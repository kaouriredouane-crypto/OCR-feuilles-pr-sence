"""Reprise du fichier Excel produit par la v1.8 (décisions D-028, D-032).

Pour chaque ligne reconnue : les cellules qui diffèrent des valeurs affichées sont PROPOSÉES comme corrections
manuelles (jamais appliquées sans confirmation), avec les mêmes contrôles qu'une saisie (RIB modulo 97…) ;
une note dans « NOTE / VALIDATION » devient une validation. Le fichier n'est jamais modifié.
"""
import io

from ocr_dossiers import config as C
from ocr_dossiers import excel_io
from openpyxl import load_workbook

from . import overrides as OV
from .results import displayed, fmt
from .si_import import name_key, norm_id

FIELDS = list(OV.EDITABLE)


def _grade_value(v):
    s = str(v or "").strip()
    if s.startswith("Conforme"):
        return "Conforme (contrôle manuel)"
    if s.startswith("Non justifié"):
        return "Non justifié (contrôle manuel)"
    return s


def prepare(db, filename, data: bytes):
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)
    except Exception:
        raise ValueError("Fichier Excel illisible : choisissez le fichier .xlsx produit par l'ancienne version.") from None
    ws = wb.worksheets[0]
    try:
        col = excel_io.resolve_columns(ws)
    except ValueError as e:
        raise ValueError(f"Ce fichier ne ressemble pas au fichier de l'ancienne version : {e}") from None
    teachers = db.q("SELECT id, name_key, cin_si FROM teacher WHERE status NOT IN ('fusionné','exclu','supprimé')")
    by_name: dict = {}
    by_cin: dict = {}
    for t in teachers:
        by_name.setdefault(t["name_key"], []).append(t["id"])
        if t["cin_si"]:
            by_cin[t["cin_si"]] = t["id"]
    results = {r["teacher_id"]: r for r in db.q("SELECT * FROM result WHERE is_current=1")}
    ovs: dict = {}
    for o in db.q("SELECT * FROM override WHERE active=1 ORDER BY id"):
        ovs.setdefault(o["teacher_id"], []).append(o)
    props, valids, unknown, n_rows = [], [], [], 0
    for r in range(C.FIRST_DATA_ROW, ws.max_row + 1):
        nom = ws[f"{col['nom']}{r}"].value
        pre = ws[f"{col['prenom']}{r}"].value
        if not (nom or pre):
            continue
        n_rows += 1
        cin_cell = norm_id(ws[f"{col['cin']}{r}"].value) if "cin" in col else ""
        tid = by_cin.get(cin_cell) if cin_cell else None
        if tid is None:
            cands = by_name.get(name_key(str(nom or ""), str(pre or "")), [])
            tid = cands[0] if len(cands) == 1 else None
        if tid is None:
            unknown.append(f"{nom or ''} {pre or ''}".strip())
            continue
        vals, _c = displayed(results.get(tid), ovs.get(tid))
        for k in FIELDS:
            if k not in col:
                continue
            xv = ws[f"{col[k]}{r}"].value
            if xv in (None, ""):
                continue
            xs = fmt(xv) if not isinstance(xv, float) else (str(int(xv)) if xv.is_integer() else str(xv))
            if k in ("score", "rib_score"):
                continue
            if k == "grade_check":
                if str(xs).strip() == str(fmt(vals.get(k)) or "").strip():
                    continue
                xs = _grade_value(xs)
            if str(xs).strip() != str(fmt(vals.get(k)) or "").strip():
                props.append({"teacher_id": tid, "nom": f"{nom or ''} {pre or ''}".strip(), "field": k,
                              "label": C.LABELS.get(k, k), "current": fmt(vals.get(k)) or "", "excel": str(xs)})
        if "note" in col:
            note = ws[f"{col['note']}{r}"].value
            if note not in (None, "") and not db.one("SELECT id FROM validation WHERE teacher_id=? AND active=1", (tid,)):
                valids.append({"teacher_id": tid, "nom": f"{nom or ''} {pre or ''}".strip(), "note": str(note)})
    draft = {"filename": filename, "rows": n_rows, "proposals": props, "validations": valids, "unknown": unknown}
    db.set_setting("migration_draft", draft)
    return summary(draft)


def summary(draft):
    return {"filename": draft["filename"], "rows": draft["rows"], "n_proposals": len(draft["proposals"]),
            "n_validations": len(draft["validations"]), "unknown": draft["unknown"][:200],
            "n_unknown": len(draft["unknown"]),
            "proposals": [dict(p, index=i) for i, p in enumerate(draft["proposals"])][:3000],
            "validations": draft["validations"][:500]}


def apply(db, indexes=None, with_validations=True):
    draft = db.get_setting("migration_draft")
    if not draft:
        raise ValueError("Aucune reprise en cours : choisissez d'abord le fichier.")
    chosen = range(len(draft["proposals"])) if indexes is None else indexes
    done, refused = 0, []
    comment = f"Repris du fichier v1.8 « {draft['filename']} »"
    for i in chosen:
        p = draft["proposals"][i]
        try:
            OV.correct(db, p["teacher_id"], p["field"], p["excel"], comment)
            done += 1
        except ValueError as e:
            refused.append({"nom": p["nom"], "champ": p["label"], "valeur": p["excel"], "raison": str(e)})
    nv = 0
    if with_validations:
        for v in draft["validations"]:
            OV.validate(db, v["teacher_id"], f"{v['note']} ({comment})")
            nv += 1
    db.set_setting("migration_draft", None)
    return {"corrections": done, "refusees": refused, "validations": nv}
