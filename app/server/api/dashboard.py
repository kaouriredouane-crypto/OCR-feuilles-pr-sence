"""Tableau de bord (phase 3)."""
import datetime as dt

from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..logs import audit
from ..services import dashboard as D
from ..state import get_state
from .teachers import _filters

router = APIRouter()


@router.get("/dashboard")
def dashboard(request: Request):
    return D.compute(get_state().db, _filters(request))


@router.get("/dashboard/kpis")
def kpis():
    return {k: v[0] for k, v in D.KPIS.items()}


class CriteriaIn(BaseModel):
    criteria: list[str]


@router.put("/dashboard/criteria")
def criteria(body: CriteriaIn):
    bad = [k for k in body.criteria if k not in D.PRIORITY_CHOICES]
    if bad:
        raise ValueError("Critère inconnu.")
    db = get_state().db
    from ..services import operations as OPS
    with OPS.operation(db, "parametre", "Critères de priorité du tableau de bord"):
        db.set_setting("priority_criteria", body.criteria)
    audit(db, "critères de priorité modifiés", None, None, {"critères": len(body.criteria)})
    return {"ok": True}


class ChartIn(BaseModel):
    title: str = ""
    png: str


class PdfIn(BaseModel):
    filters: dict = {}
    filter_label: str = ""
    charts: list[ChartIn] = []


@router.post("/dashboard/pdf")
def pdf(body: PdfIn):
    db = get_state().db
    f = {k: body.filters.get(k) for k in ("status", "segment", "departement", "pole", "periode") if body.filters.get(k)}
    f.setdefault("status", "actif")
    f.setdefault("segment", "vacataires")
    for c in body.charts:
        if len(c.png) > 3_000_000 or not c.png.startswith("data:image/png;base64,"):
            raise ValueError("Image de graphique invalide.")
    data = D.pdf(db, f, [c.model_dump() for c in body.charts], body.filter_label)
    from ..services import operations as OPS
    OPS.log(db, "export", "Export PDF du tableau de bord", reason="le fichier a quitté l'application")
    audit(db, "export PDF du tableau de bord", None, None, {"filtre": body.filter_label or "aucun"})
    name = f"Tableau_de_bord_{dt.date.today().strftime('%Y-%m-%d')}.pdf"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/campaign")
def campaign(request: Request):
    """Parcours de campagne (3.37, D-155), dans le périmètre du filtre global."""
    from ..services import campaign as CP
    return CP.steps(get_state().db, _filters(request))


# ---- rubrique Accueil (3.5, D-098) : situation en un coup d'œil, ce qui reste à faire, activité récente
@router.get("/home")
def home():
    from ..services import activity as A
    from ..services import bundles as B
    from ..services import ocr_queue as Q
    from ..services import operations as OPS
    st = get_state()
    db = st.db
    d = D.compute(db, {"status": "actif", "segment": "vacataires"})
    hero = {x["kpi"]: x for x in d["hero"]}
    from ..services import anomalies as AN
    from ..services import deadlines as DL
    from ..services import relances as RL
    AN.sync_relances(db)                       # 3.25 (D-134) : boucle relance → réception
    rl = {}
    rl_items = RL.to_do(db, {"status": "actif", "segment": "vacataires"})
    for x in rl_items:
        if x["stage"]:
            rl[x["stage"]] = rl.get(x["stage"], 0) + 1
    cov = hero.get("non_traites", {})
    val = hero.get("valides", {})
    job = Q.job_status(st)
    last_si = db.one("SELECT committed_at FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    from ..services import diagnostic as DG
    from ..services import duplicates, newprofiles, verification
    diag = DG.last() or {"items": []}
    problems = [i for i in diag["items"] if i["status"] in ("attention", "erreur")]
    todo = [
        {"key": "diagnostic", "n": len(problems), "label": "point(s) à vérifier dans l'installation",
         "href": "#/parametres?onglet=diagnostic", "action": "Voir le diagnostic",
         "grave": any(i["status"] == "erreur" for i in problems)},
        *verification.todo(db),                    # 3.32 (D-145)
        {"key": "non_attribues", "n": len(B.unassigned(db)), "label": "fichier(s) non attribué(s)", "href": "#/imports",
         "action": "Rattacher ou mettre en réserve"},
        {"key": "doublons", "n": sum(1 for p in duplicates.pairs(db) if p["probable"]),        # 3.35 (D-153)
         "label": "fiche(s) en double probable(s)", "href": "#/imports?doublons=1", "action": "Comparer et réunir"},
        {"key": "profils", "n": sum(1 for g in newprofiles.groups(db, near=False)[0]
                                    if not all(f["reserve"] for f in g["files"])),
         "label": "enseignant(s) sans profil dans les fichiers importés", "href": "#/imports?profils=1",
         "action": "Créer les profils"},
        {"key": "reserve", "n": db.val("SELECT count(*) FROM reserve_match m JOIN teacher t ON t.id=m.teacher_id "
                                       "WHERE m.state='proposé' AND t.status='actif'") or 0,
         "label": "correspondance(s) de la réserve à vérifier", "href": "#/imports", "action": "Confirmer ou rejeter"},
        {"key": "rattachements", "n": db.val("SELECT count(*) FROM anomaly a JOIN teacher t ON t.id=a.teacher_id "
                                             "WHERE a.type='rattachement' AND a.state='ouverte' AND t.status='actif'") or 0,
         "label": "rattachement(s) automatique(s) à vérifier", "href": "#/a-traiter?type=rattachement",
         "action": "Vérifier et décider"},
        {"key": "bloquants", "n": hero.get("bloquants", {}).get("value", 0), "label": "dossier(s) avec anomalie bloquante",
         "href": "#/a-traiter", "action": "Traiter les anomalies"},
        {"key": "reponses_recues", "n": rl.get("reponse", 0), "label": "réponse(s) à une relance à revoir",
         "href": "#/relances?vue=reponses", "action": "Revoir et valider"},
        {"key": "relance_suivante", "n": rl.get("partielle", 0) + rl.get("retard", 0),
         "label": "dossier(s) à relancer de nouveau (réponse partielle ou échéance dépassée)",
         "href": "#/relances?vue=suivante", "action": "Préparer la relance"},
        {"key": "sans_reponse", "n": rl.get("sans_reponse", 0), "label": "dossier(s) sans réponse après relances",
         "href": "#/relances?vue=sans", "action": "Traiter autrement"},
        {"key": "a_valider", "n": max(0, (cov.get("num") or 0) - (val.get("num") or 0)),
         "label": "dossier(s) lu(s) à valider", "href": "#/enseignants", "action": "Vérifier et valider"},
        {"key": "conflits", "n": len(A.conflicts(db)), "label": "statut(s) par période à trancher", "href": "#/periodes",
         "action": "Trancher"},
        {"key": "non_traites", "n": max(0, (cov.get("den") or 0) - (cov.get("num") or 0)),
         "label": "dossier(s) pas encore lu(s) par l'OCR", "href": "#/traitement", "action": "Lancer le traitement"},
    ]
    ops = [{"at": o["at"], "label": o["label"], "kind": OPS.KIND_LABELS.get(o["kind"], o["kind"]), "state": o["state"]}
           for o in db.q("SELECT at, kind, label, state FROM operation ORDER BY id DESC LIMIT 6")]
    return {"total": d["total"], "hero": d["hero"], "insights": d["insights"][:3], "todo": todo,
            "job": ({k: job.get(k) for k in ("state", "total", "done", "files_total", "files_done", "eta_seconds")}
                    if job and job.get("state") in ("en cours", "en pause", "en attente") else None),
            "last_si": last_si["committed_at"] if last_si else None, "last_backup": db.get_setting("last_backup"),
            "recent": ops, "fraicheur": d["fraicheur"],
            "echeances": DL.reminders(db, rl_items, has_data=bool(d["total"]))}        # 3.26 (D-135)
