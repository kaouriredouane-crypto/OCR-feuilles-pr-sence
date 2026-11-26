"""Onglet Enseignants (grille) et détail d'un enseignant."""
from fastapi import APIRouter, Request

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
    return rows


@router.get("/teachers/columns")
def columns():
    return R.grid_columns(get_state().db)


@router.get("/teachers/lookup")
def lookup(q: str = ""):
    db = get_state().db
    q = q.split(" – ")[0].strip()          # libellé complet d'une suggestion (« NOM Prénom – Département »)
    like = f"%{q}%"
    return db.q("SELECT id, nom, prenom, departement, status FROM teacher WHERE status NOT IN ('fusionné','exclu') "
                "AND (nom LIKE ? OR prenom LIKE ? OR "
                "(nom || ' ' || prenom) LIKE ?) ORDER BY status, nom, prenom LIMIT 30", (like, like, like))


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
    txt, etat = authorizations.verdict(hist, cur)
    si = display_si(loads(rec["raw_json"], {}) if rec else {}, loads(m["mapping_json"], {}) if m else {})
    return {"teacher": t, "si": si,
            "activite": activity.teacher_history(db, tid),
            "autorisations": {"annee_courante": cur, "verdict": txt, "etat": etat, "historique": hist or []},
            "values": {k: R.fmt(vals.get(k)) for k in R.OCR_FIELDS if k != "obs"},
            "labels": R.OCR_LABELS, "status": R.cell_status(vals, loads(res["doubtful_json"], []) if res else []),
            "notes": loads(res["notes_json"], []) if res else [], "computed_at": res["computed_at"] if res else None,
            "documents": [{"id": d["id"], "rel_path": d["rel_path"], "size": d["size"]} for d in docs],
            "possible": B.teacher_possible(db, tid), "changes": changes,
            "detail": loads(res["detail_json"], []) if res else []}
