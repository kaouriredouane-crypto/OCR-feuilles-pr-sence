"""Visionneuse : pages d'une pièce, image, texte, zones surlignées, source d'un champ."""
from fastapi import APIRouter
from fastapi.responses import Response

from ..services import viewer as V
from ..services.ocr_queue import cache_get
from ..state import get_state

router = APIRouter()


def _doc(did):
    d = get_state().db.one("SELECT * FROM document WHERE id=?", (did,))
    if not d:
        raise ValueError("Pièce introuvable.")
    return d


@router.get("/documents/{did}/pages")
def pages(did: int):
    st = get_state()
    d = _doc(did)
    rows = st.db.q("SELECT page_no, typ, method, conf FROM page WHERE document_id=? ORDER BY page_no", (did,))
    if not rows:
        rows = [{"page_no": p.get("page"), "typ": None, "method": p.get("method"), "conf": p.get("conf")}
                for p in (cache_get(st, d["cache_key"]) or [])]
    from ocr_dossiers import config as C
    for r in rows:
        r["label"] = C.DOC_LABEL.get(r["typ"], r["typ"] or "Non lue")
    return {"document": {"id": d["id"], "rel_path": d["rel_path"], "ext": d["ext"]}, "pages": rows}


@router.get("/documents/{did}/pages/{n}/image")
def image(did: int, n: int, w: int = 1400):
    png = V.page_png(get_state(), _doc(did), n, max(400, min(w, 2600)))
    if png is None:
        raise ValueError("Cette page est le texte d'un document Word : affichez son texte.")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/documents/{did}/pages/{n}/text")
def text(did: int, n: int):
    st = get_state()
    p = next((x for x in (cache_get(st, _doc(did)["cache_key"]) or []) if x.get("page") == n), None)
    return {"text": (p or {}).get("text", "")}


@router.get("/documents/{did}/pages/{n}/highlights")
def highlights(did: int, n: int, field: str = "", value: str = "", w: int = 1400):
    return V.highlights(get_state(), _doc(did), n, field, value, max(400, min(w, 2600)))


@router.get("/teachers/{tid}/sources")
def sources(tid: int, field: str):
    return V.sources(get_state().db, tid, field)
