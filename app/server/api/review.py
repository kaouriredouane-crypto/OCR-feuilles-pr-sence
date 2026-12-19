"""Revue rapide par lot (3.17, D-126) : files par champ, zone de la pièce, acceptation ou correction."""
from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..services import review as RV
from ..services import viewer as V
from ..state import get_state
from .teachers import _filters

router = APIRouter()
COMMENT_OK = "vérifié (revue rapide)"


class ReviewIn(BaseModel):
    teacher_id: int
    field: str
    value: str | None = None
    changed: bool = False          # False : valeur acceptée telle quelle ; True : valeur corrigée


@router.get("/review/summary")
def summary(request: Request):
    return RV.summary(get_state().db, _filters(request))


@router.get("/review/{field}")
def queue(field: str, request: Request):
    db = get_state().db
    return {"field": field, "label": RV.OCR_LABELS.get(field, field), "choices": RV.editor(db, field),
            "items": RV.queue(db, field, _filters(request))}


@router.get("/review/{field}/source/{tid}")
def source(field: str, tid: int):
    """Première page où chercher la valeur (même ordre que la loupe de la fiche)."""
    src = V.sources(get_state().db, tid, field)
    return src[0] if src else None


@router.get("/review/{field}/zone/{tid}")
def zone(field: str, tid: int, did: int, page: int, value: str = ""):
    st = get_state()
    doc = st.db.one("SELECT * FROM document WHERE id=?", (did,))
    if not doc:
        raise ValueError("Pièce introuvable.")
    png, found = V.zone_png(st, doc, page, field, RV.hint(st.db, tid, field, value))
    if png is None:
        raise ValueError("Cette pièce est un document Word : ouvrez la fiche pour lire son texte.")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store", "X-Zone": "1" if found else "0"})


@router.post("/review")
def save(body: ReviewIn):
    from .fiche import apply_correction
    db = get_state().db
    if RV.editor(db, body.field) and body.value not in RV.editor(db, body.field):
        raise ValueError("Choisissez le verdict dans la liste après avoir regardé la pièce.")
    apply_correction(db, body.teacher_id, body.field, body.value,
                     COMMENT_OK if not body.changed else "corrigé (revue rapide)")
    return {"ok": True}
