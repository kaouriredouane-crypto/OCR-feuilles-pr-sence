"""Anomalies (onglet « À traiter ») et contrôle croisé SI ↔ pièces (règle A14, MASTER_PROMPT § 7.6 et § 8.3).

Chaque anomalie a une empreinte (enseignant + type + champ) : son état « traitée » / « ignorée » (motif obligatoire)
est conservé d'un calcul à l'autre ; une anomalie qui disparaît passe « résolue automatiquement ».
Les contrôles utilisent les valeurs AFFICHÉES (corrections manuelles comprises).
"""
import datetime as dt
import re

from ocr_dossiers import config as C
from ocr_dossiers import extract as E
from rapidfuzz import fuzz

from ..db import dumps, loads, now_iso
from . import periods as P
from .formatting import rib_is_scientific
from .results import LATEST_RECORDS, displayed, fmt
from .si_import import is_permanent, norm_id

SEV = {"bloquant": 3, "à vérifier": 2, "information": 1}
TYPES = {
    "aucun_fichier": ("Aucun fichier trouvé", "bloquant"),
    "nouveau_non_traite": ("Nouveau non traité", "à vérifier"),
    "grade_ko": ("Grade non conforme", "bloquant"),
    "grade_nj": ("Grade non justifié", "à vérifier"),
    "contrat_ko": ("Contrat non signé ou non légalisé", "bloquant"),
    "contrat_av": ("Contrat à vérifier", "à vérifier"),
    "rib_0": ("RIB à 0 % (absent, illisible ou clé fausse)", "bloquant"),
    "rib_70": ("RIB à 70 % (à vérifier)", "à vérifier"),
    "banque": ("Banque à vérifier", "à vérifier"),
    "pieces": ("Pièces manquantes", "à vérifier"),
    "ecart_si": ("Écart SI ↔ pièces", "à vérifier"),
    "rib_si": ("RIB du SI illisible (format scientifique)", "à vérifier"),
    "contradiction": ("Correction contredite par une relance OCR", "à vérifier"),
    "autorisation": ("Autorisation de l'année en cours", "information"),
    "si_suspect": ("Fiche SI suspecte (vide, test, incomplète)", "à vérifier"),
    "rattachement": ("Rattachement automatique à vérifier", "à vérifier"),
    "piece_absente": ("Pièce absente du dossier partagé", "à vérifier"),
    "attestation_ancienne": ("Attestation de plus de 2 ans", "à vérifier"),      # 3.29 (D-140)
}
from .coherence import TYPES as _COH  # noqa: E402  (3.24, D-133 : contrôles entre dossiers)

TYPES.update(_COH)
# 3.25 (D-134) : relances restées sans réponse complète (dépend de la date du jour : voir sync_relances)
TYPES["relance_sans_reponse"] = ("Relances sans réponse", "à vérifier")
TIME_TYPES = ("relance_sans_reponse",)
STATES = ("ouverte", "traitée", "ignorée", "résolue automatiquement")


# ----------------------------------------------------------------------- données lues sur la carte (MRZ)
def _date_fr(iso):
    try:
        return dt.datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return "—"


def _mrz_sex(text):
    for ln in E._mrz_lines(text):
        if re.search(r"\d{7}[MF<]\d{7}", E._digits(ln[:15])):
            c = ln.ljust(30, "<")[7]
            return c if c in "MF" else None
    return None


def mrz_info(docs, pages_by_doc, detail):
    """Date de naissance (validée par son chiffre de contrôle) et sexe lus sur la zone MRZ des pages « CIN »."""
    cin_pages = {(d[0], d[1]) for d in detail or [] if str(d[2]).split(" – ")[0] == C.DOC_LABEL["CIN"]}
    out = {}
    for doc in docs:
        for p in pages_by_doc.get(doc["id"]) or []:
            if not isinstance(p, dict) or (doc["rel_path"], p.get("page")) not in cin_pages:
                continue
            m = E.parse_mrz(p.get("text", "")) or {}
            if m.get("naissance") and m.get("dob_ok") and "naissance" not in out:
                out["naissance"] = m["naissance"].isoformat()
            s = _mrz_sex(p.get("text", ""))
            if s and "sexe" not in out:
                out["sexe"] = s
    return out


def page_info(docs, pages_by_doc, detail):
    """Ce qui est gardé des pages à côté du résultat : zone MRZ de la CIN, dates des attestations (3.29, D-140)."""
    from .carryover import attestation_dates
    return {**mrz_info(docs, pages_by_doc, detail), "attestations": attestation_dates(docs, pages_by_doc, detail)}


def store_extra(db, result_id, extra):
    with db.tx() as c:
        c.execute("UPDATE result SET extra_json=? WHERE id=?", (dumps(extra), result_id))


# ----------------------------------------------------------------------- contrôle croisé SI ↔ pièces
def _bank_group(name):
    t = E.norm(name or "")
    for pat, g in C.BANK_TEXT:
        if re.search(pat, t):
            return g
    return None


def _si_date(v):
    m = re.fullmatch(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\s*", str(v or ""))
    if not m:
        return None
    try:
        return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def crosscheck(si, vals, extra):
    """[(champ, valeur SI, valeur pièces, gravité)] — seulement les champs présents des deux côtés."""
    out = []
    cin_p = str(vals.get("cin") or "")
    if si.get("cin") and re.fullmatch(r"[A-Z]{1,2}\d{3,7}", cin_p) and norm_id(si["cin"]) != cin_p:
        out.append(("N° CIN", si["cin"], cin_p, "bloquant"))
    rib_p = re.sub(r"\D", "", str(vals.get("rib") or ""))
    rib_s = re.sub(r"\D", "", str(si.get("rib") or ""))
    if len(rib_p) == 24 and len(rib_s) == 24 and rib_p != rib_s and not rib_is_scientific(si.get("rib")):
        out.append(("RIB", si["rib"], vals.get("rib"), "bloquant"))
    if si.get("banque") and vals.get("banque"):
        gs, gp = _bank_group(si["banque"]), _bank_group(vals["banque"])
        if gs and gp and gs != gp:
            out.append(("Banque", si["banque"], vals["banque"], "à vérifier"))
    if si.get("etab") and vals.get("etab") and fuzz.token_set_ratio(E.norm(si["etab"]), E.norm(vals["etab"])) < 60:
        out.append(("Établissement", si["etab"], vals["etab"], "information"))
    if si.get("specialite") and vals.get("specialite"):
        s_si = E.specialite_in(si["specialite"]) or si["specialite"]
        if E.norm(str(s_si)) != E.norm(str(vals["specialite"])) and \
                fuzz.token_set_ratio(E.norm(si["specialite"]), E.norm(vals["specialite"])) < 70:
            out.append(("Spécialité", si["specialite"], vals["specialite"], "information"))
    attendu = None
    if (si.get("n_somme") or "").strip() or E.norm(si.get("origine_public") or "").strip() in ("o", "oui"):
        attendu = "Public"
    elif (si.get("n_cnss") or "").strip():
        attendu = "Privé"
    sec = vals.get("secteur")
    if attendu and sec in ("Public", "Privé", "Militaire") and sec != attendu and \
            not (attendu == "Public" and sec == "Militaire"):        # militaire : fonction publique (D-124)
        why = "N° de Somme / établissement public" if attendu == "Public" else "N° CNSS"
        out.append(("Privé/public", f"{attendu} (d'après {why})", vals["secteur"], "à vérifier"))
    if si.get("date_naissance") and (extra or {}).get("naissance"):
        d = _si_date(si["date_naissance"])
        if d and d.isoformat() != extra["naissance"]:
            out.append(("Date de naissance", si["date_naissance"],
                        dt.date.fromisoformat(extra["naissance"]).strftime("%d/%m/%Y") + " (CIN)", "bloquant"))
    if si.get("sexe") and (extra or {}).get("sexe"):
        s = E.norm(si["sexe"]).strip()[:1].upper()
        if s in ("M", "F") and s != extra["sexe"]:
            out.append(("Sexe", si["sexe"], extra["sexe"] + " (CIN)", "à vérifier"))
    return out


# ----------------------------------------------------------------------- calcul
def _found(db, tid, si, res, ovs, aut_hist, cur_year, is_new, quality_ok=False):
    """Anomalies d'un enseignant : {empreinte: (type, champ, message, gravité)}."""
    out = {}

    def add(typ, field, msg, sev=None):
        out[f"{tid}|{typ}|{field or ''}"] = (typ, field, msg, sev or TYPES[typ][1])
    if not quality_ok:
        from .si_quality import STRONG, reasons
        rs = reasons(si)
        if rs:
            add("si_suspect", None, " ; ".join(t for _g, t in rs) + " – à exclure définitivement ou à confirmer",
                "bloquant" if any(g == STRONG for g, _t in rs) else "à vérifier")
    if res is None:
        if is_new:
            add("nouveau_non_traite", None, "Nouveau vacataire : dossier pas encore traité par l'OCR")
        return out
    vals, corrected = displayed(res, ovs)
    from . import dispense as DSP
    notes = DSP.adjust_notes(loads(res["notes_json"], []), vals, loads(res["values_json"], {}))
    extra = loads(res.get("extra_json"), {}) or {}
    if any(n.startswith("AUCUN FICHIER") for n in notes):
        add("aucun_fichier", None, "Aucun fichier trouvé pour cet enseignant dans les pièces importées")
    ge = vals.get("_grade_etat")
    if ge == "KO":
        add("grade_ko", "grade_check", str(vals.get("grade_check")))
    elif ge == "NJ":
        add("grade_nj", "grade_check", str(vals.get("grade_check")))
    ce = vals.get("_contrat_etat")
    if ce == "KO":
        add("contrat_ko", "contrat", str(vals.get("contrat")))
    elif ce == "AV":
        add("contrat_av", "contrat", str(vals.get("contrat")))
    rs = vals.get("rib_score")
    if "rib" in corrected:
        pass
    elif not rs:
        add("rib_0", "rib", f"RIB : {fmt(vals.get('rib')) or 'Non'}")
    elif rs < 100:
        add("rib_70", "rib", f"RIB {fmt(vals.get('rib'))} : une seule lecture ou chiffre complété")
    if vals.get("_banque_etat") == "AV":
        add("banque", "banque", f"Banque : {fmt(vals.get('banque'))}")
    miss = next((n for n in notes if n.startswith("Pièces manquantes")), None)
    if miss:
        add("pieces", None, miss)
    from . import carryover
    old = carryover.old_attestation(extra)
    if old:
        add("attestation_ancienne", None, carryover.anomaly_text(old))
    for field, sv, pv, sev in crosscheck(si, vals, extra):
        add("ecart_si", field, f"{field} : SI « {sv} » / pièces « {pv} »", sev)
    if si.get("rib") and rib_is_scientific(si["rib"]):
        add("rib_si", "rib", f"RIB du SI « {si['rib']} » : chiffres perdus par Excel ; exportez l'extrait en .xlsx")
    ocr = loads(res["values_json"], {})
    for o in ovs:
        if o["field"].startswith("_") or (o["comment"] or "").startswith("auto : "):
            continue
        at_time, now_ocr, mine = loads(o["ocr_value"]), ocr.get(o["field"]), loads(o["new_value"])
        if fmt(now_ocr) != fmt(at_time) and fmt(now_ocr) != fmt(mine) and now_ocr not in (None, "", "Non"):
            add("contradiction", o["field"], f"Les pièces indiquent « {fmt(now_ocr)} » "
                f"(corrigé manuellement en « {fmt(mine)} »)")
    if aut_hist is not None:
        from .authorizations import verdict
        txt, etat = verdict(aut_hist, cur_year, DSP.status(vals))
        if etat in ("ko", "av"):
            add("autorisation", "aut_verdict", txt)
    return out


def compute(db, teacher_ids=None):
    """Recalcule les anomalies (tous les enseignants actifs hors permanents, ou la liste donnée)."""
    from .authorizations import all_by_teacher
    teachers = db.q("SELECT id, statut_si, status, first_import_id, quality_ok, origin FROM teacher")
    last_imp = db.val("SELECT max(id) FROM si_import WHERE state='validé'")
    scope = {t["id"] for t in teachers if t["status"] == "actif" and not is_permanent(t["statut_si"])}
    todo = scope if teacher_ids is None else (set(teacher_ids) & scope)
    si = {r["teacher_id"]: loads(r["mapped_json"], {}) for r in db.q(LATEST_RECORDS)}
    results = {r["teacher_id"]: r for r in db.q("SELECT * FROM result WHERE is_current=1")}
    ovs = {}
    for o in db.q("SELECT * FROM override WHERE active=1 ORDER BY id"):
        ovs.setdefault(o["teacher_id"], []).append(o)
    aut = all_by_teacher(db)
    cur_year = P.current_year(db)
    first = {t["id"]: t["first_import_id"] for t in teachers}
    # profil ajouté à la main (3.5) : pas de ligne SI à contrôler
    qok = {t["id"]: bool(t["quality_ok"]) or t["origin"] == "manuel" for t in teachers}
    found = {}
    for tid in todo:
        found.update(_found(db, tid, si.get(tid, {}), results.get(tid), ovs.get(tid, []), aut.get(tid), cur_year,
                            first.get(tid) == last_imp, qok.get(tid, False)))
    import os as _os

    from .bundles import EFFECTIVE_LINKS, doubtful_links  # 3.5.1 : rattachements automatiques à vérifier (D-101)
    for tid, items in doubtful_links(db, todo).items():
        for did, rel, why in items:
            found[f"{tid}|rattachement|{did}"] = ("rattachement", str(did),
                                                 f"« {_os.path.basename(rel)} » rattaché automatiquement : {why}. "
                                                 "Vérifiez qu'il s'agit bien de cet enseignant (fiche : « C'est bien lui » "
                                                 "ou « Changer d'enseignant »).", TYPES["rattachement"][1])
    # 3.12 : pièce qui n'est plus dans le dossier de pièces réimporté (supprimée ou déplacée par un collègue ?)
    for r in db.q(f"""SELECT DISTINCT e.teacher_id, d.id, d.rel_path, d.absent_since FROM ({EFFECTIVE_LINKS}) e
                      JOIN document d ON d.id = e.document_id WHERE d.absent_since IS NOT NULL"""):
        if r["teacher_id"] in todo:
            found[f"{r['teacher_id']}|piece_absente|{r['id']}"] = (
                "piece_absente", str(r["id"]),
                f"« {_os.path.basename(r['rel_path'])} » n'est plus dans le dossier de pièces importé le "
                f"{_date_fr(r['absent_since'])} (supprimée ou déplacée par un collègue ?). Pour la garder : « Ignorer… » ; "
                "pour la retirer du dossier : fiche, visionneuse, « Supprimer ».", TYPES["piece_absente"][1])
    # 3.24 (D-133) : contrôles entre dossiers — toujours sur tous les vacataires actifs (un changement chez l'un
    # ouvre ou referme l'anomalie de l'autre)
    from . import coherence
    names = {t["id"]: t for t in db.q("SELECT id, nom, prenom, departement FROM teacher")}
    items = []
    for tid in scope:
        if tid not in results:
            continue
        vals, _c = displayed(results[tid], ovs.get(tid, []))
        t = names[tid]
        items.append({"id": tid, "nom": t["nom"], "prenom": t["prenom"], "departement": t["departement"],
                      "rib": fmt(vals.get("rib")), "cin": fmt(vals.get("cin")), "cin_si": si.get(tid, {}).get("cin"),
                      "total_h": fmt(vals.get("total_h")), "h_sem": fmt(vals.get("h_sem")),
                      "semaines": fmt(vals.get("semaines"))})
    for fp, (_tid, typ, field, msg) in coherence.find(db, items).items():
        found[fp] = (typ, field, msg, TYPES[typ][1])
    ts = now_iso()
    q_ids = list(todo) if teacher_ids is not None else None
    marks = ",".join("?" * len(coherence.TYPES))
    existing = {a["fingerprint"]: a for a in (
        db.q("SELECT * FROM anomaly") if q_ids is None else
        [a for i in range(0, len(q_ids), 500) for a in db.q(
            f"SELECT * FROM anomaly WHERE teacher_id IN ({','.join('?' * len(q_ids[i:i + 500]))})", q_ids[i:i + 500])]
        + db.q(f"SELECT * FROM anomaly WHERE type IN ({marks})", tuple(coherence.TYPES)))}
    with db.tx() as c:
        for fp, (typ, field, msg, sev) in found.items():
            tid = int(fp.split("|", 1)[0])
            a = existing.get(fp)
            if a is None:
                c.execute("INSERT INTO anomaly(teacher_id, type, severity, severity_rank, field, message, fingerprint, "
                          "state, created_at, updated_at) VALUES (?,?,?,?,?,?,?, 'ouverte', ?, ?)",
                          (tid, typ, sev, SEV[sev], field, msg, fp, ts, ts))
            else:
                state = "ouverte" if a["state"] == "résolue automatiquement" else a["state"]
                if a["message"] != msg or a["state"] != state or a["severity"] != sev:
                    c.execute("UPDATE anomaly SET message=?, severity=?, severity_rank=?, state=?, updated_at=?, "
                              "resolved_at=NULL WHERE id=?", (msg, sev, SEV[sev], state, ts, a["id"]))
        for fp, a in existing.items():
            in_scope = (a["teacher_id"] in todo or teacher_ids is None
                        or (a["type"] in coherence.TYPES and a["teacher_id"] in scope))
            if fp not in found and in_scope and a["state"] == "ouverte" and a["type"] not in TIME_TYPES:
                c.execute("UPDATE anomaly SET state='résolue automatiquement', resolved_at=?, updated_at=? WHERE id=?",
                          (ts, ts, a["id"]))
    return len(found)


def sync_relances(db):
    """Anomalies « relances sans réponse » : ouvertes ou refermées selon le suivi des relances et la date du jour
    (appelé à l'ouverture de l'Accueil, d'À traiter et des Relances ; hors du calcul par dossier, trop fréquent)."""
    from . import relances as RL
    if not db.val("SELECT 1 FROM relance LIMIT 1") and not db.val(
            "SELECT 1 FROM anomaly WHERE type='relance_sans_reponse' LIMIT 1"):
        return 0
    found = RL.sans_reponse_found(db)
    ts = now_iso()
    existing = {a["fingerprint"]: a for a in db.q("SELECT * FROM anomaly WHERE type='relance_sans_reponse'")}
    sev = TYPES["relance_sans_reponse"][1]
    changes = []
    for fp, (tid, field, msg) in found.items():
        a = existing.get(fp)
        if a is None:
            changes.append(("INSERT INTO anomaly(teacher_id, type, severity, severity_rank, field, message, "
                            "fingerprint, state, created_at, updated_at) VALUES (?, 'relance_sans_reponse', ?,?,?,?,?, "
                            "'ouverte', ?, ?)", (tid, sev, SEV[sev], field, msg, fp, ts, ts)))
        elif a["state"] == "résolue automatiquement" or a["message"] != msg:
            state = "ouverte" if a["state"] == "résolue automatiquement" else a["state"]
            changes.append(("UPDATE anomaly SET message=?, state=?, updated_at=?, resolved_at=NULL WHERE id=?",
                            (msg, state, ts, a["id"])))
    for fp, a in existing.items():
        if fp not in found and a["state"] == "ouverte":
            changes.append(("UPDATE anomaly SET state='résolue automatiquement', resolved_at=?, updated_at=? "
                            "WHERE id=?", (ts, ts, a["id"])))
    if changes:
        with db.tx() as c:
            for sql, args in changes:
                c.execute(sql, args)
    return len(found)


def set_state(db, aid, state, reason, user_id=1):
    if state not in ("traitée", "ignorée", "ouverte"):
        raise ValueError("État inconnu.")
    if state in ("traitée", "ignorée") and not (reason or "").strip():
        raise ValueError("Le motif est obligatoire pour marquer une anomalie « " + state + " ».")
    with db.tx() as c:
        c.execute("UPDATE anomaly SET state=?, reason=?, updated_at=? WHERE id=?",
                  (state, (reason or "").strip() or None, now_iso(), aid))


def summary(db, teacher_ids=None):
    rows = db.q("SELECT a.type, a.state, a.teacher_id FROM anomaly a JOIN teacher t ON t.id=a.teacher_id "
                "WHERE t.status='actif'")
    if teacher_ids is not None:
        rows = [r for r in rows if r["teacher_id"] in teacher_ids]
    out = {t: {"label": lab, "severity": sev, "ouverte": 0, "traitée": 0, "ignorée": 0, "résolue automatiquement": 0}
           for t, (lab, sev) in TYPES.items()}
    for r in rows:
        if r["type"] in out:
            out[r["type"]][r["state"]] += 1
    return out


def queue(db, typ=None, state="ouverte", teacher_ids=None):
    sql = ("SELECT a.*, t.nom, t.prenom, t.departement, t.pole FROM anomaly a JOIN teacher t ON t.id=a.teacher_id "
           "WHERE t.status='actif'")
    params = []
    if typ:
        sql += " AND a.type=?"
        params.append(typ)
    if state and state != "toutes":
        sql += " AND a.state=?"
        params.append(state)
    rows = db.q(sql + " ORDER BY a.severity_rank DESC, t.nom, t.prenom", params)
    if teacher_ids is not None:
        rows = [r for r in rows if r["teacher_id"] in teacher_ids]
    for r in rows:
        r["type_label"] = TYPES.get(r["type"], (r["type"],))[0]
    return rows
