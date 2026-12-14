"""Démarrage du serveur : instance unique, choix du port, server.json (lu par le lanceur), file OCR."""
import json
import logging
import os
import socket
import urllib.request

from . import paths
from .fileio import atomic_write
from .logs import setup_logging
from .state import clean_tmp, get_state

log = logging.getLogger(__name__)
DEFAULT_PORT = 8741


def server_file():
    return paths.sub("server.json")


def running_instance():
    """URL d'une instance déjà lancée (instance unique), sinon None."""
    try:
        with open(server_file(), encoding="utf-8") as fh:
            info = json.load(fh)
        url = f"http://127.0.0.1:{info['port']}"
        with urllib.request.urlopen(url + "/api/health", timeout=2) as r:
            if json.load(r).get("app") == paths.APP_NAME:
                return url
    except Exception:
        return None
    return None


def free_port(start):
    for p in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError("Aucun port local libre.")


def _start_ocr(state):
    from .services.ocr_queue import OcrRunner
    td = paths.tessdata_dir()
    workers = state.db.get_setting("ocr_workers")
    state.ocr = OcrRunner(state, td, workers=workers)
    state.ocr.start()
    from .services.backups import BackupRunner  # sauvegardes automatiques (3 min, si changement)
    state.backups = BackupRunner(state)
    state.backups.start()


def _start_diagnostic(state):
    from .services.diagnostic import run_at_startup  # contrôle de l'installation en arrière-plan (D-113)
    run_at_startup(state)


def _start_share(state):
    from .services.shares import apply_setting  # partage LAN : seulement si « Partage actif » était activé
    apply_setting(state)


def serve(port=None, open_browser=False):
    import uvicorn

    from .app import create_app
    os.environ.setdefault("OTEL_SDK_DISABLED", "true")
    setup_logging()
    url = running_instance()
    if url:
        log.info("instance déjà lancée : %s", url)
        if open_browser:
            import webbrowser
            webbrowser.open(url)
        return url
    clean_tmp()
    st = get_state()
    st.on_unlock.append(_start_ocr)
    st.on_unlock.append(_start_share)
    st.on_unlock.append(_start_diagnostic)
    from .prefs import local_port  # port choisi dans Paramètres (pris au lancement suivant)
    st.port = free_port(port or int(os.environ.get("CD_PORT") or local_port() or DEFAULT_PORT))
    atomic_write(server_file(), json.dumps({"port": st.port, "pid": os.getpid(),
                                            "instance": st.instance_id}).encode())
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=st.port, log_config=None, access_log=False,
                            workers=1, lifespan="off")
    server = uvicorn.Server(config)
    st.server = server
    log.info("serveur démarré sur 127.0.0.1:%s", st.port)
    if open_browser:
        import threading
        import webbrowser
        threading.Timer(1.0, webbrowser.open, args=(f"http://127.0.0.1:{st.port}",)).start()
    try:
        server.run()
    finally:
        if st.ocr:
            st.ocr.stop()
        if getattr(st, "backups", None):
            st.backups.stop()
        st.shutdown()
        try:
            os.remove(server_file())
        except OSError:
            pass
    return None
