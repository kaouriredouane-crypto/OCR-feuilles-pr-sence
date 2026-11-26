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
