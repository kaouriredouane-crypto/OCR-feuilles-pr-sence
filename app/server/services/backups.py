"""Sauvegardes (décision D-017, MASTER_PROMPT § 10).

- Automatiques : toutes les 3 minutes (v3.4.1, demande du 27/11/2026 ; 30 minutes avant) SEULEMENT si la base a
  changé ; copie cohérente par l'API de sauvegarde SQLCipher (jamais de copie à chaud du fichier), chiffrée avec la
  même clé que la base.
  Rétention : les 48 dernières + 1 par heure sur 24 heures + 1 par jour sur 30 jours + 1 par semaine sur 6 mois
  (le palier horaire garde une journée entière de points de retour malgré l'intervalle court : D-092).
- Sauvegarde complète « .cdsave » (ZIP) : manifest.json + keystore.json (clés enveloppées) + base chiffrée
  [+ pièces chiffrées, case à cocher]. Restaurable avec le mot de passe OU le code de secours valables à sa date,
  y compris sur un autre PC. Le cache OCR n'est pas sauvegardé (il se reconstruit).
- Restauration : toujours précédée d'une sauvegarde de l'état actuel.
"""
import datetime as dt
import json
import logging
import os
import re
import shutil
import threading
import time
import zipfile

from sqlcipher3 import dbapi2 as sqlcipher

from .. import crypto, paths
from ..db import now_iso
from ..fileio import atomic_write

log = logging.getLogger(__name__)
AUTO_EXT = ".cdb"
FORMAT = "controle-dossiers-sauvegarde"
FORMAT_VERSION = 1
_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})_(\d{2})h(\d{2})m(\d{2})(?:_\d+)?(?:_[a-z-]+)?\.cdb$")


def backup_dir(db=None):
    custom = db.get_setting("backup_dir") if db is not None else None
    d = custom or os.path.join(paths.data_dir(), "sauvegardes")
    os.makedirs(d, exist_ok=True)
    return d


def _backup_to(state, dest):
    """Copie cohérente de la base (API de sauvegarde SQLCipher), chiffrée avec la clé de la base."""
    tmp = dest + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    target = sqlcipher.connect(tmp)
    try:
        target.execute(f"PRAGMA key = \"x'{state.keys['db'].hex()}'\"")
        state.db.conn.backup(target)
        target.execute("PRAGMA journal_mode = DELETE")
    finally:
        target.close()
    os.replace(tmp, dest)
    return dest


def make_auto(state, tag=""):
    now = dt.datetime.now()
    d = backup_dir(state.db)
    name = now.strftime("%Y-%m-%d_%Hh%Mm%S") + (f"_{tag}" if tag else "") + AUTO_EXT
    k = 2
    while os.path.exists(os.path.join(d, name)):             # deux sauvegardes dans la même seconde
        name = now.strftime("%Y-%m-%d_%Hh%Mm%S") + f"_{k}" + (f"_{tag}" if tag else "") + AUTO_EXT
        k += 1
    path = _backup_to(state, os.path.join(d, name))
    state.db.set_setting("last_backup", {"at": now_iso(), "file": name})
    state.db.changes = 0
    from .verification import defective  # 3.32 (D-145)
    apply_retention(d, bad=defective(state.db))
    return path


def _when(name):
    m = _NAME.match(name)
    if not m:
        return None
    return dt.datetime.strptime(f"{m.group(1)} {m.group(2)}:{m.group(3)}:{m.group(4)}", "%Y-%m-%d %H:%M:%S")


def retention_keep(names, now=None):
    """Noms à garder : 48 dernières + la dernière de chaque heure (24 h) + la dernière de chaque jour (30 j) + la dernière
    de chaque semaine (6 mois)."""
    now = now or dt.datetime.now()
    dated = sorted(((w, n) for n in names if (w := _when(n))), reverse=True)
    keep = {n for _w, n in dated[:48]}
    hours, days, weeks = set(), set(), set()
    for w, n in dated:
        hr = w.replace(minute=0, second=0, microsecond=0)
        if now - w <= dt.timedelta(hours=24) and hr not in hours:
            hours.add(hr)
            keep.add(n)
        age = (now - w).days
        if age <= 30 and w.date() not in days:
            days.add(w.date())
            keep.add(n)
        wk = w.isocalendar()[:2]
        if age <= 183 and wk not in weeks:
            weeks.add(wk)
            keep.add(n)
    return keep


def apply_retention(d, now=None, bad=()):
    """bad : sauvegardes défectueuses (3.32) ; elles suivent la même règle mais ne prennent la place d'aucune bonne."""
    names = [n for n in os.listdir(d) if n.endswith(AUTO_EXT)]
    keep = retention_keep(names, now)
    if bad:
        keep = retention_keep([n for n in names if n not in bad], now) | (keep & set(bad))
    for n in names:
        if n not in keep and _when(n):
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass


def list_auto(db):
    from .verification import state_of
    d = backup_dir(db)
    out = []
    c = state_of(db)
    bad = c.get("bad") or {}
    for n in sorted(os.listdir(d), reverse=True):
        w = _when(n)
        if w:
            out.append({"name": n, "at": w.isoformat(), "size": os.path.getsize(os.path.join(d, n)),
                        "tag": "avant restauration" if "avant-restauration" in n else "",
                        "bad": bad.get(n), "verified": n == c.get("file") and c.get("state") == "ok"})
    return out


# ----------------------------------------------------------------------- fil automatique
DEFAULT_INTERVAL = 3 * 60          # secondes (3 minutes, v3.4.1 ; 30 minutes jusqu'à la v3.4.0)


def interval_seconds():
    return int(os.environ.get("CD_BACKUP_INTERVAL", DEFAULT_INTERVAL))


class BackupRunner:
    def __init__(self, state, interval_s=None):
        self.state = state
        self.interval = interval_s or interval_seconds()
        self._stop = threading.Event()
        self._t = None
        self._v = None

    def start(self):
        from . import verification  # 3.32 (D-145) : contrôle quotidien des sauvegardes et des pièces
        self._t = threading.Thread(target=self._loop, name="sauvegardes", daemon=True)
        self._t.start()
        self._v = threading.Thread(target=verification.loop, args=(self.state, self._stop), daemon=True,
                                   name="verifications")
        self._v.start()

    def stop(self, wait=False):
        self._stop.set()
        for t in (self._t, self._v):
            if wait and t is not None and t is not threading.current_thread():
                t.join(timeout=300)            # sauvegarde ou vérification en cours : on la laisse finir

    def _loop(self):
        last = time.time()
        while not self._stop.wait(min(60, self.interval)):
            if time.time() - last < self.interval:
                continue
            last = time.time()
            try:
                if self.state.db is not None and self.state.db.changes > 0:
                    make_auto(self.state)
                if self.state.db is not None:                 # 3.27 (D-136) : copies d'avant effacement > 30 jours
                    from .retention import purge_safety_copies
                    purge_safety_copies(self.state.db)
            except Exception:
                log.exception("sauvegarde automatique")


# ----------------------------------------------------------------------- sauvegarde complète
def _pieces_files():
    base = os.path.join(paths.data_dir(), "pieces")
    out = []
    for dp, _ds, fs in os.walk(base):
        for f in fs:
            full = os.path.join(dp, f)
            out.append((full, "pieces/" + os.path.relpath(full, base).replace(os.sep, "/")))
    return out


def export_size(state, with_pieces):
    """Taille approximative du fichier .cdsave (base + pièces)."""
    db_size = sum(os.path.getsize(p) for p in (state.db.path, state.db.path + "-wal") if os.path.exists(p)) \
        if getattr(state.db, "path", None) else 0
    pieces = sum(os.path.getsize(f) for f, _a in _pieces_files()) if with_pieces else 0
    return db_size + pieces


def export_full(state, out_path, with_pieces=False, progress=None, pieces=None, on_check=None):
    """progress(done, total, bytes_done) appelé pendant l'écriture (3.5.2 : export en arrière-plan).
    pieces : liste [(fichier, nom dans l'archive)] à la place de toutes les pièces (3.27 : copie avant effacement).
    3.32 (D-145) : le fichier est entièrement relu et vérifié ; inutilisable, il est supprimé et l'export échoue.
    on_check(done, total, bytes_done) suit cette vérification ; résultat dans manifest["check"]."""
    tmpdb = out_path + ".db"
    _backup_to(state, tmpdb)
    db = state.db
    manifest = {"format": FORMAT, "format_version": FORMAT_VERSION, "app_version": paths.VERSION,
                "created_at": now_iso(), "with_pieces": bool(with_pieces), "partial": pieces is not None,
                "teachers": db.val("SELECT count(*) FROM teacher"), "documents": db.val("SELECT count(*) FROM document")}
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_STORED) as z:     # déjà chiffré : rien à compresser
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
        z.write(state.keystore.path, "keystore.json")
        z.write(tmpdb, "data/app.db")
        if with_pieces:
            files = _pieces_files() if pieces is None else pieces
            done_b = 0
            for i, (full, arc) in enumerate(files):
                z.write(full, arc)
                done_b += os.path.getsize(full)
                if progress and (i % 20 == 0 or i == len(files) - 1):
                    progress(i + 1, len(files), done_b)
    os.remove(tmpdb)
    from . import verification as V
    if on_check:
        on_check(0, 0, 0)
    try:
        check = V.check_full(out_path, state.keys, on_check)
    except V.Defect as e:
        os.remove(out_path)
        raise ValueError(f"La sauvegarde a été écrite mais elle est inutilisable : {e}. Elle a été supprimée. Relancez-la ; "
                         "si cela se répète, choisissez un autre disque et lancez le Diagnostic.") from None
    return {**manifest, "check": check}


# ---- export en arrière-plan (3.5.2, D-102) : gros volumes de pièces (plusieurs Go) sans bloquer ni saturer le navigateur
_EXPORTS: dict = {}
_EX_LOCK = threading.Lock()


def start_export(state, with_pieces):
    import shutil as _sh
    d = backup_dir(state.db)
    need = export_size(state, with_pieces)
    free = _sh.disk_usage(d).free
    if need * 1.05 + 50e6 > free:
        raise ValueError(f"Espace disque insuffisant dans le dossier des sauvegardes ({d}) : il faut environ "
                         f"{need / 1e9:.1f} Go, il reste {free / 1e9:.1f} Go. Choisissez un autre dossier (disque externe) "
                         "plus bas, ou décochez « Inclure les pièces ».")
    with _EX_LOCK:
        if any(j["state"] == "en cours" for j in _EXPORTS.values()):
            raise ValueError("Une sauvegarde complète est déjà en cours de préparation.")
        tok = os.urandom(8).hex()
        name = (f"Sauvegarde_ControleDossiers_{dt.datetime.now().strftime('%Y-%m-%d_%Hh%M')}"
                f"{'_avec_pieces' if with_pieces else ''}.cdsave")
        job = {"state": "en cours", "done": 0, "total": 0, "bytes": 0, "size": need, "name": name,
               "path": os.path.join(d, name), "error": None, "with_pieces": bool(with_pieces),
               "phase": "écriture", "check": None}
        _EXPORTS[tok] = job

    def run():
        part = job["path"] + ".partiel"
        try:
            m = export_full(state, part, with_pieces,
                            progress=lambda i, n, b: job.update(done=i, total=n, bytes=b),
                            on_check=lambda i, n, b: job.update(phase="vérification", done=i, total=n, bytes=b))
            job["check"] = m["check"]
            os.replace(part, job["path"])
            job["size"] = os.path.getsize(job["path"])
            from .deadlines import note_export  # 3.26 (D-135) : rappel de sauvegarde externe
            note_export(state.db)
            job["state"] = "terminé"
        except Exception as e:  # message lisible ; fichier partiel supprimé
            log.exception("sauvegarde complète")
            job["state"], job["error"] = "erreur", (str(e) or type(e).__name__)
            for f in (part, part + ".db"):
                try:
                    os.remove(f)
                except OSError:
                    pass
    threading.Thread(target=run, name="export-cdsave", daemon=True).start()
    return tok


def export_status(tok):
    j = _EXPORTS.get(tok)
    if not j:
        raise ValueError("Sauvegarde introuvable : relancez l'export.")
    return dict(j)


def inspect(path):
    try:
        with zipfile.ZipFile(path) as z:
            m = json.loads(z.read("manifest.json"))
    except Exception:
        raise ValueError("Ce fichier n'est pas une sauvegarde complète de l'application (.cdsave).") from None
    if m.get("format") != FORMAT:
        raise ValueError("Ce fichier n'est pas une sauvegarde complète de l'application (.cdsave).")
    return m


def _swap_db(state, src_db_path, keystore_bytes=None):
    """Remplace la base (et le trousseau) : arrêt des traitements, fermeture, remplacement atomique."""
    if state.ocr:
        state.ocr.stop()
    if getattr(state, "backups", None):
        state.backups.stop()
    state.shutdown()
    data = os.path.join(paths.data_dir(), "data")
    for suffix in ("-wal", "-shm"):
        try:
            os.remove(os.path.join(data, "app.db" + suffix))
        except OSError:
            pass
    tmp = os.path.join(data, "app.db.restore")
    with open(src_db_path, "rb") as a, open(tmp, "wb") as b:
        shutil.copyfileobj(a, b, 1 << 20)
    os.replace(tmp, os.path.join(data, "app.db"))
    if keystore_bytes is not None:
        atomic_write(state.keystore.path, keystore_bytes)
    state.keystore = crypto.Keystore(state.keystore.path)


def restore_auto(state, name):
    d = backup_dir(state.db)
    if not _when(name) or not os.path.exists(os.path.join(d, name)):
        raise ValueError("Sauvegarde introuvable.")
    from . import verification as V  # 3.32 (D-145) : une sauvegarde illisible ne remplace jamais les données
    try:
        V.check_copy(os.path.join(d, name), state.keys["db"])
    except V.Defect as e:
        raise ValueError(f"Cette sauvegarde n'est pas utilisable : {e}. Rien n'a été changé : "
                         "choisissez-en une autre.") from None
    make_auto(state, "avant-restauration")
    _swap_db(state, os.path.join(d, name))


def restore_full(state, path, secret):
    m = inspect(path)
    with zipfile.ZipFile(path) as z:
        ks_bytes = z.read("keystore.json")
        tmpks = os.path.join(paths.sub("tmp"), "restore-keystore.json")
        atomic_write(tmpks, ks_bytes)
        try:
            dek = crypto.Keystore(tmpks).unlock_any("admin", secret)    # mot de passe ou code de secours
        except crypto.WrongSecret:
            raise ValueError("Mot de passe ou code de secours incorrect pour cette sauvegarde (il faut celui qui "
                             "était valable à la date de la sauvegarde).") from None
        finally:
            os.remove(tmpks)
        from . import verification as V  # 3.32 (D-145) : base vérifiée avant de toucher aux données
        try:
            with z.open("data/app.db") as a:
                V.check_copy(a, crypto.subkey(dek, "db"))
        except (V.Defect, zipfile.BadZipFile, KeyError, EOFError):
            raise ValueError("Cette sauvegarde est abîmée ou incomplète : rien n'a été changé. Essayez une autre "
                             "sauvegarde.") from None
        if state.db is not None:
            make_auto(state, "avant-restauration")
        tmpdb = os.path.join(paths.sub("tmp"), "restore-app.db")
        with z.open("data/app.db") as a, open(tmpdb, "wb") as b:
            shutil.copyfileobj(a, b, 1 << 20)
        if m.get("with_pieces"):
            base = os.path.join(paths.data_dir(), "pieces")
            for info in z.infolist():
                if info.filename.startswith("pieces/") and not info.is_dir():
                    rel = info.filename[len("pieces/"):]
                    if ".." in rel.split("/"):
                        continue
                    dst = os.path.join(base, *rel.split("/"))
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with z.open(info) as a, open(dst + ".tmp", "wb") as b:
                        shutil.copyfileobj(a, b, 1 << 20)
                    os.replace(dst + ".tmp", dst)
    _swap_db(state, tmpdb, ks_bytes)
    os.remove(tmpdb)
    return m
