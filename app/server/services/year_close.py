"""Clôture d'année (3.23, D-132) : archive figée de l'année, passage à l'année suivante, heures à confirmer.

Choix de l'utilisateur (20/12/2026) :
- tout ce qui a été fourni reste valable l'année suivante (CIN non expirée, diplômes, CV, RIB certain, attestation de
  travail, contrat) : **seule l'autorisation de l'année est à présenter de nouveau** (elle est déjà rattachée à son
  année : l'ancienne ne compte plus dès que l'année courante change) ;
- les validations sont **gardées** ; quand l'autorisation de la nouvelle année arrive avec d'autres heures, le dossier
  passe « Validé – heures à confirmer » : personne n'est payé sur des heures non relues (un clic les confirme) ;
- l'année clôturée reste consultable en lecture seule dans l'application, et un fichier d'archive chiffré (format de
  la sauvegarde complète, sans les pièces) est produit ;
- la clôture s'annule depuis le journal des opérations tant que rien n'a été fait dans la nouvelle année ; ensuite,
  par la sauvegarde « avant-cloture-<année> » faite juste avant.
"""
import base64
import datetime as dt
import json
import os
import re
import zlib

from ..db import dumps, loads, now_iso
from . import operations as OPS
from . import periods as P

SETTING = "clotures"
AUT_KEYS = ("date", "total_h", "h_sem", "semaines", "annee")      # valeurs tirées de l'autorisation (moteur)
BADGE = "Validé – heures à confirmer"
# opérations qui montrent qu'on a déjà travaillé dans la nouvelle année (la clôture ne s'annule plus au journal)
WORK_KINDS = {"correction", "correction_annulee", "validation", "devalidation", "import_si", "import_pieces",
              "rattachement", "fusion", "liste_activite", "traitement", "reclassement", "ajout_piece", "reserve",
              "reserve_retour", "reserve_decision", "reserve_auto", "profil", "statut_periode", "deplacement_piece",
              "relance", "cloture"}


def next_year(y):
    a = int(y.split("-")[0])
    return f"{a + 1}-{a + 2}"


def closures(db):
    return list(db.get_setting(SETTING) or [])


def current_closure(db):
    """Clôture qui a ouvert l'année courante (None si l'année courante n'a pas été ouverte par une clôture)."""
    cur = P.current_year(db)
    return next((c for c in reversed(closures(db)) if c["nouvelle"] == cur), None)


def hours_only(changed_fields, validated_at, closure):
    """Vrai si un dossier validé avant la clôture n'a changé que par la nouvelle autorisation (heures, date, année)."""
    return bool(closure and changed_fields and validated_at and validated_at <= closure["at"]
                and set(changed_fields) <= set(AUT_KEYS))


# ------------------------------------------------------------------ aperçu
def preview(db):
    from . import dashboard as D
    from . import payment as PAY
    from . import results as R
    from .update import busy_reason
    cur = P.current_year(db)
    rows = R.grid_rows(db, {"status": "actif", "segment": "vacataires", "with_si": False})
    valid = [r for r in rows if any(b.startswith("Validé") for b in r["badges"])]
    prets = [r for r in valid if D.pret_paiement(r) and "Validé" in r["badges"]]
    hist = PAY.history(db)
    since = (closures(db)[-1]["at"] if closures(db) else "")
    etats = [h for h in hist if h["at"] >= since]
    warn = []
    if not etats and prets:
        warn.append(f"{len(prets)} dossier(s) validé(s) et prêt(s) pour paiement, mais aucun état de paiement n'a été "
                    "édité depuis la dernière clôture.")
    if len(valid) < len(rows):
        warn.append(f"{len(rows) - len(valid)} dossier(s) actif(s) non validé(s) : ils passent tels quels dans la "
                    "nouvelle année (rien n'est perdu).")
    return {"annee": cur, "nouvelle": next_year(cur), "actifs": len(rows), "valides": len(valid),
            "prets": len(prets), "etats": len(etats), "avertissements": warn, "occupe": busy_reason(db),
            "deja_cloturee": any(c["annee"] == cur for c in closures(db)) and not _undone(db, cur)}


def _undone(db, annee):
    return db.one("SELECT id FROM year_archive WHERE annee=?", (annee,)) is None


# ------------------------------------------------------------------ archive
def _pack(obj):
    return base64.b64encode(zlib.compress(json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"), 6)).decode()


def _unpack(s):
    return json.loads(zlib.decompress(base64.b64decode(s)).decode("utf-8"))


ROW_KEYS = ("id", "nom", "prenom", "departement", "pole", "grade_si", "statut_si", "status", "badges", "aut_verdict",
            "aut_annees", "periodes", "relance", "traite_le", "valide_le", "_st")


def _snapshot(db):
    from . import dashboard as D
    from . import payment as PAY
    from . import results as R
    rows = R.grid_rows(db, {"status": "tous", "segment": "tous", "with_si": False})
    keep = []
    for r in rows:
        x = {k: r.get(k) for k in ROW_KEYS}
        x.update({k: r.get(k) for k in R.OCR_FIELDS})
        x["pret_paiement"] = D.pret_paiement(r)
        keep.append(x)
    dash = D.compute(db, {"status": "actif", "segment": "vacataires"})
    since = (closures(db)[-1]["at"] if closures(db) else "")
    etats = [h for h in PAY.history(db) if h["at"] >= since]
    return {"rows": keep, "kpis": {k: v.get("value") for k, v in dash["kpis"].items()}, "etats": etats,
            "labels": R.OCR_LABELS}


def close(state, annee_tapee):
    """Clôture l'année courante. Renvoie {annee, nouvelle, op_id, fichier}."""
    from ..logs import audit
    from . import backups
    db = state.db
    pv = preview(db)
    if pv["occupe"]:
        raise ValueError(pv["occupe"].replace("installer la mise à jour", "clôturer l'année"))
    if pv["deja_cloturee"]:
        raise ValueError(f"L'année {pv['annee']} est déjà clôturée.")
    if (annee_tapee or "").strip() != pv["annee"]:
        raise ValueError(f"Pour confirmer, tapez exactement l'année à clôturer : {pv['annee']}.")
    cur, new = pv["annee"], pv["nouvelle"]
    backup = os.path.basename(backups.make_auto(state, f"avant-cloture-{cur}"))
    snap = _snapshot(db)
    summary = {"actifs": pv["actifs"], "valides": pv["valides"], "prets": pv["prets"], "etats": len(snap["etats"]),
               "enseignants": len(snap["rows"]), "sauvegarde": backup}
    at = now_iso()
    with OPS.operation(db, "cloture", f"Clôture de l'année {cur} (passage à {new})",
                       {"annee": cur, "nouvelle": new, "sauvegarde": backup}, keep_empty=True) as op:
        with db.tx() as c:
            c.execute("INSERT INTO year_archive(annee, closed_at, summary_json, data) VALUES (?,?,?,?)",
                      (cur, at, dumps(summary), _pack(snap)))
        db.set_setting(SETTING, closures(db) + [{"annee": cur, "nouvelle": new, "at": at, "sauvegarde": backup}])
        db.set_setting("annee_courante", new)
        oid = op["id"]
    fichier = archive_file(state, cur)
    audit(db, "année clôturée", details={"annee": cur, "nouvelle": new, "enseignants": summary["enseignants"],
                                         "fichier": os.path.basename(fichier)})
    return {"annee": cur, "nouvelle": new, "op_id": oid, "fichier": os.path.basename(fichier), "sauvegarde": backup}


def archive_dir(db):
    from . import backups
    d = os.path.join(backups.backup_dir(db), "archives")
    os.makedirs(d, exist_ok=True)
    return d


def archive_file(state, annee):
    """Fichier d'archive chiffré de l'année (format de la sauvegarde complète, sans les pièces)."""
    from . import backups
    path = os.path.join(archive_dir(state.db), f"Archive_annee_{annee}.cdsave")
    backups.export_full(state, path, with_pieces=False)
    return path


def check_undo(db, op):
    """Refuse l'annulation si l'on a déjà travaillé dans la nouvelle année (la sauvegarde d'avant reste possible)."""
    marks = ",".join("?" * len(WORK_KINDS))
    later = db.q(f"SELECT kind, label FROM operation WHERE id>? AND state='active' AND kind IN ({marks})",
                 (op["id"], *sorted(WORK_KINDS)))
    if later:
        d = loads(op["details_json"], {})
        raise ValueError(
            f"La clôture ne peut plus être annulée ici : du travail a déjà été fait dans l'année {d.get('nouvelle')} "
            f"({len(later)} opération(s), dont « {later[0]['label']} »). Pour revenir en arrière, restaurez la "
            f"sauvegarde « {d.get('sauvegarde')} » (Paramètres › Sauvegardes) : le travail fait depuis serait perdu.")


# ------------------------------------------------------------------ consultation
def archives(db):
    return [{"annee": a["annee"], "closed_at": a["closed_at"], **loads(a["summary_json"], {})}
            for a in db.q("SELECT annee, closed_at, summary_json FROM year_archive ORDER BY annee DESC")]


def archive(db, annee):
    a = db.one("SELECT * FROM year_archive WHERE annee=?", (annee,))
    if not a:
        raise ValueError(f"Aucune archive pour l'année {annee}.")
    return _unpack(a["data"])


def _norm(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "").lower()) if unicodedata.category(c) != "Mn")


def archive_rows(db, annee, q="", limit=500):
    """Lignes de l'archive (lecture seule), CIN et RIB masqués (4 derniers caractères) à l'écran."""
    from ..logs import mask_value
    data = archive(db, annee)
    words = [w for w in _norm(q).split() if w]
    out = []
    for r in data["rows"]:
        if words and not all(w in _norm(f"{r['nom']} {r['prenom']} {r['departement']} {r['grade_si']}") for w in words):
            continue
        out.append({**r, "cin": mask_value(r.get("cin")), "rib": mask_value(r.get("rib"))})
    return {"annee": annee, "total": len(data["rows"]), "n": len(out), "rows": out[:limit], "kpis": data["kpis"],
            "etats": data["etats"], "labels": data["labels"]}


def archive_xlsx(db, annee):
    """Liste complète de l'année clôturée (valeurs figées, couleurs des statuts) : CIN et RIB masqués."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    from ..logs import mask_value
    from .results import OCR_FIELDS
    data = archive(db, annee)
    labels = data["labels"]
    fields = [k for k in OCR_FIELDS if k != "obs"] + ["obs"]
    cols = ([("nom", "Nom"), ("prenom", "Prénom"), ("departement", "Département d'attache"), ("grade_si", "Grade (SI)"),
             ("statut_si", "Statut SI"), ("status", "État")] + [(k, labels.get(k, k)) for k in fields]
            + [("aut_verdict", f"Autorisation {annee}"), ("valide_le", "Validé le"),
               ("pret_paiement", "Prêt pour paiement")])
    fills = {"ok": "C6EFCE", "ko": "FFC7CE", "av": "FFEB9C", "absent": "FFC7CE", "corrige": "DDEBF7"}
    wb = Workbook()
    ws = wb.active
    ws.title = f"Année {annee}"
    ws.append([t for _k, t in cols])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E79")
    for r in data["rows"]:
        vals = []
        for k, _t in cols:
            v = r.get(k)
            if k in ("cin", "rib"):
                v = mask_value(v)
            elif k == "pret_paiement":
                v = "Oui" if v else "Non"
            elif k == "valide_le" and v:
                v = _fr(v)
            vals.append(v if not isinstance(v, (list, dict)) else ", ".join(map(str, v)))
        ws.append(vals)
        st = r.get("_st") or {}
        for j, (k, _t) in enumerate(cols, 1):
            if st.get(k) in fills:
                ws.cell(ws.max_row, j).fill = PatternFill("solid", fgColor=fills[st[k]])
    for j in range(1, len(cols) + 1):
        ws.column_dimensions[get_column_letter(j)].width = 18
    ws.freeze_panes = "C2"
    k = wb.create_sheet("Indicateurs")
    k.append(["Clôture de l'année", annee])
    for name, v in (data["kpis"] or {}).items():
        k.append([name, v])
    e = wb.create_sheet("États de paiement")
    e.append(["N°", "Édité le", "Périmètre", "Enseignants", "Heures", "Montant", "Empreinte"])
    for h in data["etats"]:
        e.append([h["numero"], _fr(h["at"]), h["perimetre"], h["n"], h["heures"], h["montant"], h["empreinte"]])
    import io
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _fr(iso):
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", str(iso or ""))
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else str(iso or "")


# ------------------------------------------------------------------ heures à confirmer
def hours_to_confirm(db):
    from . import overrides as OV
    from . import results as R
    rows = [r for r in R.grid_rows(db, {"status": "actif", "segment": "tous", "with_si": False}) if BADGE in r["badges"]]
    out = []
    for r in rows:
        ch = {k: (b, n) for k, b, n in (OV.changed_since_validation(db, r["id"]) or [])}
        out.append({"teacher_id": r["id"], "nom": r["nom"], "prenom": r["prenom"], "departement": r["departement"],
                    "avant": {k: ch[k][0] for k in ch}, "maintenant": {k: ch[k][1] for k in ch},
                    "aut_verdict": r["aut_verdict"]})
    return out


def confirm_hours(db, tids):
    from ..logs import audit
    from . import overrides as OV
    want = {x["teacher_id"] for x in hours_to_confirm(db)}
    done = [t for t in tids if t in want]
    if not done:
        raise ValueError("Aucun de ces dossiers n'a d'heures à confirmer.")
    cur = P.current_year(db)
    with OPS.operation(db, "validation", f"Heures de l'autorisation {cur} confirmées ({len(done)} dossier(s))",
                       {"teachers": done}):
        for t in done:
            OV.validate(db, t, f"Heures de l'autorisation {cur} confirmées")
    for t in done:
        audit(db, "heures confirmées", "teacher", t, {"annee": cur})
    return len(done)


def today_year():
    return P.year_of(dt.date.today())
