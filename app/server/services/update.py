"""Mise à jour en un clic (3.21, D-130).

Choix de l'utilisateur (19/12/2026) : même dossier (la nouvelle version prend la place de l'ancienne, les raccourcis
restent valables), contrôle d'intégrité (empreinte SHA-256 de chaque fichier, MANIFEST.json écrit à la fabrication),
ancienne version supprimée dès que la nouvelle a démarré, ZIP repéré dans « Téléchargements » + bouton.

Aucun appel réseau : l'utilisateur télécharge lui-même le ZIP. Étapes : 1) vérification du ZIP (structure, version,
empreintes pendant l'extraction) ; 2) extraction à côté du programme (« <dossier>.nouvelle-<version> ») ;
3) sauvegarde de la base ; 4) l'installeur (le lanceur de la NOUVELLE version, copié hors du dossier du programme)
arrête l'application, échange les dossiers, démarre la nouvelle version et, si elle ne démarre pas, remet
l'ancienne et la base d'avant la mise à jour. Les données (pièces, base) ne sont jamais déplacées.
"""
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile

from .. import paths
from ..db import now_iso

log = logging.getLogger(__name__)

APP = "ControleDossiers"
MANIFEST = "MANIFEST.json"
NAME_RE = re.compile(r"^ControleDossiers[^\\/]*\.zip$", re.IGNORECASE)
MARGIN = 200 * 1024 * 1024              # place libre exigée en plus de la taille du programme
_CAND: dict = {}                        # (chemin, taille, date) -> manifeste lu (ou erreur)
_JOB: dict = {}                         # préparation en cours (une seule à la fois)
_LOCK = threading.Lock()


def is_update_zip(name):
    """Nom d'un ZIP de l'application (jamais proposé comme ZIP de pièces par la surveillance)."""
    return bool(NAME_RE.match(os.path.basename(name or "")))


def vtuple(v):
    """« 3.21.0 » → (3, 21, 0) ; les suffixes (« -phase3 ») sont ignorés."""
    out = []
    for part in str(v or "").split("-")[0].split("."):
        m = re.match(r"\d+", part)
        out.append(int(m.group()) if m else 0)
    return tuple(out + [0] * (3 - len(out)))


def maj_dir():
    return paths.sub("maj")


def result_path():
    return os.path.join(maj_dir(), "resultat.json")


# ------------------------------------------------------------------ lecture et vérification du ZIP
def read_manifest(zpath):
    """Manifeste du ZIP (sans rien extraire). ValueError si ce n'est pas un ZIP de l'application."""
    try:
        zf = zipfile.ZipFile(zpath)
    except (OSError, zipfile.BadZipFile) as e:
        raise ValueError("Ce fichier n'est pas un ZIP lisible (téléchargement incomplet ?).") from e
    with zf:
        names = zf.namelist()
        roots = {n.split("/", 1)[0] for n in names if n.strip("/")}
        if len(roots) != 1:
            raise ValueError("Ce ZIP n'est pas une version de l'application (un seul dossier attendu).")
        root = roots.pop()
        try:
            m = json.loads(zf.read(f"{root}/{MANIFEST}").decode("utf-8"))
        except KeyError as e:
            raise ValueError("Ce ZIP n'est pas une version de l'application, ou elle est antérieure à 3.21.0 "
                             "(fichier de contrôle absent).") from e
        except ValueError as e:
            raise ValueError("Le fichier de contrôle du ZIP est illisible.") from e
    if m.get("app") != APP or not m.get("version") or not isinstance(m.get("files"), dict):
        raise ValueError("Ce ZIP n'est pas une version de l'application.")
    m["root"] = root
    return m


def _safe_member(rel):
    parts = rel.split("/")
    return bool(rel) and not rel.startswith("/") and ":" not in rel and "\\" not in rel and \
        all(p not in ("", ".", "..") for p in parts)


def check_structure(zpath, current=None):
    """Structure, version et liste des fichiers (avant extraction). Renvoie le manifeste."""
    m = read_manifest(zpath)
    current = current or paths.VERSION
    if vtuple(m["version"]) == vtuple(current):
        raise ValueError(f"La version {m['version']} est déjà installée.")
    if vtuple(m["version"]) < vtuple(current):
        raise ValueError(f"Ce ZIP contient la version {m['version']}, plus ancienne que la version installée "
                         f"({current}).")
    root = m["root"]
    with zipfile.ZipFile(zpath) as zf:
        seen = {}
        for zi in zf.infolist():
            if zi.is_dir():
                continue
            rel = zi.filename[len(root) + 1:]
            if rel == MANIFEST:
                continue
            if not zi.filename.startswith(root + "/") or not _safe_member(rel):
                raise ValueError("Le ZIP contient un chemin de fichier invalide : il est refusé.")
            seen[rel] = zi.file_size
    files = m["files"]
    if set(seen) != set(files):
        extra, missing = sorted(set(seen) - set(files)), sorted(set(files) - set(seen))
        raise ValueError("Le ZIP ne correspond pas à son fichier de contrôle "
                         f"({len(missing)} fichier(s) manquant(s), {len(extra)} en trop) : téléchargez-le à nouveau.")
    bad = [r for r, size in seen.items() if size != files[r][1]]
    if bad:
        raise ValueError(f"{len(bad)} fichier(s) du ZIP n'ont pas la bonne taille : téléchargez-le à nouveau.")
    for need in ("ControleDossiers.exe", "app/main.py", "app/server/paths.py"):
        if need not in files:
            raise ValueError("Le ZIP ne contient pas le programme complet : téléchargez-le à nouveau.")
    m["total"] = sum(s for _h, s in files.values())
    return m


def extract_verified(zpath, m, dest, progress=None):
    """Extrait dans dest en vérifiant l'empreinte de chaque fichier ; tout est effacé au moindre écart."""
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    root, files, done = m["root"], m["files"], 0
    try:
        with zipfile.ZipFile(zpath) as zf:
            for rel, (sha, _size) in sorted(files.items()):
                out = os.path.join(dest, *rel.split("/"))
                os.makedirs(os.path.dirname(out), exist_ok=True)
                h = hashlib.sha256()
                with zf.open(f"{root}/{rel}") as src, open(out, "wb") as fh:
                    for bloc in iter(lambda s=src: s.read(1 << 20), b""):
                        h.update(bloc)
                        fh.write(bloc)
                        done += len(bloc)
                        if progress:
                            progress(done)
                if h.hexdigest() != sha:
                    raise ValueError(f"Fichier altéré dans le ZIP ({rel}) : téléchargez-le à nouveau.")
            with zf.open(f"{root}/{MANIFEST}") as src, open(os.path.join(dest, MANIFEST), "wb") as fh:
                shutil.copyfileobj(src, fh)
    except zipfile.BadZipFile as e:
        shutil.rmtree(dest, ignore_errors=True)
        raise ValueError("Le ZIP est abîmé : téléchargez-le à nouveau.") from e
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise


# ------------------------------------------------------------------ ZIP trouvés dans Téléchargements
def candidates():
    """ZIP de l'application plus récents que la version installée, dans « Téléchargements » (le plus récent d'abord)."""
    d = paths.downloads_dir()
    if not d:
        return []
    out = []
    try:
        names = os.listdir(d)
    except OSError:
        return []
    for f in names:
        if not is_update_zip(f):
            continue
        full = os.path.join(d, f)
        try:
            st = os.stat(full)
        except OSError:
            continue
        if time.time() - st.st_mtime < 20:           # téléchargement probablement en cours
            continue
        key = (full, st.st_size, st.st_mtime)
        if key not in _CAND:
            try:
                _CAND[key] = {"version": read_manifest(full)["version"]}
            except ValueError as e:
                _CAND[key] = {"error": str(e)}
        info = _CAND[key]
        if info.get("version") and vtuple(info["version"]) > vtuple(paths.VERSION):
            out.append({"path": full, "name": f, "size": st.st_size, "version": info["version"],
                        "mtime": st.st_mtime})
    out.sort(key=lambda c: (vtuple(c["version"]), c["mtime"]), reverse=True)
    return out


# ------------------------------------------------------------------ résultat de la dernière mise à jour
def last_result():
    try:
        with open(result_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def take_notice(db):
    """Résultat de la dernière mise à jour, donné une seule fois (message à l'ouverture) et noté dans l'audit."""
    from ..logs import audit
    r = last_result()
    if not r or r.get("vu"):
        return None
    r["vu"] = True
    try:
        with open(result_path(), "w", encoding="utf-8") as fh:
            json.dump(r, fh, ensure_ascii=False)
    except OSError:
        pass
    audit(db, "mise à jour installée" if r.get("ok") else "mise à jour annulée (retour à l'ancienne version)",
          details={"de": r.get("ancienne"), "vers": r.get("version"), "message": r.get("message", "")})
    return r


def cleanup():
    """Au démarrage : supprime ce que l'installeur n'a pas pu effacer (ancienne version, installeurs copiés).
    Seuls les chemins NOMMÉS dans resultat.json sont supprimés (jamais de suppression « au motif »)."""
    r = last_result() or {}
    for p in r.get("a_supprimer") or []:
        if p and os.path.isdir(p) and os.path.normcase(os.path.abspath(p)) != os.path.normcase(paths.ROOT_DIR):
            shutil.rmtree(p, ignore_errors=True)
    d = maj_dir()
    for f in os.listdir(d):
        if f.startswith("installeur-") and f.endswith(".exe"):
            try:
                os.remove(os.path.join(d, f))
            except OSError:
                pass                     # installeur encore en cours : effacé au prochain démarrage


# ------------------------------------------------------------------ préparation + lancement de l'installeur
def busy_reason(db):
    if db.one("SELECT id FROM ocr_job WHERE state IN ('en attente','en cours','en pause')"):
        return "Un traitement OCR est en cours : attendez sa fin (ou annulez-le) avant d'installer la mise à jour."
    if db.one("SELECT id FROM source_bundle WHERE state='en cours'"):
        return "Un import de pièces est en cours : attendez sa fin avant d'installer la mise à jour."
    return None


def can_install():
    """L'installation remplace le dossier du programme portable : seulement avec ControleDossiers.exe (Windows)."""
    return sys.platform == "win32" and os.path.isfile(os.path.join(paths.ROOT_DIR, "ControleDossiers.exe"))


def staging_dir(version):
    return paths.ROOT_DIR.rstrip("\\/") + f".nouvelle-{version}"


def job_status():
    with _LOCK:
        return dict(_JOB) if _JOB else None


def start(state, zpath, delete_after=False, spawn=None):
    """Vérifie la structure tout de suite (erreur immédiate), puis extraction + sauvegarde + installeur en fond."""
    db = state.db
    why = busy_reason(db)
    if why:
        raise ValueError(why)
    if spawn is None and not can_install():
        raise ValueError("La mise à jour en un clic se fait depuis le programme Windows (ControleDossiers.exe).")
    m = check_structure(zpath)
    parent = os.path.dirname(paths.ROOT_DIR.rstrip("\\/"))
    free = shutil.disk_usage(parent).free
    if free < m["total"] + MARGIN:
        raise ValueError(f"Place insuffisante sur le disque du programme : il faut {(m['total'] + MARGIN) / 1e6:.0f} Mo "
                         f"libres ({free / 1e6:.0f} Mo disponibles).")
    with _LOCK:
        if _JOB and _JOB.get("state") == "en cours":
            raise ValueError("Une mise à jour est déjà en préparation.")
        _JOB.clear()
        _JOB.update({"state": "en cours", "phase": "vérification", "version": m["version"], "done": 0,
                     "total": m["total"], "error": None})
    threading.Thread(target=_run, args=(state, zpath, m, delete_after, spawn), daemon=True,
                     name="mise-a-jour").start()
    return {"version": m["version"], "from": paths.VERSION}


def _set(**kw):
    with _LOCK:
        _JOB.update(kw)


def _run(state, zpath, m, delete_after, spawn):
    from ..logs import audit
    from . import backups
    dest = staging_dir(m["version"])
    try:
        _set(phase="vérification et extraction")
        extract_verified(zpath, m, dest, progress=lambda n: _set(done=n))
        if delete_after:
            try:
                os.remove(zpath)
            except OSError:
                pass
        _set(phase="sauvegarde")
        bak = backups.make_auto(state, f"avant-maj-{m['version']}")
        installer = os.path.join(maj_dir(), f"installeur-{m['version']}.exe")
        with open(os.path.join(dest, "ControleDossiers.exe"), "rb") as src, open(installer, "wb") as out:
            shutil.copyfileobj(src, out)
        try:
            os.remove(result_path())
        except OSError:
            pass
        args = [installer, "--installer", "--cible", paths.ROOT_DIR.rstrip("\\/"), "--nouveau", dest,
                "--ancienne-version", paths.VERSION, "--version", m["version"],
                "--base", state.db.path, "--sauvegarde", bak, "--resultat", result_path()]
        audit(state.db, "mise à jour lancée", details={"de": paths.VERSION, "vers": m["version"]})
        _set(phase="redémarrage")
        (spawn or _spawn)(args)
        _set(state="terminé")
    except Exception as e:  # noqa: BLE001 — message montré à l'utilisateur, l'application reste telle quelle
        log.exception("préparation de la mise à jour")
        shutil.rmtree(dest, ignore_errors=True)
        _set(state="erreur", error=str(e) if isinstance(e, ValueError) else
             "La préparation de la mise à jour a échoué : rien n'a été changé. Détail dans le journal.")


def _spawn(args):
    flags = 0x00000008 | 0x00000200        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP : survit à l'arrêt du serveur
    subprocess.Popen(args, creationflags=flags, close_fds=True, cwd=os.path.dirname(args[0]))  # noqa: S603


def status(db):
    cur = paths.VERSION
    return {"version": cur, "app_dir": paths.ROOT_DIR, "can_install": can_install(), "candidates": candidates(),
            "busy": busy_reason(db), "job": job_status(), "last": last_result(), "at": now_iso()}
