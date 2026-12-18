"""Corrections manuelles et validation (MASTER_PROMPT § 7.5, règle d'or § 6).

- Valeur affichée = correction active si elle existe, sinon valeur OCR ; une relance OCR ne touche jamais une
  correction (elle crée seulement une anomalie si les pièces disent autre chose).
- Contrôles à la saisie : RIB (24 chiffres, clé modulo 97 exacte, sinon refusé) → banque déduite du code banque,
  score RIB 100 % « saisie manuelle vérifiée » ; date jj/mm/aaaa ; heures : total = heures/semaine × semaines ;
  année AAAA-AAAA ; grade : verdict choisi avec un libellé EXACT de la table des grades.
- Validation : instantané des valeurs affichées ; si une valeur change ensuite → « validé puis modifié » (bleu).
"""
import datetime as dt
import re

from ocr_dossiers import config as C
from ocr_dossiers import rib as RIBM

from ..db import dumps, loads, now_iso
from .results import OCR_FIELDS, displayed, fmt

EDITABLE = ["grade_check", "etab", "diplomes", "specialite", "cin", "secteur", "piece_i", "contrat", "diplome_ok",
            "cv", "attest_m", "date", "total_h", "h_sem", "semaines", "annee", "rib", "banque"]
CONTRAT_CHOICES = {"Oui – signé et légalisé": "OK", "Non signé par le vacataire": "KO", "Signé – NON légalisé": "KO",
                   "Signé – légalisation à vérifier": "AV", "Signature à vérifier": "AV",
                   "Oui – signature et légalisation à vérifier": "AV", "Non": None}
CHOICES = {
    "contrat": list(CONTRAT_CHOICES), "secteur": ["Public", "Privé", "Militaire"], "cv": ["Oui", "Non"],
    "diplome_ok": ["Oui", "Non", "À vérifier"],
}
AUTO = "auto : "                       # corrections déduites d'une autre (banque et score RIB d'un RIB saisi)


class CorrectionError(ValueError):
    pass


def _current(db, tid):
    res = db.one("SELECT * FROM result WHERE teacher_id=? AND is_current=1", (tid,))
    ovs = db.q("SELECT * FROM override WHERE teacher_id=? AND active=1 ORDER BY id", (tid,))
    return res, ovs


def _parse_date(v):
    m = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*", v or "")
    if not m:
        raise CorrectionError("Date attendue au format jj/mm/aaaa (ex. 15/09/2026).")
    try:
        d = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        raise CorrectionError("Cette date n'existe pas.") from None
    if not dt.date(2000, 1, 1) <= d <= dt.date.today():
        raise CorrectionError("Date impossible (avant 2000 ou dans le futur).")
    return d


def _int(v, label, lo, hi):
    if str(v).strip() == "":
        return None
    if not re.fullmatch(r"\s*\d{1,3}\s*", str(v)):
        raise CorrectionError(f"{label} : nombre entier attendu.")
    n = int(v)
    if not lo <= n <= hi:
        raise CorrectionError(f"{label} : valeur impossible ({n}).")
    return n


def _grade_labels():
    from ..state import get_state
    from . import referentials  # libellés exacts de la table courante (Paramètres)
    return [r[0] for r in referentials.grade_table(get_state().db).rows]


def grade_choices():
    return ["Conforme (contrôle manuel)"] + [f"Non conforme → proposé : {lab}" for lab in _grade_labels()] + \
        ["Non justifié (contrôle manuel)"]


def check_value(field, value, current_vals):
    """Contrôle et normalise une valeur saisie. Renvoie {champ: valeur} (le RIB entraîne banque et score)."""
    v = "" if value is None else str(value).strip()
    if field not in EDITABLE:
        raise CorrectionError("Ce champ ne se corrige pas à la main.")
    if field == "rib":
        digits = re.sub(r"\s", "", v).upper()
        if digits.startswith("MA") and len(digits) == 28:
            digits = digits[4:]                        # IBAN marocain → RIB
        if not re.fullmatch(r"\d{24}", digits):
            raise CorrectionError("RIB attendu : 24 chiffres (espaces acceptés).")
        if not RIBM.rib_valid(digits):
            raise CorrectionError("Clé RIB invalide : vérifiez les chiffres saisis (le RIB n'a pas été enregistré).")
        name, etat, _n = RIBM.bank(digits, 100, [])
        return {"rib": digits, "rib_score": 100, "banque": name, "_banque_etat": etat or "AV"}
    if field == "date":
        return {"date": _parse_date(v) if v else None}
    if field in ("total_h", "h_sem", "semaines"):
        label = {"total_h": "Total heures", "h_sem": "Heures/semaine", "semaines": "Total semaines"}[field]
        if v.upper().startswith("N/A"):
            return {field: "N/A – Encadrement"}
        n = _int(v, label, 1, {"total_h": 999, "h_sem": 60, "semaines": 52}[field])
        vals = {k: current_vals.get(k) for k in ("total_h", "h_sem", "semaines")}
        vals[field] = n
        if all(isinstance(vals[k], int) for k in vals) and vals["total_h"] != vals["h_sem"] * vals["semaines"]:
            raise CorrectionError(f"Heures incohérentes : {vals['total_h']} ≠ {vals['h_sem']} × {vals['semaines']}. "
                                  "Corrigez les trois valeurs ensemble.")
        return {field: n}
    if field == "annee":
        if v and not (re.fullmatch(r"(20\d\d)-(20\d\d)", v) and int(v[5:]) == int(v[:4]) + 1):
            raise CorrectionError("Année attendue sous la forme 2026-2027.")
        return {"annee": v or None}
    if field == "cin":
        u = re.sub(r"\s", "", v).upper()
        if u not in ("OUI", "NON") and not re.fullmatch(r"[A-Z]{1,2}\d{3,7}", u):
            raise CorrectionError("N° CIN attendu : 1 ou 2 lettres puis des chiffres (ex. AB123456), ou Oui / Non.")
        return {"cin": u.capitalize() if u in ("OUI", "NON") else u}
    if field == "contrat":
        if v not in CONTRAT_CHOICES:
            raise CorrectionError("Choisissez un verdict de contrat dans la liste.")
        return {"contrat": v, "_contrat_etat": CONTRAT_CHOICES[v]}
    if field == "grade_check":
        if v == "Conforme (contrôle manuel)":
            return {"grade_check": v, "_grade_etat": "OK"}
        if v == "Non justifié (contrôle manuel)":
            return {"grade_check": v, "_grade_etat": "NJ"}
        if v.startswith("Non conforme → proposé : ") and v.split(" : ", 1)[1] in _grade_labels():
            return {"grade_check": v, "_grade_etat": "KO"}
        raise CorrectionError("Le grade proposé doit être un libellé exact de la table des grades (liste).")
    if field in CHOICES and v not in CHOICES[field]:
        raise CorrectionError("Choisissez une valeur dans la liste : " + ", ".join(CHOICES[field]) + ".")
    return {field: v or None}


def correct(db, tid, field, value, comment="", user_id=1):
    res, ovs = _current(db, tid)
    vals, _corr = displayed(res, ovs)
    new = check_value(field, value, vals)
    ocr = loads(res["values_json"], {}) if res else {}
    ts = now_iso()
    with db.tx() as c:
        for k, v in new.items():
            c.execute("UPDATE override SET active=0 WHERE teacher_id=? AND field=? AND active=1", (tid, k))
            c.execute("INSERT INTO override(teacher_id, field, old_value, new_value, ocr_value, comment, verified, "
                      "created_at, user_id, active) VALUES (?,?,?,?,?,?,?,?,?,1)",
                      (tid, k, dumps(vals.get(k)), dumps(v), dumps(ocr.get(k)),
                       comment if k == field else AUTO + f"déduit de « {field} »", int(field == "rib"), ts, user_id))
    return new


def revert(db, tid, field, user_id=1):
    """Annule la correction d'un champ (et les corrections qui en étaient déduites) : retour à la valeur OCR."""
    with db.tx() as c:
        c.execute("UPDATE override SET active=0 WHERE teacher_id=? AND active=1 AND (field=? OR comment=?)",
                  (tid, field, AUTO + f"déduit de « {field} »"))
        if field in ("contrat", "grade_check"):
            c.execute("UPDATE override SET active=0 WHERE teacher_id=? AND active=1 AND field=?",
                      (tid, {"contrat": "_contrat_etat", "grade_check": "_grade_etat"}[field]))


def set_dispense(db, tid, confirm, comment="", user_id=1):
    """Confirmation « autorisation non requise » (D-124) : correction « _aut_dispense », jamais touchée par l'OCR."""
    from .dispense import CONFIRMED, FIELD, status
    res, ovs = _current(db, tid)
    if not res:
        raise CorrectionError("Dossier pas encore traité.")
    vals, _c = displayed(res, ovs)
    if confirm and status(vals)["code"] != "a_confirmer":
        raise CorrectionError("Rien à confirmer : la dispense d'autorisation ne dépend pas d'une confirmation pour ce "
                              "dossier.")
    with db.tx() as c:
        c.execute("UPDATE override SET active=0 WHERE teacher_id=? AND field=? AND active=1", (tid, FIELD))
        if confirm:
            c.execute("INSERT INTO override(teacher_id, field, old_value, new_value, ocr_value, comment, verified, "
                      "created_at, user_id, active) VALUES (?,?,?,?,?,?,1,?,?,1)",
                      (tid, FIELD, dumps(vals.get(FIELD)), dumps(CONFIRMED), dumps(None), comment, now_iso(), user_id))


def history(db, tid):
    """Historique complet : corrections, validations, imports SI, traitements OCR."""
    ev = []
    for o in db.q("SELECT * FROM override WHERE teacher_id=? AND field NOT LIKE '\\_%' ESCAPE '\\' ORDER BY id", (tid,)):
        ev.append({"at": o["created_at"], "type": "correction", "text":
                   f"{C.LABELS.get(o['field'], o['field'])} : « {fmt(loads(o['old_value'])) or 'vide'} » → "
                   f"« {fmt(loads(o['new_value'])) or 'vide'} »" + (f" – {o['comment']}" if o["comment"] else "") +
                   ("" if o["active"] else " (remplacée ou annulée)")})
    for o in db.q("SELECT * FROM override WHERE teacher_id=? AND field='_aut_dispense' ORDER BY id", (tid,)):
        ev.append({"at": o["created_at"], "type": "correction", "text": "Autorisation non requise : confirmé" +
                   (f" – {o['comment']}" if o["comment"] else "") + ("" if o["active"] else " (retiré)")})
    for v in db.q("SELECT * FROM validation WHERE teacher_id=? ORDER BY id", (tid,)):
        ev.append({"at": v["validated_at"], "type": "validation", "text": "Dossier validé" +
                   (f" – {v['comment']}" if v["comment"] else "") + ("" if v["active"] else " (validation retirée)")})
    for c in db.q("SELECT c.*, i.committed_at FROM si_change c JOIN si_import i ON i.id=c.import_id WHERE c.teacher_id=?",
                  (tid,)):
        ev.append({"at": c["committed_at"], "type": "SI", "text": f"Import SI : {c['kind']}" +
                   (f" – {c['field']} : {c['old_value'] or 'vide'} → {c['new_value'] or 'vide'}" if c["field"] else "")})
    for r in db.q("SELECT computed_at, score FROM result WHERE teacher_id=? ORDER BY id", (tid,)):
        ev.append({"at": r["computed_at"], "type": "OCR", "text": f"Analyse des pièces (score {r['score']} %)"})
    return sorted(ev, key=lambda e: e["at"] or "", reverse=True)


# ----------------------------------------------------------------------- validation
SNAP_FIELDS = [k for k in OCR_FIELDS if k not in ("obs", "score")]


def snapshot(db, tid):
    res, ovs = _current(db, tid)
    vals, _ = displayed(res, ovs)
    return {k: fmt(vals.get(k)) for k in SNAP_FIELDS}


def validate(db, tid, comment="", user_id=1):
    with db.tx() as c:
        c.execute("UPDATE validation SET active=0 WHERE teacher_id=? AND active=1", (tid,))
        c.execute("INSERT INTO validation(teacher_id, validated_at, comment, user_id, snapshot_json, active) "
                  "VALUES (?,?,?,?,?,1)", (tid, now_iso(), comment, user_id, dumps(snapshot(db, tid))))


def unvalidate(db, tid):
    with db.tx() as c:
        c.execute("UPDATE validation SET active=0 WHERE teacher_id=? AND active=1", (tid,))


def changed_since_validation(db, tid, current=None):
    """Champs modifiés depuis la validation : [(champ, avant, maintenant)] ; None si le dossier n'est pas validé."""
    v = db.one("SELECT snapshot_json FROM validation WHERE teacher_id=? AND active=1", (tid,))
    if not v:
        return None
    snap = loads(v["snapshot_json"], {})
    cur = current or snapshot(db, tid)
    return [(k, snap.get(k, ""), cur.get(k, "")) for k in SNAP_FIELDS if str(snap.get(k, "")) != str(cur.get(k, ""))]
