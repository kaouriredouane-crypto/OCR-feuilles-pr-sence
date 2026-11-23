"""Journal d'audit et paramètres (phase 1)."""
import os

from fastapi import APIRouter
from pydantic import BaseModel

from ocr_dossiers import config as C

from .. import paths
from ..crypto import MIN_PASSWORD
from ..db import loads
from ..logs import audit as log_audit
from ..services.ocr_queue import default_workers
from ..state import get_state

router = APIRouter()


class SettingsIn(BaseModel):
    ocr_workers: int | None = None


@router.get("/audit")
def audit():
    rows = get_state().db.q("SELECT * FROM audit_log ORDER BY id DESC LIMIT 500")
    for r in rows:
        r["details"] = loads(r.pop("details_json"), {})
    return rows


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
