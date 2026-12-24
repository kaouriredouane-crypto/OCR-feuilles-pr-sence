"""Emplacement du dossier des données : place occupée et déplacement vers un autre disque (3.15.0, D-123).

Le dossier par défaut (%LOCALAPPDATA%\\ControleDossiers, sur C:) garde toujours server.json (lu par le lanceur) et,
quand les données sont ailleurs, emplacement.json qui indique où elles sont. Le déplacement se fait sans quitter
l'application : la lecture OCR, les sauvegardes et le partage sont arrêtés, la base est fermée, tout est copié puis
vérifié fichier par fichier ; l'application rouvre la base au nouvel endroit, et l'ancienne copie n'est effacée
qu'ensuite. En cas d'échec avant la bascule, rien n'est perdu : la copie partielle est effacée et l'application
reprend à l'ancien endroit.
"""
import datetime as dt
import json
import logging
import os
import shutil
import sys
import threading
import time

from .. import paths
from ..fileio import atomic_write

log = logging.getLogger(__name__)

KEEP_HOME = {"server.json", paths.POINTER}      # restent toujours dans le dossier par défaut
SKIP = {"tmp"}                                   # fichiers temporaires : jamais copiés
MARGIN = 500_000_000                             # place gardée libre sur le disque de destination
SYNCED = ("onedrive", "dropbox", "google drive", "googledrive", "icloud")

PARTS = [("pieces", "Pièces (copies chiffrées)"), ("cache-v2", "Lectures OCR gardées en mémoire (cache)"),
         ("cache", "Ancien cache de la version 1.8"), ("sauvegardes", "Sauvegardes automatiques"),
         ("data", "Base de données")]

_LOCK = threading.Lock()
STATUS: dict = {"state": "inactif"}


# ------------------------------------------------------------------------------------------- place occupée
def tree_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _entries(src):
    """Éléments du dossier des données à déplacer (pas server.json ni emplacement.json, pas les temporaires)."""
    out = []
    for n in sorted(os.listdir(src)):
        if n in SKIP or n in KEEP_HOME or n.startswith(".diagnostic-"):
            continue
        out.append(n)
    return out


def usage(db=None):
    """Place occupée par l'application dans son dossier de données, par rubrique."""
    base = paths.data_dir()
    sizes = {}
    for n in _entries(base):
        p = os.path.join(base, n)
        sizes[n] = tree_size(p) if os.path.isdir(p) else os.path.getsize(p)
    parts = []
    for key, label in PARTS:
        if sizes.get(key):
            parts.append({"id": key, "label": label, "bytes": sizes.pop(key)})
    other = sum(sizes.values())
    if other:
        parts.append({"id": "autres", "label": "Autres (journaux, dictionnaires, réglages)", "bytes": other})
    ext = None
    if db is not None:
        from . import backups
        custom = db.get_setting("backup_dir")
        if custom and os.path.isdir(custom) and not _inside(custom, base):
            ext = {"path": custom, "bytes": sum(b["size"] for b in backups.list_auto(db))}
    try:
        free = shutil.disk_usage(base).free
    except OSError:
        free = None
    return {"path": base, "default": paths.home_dir(), "moved": not _same(base, paths.home_dir()),
            "total": sum(p["bytes"] for p in parts), "parts": parts, "free": free, "backups_elsewhere": ext}


def summary(db=None):
    """Une phrase pour le diagnostic : « L'application y occupe 6,2 Go (sauvegardes 5,1 Go, pièces 0,9 Go…). »"""
    from .diagnostic import _gb
    u = usage(db)
    if not u["total"]:
        return ""
    top = sorted(u["parts"], key=lambda p: -p["bytes"])[:3]
    det = ", ".join(f"{p['label'].split(' (')[0].lower()} {_gb(p['bytes'])}" for p in top)
    return f"L'application y occupe {_gb(u['total'])} ({det})."


# -------------------------------------------------------------------------------------------- disques
def drives():
    """Disques fixes de Windows avec leur place libre (vide ailleurs)."""
    if sys.platform != "win32":
        return []
    import ctypes
    k = ctypes.windll.kernel32
    mask = k.GetLogicalDrives()
    cur = os.path.splitdrive(paths.data_dir())[0].upper()
    out = []
    for i in range(26):
        if not mask & (1 << i):
            continue
        root = f"{chr(65 + i)}:\\"
        if k.GetDriveTypeW(root) != 3:          # 3 = disque fixe (pas clé USB, lecteur réseau, CD)
            continue
        try:
            du = shutil.disk_usage(root)
        except OSError:
            continue
        out.append({"letter": chr(65 + i), "free": du.free, "total": du.total, "current": root[:2] == cur,
                    "suggestion": os.path.join(root, paths.APP_NAME)})
    return out


def _drive_type(path):
    if sys.platform != "win32":
        return 3
    import ctypes
    root = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
    return ctypes.windll.kernel32.GetDriveTypeW(root)


# ------------------------------------------------------------------------------------------ contrôles
def _norm(p):
    return os.path.normcase(os.path.abspath(p)).rstrip("\\/")


def _same(a, b):
    return _norm(a) == _norm(b)


def _inside(child, parent):
    c, p = _norm(child), _norm(parent)
    try:
        return os.path.commonpath([c, p]) == p
    except ValueError:              # disques différents
        return False


def check(target):
    """Vérifie la destination. Renvoie {"target", "needed", "free"} ou lève ValueError (message en français)."""
    t = (target or "").strip().strip('"')
    if not t:
        raise ValueError("Indiquez le dossier de destination (par exemple D:\\ControleDossiers).")
    if t.startswith(("\\\\", "//")):
        raise ValueError("Un dossier réseau ne convient pas : choisissez un dossier sur un disque de l'ordinateur.")
    if not os.path.isabs(t) or (sys.platform == "win32" and not os.path.splitdrive(t)[0]):
        raise ValueError("Indiquez un chemin complet, avec la lettre du disque (par exemple D:\\ControleDossiers).")
    t = os.path.abspath(t)
    src = paths.data_dir()
    home = paths.home_dir()
    if _same(t, src):
        raise ValueError("Les données sont déjà dans ce dossier.")
    if _inside(t, paths.ROOT_DIR):
        raise ValueError("La destination ne peut pas être dans le dossier du programme (il est remplacé à chaque "
                         "mise à jour).")
    low = t.lower()
    if any(s in low for s in SYNCED):
        raise ValueError("Ce dossier est synchronisé (OneDrive, Dropbox…) : la base de données s'y abîmerait. "
                         "Choisissez un dossier ordinaire, par exemple D:\\ControleDossiers.")
    if _inside(t, src) or _inside(src, t):
        raise ValueError("La destination ne peut pas être dans le dossier actuel des données, ni le contenir.")
    drive = os.path.splitdrive(t)[0]
    if sys.platform == "win32" and not os.path.isdir(drive + "\\"):
        raise ValueError(f"Le disque {drive} n'existe pas sur cet ordinateur.")
    if _drive_type(t) in (2, 4, 5):
        raise ValueError("Choisissez un disque interne de l'ordinateur (pas une clé USB, un disque externe ou un "
                         "lecteur réseau) : sans lui, l'application ne pourrait plus démarrer.")
    if os.path.exists(t):
        if not os.path.isdir(t):
            raise ValueError("Ce chemin désigne un fichier, pas un dossier.")
        left = set(os.listdir(t)) - (KEEP_HOME | SKIP | {"journaux"} if _same(t, home) else set())
        if left:
            raise ValueError("Ce dossier n'est pas vide : choisissez un dossier vide ou qui n'existe pas encore "
                             "(il sera créé).")
    probe_dir = t
    while not os.path.isdir(probe_dir):
        probe_dir = os.path.dirname(probe_dir)
    try:
        os.makedirs(t, exist_ok=True)
        probe = os.path.join(t, f".essai-{os.getpid()}.tmp")
        with open(probe, "wb") as fh:
            fh.write(b"0" * 4096)
        os.remove(probe)
    except OSError as e:
        raise ValueError(f"Impossible d'écrire dans ce dossier ({e.strerror or e}).") from None
    finally:
        _remove_if_empty_new(t, probe_dir)
    needed = sum(tree_size(os.path.join(src, n)) if os.path.isdir(os.path.join(src, n))
                 else os.path.getsize(os.path.join(src, n)) for n in _entries(src))
    free = shutil.disk_usage(probe_dir).free
    if needed + MARGIN > free:
        from .diagnostic import _gb
        raise ValueError(f"Pas assez de place sur {drive or 'ce disque'} : il faut {_gb(needed + MARGIN)}, "
                         f"il reste {_gb(free)}.")
    return {"target": t, "needed": needed, "free": free, "is_default": _same(t, home)}


def _remove_if_empty_new(t, existing_parent):
    """Le contrôle ne laisse pas de dossier vide derrière lui (il sera recréé au déplacement)."""
    if _same(t, existing_parent) or _same(t, paths.home_dir()):
        return
    try:
        if os.path.isdir(t) and not os.listdir(t):
            os.rmdir(t)
    except OSError:
        pass


# ---------------------------------------------------------------------------------------- déplacement
def moving():
    return STATUS.get("state") in ("arrêt", "copie", "vérification", "bascule", "nettoyage")


def status():
    return dict(STATUS)


def _busy_reason(state):
    db = state.db
    if db is None:
        return "Connectez-vous d'abord."
    if db.one("SELECT 1 FROM ocr_job WHERE state IN ('en cours','en attente') LIMIT 1"):
        return ("Une lecture OCR est en cours : attendez la fin ou mettez-la en pause (onglet Traitement OCR), "
                "puis recommencez.")
    from . import backups
    if any(j["state"] == "en cours" for j in backups._EXPORTS.values()):
        return "Une sauvegarde complète est en cours de préparation : attendez la fin."
    return None


def start_move(state, target, audit_ip=None):
    with _LOCK:
        if moving():
            raise ValueError("Un déplacement est déjà en cours.")
        reason = _busy_reason(state)
        if reason:
            raise ValueError(reason)
        info = check(target)
        src = paths.data_dir()
        STATUS.clear()
        STATUS.update(state="arrêt", done=0, total=info["needed"], source=src, target=info["target"],
                      message="Arrêt de la lecture OCR et des sauvegardes…", started=time.time())
    from ..logs import audit
    audit(state.db, "déplacement du dossier des données", details={"vers": info["target"]}, ip=audit_ip)
    threading.Thread(target=_run, args=(state, src, info["target"]), name="deplacement-donnees",
                     daemon=True).start()
    return info


def _quiesce(state):
    if state.ocr:
        state.ocr.stop(wait=True)
        state.ocr = None
    if getattr(state, "backups", None):
        state.backups.stop(wait=True)
        state.backups = None
    if state.share:
        state.share.stop()
    from . import authorizations
    authorizations.wait_background()
    from . import textsearch
    textsearch.stop(state)
    with state.lock:
        if state.db is not None:
            state.db.close()
            state.db = None
    _close_log()


_LOG = {"had": False}


def _close_log():
    """Ferme le journal technique (fichier ouvert dans l'ancien dossier) ; il est rouvert après la bascule."""
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, "_cd", False):
            root.removeHandler(h)
            h.close()
            _LOG["had"] = True


def _reopen(state):
    from .. import crypto
    from ..db import Database
    from ..logs import setup_logging
    paths.reset_cache()
    if _LOG["had"]:
        setup_logging()
    with state.lock:
        state.keystore = crypto.Keystore(paths.sub("keystore.json"))
        state.db = Database(paths.sub("data", "app.db"), state.keys["db"])
        if (state.db.val("PRAGMA quick_check") or "") != "ok":
            raise OSError("contrôle d'intégrité de la base copiée en échec")
    for cb in state.on_unlock:
        try:
            cb(state)
        except Exception:
            log.exception("reprise après déplacement")


def _copy_tree(src, dst, names):
    copied = []
    for n in names:
        a = os.path.join(src, n)
        if os.path.isfile(a):
            copied.append((a, os.path.join(dst, n)))
            continue
        for root, _dirs, files in os.walk(a):
            rel = os.path.relpath(root, src)
            os.makedirs(os.path.join(dst, rel), exist_ok=True)
            for f in files:
                copied.append((os.path.join(root, f), os.path.join(dst, rel, f)))
    for a, b in copied:
        os.makedirs(os.path.dirname(b), exist_ok=True)
        with open(a, "rb") as fa, open(b, "wb") as fb:          # copyfileobj (CopyFile2 absent sous Wine)
            while True:
                buf = fa.read(1 << 20)
                if not buf:
                    break
                fb.write(buf)
                STATUS["done"] = STATUS.get("done", 0) + len(buf)
            fb.flush()
            os.fsync(fb.fileno())
    return copied


def _write_pointer(home, data_dir, cleanup=None):
    p = os.path.join(home, paths.POINTER)
    d = {}
    if data_dir and not _same(data_dir, home):
        d["data_dir"] = data_dir
    if cleanup:
        d["a_nettoyer"] = cleanup
    if d:
        d["depuis"] = dt.datetime.now().isoformat(timespec="seconds")
        atomic_write(p, json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8"))
    else:
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
    paths.reset_cache()


def _delete_entries(base, names):
    """Efface les éléments donnés ; renvoie le nombre d'éléments qui n'ont pas pu l'être (fichier ouvert…)."""
    left = 0
    for n in names:
        p = os.path.join(base, n)
        try:
            if os.path.isdir(p):
                shutil.rmtree(p)
            elif os.path.exists(p):
                os.remove(p)
        except OSError:
            shutil.rmtree(p, ignore_errors=True)
            left += int(os.path.exists(p))
    return left


def _run(state, src, dst):
    home = paths.home_dir()
    created = not os.path.exists(dst)
    names = []
    switched = False
    try:
        _quiesce(state)
        names = _entries(src)
        STATUS.update(state="copie", message="Copie des données…",
                      total=sum(tree_size(os.path.join(src, n)) if os.path.isdir(os.path.join(src, n))
                                else os.path.getsize(os.path.join(src, n)) for n in names))
        os.makedirs(dst, exist_ok=True)
        copied = _copy_tree(src, dst, names)
        STATUS.update(state="vérification", message="Vérification de la copie…")
        for a, b in copied:
            if not os.path.isfile(b) or os.path.getsize(a) != os.path.getsize(b):
                raise OSError(f"copie incomplète : {os.path.relpath(a, src)}")
        STATUS.update(state="bascule", message="Ouverture des données au nouvel emplacement…")
        _write_pointer(home, dst)
        switched = True
        _reopen(state)
    except Exception as e:
        try:                                      # retour à l'ancien emplacement, intact
            if switched:
                _quiesce(state)
            _write_pointer(home, src)
            _delete_entries(dst, names)
            if created:
                try:
                    os.rmdir(dst)
                except OSError:
                    pass
            _reopen(state)
        except Exception:
            log.exception("retour à l'ancien emplacement")
        log.error("déplacement du dossier des données", exc_info=e)
        STATUS.update(state="erreur", message="Le déplacement n'a pas pu se faire ; les données sont restées à "
                                              f"l'ancien emplacement. Détail : {e}")
        return
    STATUS.update(state="nettoyage", message="Effacement de l'ancienne copie…")
    left = _delete_entries(src, names)
    shutil.rmtree(os.path.join(src, "tmp"), ignore_errors=True)
    if not _same(src, home):
        try:
            os.rmdir(src)
        except OSError:
            pass
    if left:
        _write_pointer(home, dst, cleanup=src)
    log.info("dossier des données déplacé (%d élément(s) restant à effacer)", left)
    STATUS.update(state="terminé", message="Les données sont maintenant dans " + dst + ".", finished=time.time())


def finish_cleanup():
    """Au démarrage : efface ce qui restait de l'ancienne copie (fichier encore ouvert lors du déplacement)."""
    home = paths.home_dir()
    ptr = paths.read_pointer(home)
    old = ptr.get("a_nettoyer")
    if not old or not os.path.isdir(old):
        if old:
            _write_pointer(home, ptr.get("data_dir"))
        return
    try:
        cur = paths.data_dir()
    except paths.DataDirMissing:
        return
    if _same(old, cur):
        _write_pointer(home, ptr.get("data_dir"))
        return
    left = _delete_entries(old, _entries(old) + (["tmp"] if os.path.isdir(os.path.join(old, "tmp")) else []))
    if not _same(old, home):
        try:
            os.rmdir(old)
        except OSError:
            pass
    if not left:
        _write_pointer(home, ptr.get("data_dir"))
