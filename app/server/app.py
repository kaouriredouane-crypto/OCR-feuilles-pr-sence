"""Application FastAPI : sécurité (session, CSRF, en-têtes, hôte), routes de l'API, fichiers de l'interface."""
import logging
import os
import re

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import crypto, paths
from .services import datadir as datadir_svc
from .state import get_state

log = logging.getLogger(__name__)

COOKIE = "cd_session"
PUBLIC = {"/api/health", "/api/session", "/api/auth/setup", "/api/auth/login", "/api/auth/recover",
          "/api/system/stop", "/api/client-error", "/api/data-location/status", "/api/system/alive"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
MAX_BODY = 64 * 1024 * 1024
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; "
                               "base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


def _host_ok(value):
    if not value:
        return False
    host = value.split("//")[-1].split("/")[0]
    host = host.rsplit(":", 1)[0] if not host.startswith("[") else host
    extra = set(filter(None, os.environ.get("CD_ALLOW_HOSTS", "").split(",")))
    return host in ALLOWED_HOSTS | extra


def error_ref(exc):
    """Référence d'erreur sans donnée personnelle : type + dernier emplacement dans le code de l'application."""
    import traceback
    frames = [f for f in traceback.extract_tb(exc.__traceback__)
              if any(k in f.filename.replace("\\", "/") for k in ("/server/", "/ocr_dossiers/"))]
    where = f" {os.path.basename(frames[-1].filename)}:{frames[-1].lineno}" if frames else ""
    return f"{type(exc).__name__}{where}"


def err(status, msg, code=None):
    return JSONResponse({"detail": msg, "code": code}, status_code=status)


def create_app():
    # télémétrie OpenTelemetry intégrée à FastAPI : entièrement désactivée (aucune donnée ne sort, D-010)
    app = FastAPI(title="Contrôle des dossiers vacataires", docs_url=None, redoc_url=None, openapi_url=None,
                  telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False,
                             "auto_configure": False})

    @app.middleware("http")
    async def security(request: Request, call_next):
        # protection contre le « DNS rebinding » et les requêtes d'autres sites
        if not _host_ok(request.headers.get("host")):
            return err(400, "Hôte non autorisé.")
        origin = request.headers.get("origin")
        if origin and origin != "null" and not _host_ok(origin):
            return err(403, "Origine non autorisée.")
        path = request.url.path
        # corps de requête borné (hors envoi des pièces et restauration, écrits sur disque au fil de l'eau)
        try:
            size = int(request.headers.get("content-length") or 0)
        except ValueError:
            return err(400, "Requête invalide.")
        if size > MAX_BODY and not path.startswith(("/api/bundles/", "/api/backups/restore-full")):
            return err(413, "Fichier ou requête trop volumineux.")
        if path.startswith("/api/") and path not in ("/api/health", "/api/data-location/status") and \
                datadir_svc.moving():
            return err(503, "Déplacement du dossier des données en cours : patientez quelques minutes.", "moving")
        if path.startswith("/api/") and path not in PUBLIC:
            st = get_state()
            sess = st.session(request.cookies.get(COOKIE), touch=not path.startswith("/api/events"))
            if not st.unlocked or sess is None:
                return err(401, "Session expirée : reconnectez-vous.", "auth")
            if request.method not in SAFE_METHODS and request.headers.get("x-csrf-token") != sess["csrf"]:
                return err(403, "Requête refusée (jeton de sécurité manquant). Rechargez la page.", "csrf")
            request.state.session = sess
        elif path in PUBLIC and request.method not in SAFE_METHODS and request.headers.get("x-requested-with") != "cd":
            return err(403, "Requête refusée.")
        try:
            resp = await call_next(request)
        except Exception as e:
            log.exception("erreur serveur sur %s", path)
            resp = err(500, f"Erreur inattendue (référence : {error_ref(e)}). Envoyez cette référence au support ; "
                            "le détail est dans le journal technique.", "unexpected")
        for k, v in SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        if path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        else:                    # interface : toujours revalidée (une nouvelle version est prise en compte tout de suite)
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.exception_handler(ValueError)
    async def value_error(_request, exc):
        return err(400, str(exc))

    @app.exception_handler(crypto.Locked)
    async def locked(_request, exc):
        m = (exc.seconds + 59) // 60
        return err(429, f"Trop d'essais incorrects : réessayez dans {m} minute(s).", "locked")

    @app.exception_handler(crypto.WrongSecret)
    async def wrong(_request, _exc):
        return err(401, "Mot de passe ou code de secours incorrect.", "wrong")

    from .api import (
        auth,
        backups,
        bundles,
        dashboard,
        datadir,
        deadlines,
        diagnostic,
        exports,
        fiche,
        imports,
        jobs,
        learning,
        misc,
        newprofiles,
        operations,
        payment,
        periods,
        referentials,
        relances,
        retention,
        review,
        search,
        shares,
        teachers,
        update,
        viewer,
        watch,
        year_close,
    )
    for r in (auth.router, imports.router, bundles.router, jobs.router, teachers.router, exports.router, misc.router,
              periods.router, viewer.router, fiche.router, backups.router, dashboard.router, shares.router,
              referentials.router, operations.router, diagnostic.router, datadir.router, review.router,
              relances.router, watch.router, learning.router,
              update.router, payment.router, year_close.router, deadlines.router,
              retention.router, search.router, newprofiles.router):
        app.include_router(r, prefix="/api")

    # Les fichiers de l'interface sont servis sous /v/<version>/ : après une mise à jour, le navigateur ne peut
    # jamais réutiliser un ancien écran gardé en mémoire (constaté le 24/11/2026 : « Method Not Allowed »).
    prefix = f"/v/{paths.VERSION}/"
    with open(os.path.join(paths.WEB_DIR, "index.html"), encoding="utf-8") as fh:
        index_html = re.sub(r'(href|src)="(?!/|https?:)', lambda m: f'{m.group(1)}="{prefix}', fh.read())

    @app.get("/")
    async def index():
        return HTMLResponse(index_html)

    @app.get("/guide")
    async def guide():
        """Guide d'utilisation (PDF livré à côté de ControleDossiers.exe ; dans le dépôt : docs/)."""
        from fastapi.responses import FileResponse
        for p in (os.path.join(paths.ROOT_DIR, "Guide_utilisation.pdf"),
                  os.path.join(paths.ROOT_DIR, "docs", "Guide_utilisation.pdf")):
            if os.path.isfile(p):
                return FileResponse(p, media_type="application/pdf", headers={"Content-Disposition": "inline"})
        return HTMLResponse("<p>Le guide d'utilisation (Guide_utilisation.pdf) est introuvable à côté du programme.</p>",
                            404)

    app.mount(prefix.rstrip("/"), StaticFiles(directory=paths.WEB_DIR), name="web-v")
    app.mount("/", StaticFiles(directory=paths.WEB_DIR), name="web")
    return app
