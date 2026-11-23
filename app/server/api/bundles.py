"""Onglet Imports : ZIP OneDrive / dossier, fichiers non attribués."""
import os
import shutil

from fastapi import APIRouter, File, UploadFile
from pydantic import BaseModel

from ..db import loads
from ..logs import audit
from ..services import bundles as B
from ..state import get_state, tmp_dir

router = APIRouter()


class PathIn(BaseModel):
    path: str


class AssignIn(BaseModel):
    teacher_id: int


@router.get("/bundles/suggestion")
def suggestion():
    return B.suggestion() or {}


@router.post("/bundles")
def from_path(body: PathIn):
    st = get_state()
    p = body.path.strip().strip('"')
    bid, _t = B.start_import(st, p)
    audit(st.db, "import ZIP lancé", "bundle", bid, {"fichier": os.path.basename(p)})
    return {"id": bid}


@router.post("/bundles/upload")
async def upload(file: UploadFile = File(...)):
    st = get_state()
    name = os.path.basename(file.filename or "pieces.zip")
    if not name.lower().endswith(".zip"):
        raise ValueError("Choisissez un fichier .zip (ou indiquez le chemin d'un dossier).")
    dst = os.path.join(tmp_dir(), "upload-" + os.urandom(6).hex() + ".zip")
    with open(dst, "wb") as out:
        shutil.copyfileobj(file.file, out, 1 << 20)
    bid, _t = B.start_import(st, dst, display_name=name, delete_after=True)
    audit(st.db, "import ZIP lancé", "bundle", bid, {"fichier": name})
    return {"id": bid}


@router.get("/bundles")
def list_bundles():
    rows = get_state().db.q("SELECT id, imported_at, filename, size, n_files, n_new_files, n_ignored, state, "
                            "progress, total, error FROM source_bundle ORDER BY id DESC")
    return rows


@router.get("/bundles/{bid}")
def one(bid: int):
    db = get_state().db
    b = db.one("SELECT * FROM source_bundle WHERE id=?", (bid,))
    if not b:
        raise ValueError("Import introuvable.")
    b["ignored"] = loads(b.pop("ignored_json"), [])
    b.pop("original_path", None)
    return b


@router.get("/documents/unassigned")
def unassigned():
    return B.unassigned(get_state().db)


@router.put("/documents/{did}/assign")
def assign(did: int, body: AssignIn):
    st = get_state()
    B.assign(st.db, did, body.teacher_id)
    audit(st.db, "fichier rattaché à la main", "document", did, {"enseignant": body.teacher_id})
    return {"ok": True}


@router.delete("/documents/{did}/assign/{tid}")
def unassign(did: int, tid: int):
    st = get_state()
    B.unassign(st.db, did, tid)
    audit(st.db, "rattachement retiré", "document", did, {"enseignant": tid})
    return {"ok": True}
