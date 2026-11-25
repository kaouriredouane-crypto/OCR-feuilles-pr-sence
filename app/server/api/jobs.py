"""Onglet Traitement OCR : file, progression (SSE), pause / reprise / annulation."""
import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..logs import audit
from ..services import ocr_queue as Q
from ..state import get_state

router = APIRouter()


class JobIn(BaseModel):
    scope: str = "proposition"
    teacher_ids: list[int] | None = None


@router.get("/jobs/proposal")
def proposal():
    db = get_state().db
    p = Q.proposed_scope(db)
    from ..services import activity
    from ..services import periods as P
    act = activity.active_ids(db, P.current_year(db), current=True)
    elig = Q.eligible_teachers(db)
    return {k: len(v) for k, v in p.items()} | {"tout": len(elig), "période": sum(1 for t in elig if t["id"] in act),
                                                "annee_courante": P.current_year(db)}


@router.post("/jobs")
def create(body: JobIn):
    st = get_state()
    jid = Q.create_job(st, body.scope, body.teacher_ids)
    audit(st.db, "traitement OCR lancé", "job", jid, {"périmètre": body.scope})
    return {"id": jid}


@router.get("/jobs/current")
def current():
    return Q.job_status(get_state()) or {}


@router.post("/jobs/{jid}/{action}")
def control(jid: int, action: str):
    st = get_state()
    if action not in ("pause", "resume", "cancel"):
        raise ValueError("Action inconnue.")
    getattr(st.ocr, action)(jid)
    audit(st.db, {"pause": "traitement en pause", "resume": "traitement repris",
                  "cancel": "traitement annulé"}[action], "job", jid)
    return Q.job_status(st)


@router.get("/jobs/{jid}/errors")
def errors(jid: int):
    return Q.job_errors(get_state().db, jid)


@router.get("/events")
async def events(request: Request):
    async def gen():
        last = None
        while not await request.is_disconnected():
            st = get_state()
            if not st.unlocked:
                break
            data = json.dumps(Q.job_status(st) or {}, ensure_ascii=False, default=str)
            if data != last:
                yield f"data: {data}\n\n"
                last = data
            else:
                yield ": ping\n\n"
            await asyncio.sleep(1.5)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


# ---- reprise de l'ancien cache v1.x (D-018)
@router.get("/legacy-cache")
def legacy_status():
    from ..services import legacy
    return legacy.status()


@router.post("/legacy-cache/import")
def legacy_import():
    from ..services import legacy
    st = get_state()
    r = legacy.import_all(st)
    Q.recount(st)                        # le traitement en cours n'a plus à lire ces fichiers
    audit(st.db, "reprise de l'ancien cache v1.x", None, None, r)
    return r | legacy.status()


@router.post("/legacy-cache/delete")
def legacy_delete():
    from ..services import legacy
    st = get_state()
    r = legacy.delete()
    audit(st.db, "ancien cache v1.x supprimé", None, None, r)
    return r
