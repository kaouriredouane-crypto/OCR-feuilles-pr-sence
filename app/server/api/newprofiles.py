"""API : profils à créer à partir des fichiers importés (3.31, D-144)."""
import datetime as dt
import os

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from ..logs import audit
from ..services import newprofiles as NP
from ..services import operations as OPS
from ..state import get_state, tmp_dir
from .teachers import ProfileIn

router = APIRouter()


class NewProfileIn(ProfileIn):
    doc_ids: list[int] = []


class CreateIn(BaseModel):
    items: list[NewProfileIn]
    confirm: bool = False                     # homonymes déjà vus et acceptés par l'utilisateur


class KeysIn(BaseModel):
    keys: list[str] | None = None             # None : toute la liste


class DocsIn(BaseModel):
    doc_ids: list[int]


@router.get("/new-profiles")
def listing():
    return NP.listing(get_state().db)


@router.get("/profile-options")
def options():
    return NP.options(get_state().db)


@router.post("/new-profiles/read-info")
def read_info(body: DocsIn):
    """N° de CIN déjà lu dans les fichiers : préremplit le formulaire, modifiable."""
    st = get_state()
    want = set(body.doc_ids)
    r = NP.read_info(st, [f for f in NP._files(st.db) if f["id"] in want])
    return {"cin": r["cin"], "types": r["types"], "read": r["read"]}


@router.post("/new-profiles")
def create(body: CreateIn):
    st = get_state()
    if not body.items:
        raise ValueError("Cochez d'abord au moins un profil.")
    if not body.confirm:
        homs = [{"nom": i.nom, "prenom": i.prenom, "existing": h} for i in body.items
                if (h := NP.homonyms(st.db, i.nom, i.prenom))]
        if homs:
            return {"ids": [], "homonyms": homs}
    n = len(body.items)
    lab = f"Profil créé depuis les fichiers importés : {body.items[0].nom.strip().upper()} {body.items[0].prenom.strip()}" \
        if n == 1 else f"{n} profils créés depuis les fichiers importés"
    with OPS.operation(st.db, "profil", lab) as op:
        ids = NP.create(st.db, [i.model_dump() for i in body.items])
        op["details"]["teacher_ids"] = ids
    audit(st.db, "profils créés depuis les fichiers importés", details={"profils": n})
    return {"ids": ids, "homonyms": []}


class AttachIn(BaseModel):
    teacher_id: int
    doc_ids: list[int]


class AttachAllIn(BaseModel):
    items: list[AttachIn]


@router.post("/new-profiles/attach")
def attach(body: AttachAllIn):
    """3.33 (D-146) : fichiers rattachés au profil existant reconnu, sans créer de profil. Une seule opération annulable."""
    from ..services import bundles
    st = get_state()
    db = st.db
    free = {f["id"] for f in NP._files(db)}
    tids = {i.teacher_id for i in body.items}
    docs = {(d, i.teacher_id) for i in body.items for d in i.doc_ids}
    if not docs:
        raise ValueError("Cochez d'abord au moins une ligne.")
    if any(d not in free for d, _t in docs):
        raise ValueError("Un de ces fichiers a déjà été traité : rechargez la page.")
    if any(not db.one("SELECT 1 FROM teacher WHERE id=? AND status IN ('actif','sorti')", (t,)) for t in tids):
        raise ValueError("Enseignant introuvable.")
    who = OPS.tname(db, next(iter(tids))) if len(tids) == 1 else f"{len(tids)} profils existants"
    with OPS.operation(db, "rattachement", f"{len(docs)} fichier(s) rattaché(s) à {who}", {"teacher_ids": sorted(tids)}):
        for d, t in sorted(docs):
            bundles.assign(db, d, t)
    audit(db, "fichiers rattachés à des profils existants", details={"fichiers": len(docs), "profils": len(tids)})
    return {"ids": sorted(tids), "files": len(docs)}


@router.post("/new-profiles/excel")
def excel(body: KeysIn):
    st = get_state()
    gs, _n = NP.groups(st.db)
    if body.keys is not None:
        want = set(body.keys)
        gs = [g for g in gs if g["key"] in want]
    if not gs:
        raise ValueError("Aucun profil à exporter.")
    name = f"Profils_a_creer_{dt.date.today().strftime('%Y-%m-%d')}.xlsx"
    out = os.path.join(tmp_dir(), os.urandom(6).hex() + "-" + name)
    NP.to_xlsx(st, gs, out)
    OPS.log(st.db, "export", f"Liste de {len(gs)} profil(s) à créer exportée (Excel)",
            reason="le fichier a quitté l'application")
    audit(st.db, "liste des profils à créer exportée", details={"profils": len(gs)})
    cleanup = BackgroundTask(lambda: os.remove(out) if os.path.exists(out) else None)
    return FileResponse(out, filename=name, background=cleanup,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
