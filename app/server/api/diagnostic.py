"""Diagnostic de l'installation, rapport d'incident anonymisé, erreurs de l'écran (phase 2, D-113)."""
from fastapi import APIRouter, Request
from fastapi.responses import Response

from ..logs import audit as log_audit
from ..services import diagnostic
from ..state import get_state

router = APIRouter()


@router.get("/diagnostic")
def get_diagnostic(refresh: int = 0, deep: int = 1):
    """Dernier diagnostic connu (fait au démarrage) ou nouveau diagnostic si refresh=1 (jusqu'à 1 min 30)."""
    st = get_state()
    res = diagnostic.last()
    if refresh or res is None:
        res = diagnostic.run(st, deep=bool(deep))
    return res


@router.post("/diagnostic/report")
def report():
    st = get_state()
    data, name = diagnostic.build_report(st)
    log_audit(st.db, "rapport_incident", details={"taille": len(data)})
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.post("/client-error")
async def client_error(request: Request):
    """Erreur JavaScript de l'écran : enregistrée dans le journal technique (masquée), jamais bloquante."""
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    return {"ok": diagnostic.record_client_error(payload)}
