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


class Decisions(BaseModel):
    decisions: dict[int, int]                    # ligne de l'extrait → profil existant, 0 = autre personne


@router.put("/si-imports/{iid}/decisions")
def decisions(iid: int, body: Decisions):
    S.set_decisions(get_state().db, iid, body.decisions)
    return {"ok": True}


@router.post("/si-extract/prepare")
def prepare_extract():
    """Extrait SI repéré dans « Téléchargements » : brouillon prêt à être vérifié (3.34, D-148)."""
    from ..services import si_extract
    from ..services import watch as W
    db = get_state().db
    ex = W.scan_extract(db, W.settings(db))
    if not ex:
        raise ValueError("Ce fichier n'est plus proposé (déjà importé, écarté ou supprimé).")
    return si_extract.prepare(db, ex)


class Ids(BaseModel):
    ids: list[int]


@router.get("/si-exited")
def si_exited():
    return S.exited(get_state().db)


@router.post("/si-exited/reactivate")
def si_reactivate(body: Ids):
    """Profils « sortis » par un ancien import, remis actifs (3.34.1, D-149)."""
    from ..services import anomalies
    db = get_state().db
    with OPS.operation(db, "reactivation", "Profils remis actifs") as op:
        ok = S.reactivate(db, body.ids)
        op["label"] = f"{len(ok)} profil(s) « sorti(s) » remis actif(s)"
        B.rematch(db)
        anomalies.compute(db, ok)
    audit(db, "profils remis actifs", "teacher", None, {"nombre": len(ok)})
    return {"ok": True, "n": len(ok)}


@router.get("/si-reports")
def si_reports():
    from ..services import si_extract
    return si_extract.imports(get_state().db)


@router.get("/si-reports/{iid}")
def si_report(iid: int):
    from ..services import si_extract
    return si_extract.report(get_state().db, iid)


@router.get("/si-reports/{iid}/excel")
def si_report_excel(iid: int):
    import os
    import re

    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask

    from ..services import si_extract
    from ..state import tmp_dir
    db = get_state().db
    rep = si_extract.report(db, iid)
    d = rep["import"]["committed_at"][:10]
    out = os.path.join(tmp_dir(), os.urandom(6).hex() + ".xlsx")
    si_extract.to_xlsx(rep, out)
    OPS.log(db, "export", f"Compte rendu de l'import SI du {d[8:]}/{d[5:7]}/{d[:4]} exporté (Excel)",
            reason="le fichier a quitté l'application")
    audit(db, "compte rendu d'import SI exporté", "si_import", iid)
    return FileResponse(out, filename=re.sub(r"[^\w.-]", "_", f"Compte_rendu_SI_{d}.xlsx"),
                        background=BackgroundTask(lambda: os.remove(out) if os.path.exists(out) else None),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.post("/si-imports/{iid}/commit")
def commit(iid: int, request: Request, read: bool = False):
    """read : lecture OCR des dossiers touchés lancée aussitôt (import « en un clic » de l'extrait repéré)."""
    from ..services import si_extract
    st = get_state()
    repaired = bool((S.draft_info(st.db, iid) or {}).get("repair_encoding"))
    fname = st.db.val("SELECT filename FROM si_import WHERE id=?", (iid,)) or "extrait"
    with OPS.operation(st.db, "import_si", f"Import SI « {fname} »", {"import_id": iid}) as op:
        links = si_extract.links(st.db)
        imp = S.commit(st.db, iid)
        from ..services import reserve as RSV
        before = {d["id"] for d in RSV.reserved_docs(st.db)}      # réserve avant rapprochement (3.4)
        B.rematch(st.db)
        imp["reserve"] = RSV.after_si_import(st, before)
        from ..services import activity
        activity.rematch(st.db)              # personnes des listes d'activité désormais présentes dans le SI
        from ..services import anomalies
        anomalies.compute(st.db)             # écarts SI ↔ pièces recalculés avec le nouvel extrait
        files: dict[int, int] = {}                # fichiers déjà reçus, rattachés par cet import
        for _doc, tid in si_extract.links(st.db) - links:
            files[tid] = files.get(tid, 0) + 1
        rep = {"linked": imp.pop("linked"), "skipped": imp.pop("skipped")[:500], "files": files, "reading": None}
        op["details"]["report"] = rep
        op["label"] += f" : {imp['n_new']} nouveau(x), {imp['n_modified']} modifié(s), "
        op["label"] += f"{imp['n_exited']} absent(s) de l'extrait"
        if imp["reserve"]["auto"]:
            op["label"] += f" ; réserve : {imp['reserve']['auto']} fichier(s) rattaché(s)"
        if read:
            rep["reading"] = si_extract.read_touched(st, files)
    imp["reading"], imp["files"], imp["linked"] = rep["reading"], sum(files.values()), len(rep["linked"])
    if st.watch is not None and st.watch.result:
        st.watch.result = {**st.watch.result, "extract": None}      # l'extrait importé n'est plus signalé
        st.watch.check_soon()
    audit(st.db, "import SI validé", "si_import", iid,
          {"fichier": imp["filename"], "nouveaux": imp["n_new"], "modifiés": imp["n_modified"],
           "absents": imp["n_exited"], "accents corrigés": "oui" if repaired else "non"})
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


class BulkDecision(BaseModel):
    ids: list[int]
    state: str


@router.post("/duplicates/decide")
def decide_many(body: BulkDecision):
    """Même réponse pour plusieurs doublons : une seule opération annulable (3.34.2, D-150)."""
    from ..services import anomalies, merge
    st = get_state()
    if body.state not in ("même personne", "personnes différentes"):
        raise ValueError("Décision inconnue.")
    kept, n = [], 0
    with OPS.operation(st.db, "fusion" if body.state == "même personne" else "doublon", "Doublons") as op:
        for did in dict.fromkeys(body.ids):
            d = st.db.one("SELECT * FROM duplicate_candidate WHERE id=? AND state='à confirmer'", (did,))
            if not d:
                continue
            a, b = d["teacher_a"], d["teacher_b"]
            if body.state == "même personne" and a and b and a != b:
                gone = st.db.val("SELECT count(*) FROM teacher WHERE id IN (?,?) AND "
                                 "status IN ('fusionné','supprimé','exclu')", (a, b))
                if gone:                                  # déjà réglé par une autre ligne : rien à fusionner
                    continue
                kept.append(merge.merge(st.db, a, b)[0])
            S.decide_duplicate(st.db, did, body.state)
            n += 1
        op["label"] = (f"{len(kept)} fusion(s) de fiches en double" if body.state == "même personne"
                       else f"{n} doublon(s) : personnes différentes")
        if kept:
            B.rematch(st.db)
            anomalies.compute(st.db, kept)
    audit(st.db, "doublons : décision groupée", "duplicate", None, {"décision": body.state, "nombre": n})
    return {"ok": True, "n": n, "merged": len(kept)}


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
