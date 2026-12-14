"""Onglet Périodes et autorisations : paramètres de période, listes d'activité, suivi par période et par année."""
from fastapi import APIRouter, File, UploadFile
from pydantic import BaseModel

from ..logs import audit
from ..services import activity as A
from ..services import authorizations as AU
from ..services import periods as P
from ..services import results as R
from ..state import get_state

router = APIRouter()


class PeriodSettings(BaseModel):
    annee_courante: str | None = None
    defaut: dict[str, list[str]] | None = None
    departements: dict[str, dict[str, list[str]]] | None = None


class ActOptions(BaseModel):
    mapping: dict[str, str | None]
    mode: str = "compléter"
    annee: str | None = None
    semestre: str | None = ""
    repair_encoding: bool = False


class AssignIn(BaseModel):
    teacher_id: int


@router.get("/periods/settings")
def get_settings():
    db = get_state().db
    b = P.bounds(db)
    return {"annee_courante": P.current_year(db), "annee_auto": P.year_of(__import__("datetime").date.today()),
            "defaut": b["defaut"], "departements": b["departements"], "departements_connus": R.departments(db),
            "annees": A.years(db), "listes_annee_courante": A.has_lists(db, P.current_year(db))}


@router.put("/periods/settings")
def put_settings(body: PeriodSettings):
    db = get_state().db
    from ..services import operations as OPS
    with OPS.operation(db, "periodes", "Paramètres des périodes (année universitaire, semestres)",
                       body.model_dump(exclude_none=True)):
        _put_settings(db, body)
    audit(db, "paramètres de période modifiés", "settings", "periodes", body.model_dump(exclude_none=True))
    return get_settings()


def _put_settings(db, body):
    if body.annee_courante is not None:
        y = P.norm_year(body.annee_courante)
        if not y:
            raise ValueError("Année universitaire invalide : écrivez-la sous la forme 2026-2027.")
        db.set_setting("annee_courante", y)
        from ..services import anomalies
        anomalies.compute(db)                # contrôle des autorisations sur la nouvelle année
    if body.defaut is not None or body.departements is not None:
        b = P.bounds(db)
        if body.defaut is not None:
            P.check_bounds(body.defaut)
            b["defaut"] = body.defaut
        if body.departements is not None:
            for bd in body.departements.values():
                P.check_bounds(bd)
            b["departements"] = body.departements
        db.set_setting("semestres", b)


@router.post("/activity-imports")
async def act_upload(file: UploadFile = File(...)):
    st = get_state()
    from ..fileio import check_table_upload
    iid = A.create_draft(st.db, file.filename or "liste.xlsx", check_table_upload(await file.read(), "fichier de la liste"))
    return A.draft_info(st.db, iid)


@router.put("/activity-imports/{iid}/options")
def act_options(iid: int, body: ActOptions):
    db = get_state().db
    A.set_options(db, iid, body.mapping, body.mode, body.annee, body.semestre, body.repair_encoding)
    return A.draft_info(db, iid)


@router.get("/activity-imports/{iid}/preview")
def act_preview(iid: int):
    return A.preview(get_state().db, iid)


@router.post("/activity-imports/{iid}/commit")
def act_commit(iid: int):
    db = get_state().db
    from ..services import operations as OPS
    fname = db.val("SELECT filename FROM activity_import WHERE id=?", (iid,)) or "liste"
    with OPS.operation(db, "liste_activite", f"Liste d'activité « {fname} » validée", {"import_id": iid}):
        summary = A.commit(db, iid)
    audit(db, "liste d'activité validée", "activity_import", iid, {"périodes": "; ".join(
        f"{x['periode']} +{x['ajoutes']} -{x['retires']}" for x in summary)})
    n_conf = db.val("SELECT count(*) FROM activity_override WHERE enabled=1 AND conflict_import_id=?", (iid,)) or 0
    return {"periodes": summary, "conflits": n_conf}


@router.post("/activity-imports/{iid}/cancel")
def act_cancel(iid: int):
    db = get_state().db
    from ..services import operations as OPS
    fname = db.val("SELECT filename FROM activity_import WHERE id=?", (iid,)) or "liste"
    with OPS.operation(db, "liste_activite", f"Liste d'activité « {fname} » annulée", {"import_id": iid}):
        A.cancel(db, iid)
    audit(db, "liste d'activité annulée", "activity_import", iid)
    return {"ok": True}


@router.get("/activity-imports")
def act_history():
    return A.history(get_state().db)


@router.get("/activity/unmatched")
def act_unmatched():
    return A.unmatched(get_state().db)


@router.put("/activity/{aid}/teacher")
def act_assign(aid: int, body: AssignIn):
    db = get_state().db
    from ..services import operations as OPS
    with OPS.operation(db, "liste_activite", f"Personne d'une liste rattachée à {OPS.tname(db, body.teacher_id)}",
                       {"activity_id": aid, "teacher_id": body.teacher_id}):
        A.assign(db, aid, body.teacher_id)
    audit(db, "personne d'une liste rattachée à la main", "activity", aid, {"enseignant": body.teacher_id})
    return {"ok": True}


@router.get("/periods/kpis")
def period_kpis(annee: str, semestre: str = ""):
    db = get_state().db
    y = P.norm_year(annee)
    if not y:
        raise ValueError("Année universitaire invalide.")
    out = {"annee": A.kpis(db, y)}
    for s in ("S1", "S2"):
        out[s] = A.kpis(db, y, s)
    return out


@router.get("/authorizations/year")
def aut_year(annee: str, perimetre: str = "actifs_si"):
    """perimetre : actifs_si (vacataires présents dans le SI) ou actifs_liste (actifs de l'année d'après les listes)."""
    db = get_state().db
    y = P.norm_year(annee)
    if not y:
        raise ValueError("Année universitaire invalide.")
    ids = A.active_ids(db, y) if perimetre == "actifs_liste" else None
    return AU.year_report(db, y, ids)


# ---- statut actif / inactif imposé à la main par période (3.5, D-097)
class PeriodStatusIn(BaseModel):
    annee: str
    semestre: str = ""
    is_active: bool | None = None          # None : revenir aux listes d'activité
    motif: str = ""


@router.get("/teachers/{tid}/periods")
def teacher_periods(tid: int):
    return A.teacher_periods(get_state().db, tid)


@router.put("/teachers/{tid}/periods")
def set_teacher_period(tid: int, body: PeriodStatusIn):
    db = get_state().db
    from ..services import operations as OPS
    what = "liste d'activité" if body.is_active is None else ("actif" if body.is_active else "inactif")
    with OPS.operation(db, "statut_periode", f"{OPS.tname(db, tid)} : {P.period_label(body.annee, body.semestre)} → {what}",
                       {"teacher_id": tid, "annee": body.annee, "semestre": body.semestre}):
        A.set_override(db, tid, body.annee, body.semestre, body.is_active, body.motif)
    audit(db, "statut par période", "teacher", tid, {"période": P.period_label(body.annee, body.semestre), "statut": what})
    return {"ok": True}


@router.get("/activity/conflicts")
def activity_conflicts():
    return A.conflicts(get_state().db)


class ConflictIn(BaseModel):
    keep: bool


@router.post("/activity/conflicts/{oid}")
def resolve_activity_conflict(oid: int, body: ConflictIn):
    db = get_state().db
    from ..services import operations as OPS
    o = db.one("SELECT o.teacher_id, p.annee, p.semestre FROM activity_override o JOIN period p ON p.id=o.period_id "
               "WHERE o.id=?", (oid,))
    if not o:
        raise ValueError("Conflit introuvable.")
    lab = "choix manuel gardé" if body.keep else "liste d'activité appliquée"
    with OPS.operation(db, "statut_periode",
                       f"{OPS.tname(db, o['teacher_id'])} : {P.period_label(o['annee'], o['semestre'])} "
                       f"– conflit tranché ({lab})", {"override_id": oid}):
        A.resolve_conflict(db, oid, body.keep)
    audit(db, "conflit de statut tranché", "teacher", o["teacher_id"], {"décision": lab})
    return {"ok": True}
