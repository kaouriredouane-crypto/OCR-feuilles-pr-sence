"""Clôture d'année (3.23, D-132) : aperçu, clôture, archives (lecture seule, Excel, fichier), heures à confirmer."""
import os
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from ..services import year_close as YC
from ..state import get_state

router = APIRouter()
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class CloseIn(BaseModel):
    annee: str


class HoursIn(BaseModel):
    teacher_ids: list[int]


class ArchiveIn(BaseModel):
    annee: str


def _err(e):
    return HTTPException(400, str(e))


@router.get("/cloture")
def overview():
    db = get_state().db
    return {**YC.preview(db), "archives": YC.archives(db), "heures_a_confirmer": len(YC.hours_to_confirm(db))}


@router.post("/cloture")
def close(body: CloseIn):
    try:
        return YC.close(get_state(), body.annee)
    except ValueError as e:
        raise _err(e) from e


@router.get("/cloture/archives/{annee}")
def rows(annee: str, q: str = ""):
    try:
        return YC.archive_rows(get_state().db, annee, q)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@router.post("/cloture/archives/excel")
def excel(body: ArchiveIn):
    try:
        data = YC.archive_xlsx(get_state().db, body.annee)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    name = f"Archive_annee_{body.annee}.xlsx"
    return Response(data, media_type=XLSX, headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(name)}"})


@router.post("/cloture/archives/fichier")
def archive_file(body: ArchiveIn):
    st = get_state()
    try:
        YC.archive(st.db, body.annee)                       # l'année doit être clôturée
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    path = os.path.join(YC.archive_dir(st.db), f"Archive_annee_{body.annee}.cdsave")
    if not os.path.isfile(path):
        raise HTTPException(404, "Le fichier d'archive de cette année n'est plus dans le dossier des sauvegardes "
                                 "(« archives ») : l'année reste consultable ici et dans toute sauvegarde complète.")
    return FileResponse(path, filename=os.path.basename(path), media_type="application/octet-stream")


@router.get("/cloture/heures")
def hours():
    return {"items": YC.hours_to_confirm(get_state().db)}


@router.post("/cloture/heures")
def confirm(body: HoursIn):
    try:
        return {"confirmes": YC.confirm_hours(get_state().db, body.teacher_ids)}
    except ValueError as e:
        raise _err(e) from e
