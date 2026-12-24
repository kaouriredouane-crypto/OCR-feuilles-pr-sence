"""Sauvegardes et pièces vérifiées automatiquement (3.32, D-145).

- Une fois par jour, la dernière sauvegarde automatique est essayée sur une copie temporaire : ouverture avec la clé,
  contrôle de chaque page, comptage. Si elle est défectueuse, une autre est faite et vérifiée aussitôt, et l'Accueil le
  dit. La mauvaise est marquée, jamais supprimée par ce contrôle.
- Sauvegarde complète (.cdsave) : vérifiée juste après sa création (base, trousseau, pièces), ou à la demande avec le mot
  de passe valable à sa date ; rien n'est restauré.
- Pièces du PC : présence de toutes chaque jour, lecture complète d'une partie (toutes en 30 passages).
Résultats dans `settings` (schéma inchangé), sans déclencher de nouvelle sauvegarde. Aucun nom dans les journaux.
"""
import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import zipfile

from cryptography.exceptions import InvalidTag
from sqlcipher3 import dbapi2 as sqlcipher

from .. import crypto, paths
from ..db import now_iso
from ..fileio import atomic_write
from . import bundles

log = logging.getLogger(__name__)
CHECK, PIECES = "backup_check", "pieces_check"        # clés de `settings`
CYCLE = 30                                            # passages pour lire toutes les pièces une fois
START_DELAY = 120                                     # secondes après l'ouverture : ne ralentit pas le démarrage
RETRY = 3600                                          # nouvel essai après un contrôle impossible (disque absent…)
OVERHEAD = 32                                         # octets ajoutés par le chiffrement d'une pièce
COUNTED = ("teacher", "override", "validation", "document")
_PIECE = re.compile(r"^pieces/[0-9a-f]{2}/([0-9a-f]{64})\.bin$")
_LOCK = threading.Lock()                              # un seul contrôle quotidien à la fois


class Defect(ValueError):
    """Sauvegarde illisible ou incomplète."""


def _store(db, key, value):
    """Enregistre un résultat sans compter comme une modification des données (pas de sauvegarde pour rien)."""
    with db._wlock:
        n = db.changes
        db.set_setting(key, value)
        db.changes = n


def _copy(src, dst):
    if hasattr(src, "read"):
        with open(dst, "wb") as b:
            shutil.copyfileobj(src, b, 1 << 20)
        return
    with open(src, "rb") as a, open(dst, "wb") as b:
        shutil.copyfileobj(a, b, 1 << 20)


def _tmp(ext):
    return os.path.join(paths.sub("tmp"), "verif-" + os.urandom(6).hex() + ext)


def _remove(p):
    try:
        os.remove(p)
    except OSError:
        pass


def _counts(run):
    have = {r[0] for r in run("SELECT name FROM sqlite_master WHERE type='table'")}
    if "teacher" not in have or "settings" not in have:
        raise Defect("il manque des tables à la base")
    return {t: run(f"SELECT count(*) FROM {t}")[0][0] if t in have else 0 for t in COUNTED}


def check_db(path, key):
    """Contrôle complet d'une base chiffrée (fichier temporaire, lecture seule). {comptages, pièces attendues}."""
    c = None
    try:
        c = sqlcipher.connect(path)
        c.execute(f"PRAGMA key = \"x'{key.hex()}'\"")
        c.execute("PRAGMA query_only = ON")

        def run(sql):
            return c.execute(sql).fetchall()
        n = _counts(run)
        if run("PRAGMA cipher_integrity_check"):
            raise Defect("une partie du fichier est abîmée")
        if [r[0] for r in run("PRAGMA integrity_check")] != ["ok"]:
            raise Defect("la base est incohérente")
        shas = {r[0] for r in run("SELECT DISTINCT sha256 FROM document WHERE piece_path IS NOT NULL")}
        return {"counts": n, "shas": shas}
    except sqlcipher.Error:
        raise Defect("le fichier est illisible (abîmé, tronqué, ou fait avec un autre compte)") from None
    finally:
        if c is not None:
            c.close()


def check_copy(src, key):
    """`check_db` sur une copie temporaire : la sauvegarde n'est jamais ouverte directement. OSError : fichier ou
    disque inaccessible (ce n'est pas un défaut de la sauvegarde)."""
    tmp = _tmp(".db")
    try:
        _copy(src, tmp)
        return check_db(tmp, key)
    finally:
        for s in ("", "-wal", "-shm", "-journal"):
            _remove(tmp + s)


# ------------------------------------------------------------------ sauvegardes automatiques
def state_of(db):
    return db.get_setting(CHECK) or {}


def defective(db):
    """{nom: motif} des sauvegardes automatiques reconnues défectueuses."""
    return state_of(db).get("bad") or {}


def _verify_auto(state, name):
    from . import backups
    db = state.db
    live = None
    if db.changes == 0 and (db.get_setting("last_backup") or {}).get("file") == name:
        live = _counts(lambda sql: [tuple(r.values()) for r in db.q(sql)])
        if db.changes:                                # modification entre-temps : comparaison impossible
            live = None
    r = check_copy(os.path.join(backups.backup_dir(db), name), state.keys["db"])
    if live is not None and db.changes == 0 and r["counts"] != live:
        raise Defect("il manque des données par rapport à l'application")
    return r["counts"]


def check_last(state):
    """Vérifie la dernière sauvegarde automatique ; défectueuse : en refait une et la vérifie. Renvoie l'état gardé."""
    from ..logs import audit
    from . import backups
    db = state.db
    old = state_of(db)
    d = backups.backup_dir(db)
    # la dernière faite PAR CETTE base : après une restauration, les autres fichiers peuvent avoir une autre clé
    name = (db.get_setting("last_backup") or {}).get("file")
    if not name or not os.path.exists(os.path.join(d, name)) or name in (old.get("bad") or {}):
        name = os.path.basename(backups.make_auto(state))
    res = {"at": now_iso(), "file": name, "state": "ok", "counts": None, "bad": dict(old.get("bad") or {}),
           "alert": old.get("alert"), "reason": ""}
    try:
        res["counts"] = _verify_auto(state, name)
    except Defect as e:
        res["bad"][name] = str(e)
        log.error("sauvegarde automatique défectueuse : %s — %s", name, e)
        audit(db, "sauvegarde défectueuse détectée", None, None, {"fichier": name, "motif": str(e)})
        # marquée AVANT d'en refaire une : la conservation des anciennes ne la compte plus comme bonne
        _store(db, CHECK, {**res, "state": "defectueuse", "reason": str(e)})
        new = os.path.basename(backups.make_auto(state, "remplacement"))
        res["file"] = new
        try:
            res["counts"] = _verify_auto(state, new)
            res["alert"] = {"at": now_iso(), "file": name, "new": new, "reason": str(e)}
        except Defect as e2:
            res["bad"][new] = str(e2)
            res["state"], res["reason"] = "defectueuse", str(e2)
            log.error("sauvegarde de remplacement défectueuse : %s — %s", new, e2)
    present = set(os.listdir(d))
    res["bad"] = {k: v for k, v in res["bad"].items() if k in present}
    _store(db, CHECK, res)
    return res


def _failed(state, e):
    """Contrôle impossible (dossier ou disque inaccessible, disque plein) : signalé, ce n'est pas un défaut du fichier."""
    log.warning("vérification de la sauvegarde impossible : %s", type(e).__name__)
    old = state_of(state.db)
    res = {**old, "at": now_iso(), "state": "impossible", "counts": None,
           "reason": "le dossier des sauvegardes est inaccessible ou le disque est plein"}
    _store(state.db, CHECK, res)
    return res


def acknowledge(db):
    """« J'ai compris » : l'avertissement de remplacement quitte l'Accueil (le fichier reste marqué)."""
    _store(db, CHECK, {**state_of(db), "alert": None})


# ------------------------------------------------------------------ pièces enregistrées sur le PC
def _full(sha):
    return os.path.join(paths.data_dir(), bundles.piece_path(sha))


def _presence(sha, size):
    try:
        n = os.path.getsize(_full(sha))
    except OSError:
        return "absente"
    return "abîmée" if size is not None and n != size + OVERHEAD else None


def _readable(sha, key):
    try:
        data = crypto.read_encrypted(_full(sha), key, bundles.piece_aad(sha))
    except FileNotFoundError:
        return "absente"
    except (InvalidTag, ValueError):
        return "abîmée"
    except PermissionError:                           # fichier occupé (antivirus…) : relu une autre fois
        return None
    except OSError:                                   # secteur illisible
        return "abîmée"
    return None if hashlib.sha256(data).hexdigest() == sha else "abîmée"


def check_pieces(state, stop=None, everything=False, pause=0.005):
    """Présence et taille de toutes les pièces en vigueur, lecture complète d'un trentième (ou de tout)."""
    db = state.db
    old = db.get_setting(PIECES) or {}
    docs = {r["sha256"]: r["size"] for r in
            db.q("SELECT sha256, max(size) AS size FROM document WHERE replaced_by IS NULL AND piece_path IS NOT NULL "
                 "GROUP BY sha256")}
    order = sorted(docs)
    bad = {}
    for sha in order:
        st = _presence(sha, docs[sha])
        if st:
            bad[sha] = st
    quota = len(order) if everything else -(-len(order) // CYCLE)
    cur = "" if everything else old.get("cursor") or ""
    todo = [s for s in order if s > cur][:quota]
    cycle_at = old.get("cycle_at")
    done = 0
    # pièces déjà signalées : relues à chaque passage, pour constater leur remise en état
    for sha in [s for s in old.get("bad") or {} if s in docs and s not in todo] + todo:
        if stop is not None and stop.is_set():
            return None                               # fermeture de l'application : repris au prochain passage
        if sha not in bad:
            st = _readable(sha, state.keys["pieces"])
            if st:
                bad[sha] = st
        done += 1
        if pause:
            time.sleep(pause)                         # laisse la main à l'utilisateur et à l'OCR
    end = not todo or todo[-1] == order[-1]
    if end:
        cycle_at = now_iso()
    # une pièce réimportée pendant le contrôle est de nouveau bonne
    bad = {s: v for s, v in bad.items() if v != "absente" or not os.path.exists(_full(s))}
    res = {"at": now_iso(), "n": len(order), "read": done, "cursor": "" if end else todo[-1], "cycle_at": cycle_at,
           "bad": bad}
    if bad and set(bad) != set(old.get("bad") or {}):
        log.error("pièces enregistrées : %d absente(s) ou abîmée(s)", len(bad))
    _store(db, PIECES, res)
    return res


def store_piece(state, sha, data):
    """Range une pièce chiffrée ; remplace un exemplaire absent ou abîmé (3.32)."""
    bad = (state.db.get_setting(PIECES) or {}).get("bad") or {}
    if sha not in bad and _presence(sha, len(data)) is None:
        return False
    crypto.write_encrypted(_full(sha), state.keys["pieces"], data, bundles.piece_aad(sha))
    if sha in bad:
        with state.db._wlock:
            cur = state.db.get_setting(PIECES) or {}
            (cur.get("bad") or {}).pop(sha, None)
            _store(state.db, PIECES, cur)
    return True


def bad_pieces(db, limit=200):
    """Pièces à réimporter : nom du fichier et enseignant(s)."""
    bad = (db.get_setting(PIECES) or {}).get("bad") or {}
    out = []
    for sha, st in bad.items():
        for d in db.q("SELECT id, rel_path FROM document WHERE sha256=? AND replaced_by IS NULL AND piece_path IS NOT NULL",
                      (sha,)):
            who = db.q(f"SELECT DISTINCT t.id, t.nom, t.prenom FROM ({bundles.EFFECTIVE_LINKS}) e "
                       "JOIN teacher t ON t.id=e.teacher_id WHERE e.document_id=?", (d["id"],))
            out.append({"file": d["rel_path"], "state": st,
                        "teachers": [{"id": w["id"], "name": f"{w['nom'] or ''} {w['prenom'] or ''}".strip()} for w in who]})
    out.sort(key=lambda x: x["file"].casefold())
    return {"n": len(out), "items": out[:limit]}


# ------------------------------------------------------------------ sauvegarde complète (.cdsave)
def _keys_of(ks_bytes, secret):
    tmp = _tmp(".json")
    atomic_write(tmp, ks_bytes)
    try:
        dek = crypto.Keystore(tmp).unlock_any("admin", secret)
    except crypto.WrongSecret:
        raise ValueError("Mot de passe ou code de secours incorrect pour cette sauvegarde (il faut celui qui était valable "
                         "à la date de la sauvegarde).") from None
    finally:
        _remove(tmp)
    return {k: crypto.subkey(dek, k) for k in ("db", "pieces")}


def open_full(path, secret):
    """Clés d'une sauvegarde complète. ValueError si ce n'en est pas une ou si le secret est faux."""
    from . import backups
    backups.inspect(path)
    try:
        with zipfile.ZipFile(path) as z:
            ks = z.read("keystore.json")
            json.loads(ks)
    except Exception:
        raise Defect("Sauvegarde illisible : le trousseau de clés est abîmé.") from None
    return _keys_of(ks, secret)


def check_full(path, keys, progress=None):
    """Contrôle entier d'une sauvegarde complète. Defect si elle n'est pas restaurable ; sinon {state: ok | attention}
    (attention : la base est bonne, mais des pièces manquent ou sont abîmées)."""
    from . import backups
    m = backups.inspect(path)
    if (m.get("format_version") or 1) > backups.FORMAT_VERSION:
        raise ValueError("Cette sauvegarde vient d'une version plus récente de l'application : mettez l'application à jour.")
    broken, seen = 0, set()
    try:
        with zipfile.ZipFile(path) as z:
            if not json.loads(z.read("keystore.json")).get("accounts"):
                raise Defect("le trousseau de clés est vide")
            with z.open("data/app.db") as fh:
                r = check_copy(fh, keys["db"])
            infos = [i for i in z.infolist() if i.filename.startswith("pieces/") and not i.is_dir()]
            size = 0
            for k, info in enumerate(infos, 1):
                size += info.file_size
                mt = _PIECE.match(info.filename)
                if mt:
                    sha = mt.group(1)
                    seen.add(sha)
                    try:
                        data = crypto.decrypt_bytes(keys["pieces"], z.read(info), bundles.piece_aad(sha))
                        ok = hashlib.sha256(data).hexdigest() == sha
                    except (InvalidTag, ValueError, zipfile.BadZipFile):
                        ok = False
                    broken += not ok
                if progress and (k % 20 == 0 or k == len(infos)):
                    progress(k, len(infos), size)
    except Defect:
        raise
    except (zipfile.BadZipFile, KeyError, ValueError, EOFError):
        raise Defect("le fichier est abîmé ou incomplet") from None
    missing = len(r["shas"] - seen) if m.get("with_pieces") and not m.get("partial") else 0
    return {"state": "attention" if broken or missing else "ok", "created_at": m.get("created_at"),
            "app_version": m.get("app_version"), "with_pieces": bool(m.get("with_pieces")),
            "partial": bool(m.get("partial")),
            "counts": r["counts"], "pieces": len(seen), "abimees": broken, "absentes": missing}


# ---- vérification à la demande d'un fichier envoyé par le navigateur
_JOBS: dict = {}


def upload_path():
    """Emplacement d'un nouveau fichier à vérifier ; les précédents, terminés ou abandonnés, sont effacés."""
    for tok, j in list(_JOBS.items()):
        if j["state"] != "en cours":
            _remove(j["path"])
            _JOBS.pop(tok, None)
    tok = os.urandom(8).hex()
    _JOBS[tok] = {"state": "reçu", "path": _tmp(".cdsave"), "done": 0, "total": 0, "bytes": 0, "result": None, "error": None}
    return tok, _JOBS[tok]["path"]


def drop(tok):
    j = _JOBS.pop(tok, None)
    if j:
        _remove(j["path"])


def start_check(tok, secret):
    j = _JOBS.get(tok)
    if not j or not os.path.exists(j["path"]) or j["state"] == "en cours":
        raise ValueError("Fichier introuvable : choisissez-le de nouveau.")
    keys = open_full(j["path"], secret)               # secret faux : le fichier reste là pour un nouvel essai
    j.update(state="en cours", error=None)

    def run():
        try:
            j["result"] = check_full(j["path"], keys, lambda i, n, b: j.update(done=i, total=n, bytes=b))
            j["state"] = "terminé"
        except Defect as e:
            j.update(state="erreur", error=f"Cette sauvegarde n'est pas utilisable : {e}.")
        except ValueError as e:
            j.update(state="erreur", error=str(e))
        except Exception as e:
            log.exception("vérification d'une sauvegarde complète")
            j.update(state="erreur", error=f"Vérification interrompue ({type(e).__name__}). Vérifiez la place disque.")
        finally:
            _remove(j["path"])
    threading.Thread(target=run, name="verif-cdsave", daemon=True).start()


def check_status(tok):
    j = _JOBS.get(tok)
    if not j:
        raise ValueError("Vérification introuvable : recommencez.")
    return {k: v for k, v in j.items() if k != "path"}


# ------------------------------------------------------------------ contrôle quotidien
def _due(at):
    return not at or dt.datetime.fromisoformat(at).astimezone().date() != dt.datetime.now().astimezone().date()


def daily(state, stop=None, force=False):
    """Contrôle du jour s'il n'a pas encore été fait. Renvoie False s'il faut réessayer dans une heure."""
    if not _LOCK.acquire(blocking=force):
        return True
    try:
        db, good = state.db, True
        c = state_of(db)
        if force or _due(c.get("at")) or c.get("state") == "impossible":
            try:
                check_last(state)
            except (OSError, sqlcipher.OperationalError) as e:
                _failed(state, e)
                good = False
        if force or _due((db.get_setting(PIECES) or {}).get("at")):
            check_pieces(state, stop, pause=0 if force else 0.005)
        return good
    finally:
        _LOCK.release()


def loop(state, stop):
    """Fil de fond (démarré et arrêté avec les sauvegardes automatiques)."""
    wait = float(os.environ.get("CD_VERIFY_DELAY", START_DELAY))
    while not stop.wait(wait):
        wait = 60
        try:
            if state.db is not None and not daily(state, stop):
                wait = RETRY
        except Exception:
            if stop.is_set() or state.db is None:     # base fermée pendant le contrôle (restauration, arrêt)
                return
            log.exception("vérification des sauvegardes")
            wait = RETRY


def summary(db):
    """Pour l'écran Sauvegardes, l'Accueil et le diagnostic."""
    c, p = state_of(db), db.get_setting(PIECES) or {}
    bad = bad_pieces(db)
    return {"backup": {k: c.get(k) for k in ("at", "file", "state", "reason", "counts", "alert")},
            "pieces": {"at": p.get("at"), "n": p.get("n"), "cycle_at": p.get("cycle_at"), "cycle": CYCLE,
                       "n_bad": bad["n"], "bad": bad["items"]}}


def todo(db):
    """Points pour « À faire » de l'Accueil."""
    c = state_of(db)
    href = "#/parametres?onglet=sauvegardes"
    grave = c.get("state") in ("defectueuse", "impossible")
    label = {"defectueuse": "sauvegarde défectueuse, non remplacée",
             "impossible": "sauvegarde impossible à vérifier"}.get(c.get("state"),
                                                                   "sauvegarde défectueuse, déjà remplacée")
    return [{"key": "sauvegardes", "n": int(grave or bool(c.get("alert"))), "label": label, "href": href,
             "action": "Voir les sauvegardes", "grave": grave},
            {"key": "pieces_abimees", "n": bad_pieces(db)["n"], "label": "pièce(s) absente(s) ou abîmée(s) sur ce PC",
             "href": href, "action": "Voir et réimporter", "grave": True}]
