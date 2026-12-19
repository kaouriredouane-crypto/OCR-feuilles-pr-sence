"""Relances aux enseignants (3.18, D-127) : liste, réglages, lettres PDF / Word, texte du courriel, suivi."""
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..logs import audit
from ..services import operations as OPS
from ..services import relances as RL
from ..state import get_state
from .teachers import _filters

router = APIRouter()
MIME = {"pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


class LettersIn(BaseModel):
    teacher_ids: list[int]
    langs: list[str]
    format: str = "pdf"
    record: bool = True


class MailIn(BaseModel):
    langs: list[str]


class SettingsIn(BaseModel):
    signataire: str | None = None
    entete: str | None = None
    ville: str | None = None
    delai: int | None = None
    langs: list[str] | None = None


@router.get("/relances")
def to_do(request: Request):
    db = get_state().db
    return {"items": RL.to_do(db, _filters(request)), "labels": RL.labels(db), "settings": RL.settings(db),
            "langs": RL.LANG_LABELS}


@router.get("/relances/settings")
def get_settings():
    return RL.settings(get_state().db)


@router.put("/relances/settings")
def put_settings(body: SettingsIn):
    db = get_state().db
    with OPS.operation(db, "parametre", "Réglages des relances"):
        s = RL.save_settings(db, body.model_dump(exclude_none=True))
    return s


def _batch(db, tids):
    """[(enseignant, pièces à fournir)] pour les dossiers demandés qui ont quelque chose à fournir."""
    want = set(tids)
    from ..services.results import grid_rows
    rows = [r for r in grid_rows(db, {"status": "tous", "segment": "tous", "with_si": False}) if r["id"] in want]
    return [(r, RL.items_of_row(r)) for r in rows if RL.items_of_row(r)]


@router.post("/relances/letters")
def letters(body: LettersIn):
    db = get_state().db
    langs = RL.check_langs(body.langs)
    if body.format not in MIME:
        raise ValueError("Format attendu : PDF ou Word.")
    batch = _batch(db, body.teacher_ids)
    if not batch:
        raise ValueError("Aucun des dossiers choisis n'a de pièce à fournir.")
    data = (RL.letters_pdf if body.format == "pdf" else RL.letters_docx)(db, batch, langs)
    if body.record:
        with OPS.operation(db, "relance", f"Relance par lettre de {len(batch)} enseignant(s)",
                           {"teacher_ids": [t["id"] for t, _ in batch], "langs": langs}):
            RL.record(db, [t["id"] for t, _ in batch], {t["id"]: it for t, it in batch}, langs, "lettre")
        audit(db, "relance", "teacher", None, {"enseignants": len(batch), "langues": ",".join(langs),
                                                 "format": body.format})
    name = f"Relances_{len(batch)}_enseignants.{body.format}" if len(batch) > 1 else \
        f"Relance - {batch[0][0]['nom'] or ''} {batch[0][0]['prenom'] or ''}.{body.format}".replace("/", "-")
    return Response(data, media_type=MIME[body.format],
                    headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(name)}"})


@router.get("/relances/mail/{tid}")
def mail(tid: int, langs: str = "fr"):
    db = get_state().db
    lg = RL.check_langs(langs.split(","))
    batch = _batch(db, [tid])
    if not batch:
        raise ValueError("Ce dossier n'a aucune pièce à fournir.")
    t, items = batch[0]
    subject, text = RL.mail_text(db, t, items, lg)
    return {"to": RL.emails(db).get(tid) or "", "subject": subject, "body": text}


@router.post("/relances/mail/{tid}")
def mail_sent(tid: int, body: MailIn):
    """Trace d'une relance par courriel (le courriel est écrit et envoyé par la messagerie de l'ordinateur)."""
    db = get_state().db
    lg = RL.check_langs(body.langs)
    batch = _batch(db, [tid])
    if not batch:
        raise ValueError("Ce dossier n'a aucune pièce à fournir.")
    with OPS.operation(db, "relance", f"Relance par courriel – {OPS.tname(db, tid)}", {"teacher_id": tid}):
        due = RL.record(db, [tid], {tid: batch[0][1]}, lg, "courriel")
    audit(db, "relance", "teacher", tid, {"canal": "courriel", "langues": ",".join(lg)})
    return {"due": due}
