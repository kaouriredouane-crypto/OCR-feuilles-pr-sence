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
    from ..services import pages as PG
    gone = PG.removed(st.db, [did]).get(did, set())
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
    rows = [r for r in rows if r["page_no"] not in gone]
    from ocr_dossiers import config as C

    from ..services.reclass import overrides_for
    ov = overrides_for(st.db, [did])
    for r in rows:
        r["label"] = C.DOC_LABEL.get(r["typ"], r["typ"] or "Non lue")
        f = ov.get((did, r["page_no"])) or ov.get((did, None))
        r["forced"] = f                       # type imposé à la main (reclassement), sinon None
    return {"document": {"id": d["id"], "rel_path": d["rel_path"], "ext": d["ext"]}, "pages": rows,
            "removed": sorted(gone), "editable": (d["ext"] or "").lower() == ".pdf" and bool(d["piece_path"])}


@router.get("/documents/{did}/pages/{n}/thumb")
def thumb(did: int, n: int):
    from ..services import pages as PG
    return Response(PG.thumb(get_state(), _doc(did), n), media_type="image/png", headers={"Cache-Control": "no-store"})


class PagesIn(BaseModel):
    pages: list[int]
    teacher_id: int | None = None              # déplacement : enseignant qui reçoit les pages


@router.post("/documents/{did}/pages/{action}")
def change_pages(did: int, action: str, body: PagesIn):
    """3.33 (D-147) : pages retirées (remove), remises (restore) ou envoyées dans un autre dossier (move). Annulable."""
    from ..services import anomalies as AN
    from ..services import operations as OPS
    from ..services import pages as PG
    if action not in ("remove", "restore", "move"):
        raise ValueError("Action inconnue.")
    if action == "move" and not body.teacher_id:
        raise ValueError("Choisissez l'enseignant dans la liste proposée.")
    st = get_state()
    f = os.path.basename(_doc(did)["rel_path"])
    where = ("page " if len(set(body.pages)) == 1 else "pages ") + PG.label(set(body.pages))
    lab = {"remove": f"« {f} » : {where} supprimée(s)", "restore": f"« {f} » : {where} remise(s)",
           "move": f"« {f} » : {where} → {OPS.tname(st.db, body.teacher_id) if body.teacher_id else ''}"}[action]
    with OPS.operation(st.db, "pages_piece", lab, {"document_id": did}) as op:
        new = None
        if action == "move":
            new, tids, need = PG.move(st, did, body.pages, body.teacher_id)
        else:
            tids, need = (PG.remove if action == "remove" else PG.restore)(st, did, body.pages)
        op["details"]["teacher_ids"] = tids
        if tids:
            AN.compute(st.db, tids)
    audit(st.db, {"remove": "pages supprimées d'une pièce", "restore": "pages remises dans une pièce",
                  "move": "pages déplacées vers un autre enseignant"}[action], "document", did,
          {"pages": PG.label(set(body.pages)), "vers": body.teacher_id} if action == "move"
          else {"pages": PG.label(set(body.pages))})
    return {"ok": True, "document_id": new, "reading": bool(need)}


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
        how = RC.refresh(st, body.teacher_id)     # recalcul, ou lecture OCR des pièces non lues / à relire (D-121)
    done, queued, unread = how == "recalculé", how == "lecture", 0
    if not done:
        from .fiche import unread_count
        unread = unread_count(st, body.teacher_id)
    audit(st.db, "pièce reclassée", "document", did, {"page": where, "type": lab})
    return {"ok": True, "reanalysed": done, "queued": queued, "unread": unread}

