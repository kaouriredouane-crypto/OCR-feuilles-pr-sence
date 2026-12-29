"""Démarrage du serveur : instance unique, choix du port, server.json (lu par le lanceur), file OCR."""
import json
import logging
import os
import socket
import time
import urllib.request

from . import paths
from .fileio import atomic_write
from .logs import setup_logging
from .state import clean_tmp, get_state

log = logging.getLogger(__name__)
DEFAULT_PORT = 8741


def server_file():
    return paths.home_sub("server.json")      # toujours au même endroit : le lanceur le lit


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
    from .services.watch import WatchRunner  # surveillance du dossier Drive (3.19) : noms, tailles, dates seulement
    if state.watch is None:                  # une seule surveillance (déverrouillages suivants, restauration)
        state.watch = WatchRunner(state)
        state.watch.start()
    state.watch.check_soon()


TABS_GRACE = 180        # secondes sans signe d'un onglet avant l'arrêt (onglet en arrière-plan : un signe par minute)


def busy(st):
    """Travail à ne pas interrompre : lecture OCR en cours, déplacement du dossier des données."""
    from .services import datadir
    if datadir.moving():
        return "déplacement des données"
    try:
        if st.db is not None and st.db.val("SELECT 1 FROM ocr_job WHERE state='en cours' LIMIT 1"):
            return "lecture en cours"
    except Exception:
        pass
    return None


def watch_tabs(st, grace=TABS_GRACE, step=15, sleep=time.sleep):
    """3.40.2 (D-161) : l'application est un serveur local affiché dans le navigateur. Fermer l'onglet ne l'arrêtait pas :
    seul « Quitter l'application » le faisait, et le processus restait en marche (sauvegardes toutes les 3 minutes).
    Désormais, quand plus aucun onglet ne donne signe de vie depuis `grace` secondes, elle s'arrête comme avec
    « Quitter », sauf pendant une lecture OCR ou un déplacement des données : elle attend alors leur fin."""
    from .api.auth import _stop
    while st.server is None or not st.server.should_exit:
        sleep(step)
        seen = st.last_seen
        if seen is None or time.time() - seen < grace:
            continue
        why = busy(st)
        if why:
            continue
        log.info("aucun onglet ouvert depuis %d s : arrêt de l'application", int(time.time() - seen))
        _stop(st)
        return True
    return False


def _cleanup_update():
    from .services.update import cleanup  # restes d'une mise à jour (ancienne version, installeurs copiés : D-130)
    try:
        cleanup()
    except Exception:
        log.exception("nettoyage après mise à jour")


def _start_diagnostic(state):
    from .services.diagnostic import run_at_startup  # contrôle de l'installation en arrière-plan (D-113)
    run_at_startup(state)


def _start_share(state):
    from .services.shares import apply_setting  # partage LAN : seulement si « Partage actif » était activé
    apply_setting(state)


def _start_search(state):
    from .services.textsearch import start  # index de recherche complété en arrière-plan (3.30, D-141)
    start(state)


def _missing_data_dir(target):
    """Message lisible dans le journal du dossier par défaut (le lanceur indique ce dossier)."""
    import datetime as dt
    msg = (f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} ERROR démarrage : le dossier des données « {target} » est "
           "introuvable. Vérifiez que ce disque est bien présent, puis relancez l'application. Pour revenir au dossier "
           f"par défaut, supprimez le fichier {os.path.join(paths.home_dir(), paths.POINTER)} (les données restées "
           "sur l'autre disque ne seront alors plus utilisées).\n")
    with open(paths.home_sub("journaux", "app.log"), "a", encoding="utf-8") as fh:
        fh.write(msg)


def serve(port=None, open_browser=False):
    import uvicorn

    from .app import create_app
    os.environ.setdefault("OTEL_SDK_DISABLED", "true")
    try:
        paths.data_dir()
    except paths.DataDirMissing as e:      # dossier déplacé sur un disque devenu inaccessible (D-123)
        _missing_data_dir(str(e))
        return None
    setup_logging()
    url = running_instance()
    if url:
        log.info("instance déjà lancée : %s", url)
        if open_browser:
            import webbrowser
            webbrowser.open(url)
        return url
    try:
        from .services.datadir import finish_cleanup  # reste d'une ancienne copie après un déplacement
        finish_cleanup()
    except Exception:
        log.exception("nettoyage de l'ancien dossier des données")
    clean_tmp()
    import threading
    threading.Thread(target=_cleanup_update, daemon=True, name="nettoyage-maj").start()
    st = get_state()
    st.on_unlock.append(_start_ocr)
    st.on_unlock.append(_start_share)
    st.on_unlock.append(_start_diagnostic)
    st.on_unlock.append(_start_search)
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
        import webbrowser
        threading.Timer(1.0, webbrowser.open, args=(f"http://127.0.0.1:{st.port}",)).start()
    threading.Thread(target=watch_tabs, args=(st,), daemon=True, name="onglets").start()
    try:
        server.run()
    finally:
        if st.ocr:
            st.ocr.stop()
        if getattr(st, "backups", None):
            st.backups.stop(wait=True)            # 3.40.2 : une sauvegarde en cours d'écriture se termine d'abord
        st.shutdown()
        try:
            os.remove(server_file())
        except OSError:
            pass
    return None
