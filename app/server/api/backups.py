"""Sauvegardes : liste, sauvegarde immédiate, export complet .cdsave, restaurations."""
import datetime as dt
import os
import shutil

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from ..logs import audit
from ..services import backups as BK
from ..services import verification as V
from ..state import get_state, tmp_dir

router = APIRouter()


class ExportIn(BaseModel):
    with_pieces: bool = False


class RestoreAutoIn(BaseModel):
    name: str


class DirIn(BaseModel):
    dir: str | None = None


@router.get("/backups")
def list_backups():
    db = get_state().db
    return {"auto": BK.list_auto(db), "last": db.get_setting("last_backup"), "dir": BK.backup_dir(db),
            "custom_dir": db.get_setting("backup_dir"), "pending_changes": db.changes > 0,
            "interval_minutes": max(1, BK.interval_seconds() // 60), "check": V.summary(db)}


@router.post("/backups/now")
def backup_now():
    st = get_state()
    p = BK.make_auto(st, "manuelle")
    from ..services import operations as OPS
    OPS.log(st.db, "sauvegarde", "Sauvegarde manuelle", reason="une sauvegarde ne s'annule pas")
    audit(st.db, "sauvegarde manuelle", None, None, {"fichier": os.path.basename(p)})
    return {"name": os.path.basename(p)}


@router.post("/backups/export")
def export(body: ExportIn):
    st = get_state()
    name = f"Sauvegarde_ControleDossiers_{dt.datetime.now().strftime('%Y-%m-%d_%Hh%M')}.cdsave"
    out = os.path.join(tmp_dir(), os.urandom(6).hex() + "-" + name)
    BK.export_full(st, out, body.with_pieces)
    from ..services.deadlines import note_export  # 3.26 (D-135) : rappel de sauvegarde externe
    note_export(st.db)
    from ..services import operations as OPS
    OPS.log(st.db, "sauvegarde", "Sauvegarde complète exportée", reason="le fichier a quitté l'application")
    audit(st.db, "sauvegarde complète exportée", None, None, {"avec pièces": "oui" if body.with_pieces else "non"})
    return FileResponse(out, filename=name, media_type="application/octet-stream",
                        background=BackgroundTask(lambda: os.remove(out) if os.path.exists(out) else None))


@router.post("/backups/restore-auto")
def restore_auto(body: RestoreAutoIn):
    st = get_state()
    audit(st.db, "restauration d'une sauvegarde automatique", None, None, {"fichier": body.name})
    BK.restore_auto(st, body.name)
    return {"ok": True, "relogin": True}


@router.post("/backups/restore-full")
async def restore_full(file: UploadFile = File(...), secret: str = Form(...)):
    st = get_state()
    dst = os.path.join(tmp_dir(), "restore-" + os.urandom(6).hex() + ".cdsave")
    with open(dst, "wb") as out:
        shutil.copyfileobj(file.file, out, 1 << 20)
    try:
        BK.inspect(dst)
        if st.db is not None:
            audit(st.db, "restauration d'une sauvegarde complète", None, None, {"fichier": file.filename})
        m = BK.restore_full(st, dst, secret)
    finally:
        if os.path.exists(dst):
            os.remove(dst)
    return {"ok": True, "relogin": True, "manifest": m}


@router.put("/backups/settings")
def settings(body: DirIn):
    db = get_state().db
    d = (body.dir or "").strip().strip('"')
    if d:
        try:
            os.makedirs(d, exist_ok=True)
            test = os.path.join(d, ".test-ecriture")
            with open(test, "w") as fh:
                fh.write("ok")
            os.remove(test)
        except OSError:
            raise ValueError("Impossible d'écrire dans ce dossier : choisissez-en un autre.") from None
    from ..services import operations as OPS
    with OPS.operation(db, "parametre", f"Dossier des sauvegardes : {d or '(par défaut)'}"):
        db.set_setting("backup_dir", d or None)
    audit(db, "dossier des sauvegardes modifié", "settings", "backup_dir", {"dossier": d or "(par défaut)"})
    return list_backups()


# ---- export en arrière-plan (3.5.2, D-102)
@router.post("/backups/export/start")
def export_start(body: ExportIn):
    st = get_state()
    tok = BK.start_export(st, body.with_pieces)
    from ..services import operations as OPS
    OPS.log(st.db, "sauvegarde", "Sauvegarde complète préparée" + (" (avec les pièces)" if body.with_pieces else ""),
            reason="fichier de sauvegarde hors de l'application")
    audit(st.db, "sauvegarde complète préparée", None, None, {"avec pièces": "oui" if body.with_pieces else "non"})
    return {"token": tok}


@router.get("/backups/export/{tok}")
def export_status(tok: str):
    return BK.export_status(tok)


@router.get("/backups/export/{tok}/file")
def export_file(tok: str):
    j = BK.export_status(tok)
    if j["state"] != "terminé" or not os.path.exists(j["path"]):
        raise ValueError("La sauvegarde n'est pas encore prête.")
    return FileResponse(j["path"], filename=j["name"], media_type="application/octet-stream")


# ---- vérification (3.32, D-145)
class CheckIn(BaseModel):
    token: str
    secret: str


@router.post("/backups/verify")
def verify_now():
    """« Vérifier maintenant » : dernière sauvegarde automatique et pièces du jour, sans attendre le contrôle quotidien."""
    st = get_state()
    V.daily(st, force=True)
    audit(st.db, "vérification des sauvegardes demandée")
    return V.summary(st.db)


@router.post("/backups/verify/seen")
def verify_seen():
    V.acknowledge(get_state().db)
    return {"ok": True}


@router.put("/backups/check/upload")
async def check_upload(request: Request):
    """Fichier .cdsave à vérifier (corps brut), gardé le temps du contrôle."""
    size = int(request.headers.get("content-length") or 0)
    if size + 200e6 > shutil.disk_usage(tmp_dir()).free:
        raise ValueError("Espace disque insuffisant pour vérifier ce fichier : il est copié sur ce PC le temps du contrôle.")
    tok, dst = V.upload_path()
    try:
        with open(dst, "wb") as out:
            async for chunk in request.stream():
                out.write(chunk)
        BK.inspect(dst)
    except BaseException:
        V.drop(tok)
        raise
    return {"token": tok}


@router.post("/backups/check")
def check_start(body: CheckIn):
    V.start_check(body.token, body.secret)
    audit(get_state().db, "sauvegarde complète vérifiée")
    return {"token": body.token}


@router.get("/backups/check/{tok}")
def check_status(tok: str):
    return V.check_status(tok)
