"""Onglet Enseignants (grille) et détail d'un enseignant."""
from fastapi import APIRouter, Request
from pydantic import BaseModel

from ..db import loads
from ..services import bundles as B
from ..services import results as R
from ..state import get_state

router = APIRouter()


def _filters(request: Request):
    q = request.query_params
    return {"status": q.get("status", "actif"), "departement": q.get("departement") or None,
            "pole": q.get("pole") or None, "segment": q.get("segment", "vacataires"),
            "since": q.get("since") or None, "new_only": q.get("new_only") == "1", "periode": q.get("periode") or None}


@router.get("/teachers")
def teachers(request: Request):
    db = get_state().db
    rows = R.grid_rows(db, _filters(request))
    kpi = request.query_params.get("kpi")
    if kpi:
        from ..services import dashboard
        rows = dashboard.filter_rows(db, rows, kpi)
    from ..services import duplicates
    twins = duplicates.same_name_ids(db)         # 3.35 (D-153) : visible aussi dans la grille
    for r in rows:
        if r["id"] in twins:
            r["badges"].insert(0, duplicates.BADGE)
    return rows


@router.get("/teachers/columns")
def columns():
    return R.grid_columns(get_state().db)


@router.get("/teachers/lookup")
def lookup(q: str = ""):
    db = get_state().db
    q = q.split(" – ")[0].strip()          # libellé complet d'une suggestion (« NOM Prénom – Département »)
    like = f"%{q}%"
    # recherche rapide (3.7) : aussi par CIN ou matricule, à partir de 4 caractères ;
    # seuls les 4 derniers caractères du CIN sont renvoyés
    ident = like if len(q) >= 4 else "\x00"
    rows = db.q("SELECT id, nom, prenom, departement, status, cin_si FROM teacher "
                "WHERE status NOT IN ('fusionné','exclu','supprimé') "
                "AND (nom LIKE ? OR prenom LIKE ? OR (nom || ' ' || prenom) LIKE ? OR cin_si LIKE ? OR matricule LIKE ?) "
                "ORDER BY status, nom, prenom LIMIT 30", (like, like, like, ident, ident))
    for r in rows:
        cin = r.pop("cin_si") or ""
        r["cin_tail"] = cin[-4:] if len(cin) >= 4 else ""
    return rows


@router.get("/filters")
def filters():
    db = get_state().db
    return {"departements": R.departments(db), "poles": R.poles(db)}


@router.get("/teachers/{tid}")
def detail(tid: int):
    db = get_state().db
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    if not t:
        raise ValueError("Enseignant introuvable.")
    rec = db.one("SELECT raw_json FROM si_record WHERE teacher_id=? ORDER BY import_id DESC LIMIT 1", (tid,))
    res = db.one("SELECT * FROM result WHERE teacher_id=? AND is_current=1", (tid,))
    ovs = db.q("SELECT * FROM override WHERE teacher_id=? AND active=1", (tid,))
    vals, corrected = R.displayed(res, ovs)
    docs = B.teacher_documents(db, tid)
    changes = db.q("SELECT c.kind, c.field, c.old_value, c.new_value, i.committed_at FROM si_change c "
                   "JOIN si_import i ON i.id=c.import_id WHERE c.teacher_id=? ORDER BY c.id DESC", (tid,))
    from ..services import activity, authorizations
    from ..services.formatting import display_si
    m = db.one("SELECT mapping_json FROM field_mapping WHERE is_current=1 ORDER BY id DESC LIMIT 1")
    hist = authorizations.by_teacher(db, tid)
    cur = authorizations.current_year(db)
    from ..services import dispense as DSP
    txt, etat = authorizations.verdict(hist, cur, DSP.status(vals) if res else None)
    si = display_si(loads(rec["raw_json"], {}) if rec else {}, loads(m["mapping_json"], {}) if m else {})
    return {"teacher": t, "si": si,
            "activite": activity.teacher_history(db, tid),
            "autorisations": {"annee_courante": cur, "verdict": txt, "etat": etat, "historique": hist or []},
            "values": {k: R.fmt(vals.get(k)) for k in R.OCR_FIELDS if k != "obs"},
            "labels": R.OCR_LABELS, "status": R.cell_status(vals, loads(res["doubtful_json"], []) if res else []),
            "notes": DSP.adjust_notes(loads(res["notes_json"], []), vals, loads(res["values_json"], {})) if res else [],
            "computed_at": res["computed_at"] if res else None,
            "documents": [{"id": d["id"], "rel_path": d["rel_path"], "size": d["size"]} for d in docs],
            "possible": B.teacher_possible(db, tid), "changes": changes,
            "detail": loads(res["detail_json"], []) if res else []}


# ---- profils gérés à la main (3.5, D-095, D-096)
class ProfileIn(BaseModel):
    nom: str
    prenom: str
    cin: str = ""
    matricule: str = ""
    passeport: str = ""
    departement: str = ""
    pole: str = ""
    grade_si: str = ""
    statut_si: str = "Vacataire"
    specialite: str = ""
    confirm_homonym: bool = False


class RenameIn(BaseModel):
    nom: str
    prenom: str


class MoveIn(BaseModel):
    from_teacher: int
    to_teacher: int | None = None


@router.post("/teachers")
def create_teacher(body: ProfileIn):
    from ..logs import audit
    from ..services import operations as OPS
    from ..services import profiles as PR
    st = get_state()
    if not body.confirm_homonym:              # même nom et prénom : créé seulement après confirmation (3.31)
        from ..services import newprofiles as NP
        same = NP.homonyms(st.db, body.nom, body.prenom)
        if same:
            PR.check(st.db, body.model_dump())
            return {"id": None, "homonyms": same}
    with OPS.operation(st.db, "profil", f"Profil ajouté à la main : {body.nom.strip().upper()} {body.prenom.strip()}") as op:
        tid = PR.create(st.db, body.model_dump())
        op["details"]["teacher_id"] = tid
    audit(st.db, "profil ajouté à la main", "teacher", tid, {"nom": f"{body.nom} {body.prenom}"})
    return {"id": tid}


@router.put("/teachers/{tid}/profile")
def update_profile(tid: int, body: ProfileIn):
    from ..logs import audit
    from ..services import operations as OPS
    from ..services import profiles as PR
    from ..services.reclass import reanalyse_now
    st = get_state()
    with OPS.operation(st.db, "profil", f"Profil complété : {OPS.tname(st.db, tid)}", {"teacher_id": tid}):
        PR.update(st.db, tid, body.model_dump())
        if B.teacher_documents(st.db, tid):
            reanalyse_now(st, tid)                 # le grade et la CIN entrent dans les contrôles du dossier
    audit(st.db, "profil créé à la main complété", "teacher", tid)
    return {"ok": True}


@router.put("/teachers/{tid}/identity")
def rename_teacher(tid: int, body: RenameIn):
    from ..logs import audit
    from ..services import operations as OPS
    from ..services import profiles as PR
    st = get_state()
    old = OPS.tname(st.db, tid)
    with OPS.operation(st.db, "profil", f"Nom modifié : {old} → {body.nom.strip()} {body.prenom.strip()}",
                       {"teacher_id": tid}):
        PR.rename(st.db, tid, body.nom, body.prenom)
    audit(st.db, "nom et prénom modifiés", "teacher", tid, {"avant": old, "après": f"{body.nom} {body.prenom}"})
    return {"ok": True}


@router.post("/documents/{did}/move")
def move_document(did: int, body: MoveIn):
    import os

    from ..logs import audit
    from ..services import operations as OPS
    from ..services import profiles as PR
    st = get_state()
    f = os.path.basename(st.db.val("SELECT rel_path FROM document WHERE id=?", (did,)) or "")
    dest = OPS.tname(st.db, body.to_teacher) if body.to_teacher else "fichiers non attribués"
    with OPS.operation(st.db, "deplacement_piece", f"« {f} » : {OPS.tname(st.db, body.from_teacher)} → {dest}",
                       {"document_id": did, "teacher_id": body.from_teacher}):
        done = PR.move_document(st, did, body.from_teacher, body.to_teacher)
        from ..services import anomalies as AN
        AN.compute(st.db, [t for t in (body.from_teacher, body.to_teacher) if t])
    audit(st.db, "pièce changée d'enseignant", "document", did,
          {"de": body.from_teacher, "vers": body.to_teacher or "aucun"})
    return {"ok": True, "recalculated": {str(k): v for k, v in done.items()}}



class ConfirmIn(BaseModel):
    teacher_id: int


@router.post("/documents/{did}/confirm")
def confirm_document(did: int, body: ConfirmIn):
    """Rattachement automatique signalé comme douteux : « C'est bien lui » (3.5.1, D-101)."""
    import os

    from ..logs import audit
    from ..services import anomalies as AN
    from ..services import operations as OPS
    st = get_state()
    f = os.path.basename(st.db.val("SELECT rel_path FROM document WHERE id=?", (did,)) or "")
    with OPS.operation(st.db, "rattachement", f"Rattachement confirmé : « {f} » → {OPS.tname(st.db, body.teacher_id)}",
                       {"document_id": did, "teacher_id": body.teacher_id}):
        B.confirm_link(st.db, did, body.teacher_id)
        AN.compute(st.db, [body.teacher_id])
    audit(st.db, "rattachement automatique confirmé", "document", did, {"enseignant": body.teacher_id})
    return {"ok": True}



class DeleteTeacherIn(BaseModel):
    pieces: str = "detacher"
    motif: str = ""


@router.post("/documents/{did}/delete")
def delete_document(did: int):
    import os

    from ..logs import audit
    from ..services import anomalies as AN
    from ..services import operations as OPS
    from ..services import profiles as PR
    st = get_state()
    f = os.path.basename(st.db.val("SELECT rel_path FROM document WHERE id=?", (did,)) or "")
    with OPS.operation(st.db, "suppression", f"Pièce supprimée : « {f} »", {"document_id": did}):
        owners = PR.delete_document(st, did)
        if owners:
            AN.compute(st.db, owners)
    audit(st.db, "pièce supprimée", "document", did, {"fichier": f})
    return {"ok": True}


@router.post("/teachers/{tid}/delete")
def delete_teacher(tid: int, body: DeleteTeacherIn):
    from ..logs import audit
    from ..services import operations as OPS
    from ..services import profiles as PR
    st = get_state()
    name = OPS.tname(st.db, tid)
    with OPS.operation(st.db, "suppression",
                       f"Profil supprimé : {name}" + (" (avec ses pièces)" if body.pieces == "supprimer" else ""),
                       {"teacher_id": tid}):
        n = PR.delete_teacher(st, tid, body.pieces, body.motif)
    audit(st.db, "profil supprimé", "teacher", tid, {"nom": name, "pièces": body.pieces, "nombre": n})
    return {"ok": True}
