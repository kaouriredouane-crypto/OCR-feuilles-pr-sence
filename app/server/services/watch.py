"""Surveillance du dossier Drive (3.19, D-128) : dossier synchronisé et nouveaux ZIP dans « Téléchargements ».

Choix de l'utilisateur (19/12/2026) : « les deux » sources, « signaler + 1 clic », toutes les 15 minutes, seulement
pendant que l'application est ouverte. La vérification ne lit QUE les noms, tailles et dates des fichiers (aucun
contenu : un dossier OneDrive / Google Drive « à la demande » n'est pas téléchargé). Rien n'est importé sans un clic
sur « Importer et lire » ; l'import est ensuite l'import ordinaire (D-119 : déplacés reconnus, absents signalés).
"""
import datetime as dt
import logging
import os
import threading
import time

from ocr_dossiers import engine

from .. import paths
from ..db import now_iso
from . import update

log = logging.getLogger(__name__)

KEY = "surveillance"
KEY_SEEN = "surveillance_vus"      # arrivée des fichiers en attente d'import (3.28.2, D-139)
DEFAULTS = {"folder": "", "downloads": True, "interval": 15, "imported_at": "", "ignored_zips": [],
            "zips_since": ""}
LIST_MAX = 300                     # au-delà, seuls les nombres sont donnés


def settings(db):
    s = dict(DEFAULTS)
    s.update(db.get_setting(KEY) or {})
    return s


def _save(db, s):
    db.set_setting(KEY, {k: s[k] for k in DEFAULTS})


def _norm(p):
    return os.path.normcase(os.path.abspath(p))


def check_folder(path):
    """Dossier surveillé valable : existe, n'est ni le dossier des données ni celui du programme."""
    p = (path or "").strip().strip('"')
    if not p:
        return ""
    if not os.path.isabs(p):
        raise ValueError("Indiquez le chemin complet du dossier (ex. C:\\Users\\…\\Google Drive\\Pièces).")
    if not os.path.isdir(p):
        raise ValueError("Ce dossier est introuvable sur cet ordinateur : " + p)
    n = _norm(p)
    for own in (paths.data_dir(), paths.home_dir(), paths.ROOT_DIR):
        o = _norm(own)
        if n == o or n.startswith(o + os.sep) or o.startswith(n + os.sep):
            raise ValueError("Choisissez le dossier des pièces, pas celui de l'application ou de ses données.")
    return p


def save_settings(db, body):
    s = settings(db)
    if "folder" in body:
        new = check_folder(body["folder"])
        if _norm(new or ".") != _norm(s["folder"] or "."):
            # point de départ = maintenant : un dossier synchronisé ou recopié a des dates récentes sans que le contenu
            # ait changé ; ensuite, toute modification datée est vue (une taille différente l'est toujours)
            s["imported_at"] = now_iso() if new else ""
        s["folder"] = new
    if "downloads" in body:
        s["downloads"] = bool(body["downloads"])
        if s["downloads"] and not s["zips_since"]:
            s["zips_since"] = now_iso()
    if "interval" in body:
        v = int(body["interval"])
        if not 5 <= v <= 120:
            raise ValueError("Fréquence : entre 5 et 120 minutes.")
        s["interval"] = v
    _save(db, s)
    return s


def suggestions():
    """Racines de synchronisation présentes sur ce PC (OneDrive, Google Drive pour ordinateur) : aide à la saisie."""
    home = os.path.expanduser("~")
    c = []
    try:
        c += [os.path.join(home, f) for f in os.listdir(home) if f.lower().startswith(("onedrive", "google drive"))]
    except OSError:
        pass
    c += [os.path.join(home, f) for f in ("Google Drive", "My Drive", "Mon Drive")]
    if os.name == "nt":                         # Google Drive pour ordinateur : lecteur virtuel (G: …), type « fixe »
        from .datadir import drives
        for d in drives():
            for f in ("Mon Drive", "My Drive", "Drives partagés", "Shared drives"):
                c.append(f"{d['letter']}:\\{f}")
    out = []
    for p in c:
        try:
            if os.path.isdir(p) and p not in out:
                out.append(p)
        except OSError:
            continue
    return out[:12]


def _iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.UTC).isoformat(timespec="seconds")


def _created(st):
    """Date de création du fichier sur ce PC (Windows), ou None si le système ne la donne pas."""
    b = getattr(st, "st_birthtime", None)
    return _iso(b) if b and b > 0 else None


def _arrivals(db, folder, files, pend, since, last_check, now):
    """{chemin : (arrivée ISO ou None, exacte ?)} des fichiers nouveaux ou modifiés (D-139).

    La date de création donnée par Windows n'est retenue que si elle est postérieure au dernier moment où le fichier
    n'était pas là (vérification ou import précédents) : la synchronisation recopie parfois la date de création
    d'origine. Sinon : heure de la vérification qui a repéré le fichier (exacte = False), et rien du tout à la toute
    première vérification du dossier, où l'on ne peut pas savoir. Mémorisé tant que le fichier n'est pas importé ;
    rien n'est écrit si rien n'a changé (sinon chaque vérification déclencherait une sauvegarde automatique)."""
    old = db.get_setting(KEY_SEEN) or {}
    first = old.get("folder") != folder
    seen = {} if first else old.get("files", {})
    lower = max(since or "", "" if first else old.get("checked_at") or "", last_check or "")
    out = {}
    for rel in pend:
        size, mtime, created = files[rel]
        k = seen.get(rel)
        if k and k[0] == size and k[1] == mtime:
            out[rel] = k
        elif created and lower and lower <= created <= now:
            out[rel] = [size, mtime, created, True]
        else:
            out[rel] = [size, mtime, None if first else now, False]
    if first or out != seen:
        db.set_setting(KEY_SEEN, {"folder": folder, "checked_at": now, "files": out})
    return {rel: (k[2], k[3]) for rel, k in out.items()}


def _listing(folder):
    """{chemin relatif : (taille, date de modification ISO, création sur ce PC ISO ou None)} — mêmes fichiers que
    l'import (engine.Source)."""
    out = {}
    for name, full in engine.Source(folder).files:
        try:
            st = os.stat(full)
        except OSError:
            continue
        out[name] = (st.st_size, _iso(st.st_mtime), _created(st))
    return out


def _known(db):
    """Pièces en vigueur : {chemin relatif : ligne} (la plus récente si plusieurs)."""
    out = {}
    for r in db.q("SELECT id, bundle_id, rel_path, size, created_at, absent_since FROM document "
                  "WHERE replaced_by IS NULL ORDER BY id"):
        out[r["rel_path"]] = r
    return out


def detect_prefix(names, known):
    """Préfixe à ajouter aux chemins du dossier pour retrouver ceux des imports précédents. Un ZIP téléchargé du Drive
    contient souvent le dossier lui-même (« Pièces/Nom/CIN.pdf ») alors que le dossier synchronisé donne « Nom/CIN.pdf »."""
    score = {"": 0}
    for rel in known:
        parts = rel.split("/")
        for k in range(0, min(3, len(parts))):
            p = "/".join(parts[:k]) + "/" if k else ""
            if "/".join(parts[k:]) in names:
                score[p] = score.get(p, 0) + 1
    best = max(score.items(), key=lambda x: (x[1], x[0] == ""))
    return best[0] if best[1] else ""


def scan_folder(db, s, cap=LIST_MAX, last_check=None):
    """last_check : heure de la vérification précédente de ce même dossier (affine l'heure d'arrivée)."""
    now = now_iso()                              # avant la lecture du dossier
    folder = s["folder"]
    res = {"path": folder, "ok": False, "error": None, "prefix": "", "n_files": 0,
           "new": [], "modified": [], "removed": [], "dates": {}, "n_new": 0, "n_modified": 0, "n_removed": 0}
    if not folder:
        return None
    if not os.path.isdir(folder):
        res["error"] = "Dossier introuvable (disque débranché, synchronisation arrêtée ou dossier renommé ?)."
        return res
    try:
        files = _listing(folder)
    except OSError as e:
        res["error"] = f"Lecture du dossier impossible : {e.strerror or e}"
        return res
    known = _known(db)
    prefix = detect_prefix(set(files), known)
    since = s["imported_at"] or ""
    new, mod = [], []
    for rel, (size, mtime, _c) in files.items():
        d = known.get(prefix + rel)
        if d is None:
            new.append(rel)
        elif size != d["size"] or mtime > max(d["created_at"] or "", since) or d["absent_since"]:
            mod.append(rel)
    # disparus : pièces des imports de CE dossier (au moins la moitié de leurs pièces retrouvées, comme D-119)
    names = {prefix + r for r in files}
    by_bundle = {}
    for d in known.values():
        if d["rel_path"].startswith(prefix):
            by_bundle.setdefault(d["bundle_id"], []).append(d)
    gone = []
    for docs in by_bundle.values():
        found = sum(1 for d in docs if d["rel_path"] in names)
        if found and found * 2 >= len(docs):
            gone += [d["rel_path"][len(prefix):] for d in docs if d["rel_path"] not in names and not d["absent_since"]]
    arr = _arrivals(db, folder, files, new + mod, since, last_check, now)

    def recent(rels):                            # du plus récent au plus ancien, puis par nom
        return sorted(sorted(rels), key=lambda r: arr[r][0] or files[r][1], reverse=True)[:cap]
    new_l, mod_l = recent(new), recent(mod)
    res["dates"] = {r: {"file_date": files[r][1], "arrived_at": arr[r][0], "exact": arr[r][1]} for r in new_l + mod_l}
    res.update(ok=True, prefix=prefix, n_files=len(files), n_new=len(new), n_modified=len(mod), n_removed=len(gone),
               new=new_l, modified=mod_l, removed=sorted(gone)[:cap])
    return res


def _zip_key(z):
    return f"{z['name']}|{z['size']}"


def scan_zips(db, s):
    """Nouveaux ZIP de « Téléchargements » : déposés depuis l'activation, ni importés ni écartés."""
    if not s["downloads"]:
        return []
    d = paths.downloads_dir()
    if not d:
        return []
    done = {f"{r['filename']}|{r['size']}" for r in db.q("SELECT filename, size FROM source_bundle "
                                                         "WHERE state IN ('terminé','en cours')")}
    out = []
    for f in os.listdir(d):
        if not f.lower().endswith(".zip") or update.is_update_zip(f):    # ZIP de l'application (D-130)
            continue
        full = os.path.join(d, f)
        try:
            st = os.stat(full)
        except OSError:
            continue
        z = {"path": full, "name": f, "size": st.st_size, "mtime": _iso(st.st_mtime)}
        if z["mtime"] < (s["zips_since"] or "") or _zip_key(z) in done or _zip_key(z) in s["ignored_zips"]:
            continue
        if time.time() - st.st_mtime < 20:       # téléchargement probablement en cours
            continue
        out.append(z)
    return sorted(out, key=lambda z: z["mtime"], reverse=True)


def scan_extract(db, s):
    """3.34 (D-148) : nouvel extrait SI de « Téléchargements » (reconnu à ses colonnes)."""
    if not s["downloads"]:
        return None
    from . import si_extract
    try:
        return si_extract.find(db, paths.downloads_dir(), s["ignored_zips"])
    except OSError as e:
        log.warning("extrait SI non recherché (%s)", type(e).__name__)
        return None


def scan(db, previous=None):
    """previous : résultat de la vérification précédente (None au démarrage)."""
    s = settings(db)
    pf = (previous or {}).get("folder") or {}
    last = previous["checked_at"] if previous and pf.get("ok") and pf.get("path") == s["folder"] else None
    return {"checked_at": now_iso(), "folder": scan_folder(db, s, last_check=last), "zips": scan_zips(db, s),
            "extract": scan_extract(db, s),
            "interval": s["interval"], "downloads": s["downloads"]}


def pending(result):
    """Nombre de changements à signaler (bandeau, pastille de l'onglet Imports)."""
    if not result:
        return 0
    f = result.get("folder") or {}
    n = f.get("n_new", 0) + f.get("n_modified", 0) + f.get("n_removed", 0)
    return n + len(result.get("zips") or []) + bool(result.get("extract"))


def ignore_zip(db, name, size):
    s = settings(db)
    k = f"{name}|{size}"
    if k not in s["ignored_zips"]:
        s["ignored_zips"] = (s["ignored_zips"] + [k])[-200:]
    _save(db, s)


# ------------------------------------------------------------------ import + lecture (un clic)
def teachers_of_bundle(db, bid):
    """Enseignants dont une pièce vient d'arriver (nouvelle ou remplacée) avec cet import."""
    return [r["teacher_id"] for r in db.q(
        "SELECT DISTINCT l.teacher_id FROM document_link l JOIN document d ON d.id=l.document_id "
        "WHERE d.bundle_id=? AND l.active=1 AND l.kind IN ('auto','manuel')", (bid,))]


def import_and_read(state, what, path=None):
    """what = 'folder' (dossier surveillé) ou 'zip' (path = un ZIP signalé). Lance l'import ordinaire puis, s'il
    réussit, la lecture OCR des seuls dossiers touchés."""
    from . import bundles as B
    db = state.db
    s = settings(db)
    if state.watch is not None and state.watch.updating():
        raise ValueError("Un import est déjà en cours : attendez la mise à jour de la liste.")
    if what == "folder":
        if not s["folder"]:
            raise ValueError("Aucun dossier surveillé : indiquez-le d'abord.")
        res = scan_folder(db, s, cap=None)
        if not res or not res["ok"]:
            raise ValueError((res or {}).get("error") or "Dossier surveillé introuvable.")
        src, prefix, name = s["folder"], res["prefix"], os.path.basename(s["folder"].rstrip("/\\")) or "dossier"
        only = {prefix + r for r in res["new"] + res["modified"]}      # seuls les fichiers changés sont lus
        dates = {prefix + r: (d["file_date"], d["arrived_at"]) for r, d in res["dates"].items()}
        if not (res["new"] or res["modified"] or res["removed"]):
            raise ValueError("Rien de nouveau dans le dossier surveillé depuis le dernier import.")
    else:
        allowed = {z["path"] for z in scan_zips(db, s)}
        if path not in allowed:
            raise ValueError("Ce ZIP n'est plus proposé (déjà importé, écarté ou supprimé).")
        src, prefix, name, only, dates = path, "", os.path.basename(path), None, None

    def then(bid):
        try:
            follow(bid)
        finally:                                  # 3.30 (D-142) : liste refaite AVANT d'être réaffichée
            if state.watch is not None:
                state.watch.check_now()
                state.watch.importing = None

    def follow(bid):
        if what == "folder":
            s2 = settings(db)
            s2["imported_at"] = now_iso()
            _save(db, s2)
        ids = teachers_of_bundle(db, bid)
        note = {"bundle_id": bid, "teachers": len(ids), "job_id": None, "message": None}
        if ids:
            from . import ocr_queue as Q
            try:
                note["job_id"] = Q.create_job(state, "sélection", ids)
            except ValueError as e:               # un traitement est déjà en cours
                note["message"] = str(e)
        else:
            note["message"] = "Aucun dossier à relire : les fichiers reçus n'ont changé aucune pièce rattachée."
        if state.watch is not None:
            state.watch.last_import = note
    bid, t = B.start_import(state, src, display_name=name, prefix=prefix, then=then, only=only, dates=dates)
    if state.watch is not None:
        state.watch.importing = t
    return bid


# ------------------------------------------------------------------ vérification périodique
class WatchRunner:
    def __init__(self, state):
        self.state = state
        self.result = None
        self.last_import = None
        self.error = None
        self.importing = None          # fil de l'import lancé d'ici : la liste affichée ne vaut plus rien jusqu'à sa fin
        self._stop = threading.Event()
        self._soon = threading.Event()
        self._busy = threading.Lock()
        self._t = None

    def start(self):
        self._t = threading.Thread(target=self._loop, name="surveillance", daemon=True)
        self._t.start()

    def stop(self):
        self._stop.set()
        self._soon.set()

    def updating(self):
        t = self.importing
        return t is not None and t.is_alive()

    def check_soon(self):
        self._soon.set()

    def check_now(self):
        with self._busy:
            db = self.state.db
            if db is None:
                return None
            try:
                self.result = scan(db, self.result)
                self.error = None
            except Exception as e:                 # jamais d'arrêt de la surveillance
                log.exception("surveillance du dossier")
                self.error = str(e)
            return self.result

    def _loop(self):
        last = 0.0
        while not self._stop.is_set():
            self._soon.wait(30)
            forced = self._soon.is_set()
            self._soon.clear()
            if self._stop.is_set():
                break
            db = self.state.db
            if db is None:
                continue
            try:
                interval = settings(db)["interval"] * 60
            except Exception:
                interval = 900
            if forced or time.time() - last >= interval:
                last = time.time()
                self.check_now()
