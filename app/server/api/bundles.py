"""Onglet Imports : ZIP OneDrive / dossier, fichiers non attribués."""
import os

from fastapi import APIRouter, Request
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


def _safe_rel(rel):
    """Chemin relatif envoyé par le navigateur → chemin sûr (jamais en dehors du dossier temporaire)."""
    parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    if not parts or any(":" in p for p in parts):
        raise ValueError("Nom de fichier invalide : " + rel)
    return os.path.join(*parts)


async def _stream_to(request: Request, dst):
    """Écrit le corps de la requête directement dans dst (pas de fichier temporaire système)."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    n = 0
    with open(dst, "wb") as out:
        async for chunk in request.stream():
            out.write(chunk)
            n += len(chunk)
    return n


@router.put("/bundles/upload")
async def upload(request: Request, name: str = "pieces.zip"):
    """Envoi d'un fichier ZIP choisi avec « Choisir un fichier ZIP… » (corps brut)."""
    st = get_state()
    name = os.path.basename(name)
    if not name.lower().endswith(".zip"):
        raise ValueError("Choisissez un fichier .zip (ou utilisez « Choisir un dossier… »).")
    dst = os.path.join(tmp_dir(), "upload-" + os.urandom(6).hex() + ".zip")
    await _stream_to(request, dst)
    bid, _t = B.start_import(st, dst, display_name=name, delete_after=True)
    audit(st.db, "import ZIP lancé", "bundle", bid, {"fichier": name})
    return {"id": bid}


_FOLDERS = {}          # jeton -> dossier temporaire en cours d'envoi


@router.post("/bundles/folder")
def folder_start():
    tok = os.urandom(8).hex()
    _FOLDERS[tok] = os.path.join(tmp_dir(), "dossier-" + tok)
    os.makedirs(_FOLDERS[tok])
    return {"token": tok}


@router.put("/bundles/folder/{tok}")
async def folder_file(tok: str, request: Request, path: str):
    base = _FOLDERS.get(tok)
    if not base:
        raise ValueError("Envoi du dossier expiré : recommencez.")
    await _stream_to(request, os.path.join(base, _safe_rel(path)))
    return {"ok": True}


class FolderEnd(BaseModel):
    name: str


@router.post("/bundles/folder/{tok}/finish")
def folder_finish(tok: str, body: FolderEnd):
    st = get_state()
    base = _FOLDERS.pop(tok, None)
    if not base:
        raise ValueError("Envoi du dossier expiré : recommencez.")
    name = os.path.basename(body.name) or "dossier"
    bid, _t = B.start_import(st, base, display_name=name, delete_after=True)
    audit(st.db, "import d'un dossier de pièces lancé", "bundle", bid, {"dossier": name})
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
    from ..services import operations as OPS
    doc = st.db.val("SELECT rel_path FROM document WHERE id=?", (did,)) or ""
    with OPS.operation(st.db, "rattachement",
                       f"Fichier « {os.path.basename(doc)} » rattaché à {OPS.tname(st.db, body.teacher_id)}",
                       {"document_id": did, "teacher_id": body.teacher_id}):
        B.assign(st.db, did, body.teacher_id)
    audit(st.db, "fichier rattaché à la main", "document", did, {"enseignant": body.teacher_id})
    return {"ok": True}


@router.delete("/documents/{did}/assign/{tid}")
def unassign(did: int, tid: int):
    st = get_state()
    from ..services import operations as OPS
    doc = st.db.val("SELECT rel_path FROM document WHERE id=?", (did,)) or ""
    with OPS.operation(st.db, "rattachement", f"Fichier « {os.path.basename(doc)} » détaché de {OPS.tname(st.db, tid)}",
                       {"document_id": did, "teacher_id": tid}):
        B.unassign(st.db, did, tid)
    audit(st.db, "rattachement retiré", "document", did, {"enseignant": tid})
    return {"ok": True}
