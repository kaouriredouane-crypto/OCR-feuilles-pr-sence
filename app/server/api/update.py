"""Mise à jour en un clic (3.21, D-130) : ZIP trouvés, installation (chemin ou fichier envoyé), avancement, résultat."""
import os

from fastapi import APIRouter, Request
from pydantic import BaseModel

from ..services import update as U
from ..state import get_state, tmp_dir
from .bundles import _stream_to

router = APIRouter()


class InstallIn(BaseModel):
    path: str


@router.get("/update")
def status():
    return U.status(get_state().db)


@router.post("/update/install")
def install(body: InstallIn):
    p = body.path.strip().strip('"')
    if not os.path.isfile(p):
        raise ValueError("Fichier introuvable : " + p)
    return U.start(get_state(), p)


@router.put("/update/upload")
async def upload(request: Request, name: str = "ControleDossiers.zip"):
    """ZIP choisi avec « Choisir le fichier… » (corps brut), vérifié puis installé ; effacé après extraction."""
    if not os.path.basename(name).lower().endswith(".zip"):
        raise ValueError("Choisissez le fichier .zip de la nouvelle version.")
    dst = os.path.join(tmp_dir(), "maj-" + os.urandom(6).hex() + ".zip")
    await _stream_to(request, dst)
    try:
        return U.start(get_state(), dst, delete_after=True)
    except Exception:
        os.remove(dst)
        raise


@router.get("/update/job")
def job():
    return U.job_status() or {}


@router.post("/update/notice")
def notice():
    """Résultat de la dernière mise à jour, une seule fois (message à l'ouverture)."""
    return {"notice": U.take_notice(get_state().db)}
