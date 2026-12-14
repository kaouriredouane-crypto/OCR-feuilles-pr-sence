"""Onglet Exports : export « Format modèle OCR » (phase 1)."""
import datetime as dt
import os

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..db import loads
from ..logs import audit
from ..services import export_ocr
from ..services import results as R
from ..state import get_state, tmp_dir

router = APIRouter()


class OcrExportIn(BaseModel):
    status: str = "actif"
    segment: str = "vacataires"
    departement: str | None = None
    pole: str | None = None
    periode: str | None = None
    teacher_ids: list[int] | None = None
    si_columns: list[str] = []
    remember: bool = True


@router.get("/exports/ocr-template/options")
def options():
    db = get_state().db
    imp = db.one("SELECT headers_json FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    headers = loads(imp["headers_json"], []) if imp else []
    m = db.one("SELECT mapping_json FROM field_mapping WHERE is_current=1 ORDER BY id DESC LIMIT 1")
    mapping = loads(m["mapping_json"], {}) if m else {}
    from ..services.si_import import SENSITIVE
    return {"si_columns": [{"title": h, "sensitive": mapping.get(h) in SENSITIVE} for h in headers],
            "saved": db.get_setting("export_ocr_si_columns", [])}


@router.post("/exports/ocr-template")
def export(body: OcrExportIn):
    st = get_state()
    db = st.db
    if body.teacher_ids:
        ids = body.teacher_ids
    else:
        rows = R.grid_rows(db, {"status": body.status, "segment": body.segment, "departement": body.departement,
                                "pole": body.pole, "periode": body.periode,
                                "with_si": False})
        ids = [r["id"] for r in rows]
    if not ids:
        raise ValueError("Aucun enseignant ne correspond à ce choix.")
    if body.remember:
        db.set_setting("export_ocr_si_columns", body.si_columns)
    name = f"Controle_dossiers_{dt.date.today().strftime('%Y-%m-%d')}.xlsx"
    out = os.path.join(tmp_dir(), os.urandom(6).hex() + "-" + name)
    export_ocr.export(db, out, ids, body.si_columns)
    from ..services import operations as OPS
    OPS.log(db, "export", "Export « Format modèle OCR » (Excel)", reason="le fichier a quitté l'application")
    audit(db, "export « Format modèle OCR »", None, None, {"enseignants": len(ids),
                                                         "colonnes SI": len(body.si_columns)})
    return FileResponse(out, filename=name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ----------------------------------------------------------------------- exports personnalisables (phase 3)
class CustomIn(BaseModel):
    name: str = "Export"
    fields: list[str]
    filters: dict = {}
    format: str = "xlsx"
    mask: bool = True
    teacher_ids: list[int] | None = None
    filter_label: str = ""


class TemplateIn(BaseModel):
    name: str
    fields: list[str]
    filters: dict = {}
    format: str = "xlsx"
    mask: bool = True


@router.get("/exports/custom/catalog")
def custom_catalog():
    from ..services import export_custom as X
    db = get_state().db
    return {"fields": X.catalog(db), "templates": X.templates(db)}


@router.post("/exports/custom")
def custom_export(body: CustomIn):
    import re

    from fastapi.responses import Response

    from ..services import export_custom as X
    db = get_state().db
    data, ext, mime, n = X.render(db, body.model_dump())
    safe = re.sub(r"[^\w\-]+", "_", body.name, flags=re.UNICODE).strip("_") or "Export"
    name = f"{safe}_{dt.date.today().strftime('%Y-%m-%d')}.{ext}"
    from ..services import operations as OPS
    OPS.log(db, "export", f"Export personnalisé « {body.name} » ({ext}, {n} enseignant(s))",
            reason="le fichier a quitté l'application")
    audit(db, "export personnalisé", None, None, {"modèle": body.name, "format": ext, "enseignants": n,
                                                  "champs": len(body.fields), "masquage": "oui" if body.mask else "non"})
    from urllib.parse import quote
    return Response(data, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(name)}"})


@router.post("/exports/custom/templates")
def create_template(body: TemplateIn):
    from ..services import export_custom as X
    db = get_state().db
    from ..services import operations as OPS
    with OPS.operation(db, "modele_export", f"Modèle d'export « {body.name} » créé"):
        tid = X.save_template(db, body.name, body.fields, body.filters, body.format, body.mask)
    audit(db, "modèle d'export créé", "export_template", tid, {"nom": body.name})
    return {"id": tid}


@router.put("/exports/custom/templates/{tid}")
def update_template(tid: int, body: TemplateIn):
    from ..services import export_custom as X
    db = get_state().db
    from ..services import operations as OPS
    with OPS.operation(db, "modele_export", f"Modèle d'export « {body.name} » modifié"):
        X.save_template(db, body.name, body.fields, body.filters, body.format, body.mask, tid)
    audit(db, "modèle d'export modifié", "export_template", tid, {"nom": body.name})
    return {"id": tid}


@router.delete("/exports/custom/templates/{tid}")
def delete_template(tid: int):
    from ..services import export_custom as X
    db = get_state().db
    from ..services import operations as OPS
    nm = db.val("SELECT name FROM export_template WHERE id=?", (tid,)) or ""
    with OPS.operation(db, "modele_export", f"Modèle d'export « {nm} » supprimé"):
        name = X.delete_template(db, tid)
    audit(db, "modèle d'export supprimé", "export_template", tid, {"nom": name})
    return {"ok": True}
