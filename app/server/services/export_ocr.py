"""Export « Format modèle OCR » (décisions D-023, D-031) : même fichier que la v1.8, écrit par `excel_io`.

Disposition réelle du fichier de travail : Nom, Prenom, Departement d'attache (C), Grade (D), puis les colonnes du
modèle ; NOTE / VALIDATION, CONTRÔLE GRADE (C), RIB, SCORE RIB, BANQUE sont ajoutées par `excel_io` comme en v1.8.
Colonnes SI supplémentaires cochées : à droite, titrées « SI – <titre> » (le préfixe empêche toute confusion avec
les colonnes retrouvées par leur titre).
"""
import datetime as dt
import glob
import os

from ocr_dossiers import excel_io
from openpyxl import load_workbook
from openpyxl.styles import Font

from .. import paths
from ..db import loads
from . import bundles
from .results import LATEST_RECORDS, displayed

DEPT_TITLE = " Departement d'attache"


def build_template(dst):
    """Copie du modèle avec la colonne « Departement d'attache » insérée en C (avant Grade)."""
    wb = load_workbook(os.path.join(paths.referentiels_dir(), "Template_OCR.xlsx"))
    ws = wb.worksheets[0]
    merged = [str(r) for r in ws.merged_cells.ranges]
    for r in merged:
        ws.unmerge_cells(r)
    ws.insert_cols(3)
    ws["C2"] = DEPT_TITLE
    ws["C2"].font = Font(bold=True)
    if "N1:R1" in merged:
        ws["O1"] = ws["N1"].value
        ws["N1"] = None
        ws.merge_cells("O1:S1")
    wb.save(dst)


def export(db, out_path, teacher_ids, si_columns=(), today=None):
    """Écrit le fichier dans out_path. teacher_ids : ordre des lignes."""
    today = today or dt.date.today()
    work = out_path + ".work.xlsx"
    build_template(work)
    teachers = {t["id"]: t for t in db.q("SELECT * FROM teacher")}
    from .formatting import display_si  # téléphones au format +212, RIB illisibles signalés
    m = db.one("SELECT mapping_json FROM field_mapping WHERE is_current=1 ORDER BY id DESC LIMIT 1")
    mapping = loads(m["mapping_json"], {}) if m else {}
    records = {r["teacher_id"]: display_si(loads(r["raw_json"], {}), mapping) for r in db.q(LATEST_RECORDS)}
    wb = load_workbook(work)
    ws = wb.worksheets[0]
    rows = {}
    for i, tid in enumerate(teacher_ids):
        t = teachers[tid]
        r = 3 + i
        ws.cell(r, 1, t["nom"])
        ws.cell(r, 2, t["prenom"])
        ws.cell(r, 3, t["departement"] or None)
        ws.cell(r, 4, t["grade_si"] or None)
        rows[tid] = r
    wb.save(work)

    results, details = {}, {}
    for tid, r in rows.items():
        t = teachers[tid]
        res = db.one("SELECT * FROM result WHERE teacher_id=? AND is_current=1", (tid,))
        if not res:
            continue
        ovs = db.q("SELECT * FROM override WHERE teacher_id=? AND active=1 ORDER BY id", (tid,))
        vals, corrected = displayed(res, ovs)
        doubtful = set(loads(res["doubtful_json"], [])) - corrected
        from .dispense import adjust_notes
        notes = adjust_notes(loads(res["notes_json"], []), vals, loads(res["values_json"], {}))
        results[r] = {"vals": vals, "doubtful": doubtful, "notes": notes}
        details[(t["nom"], t["prenom"])] = [tuple(d) for d in loads(res["detail_json"], [])]
    unassigned = [d["rel_path"] for d in bundles.unassigned(db)]
    excel_io.write_results(work, results, details, unassigned, today)
    for b in glob.glob(os.path.join(os.path.dirname(work), "Sauvegardes", "*.work_sauvegarde_*")):
        try:
            os.remove(b)
        except OSError:
            pass

    wb = load_workbook(work)
    ws = wb.worksheets[0]
    col = excel_io.resolve_columns(ws)
    # NOTE / VALIDATION depuis les validations de l'application
    for tid, r in rows.items():
        v = db.one("SELECT validated_at, comment FROM validation WHERE teacher_id=? AND active=1 ORDER BY id DESC "
                   "LIMIT 1", (tid,))
        if v:
            d = dt.datetime.fromisoformat(v["validated_at"]).astimezone().strftime("%d/%m/%Y")
            ws[f"{col['note']}{r}"] = f"Validé le {d}" + (f" – {v['comment']}" if v["comment"] else "")
    # colonnes SI supplémentaires, à droite
    last = ws.max_column
    for j, h in enumerate(si_columns, start=1):
        c = ws.cell(2, last + j, "SI – " + h)
        c.font = Font(bold=True)
        for tid, r in rows.items():
            val = records.get(tid, {}).get(h, "")
            ws.cell(r, last + j, val if val != "" else None)
    if "Légende" in wb.sheetnames:
        lg = wb["Légende"]
        for row in lg.iter_rows():
            if row[0].value == "Dernière sauvegarde":
                row[0].value = "Produit par"
                row[1].value = f"Application Contrôle des dossiers – export du {today.strftime('%d/%m/%Y')}"
    wb.save(work)
    os.replace(work, out_path)
    try:                                              # dossier de sauvegarde créé par excel_io, s'il est vide
        os.rmdir(os.path.join(os.path.dirname(work), "Sauvegardes"))
    except OSError:
        pass
    return out_path
