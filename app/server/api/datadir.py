"""Emplacement du dossier des données : place occupée, disques, déplacement (3.15.0, D-123)."""
from fastapi import APIRouter, Request
from pydantic import BaseModel

from ..services import datadir
from ..state import get_state

router = APIRouter()


class TargetIn(BaseModel):
    target: str


@router.get("/data-location")
def location():
    st = get_state()
    return {**datadir.usage(st.db), "drives": datadir.drives(), "status": datadir.status()}


@router.post("/data-location/check")
def check(body: TargetIn):
    return datadir.check(body.target)


@router.post("/data-location/move")
def move(body: TargetIn, request: Request):
    st = get_state()
    ip = request.client.host if request.client else None
    return datadir.start_move(st, body.target, audit_ip=ip)


@router.get("/data-location/status")
def move_status():
    """Public (pas de session) : pendant le déplacement la base est fermée ; seul l'avancement est donné."""
    s = datadir.status()
    return {k: s.get(k) for k in ("state", "done", "total", "message")}
