"""Apprendre des corrections (3.20, D-129) : propositions, accord (nouvelle version d'un référentiel), mise à l'écart,
recalcul des dossiers déjà lus (proposé après accord, jamais automatique)."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..logs import audit
from ..services import learning as L
from ..state import get_state

router = APIRouter()


class IdIn(BaseModel):
    id: str


@router.get("/learning")
def analyse(refresh: bool = False):
    return L.analyse(get_state(), force=refresh)


@router.post("/learning/accept")
def accept(body: IdIn):
    st = get_state()
    r = L.accept(st, body.id)
    audit(st.db, "proposition acceptée", "referential", r["kind"], {"référentiel": r["kind"], "version": r["version"],
                                                                     "détail": r["comment"]})
    return r


@router.post("/learning/dismiss")
def dismiss(body: IdIn):
    st = get_state()
    L.dismiss(st.db, body.id)
    audit(st.db, "proposition écartée", "referential", None, {"proposition": body.id.split("|")[0]})
    return {"ok": True}


@router.post("/learning/recalc")
def recalc():
    """Recalcul des dossiers déjà lus avec les référentiels courants (pièces en cache : pas d'OCR)."""
    from ..services import ocr_queue as Q
    st = get_state()
    jid = Q.create_job(st, "recalcul")
    audit(st.db, "traitement OCR lancé", "job", jid, {"périmètre": "recalcul (proposition acceptée)"})
    return {"job_id": jid}
