"""Export « prêt pour paiement » (3.22, D-131) : aperçu, réglages (taux horaires), Excel et état PDF."""
import datetime as dt
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..services import payment as PAY
from ..state import get_state
from .teachers import _filters

router = APIRouter()
MIME = {"pdf": "application/pdf", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


class SettingsIn(BaseModel):
    taux: dict[str, str | float | int | None] | None = None
    signatures: list[str] | None = None
    titre: str | None = None


@router.get("/payment/settings")
def get_settings():
    db = get_state().db
    return {"settings": PAY.settings(db), "grades": PAY.grades_for_rates(db)}


@router.put("/payment/settings")
def put_settings(body: SettingsIn):
    try:
        return {"settings": PAY.save_settings(get_state().db, body.model_dump(exclude_none=True))}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/payment/preview")
def preview(request: Request):
    db = get_state().db
    return {**PAY.preview(db, _filters(request)), "historique": PAY.history(db)[:10]}


class ExportIn(BaseModel):
    format: str = "xlsx"
    departement: str | None = None
    pole: str | None = None
    periode: str | None = None


@router.post("/payment/export")
def export(body: ExportIn):
    f = body.model_dump()
    fmt = f.pop("format")
    try:
        data, numero = PAY.export(get_state().db, f, fmt)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    name = f"Etat_paiement_{numero}_{dt.date.today():%Y-%m-%d}.{fmt}"
    return Response(data, media_type=MIME[fmt],
                    headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(name)}"})
