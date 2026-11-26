"""Paramètres › Référentiels (phase 4) : consultation, modification historisée, retour à une version."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..logs import audit
from ..services import referentials as RF
from ..state import get_state

router = APIRouter()


@router.get("/referentials")
def overview():
    db = get_state().db
    return [{"kind": k, "label": v, "version": RF.current_version(db, k)} for k, v in RF.KINDS.items()]


@router.get("/referentials/{kind}")
def get(kind: str):
    db = get_state().db
    content = RF.current(db, kind)
    out = {"kind": kind, "label": RF.KINDS[kind], "content": content, "version": RF.current_version(db, kind),
           "history": RF.history(db, kind)}
    if kind == "grades":
        out["rules"] = [RF.grade_rule(r["fr"]) for r in content]
    if kind in ("keywords", "filename_hints"):
        from ocr_dossiers import config as C
        out["doc_labels"] = C.DOC_LABEL
    return out


class SaveIn(BaseModel):
    content: dict | list
    comment: str = ""


@router.put("/referentials/{kind}")
def save(kind: str, body: SaveIn):
    db = get_state().db
    if kind not in RF.KINDS:
        raise ValueError("Référentiel inconnu.")
    from ..services import operations as OPS
    with OPS.operation(db, "referentiel",
                       f"{RF.KINDS[kind]} : nouvelle version" + (f" ({body.comment})" if body.comment else ""),
                       {"kind": kind}):
        v = RF.save(db, kind, body.content, body.comment)
    audit(db, "référentiel modifié", "referential", kind, {"référentiel": RF.KINDS[kind], "version": v,
                                                          "commentaire": body.comment or "—"})
    return get(kind)


class RestoreIn(BaseModel):
    version_id: int


@router.post("/referentials/{kind}/restore")
def restore(kind: str, body: RestoreIn):
    db = get_state().db
    if kind not in RF.KINDS:
        raise ValueError("Référentiel inconnu.")
    from ..services import operations as OPS
    with OPS.operation(db, "referentiel", f"{RF.KINDS[kind]} : retour à une version précédente", {"kind": kind}):
        v = RF.restore(db, kind, body.version_id)
    audit(db, "référentiel restauré", "referential", kind, {"référentiel": RF.KINDS[kind], "nouvelle version": v})
    return get(kind)


class KeywordIn(BaseModel):
    text: str


@router.post("/referentials/keywords/pattern")
def keyword_pattern(body: KeywordIn):
    return {"pattern": RF.keyword_pattern(body.text)}


class ClassifyIn(BaseModel):
    text: str
    filename: str = ""


@router.post("/referentials/keywords/test")
def classify(body: ClassifyIn):
    from ocr_dossiers import config as C
    from ocr_dossiers import extract as E
    typ, scores = E.classify(body.text[:200_000], body.filename[:300])
    return {"type": typ, "label": C.DOC_LABEL.get(typ, typ),
            "scores": sorted(([C.DOC_LABEL.get(k, k), v] for k, v in scores.items() if v), key=lambda x: -x[1])}
