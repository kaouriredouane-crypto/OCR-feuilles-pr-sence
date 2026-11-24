"""Emplacements : dossier de l'application (lecture seule) et dossier des données utilisateur."""
import os
import sys

APP_NAME = "ControleDossiers"
VERSION = "2.0.1-phase1"

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # .../app
ROOT_DIR = os.path.dirname(APP_DIR)                                        # dossier portable (ou dépôt)
WEB_DIR = os.path.join(APP_DIR, "web")


def _first_existing(*cands, marker=None):
    for c in cands:
        if os.path.isdir(c) and (marker is None or os.path.exists(os.path.join(c, marker))):
            return c
    return None


def engine_dir():
    """Dossier qui contient le paquet ocr_dossiers : app/ (paquet portable) ou moteur/ (dépôt)."""
    return _first_existing(APP_DIR, os.path.join(ROOT_DIR, "moteur"), marker="ocr_dossiers") or APP_DIR


def tessdata_dir():
    env = os.environ.get("CD_TESSDATA")
    return _first_existing(*(c for c in (env, os.path.join(ROOT_DIR, "tessdata"),
                                         os.path.join(ROOT_DIR, "moteur", "tessdata")) if c),
                           marker="fra.traineddata")


def referentiels_dir():
    return os.path.join(ROOT_DIR, "referentiels")


def _known_local_appdata():
    """%LOCALAPPDATA% via l'API Windows (sous Wine, la variable d'environnement n'est pas fiable)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        import uuid
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]
        u = uuid.UUID("{F1B32785-6FBA-4FCF-9D55-7B8E7F157091}")      # FOLDERID_LocalAppData
        g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
            val = p.value
            ctypes.windll.ole32.CoTaskMemFree(p)
            return val
    except Exception:
        return None
    return None


def data_dir():
    """Dossier des données : CD_DATA_DIR (tests) sinon %LOCALAPPDATA%\\ControleDossiers."""
    env = os.environ.get("CD_DATA_DIR")
    if env:
        base = env
    else:
        root = _known_local_appdata() or os.environ.get("LOCALAPPDATA") or \
            os.path.join(os.path.expanduser("~"), ".local", "share")
        base = os.path.join(root, APP_NAME)
    os.makedirs(base, exist_ok=True)
    return base


def sub(*parts, make=True):
    p = os.path.join(data_dir(), *parts)
    if make:
        os.makedirs(p if not os.path.splitext(p)[1] else os.path.dirname(p), exist_ok=True)
    return p


def downloads_dir():
    home = os.path.expanduser("~")
    for name in ("Downloads", "Téléchargements"):
        d = os.path.join(home, name)
        if os.path.isdir(d):
            return d
    return None
