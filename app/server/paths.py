"""Emplacements : dossier de l'application (lecture seule) et dossier des données utilisateur."""
import os
import sys

APP_NAME = "ControleDossiers"
VERSION = "3.25.0"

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


def _ascii(p):
    try:
        p.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


_TESS: dict = {}


def tessdata_dir():
    """Dictionnaires de Tesseract. Sous Windows, Tesseract refuse un chemin contenant des accents (ex. dossier OneDrive
    « Université Privé… ») : « Failed to init API, possibly an invalid tessdata path » (signalé le 05/12/2026). On utilise
    alors le nom court Windows du dossier, sinon une copie des dictionnaires dans un dossier au chemin sans accent
    (données locales de l'application), faite une seule fois (3.5.4, D-107)."""
    env = os.environ.get("CD_TESSDATA")
    src = _first_existing(*(c for c in (env, os.path.join(ROOT_DIR, "tessdata"),
                                        os.path.join(ROOT_DIR, "moteur", "tessdata")) if c),
                          marker="fra.traineddata")
    if src is None or _ascii(src):
        return src
    if src in _TESS:
        return _TESS[src]
    out = _short_path(src) or _ascii_copy(src) or src
    _TESS[src] = out
    return out


def _short_path(p):
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(p, buf, 1024)
        if n and _ascii(buf.value) and os.path.isfile(os.path.join(buf.value, "fra.traineddata")):
            return buf.value
    except Exception:
        pass
    return None


def _ascii_copy(src):
    import shutil
    bases = [os.path.join(data_dir(), "tessdata")]
    if sys.platform == "win32":
        bases.append(os.path.join(os.environ.get("PUBLIC") or r"C:\Users\Public", "ControleDossiers", "tessdata"))
        bases.append(os.path.join((os.environ.get("SystemDrive") or "C:") + "\\", "ProgramData",
                                  "ControleDossiers", "tessdata"))
    for dst in bases:
        if not _ascii(dst):
            continue
        try:
            os.makedirs(dst, exist_ok=True)
            for name in os.listdir(src):
                a, b = os.path.join(src, name), os.path.join(dst, name)
                if not os.path.isfile(a) or (os.path.exists(b) and os.path.getsize(b) == os.path.getsize(a)):
                    continue
                with open(a, "rb") as fa, open(b + ".tmp", "wb") as fb:      # copyfileobj (CopyFile2 absent sous Wine)
                    shutil.copyfileobj(fa, fb, 1 << 20)
                os.replace(b + ".tmp", b)
            if os.path.isfile(os.path.join(dst, "fra.traineddata")):
                return dst
        except OSError:
            continue
    return None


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


POINTER = "emplacement.json"      # dans le dossier par défaut : dossier des données déplacé ailleurs (D-123)


class DataDirMissing(RuntimeError):
    """Le dossier des données a été déplacé sur un disque qui n'est plus accessible."""


def home_dir():
    """Dossier par défaut : CD_DATA_DIR (tests) sinon %LOCALAPPDATA%\\ControleDossiers. Il garde toujours server.json
    (lu par le lanceur) et, si les données ont été déplacées, emplacement.json qui indique où elles sont."""
    env = os.environ.get("CD_DATA_DIR")
    if env:
        base = env
    else:
        root = _known_local_appdata() or os.environ.get("LOCALAPPDATA") or \
            os.path.join(os.path.expanduser("~"), ".local", "share")
        base = os.path.join(root, APP_NAME)
    os.makedirs(base, exist_ok=True)
    return base


def read_pointer(home=None):
    """Contenu de emplacement.json ({"data_dir": …, "a_nettoyer": …}) ou {}."""
    import json
    try:
        with open(os.path.join(home or home_dir(), POINTER), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


_RESOLVED: dict = {}


def reset_cache():
    _RESOLVED.clear()
    _TESS.clear()


def data_dir():
    """Dossier des données : le dossier par défaut, ou celui choisi dans Paramètres › Emplacement des données."""
    home = home_dir()
    hit = _RESOLVED.get(home)
    if hit:
        return hit
    target = read_pointer(home).get("data_dir")
    if target and os.path.normcase(os.path.abspath(target)) != os.path.normcase(os.path.abspath(home)):
        if not os.path.isdir(target):
            raise DataDirMissing(target)
        base = target
    else:
        base = home
    _RESOLVED[home] = base
    return base


def home_sub(*parts):
    p = os.path.join(home_dir(), *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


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
