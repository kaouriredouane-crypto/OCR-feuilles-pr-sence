"""Onglet Imports : extrait SI."""
from fastapi import APIRouter, File, Form, Request, UploadFile
from pydantic import BaseModel

from ..logs import audit
from ..services import bundles as B
from ..services import operations as OPS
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
    from ..fileio import check_table_upload
    data = check_table_upload(await file.read(), "fichier de l'extrait SI")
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
    fname = st.db.val("SELECT filename FROM si_import WHERE id=?", (iid,)) or "extrait"
    with OPS.operation(st.db, "import_si", f"Import SI « {fname} »", {"import_id": iid}) as op:
        imp = S.commit(st.db, iid)
        from ..services import reserve as RSV
        before = {d["id"] for d in RSV.reserved_docs(st.db)}      # réserve avant rapprochement (3.4)
        B.rematch(st.db)
        imp["reserve"] = RSV.after_si_import(st, before)
        from ..services import activity
        activity.rematch(st.db)              # personnes des listes d'activité désormais présentes dans le SI
        from ..services import anomalies
        anomalies.compute(st.db)             # écarts SI ↔ pièces recalculés avec le nouvel extrait
        op["label"] += f" : {imp['n_new']} nouveau(x), {imp['n_modified']} modifié(s), {imp['n_exited']} sorti(s)"
        if imp["reserve"]["auto"]:
            op["label"] += f" ; réserve : {imp['reserve']['auto']} fichier(s) rattaché(s)"
    audit(st.db, "import SI validé", "si_import", iid,
          {"fichier": imp["filename"], "nouveaux": imp["n_new"], "modifiés": imp["n_modified"],
           "sortis": imp["n_exited"], "accents corrigés": "oui" if repaired else "non"})
    return imp


@router.post("/si-imports/{iid}/cancel")
def cancel(iid: int):
    st = get_state()
    fname = st.db.val("SELECT filename FROM si_import WHERE id=?", (iid,)) or "extrait"
    with OPS.operation(st.db, "import_si_annule", f"Import SI « {fname} » annulé", {"import_id": iid}):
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
    fusion = body.state == "même personne" and d["teacher_a"] and d["teacher_b"] and d["teacher_a"] != d["teacher_b"]
    names = (f"{OPS.tname(st.db, d['teacher_a'])} / {OPS.tname(st.db, d['teacher_b'])}"
             if d["teacher_a"] and d["teacher_b"] else "")
    with OPS.operation(st.db, "fusion" if fusion else "doublon",
                       (f"Fusion des fiches {names}" if fusion else f"Doublon « {body.state} » : {names}"),
                       {"duplicate_id": did, "state": body.state}):
        if fusion:
            from ..services import anomalies, merge
            merged = merge.merge(st.db, d["teacher_a"], d["teacher_b"])     # fiches fusionnées (D-041)
            B.rematch(st.db)
            anomalies.compute(st.db, [merged[0]])
        S.decide_duplicate(st.db, did, body.state)
    audit(st.db, "doublon : décision", "duplicate", did,
          {"décision": body.state, "fusion": f"{merged[1]} → {merged[0]}" if merged else "non"})
    return {"ok": True, "merged": merged}


# ---- qualité de l'extrait SI : lignes suspectes, exclusions définitives (D-067)
class ExcludeIn(BaseModel):
    reason: str


class BulkExcludeIn(BaseModel):
    ids: list[int]
    reason: str


def _after_quality(db, tids=None):
    from ..services import anomalies
    anomalies.compute(db, tids)


@router.get("/si-quality/suspects")
def quality_suspects():
    from ..services import si_quality
    return si_quality.suspects(get_state().db)


@router.post("/si-quality/{tid}/exclude")
def quality_exclude(tid: int, body: ExcludeIn):
    from ..services import si_quality
    db = get_state().db
    with OPS.operation(db, "exclusion", f"Fiche SI exclue – {OPS.tname(db, tid)}",
                       {"teacher_id": tid, "reason": body.reason}):
        si_quality.exclude(db, tid, body.reason)
    audit(db, "fiche SI exclue définitivement", "teacher", tid, {"motif": body.reason})
    return {"ok": True}


@router.post("/si-quality/exclude")
def quality_exclude_bulk(body: BulkExcludeIn):
    from ..services import si_quality
    db = get_state().db
    with OPS.operation(db, "exclusion", f"{len(body.ids)} fiche(s) SI exclue(s)", {"teacher_ids": body.ids[:500],
                                                                                  "reason": body.reason}):
        for tid in body.ids:
            si_quality.exclude(db, tid, body.reason)
    audit(db, "fiches SI exclues définitivement", None, None, {"fiches": len(body.ids), "motif": body.reason})
    return {"ok": True, "n": len(body.ids)}


@router.post("/si-quality/{tid}/keep")
def quality_keep(tid: int):
    from ..services import si_quality
    db = get_state().db
    with OPS.operation(db, "exclusion", f"Fiche SI confirmée (vrai vacataire) – {OPS.tname(db, tid)}",
                       {"teacher_id": tid}):
        si_quality.keep(db, tid)
        _after_quality(db, [tid])
    audit(db, "fiche SI confirmée (vrai vacataire)", "teacher", tid)
    return {"ok": True}


@router.get("/si-quality/exclusions")
def quality_exclusions():
    from ..services import si_quality
    return si_quality.exclusions(get_state().db)


@router.post("/si-quality/{tid}/reintegrate")
def quality_reintegrate(tid: int):
    from ..services import si_quality
    db = get_state().db
    with OPS.operation(db, "exclusion", f"Fiche SI réintégrée – {OPS.tname(db, tid)}", {"teacher_id": tid}):
        si_quality.reintegrate(db, tid)
        _after_quality(db, [tid])
    audit(db, "fiche SI réintégrée", "teacher", tid)
    return {"ok": True}
