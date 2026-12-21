"""Échéances et rappels (3.26, D-135) : calendrier de campagne, réglages, rappels de l'Accueil."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..logs import audit
from ..services import deadlines as DL
from ..services import operations as OPS
from ..state import get_state

router = APIRouter()


class EcheanceIn(BaseModel):
    title: str | None = None
    date: str | None = None
    lead: int | None = None
    note: str | None = None


class DoneIn(BaseModel):
    done: bool = True


class RappelsIn(BaseModel):
    lead: int | None = None
    backup_days: int | None = None


def _relance_items(db):
    from ..services import relances as RL
    return RL.to_do(db, {"status": "actif", "segment": "vacataires"})


def has_data(db):
    return bool(db.val("SELECT 1 FROM teacher LIMIT 1"))


@router.get("/echeances")
def listing():
    db = get_state().db
    return {"items": DL.calendar(db), "settings": DL.settings(db), "sauvegarde": DL.backup_state(db),
            "rappels": DL.reminders(db, _relance_items(db), has_data=has_data(db))}


@router.get("/echeances/rappels")
def rappels():
    """Pour la pastille de l'onglet Accueil."""
    db = get_state().db
    r = DL.reminders(db, _relance_items(db), has_data=has_data(db))
    return {"n": len(r), "ko": sum(1 for x in r if x["level"] == "ko")}


@router.post("/echeances")
def add(body: EcheanceIn):
    db = get_state().db
    with OPS.operation(db, "parametre", f"Échéance ajoutée : {(body.title or '').strip()[:60]}"):
        e = DL.add(db, body.model_dump(exclude_none=True))
    audit(db, "échéance ajoutée", "settings", "echeances", {"intitulé": e["title"], "date": e["date"]})
    return e


@router.put("/echeances/{eid}")
def update(eid: str, body: EcheanceIn):
    db = get_state().db
    data = body.model_dump(exclude_unset=True)
    cur = next((x for x in DL.calendar(db) if x["id"] == eid), None)
    moved = cur is not None and "date" in data and str(data["date"])[:10] != cur["date"]
    label = (f"Échéance reportée : {cur['title'][:60]} ({DL._fr(cur['date'])} → {DL._fr(str(data['date'])[:10])})"
             if moved and cur else f"Échéance modifiée : {(cur or {}).get('title', '')[:60]}")
    with OPS.operation(db, "parametre", label):
        e, before = DL.update(db, eid, data)
    audit(db, "échéance reportée" if e["date"] != before else "échéance modifiée", "settings", "echeances",
          {"intitulé": e["title"], "avant": before, "après": e["date"]})
    return e


@router.post("/echeances/{eid}/fait")
def done(eid: str, body: DoneIn):
    db = get_state().db
    cur = next((x for x in DL.calendar(db) if x["id"] == eid), {"title": ""})
    with OPS.operation(db, "parametre", f"Échéance {'faite' if body.done else 'à refaire'} : {cur['title'][:60]}"):
        e = DL.set_done(db, eid, body.done)
    audit(db, "échéance faite" if body.done else "échéance à refaire", "settings", "echeances",
          {"intitulé": e["title"]})
    return e


@router.delete("/echeances/{eid}")
def delete(eid: str):
    db = get_state().db
    cur = next((x for x in DL.calendar(db) if x["id"] == eid), {"title": ""})
    with OPS.operation(db, "parametre", f"Échéance supprimée : {cur['title'][:60]}"):
        e = DL.delete(db, eid)
    audit(db, "échéance supprimée", "settings", "echeances", {"intitulé": e["title"]})
    return {"ok": True}


@router.put("/echeances-reglages")
def put_settings(body: RappelsIn):
    db = get_state().db
    with OPS.operation(db, "parametre", "Réglages des rappels"):
        s = DL.save_settings(db, body.model_dump(exclude_none=True))
    return s


@router.post("/echeances/sauvegarde-copiee")
def backup_copied():
    db = get_state().db
    with OPS.operation(db, "parametre", "Sauvegarde copiée hors du PC (confirmé)"):
        DL.confirm_copy(db)
    audit(db, "sauvegarde copiée hors du PC (confirmé)", None, None, {})
    return DL.backup_state(db)
