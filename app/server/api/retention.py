"""Durées de conservation et effacement contrôlé (3.27, D-136) : échéances, exclusions, effacement, procès-verbal."""
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from ..logs import audit
from ..services import operations as OPS
from ..services import retention as RT
from ..state import get_state

router = APIRouter()


class SettingsIn(BaseModel):
    pieces_years: int | None = None
    archive_years: int | None = None


class ExclusionIn(BaseModel):
    motif: str = ""
    exclu: bool = True


class EraseIn(BaseModel):
    confirmation: str = ""


def _err(e):
    return HTTPException(400, str(e))


@router.get("/conservation")
def overview():
    db = get_state().db
    RT.purge_safety_copies(db)
    d = RT.due(db)
    hist = [{k: r.get(k) for k in ("numero", "at", "dossiers", "pieces", "archives", "exclus", "copie", "copie_expire",
                                   "copie_detruite")} for r in reversed(RT.runs(db))]
    return {**d, "historique": hist, "copie_jours": RT.SAFETY_DAYS, "mot": RT.CONFIRM_WORD}


@router.put("/conservation/reglages")
def save(body: SettingsIn):
    db = get_state().db
    try:
        with OPS.operation(db, "parametre", "Durées de conservation"):
            s = RT.save_settings(db, body.model_dump())
    except ValueError as e:
        raise _err(e) from e
    audit(db, "durées de conservation", details=s)
    return s


@router.post("/conservation/exclusions/{tid}")
def exclusion(tid: int, body: ExclusionIn):
    try:
        RT.set_exclusion(get_state().db, tid, body.motif, body.exclu)
    except ValueError as e:
        raise _err(e) from e
    return {"ok": True}


@router.post("/conservation/effacer")
def erase(body: EraseIn):
    try:
        r = RT.erase(get_state(), body.confirmation)
    except ValueError as e:
        raise _err(e) from e
    return {k: r[k] for k in ("numero", "dossiers", "pieces", "archives", "copie", "copie_expire")}


@router.post("/conservation/pv/{numero}")
def pv(numero: str):
    try:
        data = RT.pv_pdf(get_state().db, numero)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    name = f"Proces-verbal_effacement_{numero}.pdf"
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(name)}"})
