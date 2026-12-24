"""Surveillance du dossier Drive (3.19, D-128) : état, réglages, vérification immédiate, import et lecture en un clic."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..logs import audit
from ..services import watch as W
from ..state import get_state

router = APIRouter()


class SettingsIn(BaseModel):
    folder: str | None = None
    downloads: bool | None = None
    interval: int | None = None


class ImportIn(BaseModel):
    what: str                      # folder | zip
    path: str | None = None


class IgnoreIn(BaseModel):
    name: str
    size: int


def _runner():
    st = get_state()
    if st.watch is None:           # tests, ou démarrage sans file OCR : surveillance créée à la demande
        st.watch = W.WatchRunner(st)
    return st.watch


def _status(r):
    busy = r.updating()                  # import en cours : la liste d'avant l'import n'est plus proposée (D-142)
    return {"settings": W.settings(get_state().db), "result": r.result, "updating": busy,
            "pending": 0 if busy else W.pending(r.result),
            "last_import": r.last_import, "error": r.error}


@router.get("/watch")
def status():
    r = _runner()
    if r.result is None:
        r.check_now()
    return _status(r)


@router.get("/watch/suggestions")
def suggestions():
    return W.suggestions()


@router.post("/watch/check")
def check():
    r = _runner()
    r.check_now()
    return _status(r)


@router.put("/watch/settings")
def put_settings(body: SettingsIn):
    st = get_state()
    s = W.save_settings(st.db, body.model_dump(exclude_none=True))
    audit(st.db, "surveillance du dossier réglée", "setting", None,
          {"dossier": "oui" if s["folder"] else "non", "téléchargements": s["downloads"], "minutes": s["interval"]})
    return check()


@router.post("/watch/import")
def do_import(body: ImportIn):
    st = get_state()
    if body.what not in ("folder", "zip"):
        raise ValueError("Choix inconnu.")
    bid = W.import_and_read(st, body.what, body.path)
    audit(st.db, "import des changements du dossier surveillé", "bundle", bid, {"source": body.what})
    return {"id": bid}


@router.post("/watch/ignore")
def ignore(body: IgnoreIn):
    st = get_state()
    W.ignore_zip(st.db, body.name, body.size)
    return check()
