"""Visionneuse : pages d'une pièce, image, texte, zones surlignées, source d'un champ."""
import logging
import os

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel

from ..logs import audit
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
    if not rows:                              # pas encore lue : pages comptées dans le fichier (aperçu, 3.4)
        try:
            n = V.page_count(st, d)
        except Exception as e:                # fichier illisible : une page affichée, la cause est tracée (D-113)
            logging.getLogger(__name__).warning("nombre de pages inconnu pour la pièce %s (%s)", d["id"], type(e).__name__)
            n = 1
        rows = [{"page_no": i, "typ": None, "method": None, "conf": None} for i in range(1, min(n, 500) + 1)]
    from ocr_dossiers import config as C

    from ..services.reclass import overrides_for
    ov = overrides_for(st.db, [did])
    for r in rows:
        r["label"] = C.DOC_LABEL.get(r["typ"], r["typ"] or "Non lue")
        f = ov.get((did, r["page_no"])) or ov.get((did, None))
        r["forced"] = f                       # type imposé à la main (reclassement), sinon None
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


# ----------------------------------------------------------------------- reclassement / ajout manuel (3.3, D-087)
@router.get("/doc-types")
def doc_types():
    from ..services import reclass as RC
    return {"types": RC.doc_types(), "fields": RC.FIELD_TYPES}


class PageTypeIn(BaseModel):
    typ: str
    scope: str = "page"            # « page » ou « document » (toute la pièce)
    teacher_id: int


@router.put("/documents/{did}/pages/{n}/type")
def set_page_type(did: int, n: int, body: PageTypeIn):
    from ocr_dossiers import config as C

    from ..services import operations as OPS
    from ..services import reclass as RC
    st = get_state()
    d = _doc(did)
    lab = "classement automatique" if body.typ == RC.AUTO else C.DOC_LABEL.get(body.typ, body.typ)
    where = "toute la pièce" if body.scope == "document" else f"page {n}"
    with OPS.operation(st.db, "reclassement", f"« {os.path.basename(d['rel_path'])} » ({where}) → {lab} – "
                       f"{OPS.tname(st.db, body.teacher_id)}", {"teacher_id": body.teacher_id, "document_id": did}):
        RC.set_page_type(st.db, did, None if body.scope == "document" else n, body.typ)
        done = RC.reanalyse_now(st, body.teacher_id)
    queued, unread = False, 0
    if not done:          # 3.5 : des pièces du dossier n'ont jamais été lues → lecture lancée, recalcul à la fin
        from ..services import ocr_queue as Q
        from .fiche import unread_count
        unread = unread_count(st, body.teacher_id)
        try:
            Q.create_job(st, "sélection", [body.teacher_id])
            queued = True
        except ValueError:
            queued = False
    audit(st.db, "pièce reclassée", "document", did, {"page": where, "type": lab})
    return {"ok": True, "reanalysed": done, "queued": queued, "unread": unread}

