"""Sauvegardes (décision D-017, MASTER_PROMPT § 10).

- Automatiques : toutes les 3 minutes (v3.4.1, demande du 27/11/2026 ; 30 minutes avant) SEULEMENT si la base a
  changé ; copie cohérente par l'API de sauvegarde SQLCipher (jamais de copie à chaud du fichier), chiffrée avec la
  même clé que la base.
  Rétention (3.40.2, D-160, demande de l'utilisateur du 29/12/2026) : UNE seule sauvegarde automatique, remplacée à
  chaque fois (la nouvelle est écrite à part puis mise en place ; l'ancienne n'est effacée qu'ensuite, la dernière bonne
  copie n'est donc jamais perdue), plus la dernière de chaque sauvegarde d'étape (avant mise à jour, avant restauration,
  avant clôture, manuelle). Avant la 3.40.2 : 48 dernières + 1 par heure, par jour, par semaine (D-092), soit jusqu'à
  environ 120 copies complètes, et les copies d'avant mise à jour n'étaient jamais effacées (nom non reconnu).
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
# 3.40.2 : l'étiquette peut porter un numéro (« avant-maj-3.40.1 », « avant-cloture-2025-2026 ») ; avant, ces copies
# n'étaient ni listées ni jamais effacées
_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})_(\d{2})h(\d{2})m(\d{2})(?:_\d+)?(?:_(?P<tag>[a-z][a-z0-9.-]*))?\.cdb$")
_LEFTOVER = re.compile(r"^(.+\.cdb)\.(?:tmp|tmp-journal|part)$")     # restes d'une écriture coupée
MAX_DAYS = 183                         # = retention.AUTO_BACKUP_DAYS (copies d'étape au plus 6 mois)
ROUTINE = ("", "remplacement")        # sauvegardes automatiques ordinaires (remplacement : refaite après un contrôle raté)
LABELS = {"avant-restauration": "avant restauration", "avant-maj": "avant mise à jour", "avant-cloture": "avant clôture",
          "manuelle": "manuelle", "remplacement": "remplacement"}


def backup_dir(db=None):
    custom = db.get_setting("backup_dir") if db is not None else None
    d = custom or os.path.join(paths.data_dir(), "sauvegardes")
    os.makedirs(d, exist_ok=True)
    return d


def _remove(*paths_):
    for p in paths_:
        try:
            if os.path.exists(p):
                os.remove(p)
        except OSError:
            pass


def _replace(src, dest, tries=6):
    """os.replace qui réessaie : OneDrive (ou un antivirus) peut tenir le fichier un instant pendant la synchronisation."""
    for i in range(tries):
        try:
            os.replace(src, dest)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.5 * (i + 1))


def _local(d):
    """Vrai si le dossier est dans le dossier local de l'application (jamais synchronisé)."""
    home = os.path.normcase(os.path.abspath(paths.home_dir()))
    return os.path.normcase(os.path.abspath(d)).startswith(home + os.sep)


def _backup_to(state, dest):
    """Copie cohérente de la base (API de sauvegarde SQLCipher), chiffrée avec la clé de la base. 3.40.2 (D-160) : la
    copie est écrite d'abord dans le dossier local de l'application, puis posée dans le dossier des sauvegardes en une
    fois (fichier « .part » remplacé à la fin). Un dossier synchronisé (OneDrive) ne voit donc jamais une base en cours
    d'écriture ; avant, chaque écriture coupée y laissait un « .cdb.tmp » et son « -journal ». En cas d'échec, rien ne
    reste et la sauvegarde précédente est intacte."""
    local = _local(os.path.dirname(dest))
    stage = os.path.dirname(dest) if local else os.path.dirname(paths.home_sub("sauvegarde_en_cours", "x"))
    tmp = os.path.join(stage, os.path.basename(dest) + ".tmp")
    part = dest + ".part"
    _remove(tmp, tmp + "-journal")
    done = False
    try:
        target = sqlcipher.connect(tmp)
        try:
            target.execute(f"PRAGMA key = \"x'{state.keys['db'].hex()}'\"")
            state.db.conn.backup(target)
            target.execute("PRAGMA journal_mode = DELETE")
        finally:
            target.close()
        if local:
            _replace(tmp, dest)
        else:
            with open(tmp, "rb") as a, open(part, "wb") as b:
                shutil.copyfileobj(a, b, 1 << 20)
            _replace(part, dest)
        done = True
    finally:
        _remove(tmp + "-journal", part)
        if not done or not local:
            _remove(tmp)
    return dest


def make_auto(state, tag=""):
    now = dt.datetime.now()
    seen = state.db.changes      # 3.40.3 : une modification faite pendant l'écriture de la copie compte pour la suivante
    d = backup_dir(state.db)
    name = now.strftime("%Y-%m-%d_%Hh%Mm%S") + (f"_{tag}" if tag else "") + AUTO_EXT
    k = 2
    while os.path.exists(os.path.join(d, name)):             # deux sauvegardes dans la même seconde
        name = now.strftime("%Y-%m-%d_%Hh%Mm%S") + f"_{k}" + (f"_{tag}" if tag else "") + AUTO_EXT
        k += 1
    path = _backup_to(state, os.path.join(d, name))
    during = state.db.changes - seen
    state.db.set_setting("last_backup", {"at": now_iso(), "file": name})
    state.db.changes = max(0, during)
    from .verification import defective  # 3.32 (D-145)
    apply_retention(d, bad=defective(state.db))
    return path


def _when(name):
    m = _NAME.match(name)
    if not m:
        return None
    return dt.datetime.strptime(f"{m.group(1)} {m.group(2)}:{m.group(3)}:{m.group(4)}", "%Y-%m-%d %H:%M:%S")


def family(name):
    """Famille d'une sauvegarde : "" (ordinaire), "avant-maj", "avant-restauration", "avant-cloture", "manuelle"…"""
    m = _NAME.match(name)
    tag = (m.group("tag") or "") if m else ""
    if tag in ROUTINE:
        return ""
    return re.sub(r"-[0-9][0-9.-]*$", "", tag)


def retention_keep(names, now=None, bad=()):
    """Noms à garder (3.40.2, D-160) : la plus récente sauvegarde ordinaire BONNE (une défectueuse ne prend jamais sa
    place ; la plus récente défectueuse reste aussi, marquée, comme le dit le guide) et la plus récente de chaque famille
    d'étape, si elle a moins de MAX_DAYS jours (données effacées au terme de leur durée de conservation : D-136)."""
    now = now or dt.datetime.now()
    dated = sorted(((w, n) for n in names if (w := _when(n))), reverse=True)
    keep, seen = set(), set()
    good = next((n for _w, n in dated if family(n) == "" and n not in bad), None)
    worst = next((n for w, n in dated if family(n) == "" and n in bad and (now - w).days <= MAX_DAYS), None)
    for w, n in dated:
        f = family(n)
        if f == "":
            if n in (good, worst) or (good is None and "" not in seen):
                keep.add(n)
            seen.add("")
        elif f not in seen:
            seen.add(f)
            if (now - w).days <= MAX_DAYS:
                keep.add(n)
    return keep


def apply_retention(d, now=None, bad=()):
    """bad : sauvegardes défectueuses (3.32) ; elles ne prennent la place d'aucune bonne. Renvoie le nombre de fichiers
    effacés (copies devenues inutiles et fichiers temporaires d'une écriture interrompue)."""
    names = [n for n in os.listdir(d) if n.endswith(AUTO_EXT)]
    keep = retention_keep(names, now, bad)
    gone = 0
    for n in os.listdir(d):
        m = _LEFTOVER.match(n)
        if m and _when(m.group(1)):
            try:
                if time.time() - os.path.getmtime(os.path.join(d, n)) > 3600:     # écriture interrompue il y a longtemps
                    os.remove(os.path.join(d, n))
                    gone += 1
            except OSError:
                pass
    for n in names:
        if n not in keep and _when(n):
            try:
                os.remove(os.path.join(d, n))
                gone += 1
            except OSError:
                pass
    return gone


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
                        "tag": LABELS.get(family(n) or (_NAME.match(n).group("tag") or ""), ""),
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
        self.cleanup()
        self._t = threading.Thread(target=self._loop, name="sauvegardes", daemon=True)
        self._t.start()
        self._v = threading.Thread(target=verification.loop, args=(self.state, self._stop), daemon=True,
                                   name="verifications")
        self._v.start()

    def stop(self, wait=False):
        self._stop.set()
        # sauvegarde en cours : on la laisse finir (2 min au plus) ; une vérification, elle, peut être interrompue
        # (3.40.2 : attendre la fin d'un contrôle des pièces gardait le processus en marche après « Quitter »)
        for t, limit in ((self._t, 120), (self._v, 5)):
            if wait and t is not None and t is not threading.current_thread():
                t.join(timeout=limit)

    def cleanup(self):
        """3.40.2 (D-160) : au démarrage (donc juste après une mise à jour), les anciennes sauvegardes automatiques en
        trop sont effacées, sans attendre la prochaine sauvegarde."""
        try:
            if self.state.db is not None:
                from .verification import defective
                n = apply_retention(backup_dir(self.state.db), bad=defective(self.state.db))
                if n:
                    log.info("sauvegardes : %d ancienne(s) copie(s) effacée(s)", n)
        except Exception:
            log.exception("nettoyage des sauvegardes")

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
