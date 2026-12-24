"""Diagnostic de l'installation et rapport d'incident anonymisé (feuille de route phase 2, D-113).

Le diagnostic vérifie ce qui a déjà causé des pannes chez l'utilisateur : Tesseract et ses dictionnaires (chemin avec
accents, 3.5.4), le processus de lecture OCR (pool cassé, 3.5.3), l'écriture et la place disque (export de
sauvegarde, 3.5.2), la base, les sauvegardes, les erreurs récentes. Chaque point : ok / attention / erreur, avec la
marche à suivre en français.

Le rapport d'incident est un ZIP à envoyer au support : diagnostic, journal technique et erreurs de l'interface,
anonymisés (noms des enseignants, noms de fichiers, CIN, RIB, chemins personnels). Jamais de pièce ni de base.
"""
import collections
import datetime as dt
import io
import json
import logging
import os
import platform
import re
import shutil
import sys
import threading
import time
import unicodedata
import zipfile

from .. import paths
from ..logs import mask_text

log = logging.getLogger(__name__)

ORDER = {"ok": 0, "info": 0, "attention": 1, "erreur": 2}
SELFTEST_TIMEOUT = 90           # secondes : premier lancement de Tesseract compris
_LAST = {"result": None}
_LOCK = threading.Lock()


def _item(id_, title, status, detail, remedy=""):
    return {"id": id_, "title": title, "status": status, "detail": detail, "remedy": remedy}


def _local(iso):
    return dt.datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y %H:%M")


def _gb(n):
    if n < 1e9:
        return f"{n / 1e6:.0f} Mo"
    return f"{n / 1e9:.1f} Go".replace(".", ",")


# ----------------------------------------------------------------------------------------------- contrôles
def _check_program():
    root = paths.ROOT_DIR
    accents = not paths._ascii(root)
    detail = f"Version {paths.VERSION}. Dossier du programme : {anonymise_path(root)}."
    if accents:
        detail += " Le chemin contient des accents : pris en charge (nom court Windows ou copie des dictionnaires)."
    return _item("programme", "Programme", "ok", detail)


def _check_tessdata():
    src = None
    for c in (os.environ.get("CD_TESSDATA"), os.path.join(paths.ROOT_DIR, "tessdata"),
              os.path.join(paths.ROOT_DIR, "moteur", "tessdata")):
        if c and os.path.isfile(os.path.join(c, "fra.traineddata")):
            src = c
            break
    if src is None:
        return _item("dictionnaires", "Dictionnaires de lecture (Tesseract)", "erreur",
                     "Le dossier « tessdata » est introuvable à côté du programme.",
                     "Décompressez de nouveau le ZIP de l'application en entier (le dossier tessdata doit être à côté "
                     "de ControleDossiers.exe).")
    missing = [lang for lang in ("fra", "ara", "eng", "osd")
               if not os.path.isfile(os.path.join(src, f"{lang}.traineddata"))
               or os.path.getsize(os.path.join(src, f"{lang}.traineddata")) < 1_000_000]
    if missing:
        return _item("dictionnaires", "Dictionnaires de lecture (Tesseract)", "erreur",
                     "Dictionnaire(s) absent(s) ou abîmé(s) : " + ", ".join(missing) + ".",
                     "Décompressez de nouveau le ZIP de l'application en entier.")
    used = paths.tessdata_dir()
    detail = "fra, ara, eng et osd présents."
    if used and used != src:
        detail += (" Le dossier du programme contient des accents : Tesseract utilise "
                   + ("le nom court Windows du dossier." if "~" in used else "une copie dans un dossier sans accent."))
    if used and not paths._ascii(used):
        return _item("dictionnaires", "Dictionnaires de lecture (Tesseract)", "erreur",
                     detail + " Aucun chemin sans accent n'a pu être obtenu : Tesseract refusera de démarrer.",
                     "Déplacez le dossier de l'application dans un dossier sans accent (ex. C:\\ControleDossiers), "
                     "puis relancez-la.")
    return _item("dictionnaires", "Dictionnaires de lecture (Tesseract)", "ok", detail)


def _check_ocr(state):
    title = "Lecture OCR (processus de lecture + Tesseract)"
    runner = getattr(state, "ocr", None)
    if runner is None:
        return _item("lecture", title, "attention", "La file de lecture n'est pas démarrée.",
                     "Fermez l'application (Quitter) puis relancez-la.")
    from concurrent.futures import TimeoutError as FutTimeout
    from concurrent.futures.process import BrokenProcessPool

    from . import ocr_worker
    t0 = time.time()
    for attempt in (1, 2):
        try:
            res = runner._get_pool().submit(ocr_worker.selftest).result(timeout=SELFTEST_TIMEOUT)
            break
        except BrokenProcessPool:
            if attempt == 2:
                return _item("lecture", title, "erreur", "Le processus de lecture s'est arrêté deux fois de suite.",
                             "Fermez l'application (Quitter) puis relancez-la. Si cela se répète, envoyez le "
                             "rapport d'incident.")
            runner._reset_pool()
        except FutTimeout:
            busy = state.db is not None and state.db.one(
                "SELECT 1 FROM ocr_job WHERE state='en cours' LIMIT 1") is not None
            if busy:
                return _item("lecture", title, "info", "Une lecture est en cours : le test passera après elle.",
                             "Relancez le diagnostic une fois la lecture terminée.")
            return _item("lecture", title, "erreur", f"Pas de réponse en {SELFTEST_TIMEOUT} s.",
                         "Fermez l'application (Quitter) puis relancez-la. Si cela se répète, envoyez le rapport "
                         "d'incident.")
        except Exception as e:      # message de Tesseract (ex. « Failed to init API… tessdata path »)
            return _item("lecture", title, "erreur", "Tesseract n'a pas pu démarrer : " + mask_text(str(e))[:300],
                         "Envoyez le rapport d'incident (bouton ci-dessous).")
    secs = time.time() - t0
    lu = re.sub(r"\s+", " ", res.get("text") or "").upper()
    detail = f"{res.get('version') or 'Tesseract'} : test lu en " + f"{secs:.1f} s".replace(".", ",")
    if "2026" not in lu and "CONTROLE" not in lu:
        return _item("lecture", title, "attention", detail + f", mais le texte de test est mal lu (« {lu[:40]} »).",
                     "Envoyez le rapport d'incident.")
    return _item("lecture", title, "ok", detail + ".")


def _check_disk(id_, title, folder, warn=2e9, error=0.5e9):
    try:
        os.makedirs(folder, exist_ok=True)
        probe = os.path.join(folder, f".diagnostic-{os.getpid()}.tmp")
        with open(probe, "wb") as fh:
            fh.write(b"0" * 4096)
            fh.flush()
            os.fsync(fh.fileno())
        os.remove(probe)
    except OSError as e:
        return _item(id_, title, "erreur", f"Écriture impossible dans {anonymise_path(folder)} ({e.strerror or e}).",
                     "Vérifiez que le disque n'est pas plein ou protégé, puis relancez l'application.")
    free = shutil.disk_usage(folder).free
    detail = f"{anonymise_path(folder)} : écriture possible, {_gb(free)} libres."
    if free < error:
        return _item(id_, title, "erreur", detail, "Libérez de la place sur le disque (au moins 2 Go conseillés).")
    if free < warn:
        return _item(id_, title, "attention", detail, "Peu de place : libérez de la place sur le disque.")
    return _item(id_, title, "ok", detail)


def _check_data_dir(state):
    """Place libre + place occupée par l'application, rubrique par rubrique (3.15.0, D-123)."""
    it = _check_disk("donnees", "Dossier des données", paths.data_dir())
    try:
        from . import datadir
        s = datadir.summary(state.db)
    except Exception:
        log.exception("place occupée")
        s = ""
    if s:
        it["detail"] += " " + s
    if it["status"] in ("attention", "erreur"):
        it["remedy"] = ("Libérez de la place sur le disque, ou déplacez le dossier des données sur un autre disque "
                        "(Paramètres › Emplacement des données).")
    return it


def _check_database(state):
    title = "Base de données (chiffrée)"
    if state.db is None:
        return _item("base", title, "info", "Base verrouillée : connectez-vous pour la vérifier.")
    try:
        verdict = state.db.val("PRAGMA quick_check") or ""
    except Exception as e:
        return _item("base", title, "erreur", "Vérification impossible : " + mask_text(str(e))[:200],
                     "Restaurez la dernière sauvegarde (Paramètres › Sauvegardes) et envoyez le rapport d'incident.")
    size = os.path.getsize(paths.sub("data", "app.db")) if os.path.exists(paths.sub("data", "app.db")) else 0
    if verdict != "ok":
        return _item("base", title, "erreur", "Contrôle d'intégrité : anomalie détectée.",
                     "Restaurez la dernière sauvegarde (Paramètres › Sauvegardes) et envoyez le rapport d'incident.")
    return _item("base", title, "ok", f"Intégrité vérifiée ({_gb(size)}).")


def _check_backups(state):
    title = "Sauvegardes automatiques"
    if state.db is None:
        return _item("sauvegardes", title, "info", "Connectez-vous pour les vérifier.")
    from . import backups
    folder = backups.backup_dir(state.db)
    disk = _check_disk("sauvegardes", title, folder, warn=1e9, error=0.3e9)
    if disk["status"] == "erreur":
        return disk
    autos = backups.list_auto(state.db)
    if not autos:
        return _item("sauvegardes", title, "info" if disk["status"] == "ok" else disk["status"],
                     "Aucune sauvegarde automatique pour l'instant (elle se fait quand des données changent). "
                     + disk["detail"], disk["remedy"])
    last = dt.datetime.fromisoformat(autos[0]["at"])
    d = last.strftime("%d/%m/%Y %H:%M")
    from .verification import state_of  # 3.32 (D-145)
    c = state_of(state.db)
    if c.get("state") in ("defectueuse", "impossible"):
        word = "échouée" if c["state"] == "defectueuse" else "impossible"
        return _item("sauvegardes", title, "erreur", f"Dernière : {d}. Vérification {word} : {c.get('reason')}.",
                     "Choisissez un autre dossier de sauvegarde (Paramètres › Sauvegardes), puis « Vérifier maintenant ».")
    return _item("sauvegardes", title, disk["status"],
                 f"Dernière : {d} ({len(autos)} conservée(s)). "
                 + (f"Dernière vérification réussie : {_local(c['at'])}. " if c.get("at") else "")
                 + disk["detail"], disk["remedy"])


def piece_counts(db):
    """Pièces rattachées à un dossier et jamais lues (même règle que la fiche : pas de lecture OCR gardée), fichiers
    en réserve, fichiers sans enseignant (3.16.1 : avant, tout fichier sans page enregistrée comptait comme non lu)."""
    from .bundles import EFFECTIVE_LINKS
    from .ocr_queue import cache_path
    linked = db.q(f"SELECT DISTINCT d.cache_key FROM ({EFFECTIVE_LINKS}) e JOIN document d ON d.id = e.document_id "
                  "WHERE d.replaced_by IS NULL")
    reserve = db.val("SELECT COUNT(*) FROM document_reserve r JOIN document d ON d.id = r.document_id "
                     "WHERE r.active=1 AND d.replaced_by IS NULL")
    alone = db.val(f"SELECT COUNT(*) FROM document d WHERE d.replaced_by IS NULL "
                   f"AND d.id NOT IN (SELECT document_id FROM ({EFFECTIVE_LINKS})) "
                   f"AND d.id NOT IN (SELECT document_id FROM document_reserve WHERE active=1)")
    return {"a_lire": sum(1 for r in linked if not os.path.exists(cache_path(r["cache_key"]))),
            "reserve": reserve or 0, "sans_enseignant": alone or 0}


def _check_reading_state(state):
    title = "Pièces et file de lecture"
    if state.db is None:
        return _item("pieces", title, "info", "Connectez-vous pour les vérifier.")
    db = state.db
    errs = db.val("SELECT COUNT(*) FROM reserve_read_error")
    task_errs = db.val("SELECT COUNT(*) FROM ocr_task WHERE state='erreur' AND finished_at >= ?",
                       ((dt.datetime.now() - dt.timedelta(days=7)).isoformat(timespec="seconds"),))
    n = piece_counts(db)
    job = db.val("SELECT state FROM ocr_job WHERE state IN ('en cours','en attente','en pause') ORDER BY id DESC "
                 "LIMIT 1")
    parts = [f"{n['a_lire']} pièce(s) de dossier pas encore lue(s)"]
    if n["reserve"]:
        parts.append(f"{n['reserve']} fichier(s) en réserve")
    if n["sans_enseignant"]:
        parts.append(f"{n['sans_enseignant']} fichier(s) sans enseignant")
    if job:
        parts.append(f"une lecture est {job}")
    if errs or task_errs:
        parts.append(f"{errs + task_errs} lecture(s) en erreur récente(s)")
        return _item("pieces", title, "attention", " ; ".join(parts) + ".",
                     "La raison est indiquée sur la fiche de l'enseignant ou dans l'onglet Traitement OCR. Si la même "
                     "erreur revient sur beaucoup de pièces, envoyez le rapport d'incident.")
    return _item("pieces", title, "ok", " ; ".join(parts) + ".")


def _log_files():
    base = paths.sub("journaux", "app.log")
    return [p for p in [base] + [f"{base}.{i}" for i in range(1, 6)] if os.path.exists(p)]


_LOG_TIME = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")


def recent_log_errors(hours=24):
    since = dt.datetime.now() - dt.timedelta(hours=hours)
    n = 0
    for p in _log_files()[:2]:
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    m = _LOG_TIME.match(line)
                    if m and (" ERROR " in line or " CRITICAL " in line):
                        try:
                            if dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S") >= since:
                                n += 1
                        except ValueError:
                            pass
        except OSError:
            continue
    return n


def _check_errors():
    n = recent_log_errors()
    m = len([e for e in CLIENT_ERRORS if time.time() - e["t"] < 86400])
    title = "Erreurs des dernières 24 h"
    if n == 0 and m == 0:
        return _item("erreurs", title, "ok", "Aucune erreur enregistrée.")
    return _item("erreurs", title, "attention",
                 f"{n} erreur(s) du serveur et {m} erreur(s) de l'écran enregistrées.",
                 "Si quelque chose ne marche pas, envoyez le rapport d'incident : il contient ces erreurs, "
                 "anonymisées.")


def _system_name():
    """Nom du système sans requête WMI : sous Windows, platform.platform() interroge WMI, qui peut dépasser son délai
    et lever une erreur dans Python 3.12 (vu sur un PC le 18/12/2026, 3.16.1)."""
    try:
        if sys.platform == "win32":
            v = sys.getwindowsversion()
            arch = os.environ.get("PROCESSOR_ARCHITECTURE", "")
            return f"Windows {v.major}.{v.minor}.{v.build}" + (f" SP{v.service_pack_major}" if v.service_pack_major
                                                                else "") + (f" {arch}" if arch else "")
        return f"{platform.system()} {platform.release()}"
    except Exception:                                   # noqa: BLE001 — une ligne d'information ne doit rien casser
        return "système inconnu"


def _check_system():
    import locale
    win = _system_name()
    return _item("systeme", "Système", "info",
                 f"{win} ; Python {platform.python_version()} ; encodage {locale.getpreferredencoding(False)} ; "
                 f"{os.cpu_count() or '?'} cœurs.")


def run(state, deep=True):
    """Lance tous les contrôles. deep=False : sans le test de lecture (rapide)."""
    t0 = time.time()
    items = [_check_program(), _check_tessdata()]
    if deep:
        items.append(_check_ocr(state))
    items += [_check_data_dir(state), _check_database(state),
              _check_backups(state), _check_reading_state(state), _check_errors(), _check_system()]
    worst = max((i["status"] for i in items), key=lambda s: ORDER.get(s, 0))
    res = {"at": dt.datetime.now().isoformat(timespec="seconds"), "version": paths.VERSION, "deep": deep,
           "worst": "ok" if ORDER.get(worst, 0) == 0 else worst, "seconds": round(time.time() - t0, 1),
           "items": items}
    with _LOCK:
        _LAST["result"] = res
    for i in items:
        if i["status"] in ("attention", "erreur"):
            log.warning("diagnostic : %s : %s — %s", i["status"], i["title"], i["detail"])
    return res


def last():
    with _LOCK:
        return _LAST["result"]


def run_at_startup(state, delay=20):
    """Au déverrouillage : diagnostic complet en arrière-plan (les problèmes apparaissent sur l'Accueil)."""
    def go():
        time.sleep(delay)
        try:
            if state.db is not None:
                run(state, deep=True)
        except Exception:
            log.exception("diagnostic au démarrage")
    threading.Thread(target=go, name="diagnostic", daemon=True).start()


# ------------------------------------------------------------------------------------ erreurs de l'interface
CLIENT_ERRORS: collections.deque = collections.deque(maxlen=100)
_RATE: collections.deque = collections.deque(maxlen=30)
_clog = logging.getLogger("cd.interface")


def record_client_error(payload):
    """Erreur JavaScript remontée par l'écran (fenêtre ou promesse non gérée). Limité à 20 par minute."""
    if str(payload.get("message") or "").startswith("ResizeObserver loop"):   # bénin (onglets ouverts avant 3.16.1)
        return False
    now = time.time()
    while _RATE and now - _RATE[0] > 60:
        _RATE.popleft()
    if len(_RATE) >= 20:
        return False
    _RATE.append(now)
    e = {"t": now, "at": dt.datetime.now().isoformat(timespec="seconds")}
    for k, limit in (("message", 500), ("source", 200), ("stack", 2000), ("view", 100), ("kind", 30)):
        v = payload.get(k)
        if v is not None:
            e[k] = mask_text(str(v))[:limit]
    for k in ("line", "col"):
        if isinstance(payload.get(k), int):
            e[k] = payload[k]
    CLIENT_ERRORS.append(e)
    _clog.warning("erreur de l'écran (%s) : %s [%s:%s] vue=%s", e.get("kind", "?"), e.get("message", ""),
                  os.path.basename(e.get("source", "") or ""), e.get("line", ""), e.get("view", ""))
    return True


# ------------------------------------------------------------------------------------------ anonymisation
_EXT = r"(?:pdf|jpe?g|png|tiff?|bmp|webp|docx?|zip|xlsx?|xlsm|csv|cdsave|cdb|txt)"
_FILE = re.compile(r"[^\s\\/\"'<>|:,;()\[\]]+\." + _EXT + r"\b", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_USERS = re.compile(r"(?i)([a-z]:\\(?:users|utilisateurs|documents and settings)\\)[^\\/\"'\r\n]+")
_HOME = re.compile(r"(/(?:home|Users)/)[^/\"'\s]+")
_DIGITS = re.compile(r"(?<!\d)\d{6,}(\d{4})(?!\d)")


def _fold(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def anonymise_path(p):
    s = str(p)
    s = _USERS.sub(lambda m: m.group(1) + "[utilisateur]", s)
    return _HOME.sub(lambda m: m.group(1) + "[utilisateur]", s)


class Anonymiser:
    """Remplace les noms et prénoms des enseignants (forme exacte et sans accents, toutes casses), les noms de
    fichiers, adresses e-mail, chemins personnels, CIN, RIB et longues suites de chiffres."""

    def __init__(self, db=None, extra_names=()):
        tokens = set()
        rows = db.q("SELECT nom, prenom FROM teacher") if db is not None else []
        for r in [(x["nom"], x["prenom"]) for x in rows] + [tuple(extra_names)]:
            for v in r:
                for t in re.split(r"[\s\-']+", str(v or "")):
                    t = t.strip(".,")
                    if len(t) >= 3 and not t.isdigit():
                        tokens.add(t.lower())
                        tokens.add(_fold(t).lower())
        self._names = None
        if tokens:
            alt = "|".join(re.escape(t) for t in sorted(tokens, key=len, reverse=True))
            self._names = re.compile(r"(?<!\w)(?:" + alt + r")(?!\w)", re.I)

    def __call__(self, text):
        s = str(text)
        s = _EMAIL.sub("[e-mail]", s)
        s = anonymise_path(s)
        s = _FILE.sub(lambda m: "[fichier]." + m.group(0).rsplit(".", 1)[1].lower(), s)
        if self._names is not None:
            s = self._names.sub("[nom]", s)
        s = mask_text(s)
        return _DIGITS.sub(lambda m: "••••" + m.group(1), s)


# ---------------------------------------------------------------------------------------- rapport d'incident
README = """Rapport d'incident — Contrôle des dossiers vacataires {version}
Fabriqué le {date}.

Contenu :
  diagnostic.json         résultat du diagnostic de l'installation
  journal.txt             journal technique récent (anonymisé)
  erreurs_ecran.json      erreurs de l'interface depuis le démarrage (anonymisées)
  activite.json           compteurs (nombre d'enseignants, de pièces, de lectures…), sans aucune donnée nominative

Ce rapport ne contient AUCUNE pièce, AUCUNE base de données, AUCUN mot de passe.
Les noms et prénoms des enseignants sont remplacés par [nom], les noms de fichiers par [fichier], les CIN et RIB
ne gardent que leurs 4 derniers caractères, les chemins personnels sont remplacés par [utilisateur].
Vous pouvez ouvrir chaque fichier avec le Bloc-notes pour le vérifier avant de l'envoyer.
"""


def _journal(anon, max_lines=4000):
    lines = []
    for p in reversed(_log_files()[:3]):           # du plus ancien au plus récent
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                lines.extend(fh.readlines())
        except OSError:
            continue
    return "".join(anon(x) for x in lines[-max_lines:])


def _activity(db):
    if db is None:
        return {"base": "verrouillée"}
    one = db.val
    jobs = db.q("SELECT id, state AS etat, total, done AS faits, errors AS erreurs, started_at AS debut, "
                "finished_at AS fin FROM ocr_job ORDER BY id DESC LIMIT 10")
    return {
        "enseignants": one("SELECT COUNT(*) FROM teacher"),
        "pieces": one("SELECT COUNT(*) FROM document WHERE replaced_by IS NULL"),
        "pages": one("SELECT COUNT(*) FROM page"),
        **{f"pieces_{k}": v for k, v in piece_counts(db).items()},
        "erreurs_de_lecture": one("SELECT COUNT(*) FROM reserve_read_error"),
        "dernieres_lectures": jobs,
        "lectures_en_parallele": db.get_setting("ocr_workers"),
    }


def build_report(state):
    db = state.db
    anon = Anonymiser(db)
    diag = run(state, deep=False)
    errors = [{k: (anon(v) if isinstance(v, str) else v) for k, v in e.items() if k != "t"} for e in CLIENT_ERRORS]
    now = dt.datetime.now()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("LISEZ-MOI.txt", README.format(version=paths.VERSION, date=now.strftime("%d/%m/%Y %H:%M")))
        z.writestr("diagnostic.json", anon(json.dumps(diag, ensure_ascii=False, indent=1)))
        z.writestr("journal.txt", _journal(anon))
        z.writestr("erreurs_ecran.json", json.dumps(errors, ensure_ascii=False, indent=1))
        z.writestr("activite.json", json.dumps(_activity(db), ensure_ascii=False, indent=1))
    return buf.getvalue(), f"rapport_incident_{now.strftime('%Y-%m-%d_%Hh%M')}.zip"
