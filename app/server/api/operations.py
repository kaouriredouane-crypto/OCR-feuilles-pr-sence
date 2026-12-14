"""Journal des opérations (version 3.1) : consulter, annuler (avec les opérations dépendantes), rétablir, modifier."""
from fastapi import APIRouter, Request
from pydantic import BaseModel

from ..logs import audit
from ..services import operation_edit as ED
from ..services import operations as OPS
from ..state import get_state

router = APIRouter()


@router.get("/operations")
def listing(request: Request):
    q = request.query_params
    db = get_state().db
    d = OPS.listing(db, q.get("kind") or None, q.get("q") or None, int(q.get("teacher_id") or 0) or None,
                    q.get("du") or None, q.get("au") or None, q.get("state") or None,
                    min(int(q.get("limit") or 300), 1000), int(q.get("offset") or 0))
    for o in d["rows"]:
        o["open"] = ED.open_target(o)
    return d


@router.get("/operations/{oid}/plan")
def plan(oid: int):
    return OPS.plan(get_state().db, oid)


class UndoIn(BaseModel):
    ids: list[int]


@router.post("/operations/{oid}/undo")
def undo(oid: int, body: UndoIn):
    db = get_state().db
    target = OPS.get(db, oid)
    nid = OPS.undo(db, oid, body.ids)
    audit(db, "opération rétablie" if target["kind"] == "annulation" else "opération annulée", "operation", oid,
          {"opération": target["label"][:200], "opérations concernées": len(body.ids)})
    return {"id": nid}


@router.get("/operations/{oid}/form")
def form(oid: int):
    f = ED.form(get_state().db, oid)
    return {"fields": f["fields"], "label": f["op"]["label"]}


class ModifyIn(BaseModel):
    values: dict


@router.post("/operations/{oid}/modify")
def modify(oid: int, body: ModifyIn):
    db = get_state().db
    nid = ED.modify(db, oid, body.values)
    audit(db, "opération modifiée", "operation", oid, {"nouvelle opération": nid})
    return {"id": nid}
