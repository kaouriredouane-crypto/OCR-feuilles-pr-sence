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


_FOLDERS: dict = {}          # jeton -> dossier temporaire en cours d'envoi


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


# ---- réserve des fichiers non attribués (3.4, D-090)
class ReserveIn(BaseModel):
    doc_ids: list[int]
    motif: str = ""


class ReleaseIn(BaseModel):
    doc_ids: list[int]


class DecisionIn(BaseModel):
    accept: bool


def _files_label(db, ids):
    if len(ids) == 1:
        return "« " + os.path.basename(db.val("SELECT rel_path FROM document WHERE id=?", (ids[0],)) or "") + " »"
    return f"{len(ids)} fichiers"


@router.get("/reserve")
def reserve_list():
    from ..services import reserve as RSV
    return RSV.listing(get_state())


@router.post("/reserve")
def reserve_put(body: ReserveIn):
    st = get_state()
    from ..services import operations as OPS
    from ..services import reserve as RSV
    ids = list(dict.fromkeys(body.doc_ids))[:5000]
    if not ids:
        raise ValueError("Aucun fichier choisi.")
    if len(body.motif) > 300:
        raise ValueError("Motif trop long (300 caractères au plus).")
    with OPS.operation(st.db, "reserve", f"{_files_label(st.db, ids)} mis en réserve",
                       {"documents": len(ids), "motif": body.motif.strip()}) as op:
        n = RSV.put(st.db, ids, body.motif)
        res = RSV.detect(st, [d for d in RSV.reserved_docs(st.db) if d["id"] in set(ids)])
        if n != len(ids):
            op["label"] = f"{n} fichier(s) mis en réserve"
    audit(st.db, "fichiers mis en réserve", "document", ids[0] if len(ids) == 1 else None, {"nombre": n})
    return {"reserved": n, **res}


@router.post("/reserve/release")
def reserve_release(body: ReleaseIn):
    st = get_state()
    from ..services import operations as OPS
    from ..services import reserve as RSV
    ids = list(dict.fromkeys(body.doc_ids))[:5000]
    with OPS.operation(st.db, "reserve_retour", f"{_files_label(st.db, ids)} remis dans les fichiers non attribués"):
        n = RSV.release(st.db, ids)
    audit(st.db, "fichiers sortis de la réserve", "document", ids[0] if len(ids) == 1 else None, {"nombre": n})
    return {"released": n}


@router.post("/reserve/matches/{mid}")
def reserve_decide(mid: int, body: DecisionIn):
    st = get_state()
    from ..services import operations as OPS
    from ..services import reserve as RSV
    m = st.db.one("SELECT document_id, teacher_id FROM reserve_match WHERE id=?", (mid,))
    if not m:
        raise ValueError("Proposition introuvable.")
    doc = os.path.basename(st.db.val("SELECT rel_path FROM document WHERE id=?", (m["document_id"],)) or "")
    verb = "rattaché à" if body.accept else "non rattaché à (proposition rejetée)"
    with OPS.operation(st.db, "reserve_decision", f"Réserve : « {doc} » {verb} {OPS.tname(st.db, m['teacher_id'])}",
                       {"match_id": mid, "accept": body.accept}):
        RSV.decide(st.db, mid, body.accept)
    audit(st.db, "réserve : proposition " + ("confirmée" if body.accept else "rejetée"), "document", m["document_id"],
          {"enseignant": m["teacher_id"]})
    return {"ok": True}


@router.post("/reserve/scan")
def reserve_scan():
    st = get_state()
    from ..services import operations as OPS
    from ..services import reserve as RSV
    with OPS.operation(st.db, "reserve_auto", "Réserve : nouvelle recherche de correspondances") as op:
        res = RSV.detect(st)
        op["label"] += f" ({res['auto']} rattaché(s), {res['proposals']} proposition(s))"
    return res


# ---- compte rendu d'import (3.28.1, D-138)
@router.get("/import-reports")
def import_reports():
    from ..services import import_report as IR
    return IR.bundles(get_state().db)


@router.get("/import-reports/{bid}")
def import_report(bid: int):
    from ..services import import_report as IR
    return IR.report(get_state().db, bid)


@router.get("/import-reports/{bid}/excel")
def import_report_excel(bid: int):
    import datetime as dt

    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask

    from ..services import import_report as IR
    from ..services import operations as OPS
    db = get_state().db
    rep = IR.report(db, bid)
    name = f"Compte_rendu_import_{bid}_{dt.date.today().strftime('%Y-%m-%d')}.xlsx"
    out = os.path.join(tmp_dir(), os.urandom(6).hex() + "-" + name)
    IR.to_xlsx(rep, out)
    OPS.log(db, "export", f"Compte rendu de l'import « {rep['bundle']['filename']} » exporté (Excel)",
            reason="le fichier a quitté l'application")
    audit(db, "compte rendu d'import exporté", "source_bundle", bid, {"enseignants": len(rep["teachers"])})
    cleanup = BackgroundTask(lambda: os.remove(out) if os.path.exists(out) else None)
    return FileResponse(out, filename=name, background=cleanup,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
