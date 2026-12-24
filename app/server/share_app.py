"""Serveur de partage (lecture seule) : routes /s/<jeton>/… uniquement, méthodes GET/HEAD seulement.

Aucune session, aucun cookie : le jeton long du lien est la seule clé ; il est vérifié (haché) à chaque requête,
si bien qu'une révocation ou une expiration prend effet immédiatement. Données filtrées et masquées côté serveur.
"""
import logging
import os

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import paths
from .services import shares as SH
from .state import get_state

log = logging.getLogger("cd")
SHARE_DIR = os.path.join(paths.WEB_DIR, "share")
STATIC = {"share.js": "share/share.js", "share.css": "share/share.css", "app.css": "css/app.css",
          "chart.umd.min.js": "vendor/chartjs/chart.umd.min.js", "icon.svg": "img/icon.svg"}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                               "form-action 'none'",
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
}
GONE = ("<!doctype html><html lang='fr'><meta charset='utf-8'><title>Lien indisponible</title>"
        "<body style='font-family:sans-serif;padding:2rem'><h1>Lien indisponible</h1><p>Ce lien de partage est invalide, "
        "a expiré ou a été révoqué, ou l'application qui le sert est arrêtée. Demandez un nouveau lien à son auteur.</p>")


def _err(status, msg):
    return JSONResponse({"detail": msg}, status_code=status)


def create_share_app():
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None,
                  telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False,
                             "auto_configure": False})

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method not in ("GET", "HEAD"):
            resp = _err(405, "Partage en lecture seule.")
        else:
            try:
                resp = await call_next(request)
            except Exception:
                log.exception("partage : erreur")
                resp = _err(500, "Erreur inattendue.")
        for k, v in HEADERS.items():
            resp.headers[k] = v
        return resp

    def ctx(request: Request, token: str, section: str):
        st = get_state()
        if not st.unlocked:
            return None
        share = SH.resolve(st.db, token)
        if share:
            ip = request.client.host if request.client else ""
            SH.log_access(st.db, share, ip, section, request.url.path.replace(token, "…"))
        return share

    @app.get("/s/static/{name}")
    def static(name: str):
        rel = STATIC.get(name)
        if not rel:
            return _err(404, "Introuvable.")
        return FileResponse(os.path.join(paths.WEB_DIR, rel))

    @app.get("/s/{token}/")
    def index(request: Request, token: str):
        if not ctx(request, token, "accueil"):
            return Response(GONE, status_code=404, media_type="text/html; charset=utf-8")
        return FileResponse(os.path.join(SHARE_DIR, "index.html"), media_type="text/html; charset=utf-8")

    @app.get("/s/{token}/api/info")
    def info(token: str):
        st = get_state()
        share = SH.resolve(st.db, token) if st.unlocked else None
        if not share:
            return _err(404, "Lien invalide, expiré ou révoqué.")
        from .db import loads
        return {"recipient": share["recipient"], "sections": loads(share["sections_json"], []),
                "filters": loads(share["filters_json"], {}), "expires_at": share["expires_at"],
                "show_cin": bool(share["show_cin"]), "show_rib": bool(share["show_rib"]),
                "allow_pieces": bool(share["allow_pieces"]), "labels": SH.SECTIONS}

    def need(request, token, section):
        share = ctx(request, token, SH.SECTIONS.get(section, section))
        if not share:
            return None, _err(404, "Lien invalide, expiré ou révoqué.")
        from .db import loads
        if section not in loads(share["sections_json"], []):
            return None, _err(403, "Cette rubrique n'est pas partagée.")
        return share, None

    @app.get("/s/{token}/api/dashboard")
    def dashboard(request: Request, token: str):
        share, e = need(request, token, "tableau")
        if e:
            return e
        from .db import loads
        return SH.dashboard_data(get_state().db, loads(share["filters_json"], {}))

    @app.get("/s/{token}/api/list")
    def lst(request: Request, token: str):
        share, e = need(request, token, "liste")
        if e:
            return e
        from .db import loads
        return SH.list_data(get_state().db, loads(share["filters_json"], {}), share["show_cin"], share["show_rib"])

    @app.get("/s/{token}/api/teacher/{tid}")
    def fiche(request: Request, token: str, tid: int):
        share, e = need(request, token, "fiches")
        if e:
            return e
        try:
            return SH.fiche_data(get_state().db, share, tid)
        except LookupError:
            return _err(404, "Enseignant hors du périmètre de ce partage.")

    @app.get("/s/{token}/api/teacher/{tid}/doc/{did}/page/{n}")
    def page(request: Request, token: str, tid: int, did: int, n: int):
        share, e = need(request, token, "fiches")
        if e:
            return e
        st = get_state()
        if not SH.doc_allowed(st.db, share, tid, did):
            return _err(403, "Les pièces ne sont pas consultables avec ce lien.")
        from .services import pages as PG
        from .services import viewer as V
        if n in PG.removed(st.db, [did]).get(did, ()):
            return _err(404, "Page non affichable.")
        d = st.db.one("SELECT * FROM document WHERE id=?", (did,))
        png = V.page_png(st, d, n, 1400)
        if png is None:
            return _err(404, "Page non affichable.")
        return Response(png, media_type="image/png")

    return app
