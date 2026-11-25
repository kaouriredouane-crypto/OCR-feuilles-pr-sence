"""Journal d'audit et paramètres (phase 1)."""
import os

from fastapi import APIRouter, File, UploadFile
from ocr_dossiers import config as C
from pydantic import BaseModel

from .. import paths
from ..crypto import MIN_PASSWORD
from ..db import loads
from ..logs import audit as log_audit
from ..services.ocr_queue import default_workers
from ..state import get_state

router = APIRouter()


class SettingsIn(BaseModel):
    ocr_workers: int | None = None


def _audit_rows(action=None, q=None, du=None, au=None, limit=1000):
    sql, params = "SELECT * FROM audit_log WHERE 1=1", []
    if action:
        sql += " AND action=?"
        params.append(action)
    if du:
        sql += " AND at>=?"
        params.append(du)
    if au:
        sql += " AND at<=?"
        params.append(au + "T23:59:59+99:99")
    rows = get_state().db.q(sql + " ORDER BY id DESC" + (f" LIMIT {int(limit)}" if limit else ""), params)
    for r in rows:
        r["details"] = loads(r.pop("details_json"), {})
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in (r["action"] + " " + str(r["details"]) + " " + str(r["object_id"] or "")).lower()]
    return rows


@router.get("/audit")
def audit(action: str = "", q: str = "", du: str = "", au: str = "", limit: int = 1000):
    db = get_state().db
    actions = [r["action"] for r in db.q("SELECT DISTINCT action FROM audit_log ORDER BY action")]
    return {"rows": _audit_rows(action or None, q or None, du or None, au or None, min(limit, 20000)), "actions": actions}


@router.get("/audit/export")
def audit_export(action: str = "", q: str = "", du: str = "", au: str = ""):
    import datetime as dt
    import os

    from fastapi.responses import FileResponse
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from starlette.background import BackgroundTask

    from ..state import tmp_dir
    rows = _audit_rows(action or None, q or None, du or None, au or None, limit=None)
    wb = Workbook()
    ws = wb.active
    ws.title = "Journal d'audit"
    ws.append(["Date", "Heure", "Action", "Objet", "Détails", "Adresse"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        at = dt.datetime.fromisoformat(r["at"]).astimezone()
        ws.append([at.strftime("%d/%m/%Y"), at.strftime("%H:%M:%S"), r["action"],
                   f"{r['object_type'] or ''} {r['object_id'] or ''}".strip(),
                   " · ".join(f"{k} : {v}" for k, v in (r["details"] or {}).items()), r["ip"] or ""])
    for col, w in zip("ABCDEF", (12, 10, 38, 18, 80, 14), strict=True):
        ws.column_dimensions[col].width = w
    name = f"Journal_audit_{dt.date.today().strftime('%Y-%m-%d')}.xlsx"
    out = os.path.join(tmp_dir(), os.urandom(6).hex() + "-" + name)
    wb.save(out)
    log_audit(get_state().db, "journal d'audit exporté", None, None, {"lignes": len(rows)})
    return FileResponse(out, filename=name, background=BackgroundTask(lambda: os.path.exists(out) and os.remove(out)),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---- reprise du fichier Excel de la v1.8 (D-032)
class MigrationApply(BaseModel):
    indexes: list[int] | None = None
    with_validations: bool = True


@router.post("/migration")
async def migration_prepare(file: UploadFile = File(...)):
    from ..services import migration
    return migration.prepare(get_state().db, file.filename or "fichier.xlsx", await file.read())


@router.get("/migration")
def migration_get():
    from ..services import migration
    d = get_state().db.get_setting("migration_draft")
    return migration.summary(d) if d else {}


@router.post("/migration/apply")
def migration_apply(body: MigrationApply):
    from ..services import anomalies, migration
    db = get_state().db
    r = migration.apply(db, body.indexes, body.with_validations)
    anomalies.compute(db)
    log_audit(db, "reprise du fichier v1.8", None, None, {"corrections": r["corrections"],
                                                         "refusées": len(r["refusees"]), "validations": r["validations"]})
    return r


@router.delete("/migration")
def migration_cancel():
    get_state().db.set_setting("migration_draft", None)
    return {"ok": True}


@router.get("/settings")
def settings():
    db = get_state().db
    return {"ocr_workers": db.get_setting("ocr_workers") or default_workers(), "default_workers": default_workers(),
            "cpu_count": os.cpu_count(), "data_dir": paths.data_dir(), "version": paths.VERSION,
            "engine_version": C.VERSION, "min_password": MIN_PASSWORD}


@router.put("/settings")
def save(body: SettingsIn):
    db = get_state().db
    if body.ocr_workers is not None:
        if not 1 <= body.ocr_workers <= 16:
            raise ValueError("Nombre de lectures en parallèle : entre 1 et 16.")
        db.set_setting("ocr_workers", body.ocr_workers)
        log_audit(db, "paramètre modifié", "settings", "ocr_workers", {"valeur": body.ocr_workers})
    return settings()
