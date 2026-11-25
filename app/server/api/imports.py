"""Onglet Imports : extrait SI."""
from fastapi import APIRouter, File, Form, Request, UploadFile
from pydantic import BaseModel

from ..logs import audit
from ..services import bundles as B
from ..services import si_import as S
from ..state import get_state

router = APIRouter()


class Mapping(BaseModel):
    mapping: dict[str, str | None]
    repair_encoding: bool | None = None


class Decision(BaseModel):
    state: str


@router.post("/si-imports")
async def upload(file: UploadFile = File(...), sheet: str | None = Form(None)):
    st = get_state()
    data = await file.read()
    iid = S.create_draft(st.db, file.filename or "extrait.xlsx", data, sheet)
    return S.draft_info(st.db, iid)


@router.get("/si-imports")
def history():
    return S.history(get_state().db)


@router.get("/si-imports/{iid}")
def info(iid: int):
    return S.draft_info(get_state().db, iid)


@router.put("/si-imports/{iid}/mapping")
def set_mapping(iid: int, body: Mapping):
    st = get_state()
    S.set_mapping(st.db, iid, body.mapping, body.repair_encoding)
    return S.draft_info(st.db, iid)


@router.get("/si-imports/{iid}/preview")
def preview(iid: int):
    return S.preview(get_state().db, iid)


@router.post("/si-imports/{iid}/commit")
def commit(iid: int, request: Request):
    st = get_state()
    repaired = bool((S.draft_info(st.db, iid) or {}).get("repair_encoding"))
    imp = S.commit(st.db, iid)
    B.rematch(st.db)
    from ..services import activity
    activity.rematch(st.db)                  # personnes des listes d'activité désormais présentes dans le SI
    from ..services import anomalies
    anomalies.compute(st.db)                 # écarts SI ↔ pièces recalculés avec le nouvel extrait
    audit(st.db, "import SI validé", "si_import", iid,
          {"fichier": imp["filename"], "nouveaux": imp["n_new"], "modifiés": imp["n_modified"],
           "sortis": imp["n_exited"], "accents corrigés": "oui" if repaired else "non"})
    return imp


@router.post("/si-imports/{iid}/cancel")
def cancel(iid: int):
    st = get_state()
    S.cancel(st.db, iid)
    B.rematch(st.db)
    audit(st.db, "import SI annulé", "si_import", iid)
    return {"ok": True}


@router.get("/duplicates")
def duplicates():
    db = get_state().db
    rows = db.q("SELECT d.*, a.nom AS a_nom, a.prenom AS a_prenom, b.nom AS b_nom, b.prenom AS b_prenom "
                "FROM duplicate_candidate d LEFT JOIN teacher a ON a.id=d.teacher_a LEFT JOIN teacher b ON b.id=d.teacher_b "
                "ORDER BY d.state='à confirmer' DESC, d.id DESC")
    from ..db import loads
    for r in rows:
        r["details"] = loads(r.pop("details_json"), {}).get("details")
    return rows


@router.patch("/duplicates/{did}")
def decide(did: int, body: Decision):
    st = get_state()
    d = st.db.one("SELECT * FROM duplicate_candidate WHERE id=?", (did,))
    if not d:
        raise ValueError("Doublon introuvable.")
    merged = None
    if body.state == "même personne" and d["teacher_a"] and d["teacher_b"] and d["teacher_a"] != d["teacher_b"]:
        from ..services import anomalies, merge
        merged = merge.merge(st.db, d["teacher_a"], d["teacher_b"])         # fiches fusionnées (D-041)
        B.rematch(st.db)
        anomalies.compute(st.db, [merged[0]])
    S.decide_duplicate(st.db, did, body.state)
    audit(st.db, "doublon : décision", "duplicate", did,
          {"décision": body.state, "fusion": f"{merged[1]} → {merged[0]}" if merged else "non"})
    return {"ok": True, "merged": merged}
