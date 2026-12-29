"""File de traitement OCR persistée (ARCHITECTURE § 6.3, décision D-002).

Reproduit la boucle de `engine.read_all` avec les mêmes briques du moteur (`_cache_key`, `_needs_sig`,
`_worker_init`, `_read_job`) mais avec un cache CHIFFRÉ, une file en base, la pause, l'annulation et la reprise
après coupure. L'analyse d'un enseignant est faite par `engine.analyse_teacher`, telle quelle.
"""
import concurrent.futures as cf
import datetime as dt
import json
import logging
import os
import threading
import time
from concurrent.futures.process import BrokenProcessPool

from ocr_dossiers import config as C
from ocr_dossiers import engine

from .. import crypto, paths
from ..db import dumps, loads, now_iso
from . import bundles

log = logging.getLogger(__name__)


# ----------------------------------------------------------------------- cache chiffré
def cache_path(ck):
    return os.path.join(paths.data_dir(), "cache-v2", ck[:2], ck + ".bin")


def cache_get(state, ck):
    p = cache_path(ck)
    if not os.path.exists(p):
        return None
    try:
        return json.loads(crypto.read_encrypted(p, state.keys["cache"], b"cache|" + ck.encode()))
    except Exception as e:          # cache abîmé : la pièce sera relue (tracé pour le diagnostic, D-113)
        log.warning("cache OCR illisible (%s) : la pièce sera relue", type(e).__name__)
        return None


def cache_put(state, ck, pages):
    crypto.write_encrypted(cache_path(ck), state.keys["cache"],
                           json.dumps(pages, ensure_ascii=False).encode("utf-8"), b"cache|" + ck.encode())
    from .textsearch import touched  # la page lue devient cherchable (3.30)
    touched(state, ck)


def cached_pages(state, ck):
    """Pages en cache utilisables (sinon None : le fichier doit être lu ou relu)."""
    pages = cache_get(state, ck)
    if pages is None or engine._needs_sig(pages):
        return None
    return pages


def fresh_pages(state, doc):
    """Pages en cache lues selon les règles actuelles, y compris la couche texte invisible (D-121), l'éclairage
    inégal (D-154) et la relecture des lectures faibles (D-158) ; sinon None (la pièce doit être relue). Une pièce
    vérifiée est marquée à jour dans le cache."""
    pages = cached_pages(state, doc["cache_key"])
    if pages is None:
        return None
    from ocr_dossiers.reader import LIGHT_VERSION, QUAL_VERSION, TEXT_VERSION
    marked = any(p.get("method") == "ocr" and p.get("qualv") != QUAL_VERSION for p in pages if isinstance(p, dict))
    if engine.qual_stale(pages):
        # 3.40.1 : relire suppose la pièce sur ce PC ; absente ou abîmée, la lecture existante est gardée (en 3.40.0,
        # le fichier passait « non lu » et ses valeurs disparaissaient du dossier). Elle sera relue quand la pièce reviendra.
        try:
            bundles.read_piece(state, doc)
        except Exception:
            return pages
        return None
    if any((p.get("method") == "texte" and p.get("txtv") != TEXT_VERSION) or
           (p.get("method") == "ocr" and p.get("lightv") != LIGHT_VERSION) for p in pages if isinstance(p, dict)):
        try:
            data = bundles.read_piece(state, doc)
        except Exception:
            return pages                     # pièce absente des données : on garde la lecture existante
        if engine.text_layer_stale(pages, doc["rel_path"], data) or engine.light_stale(pages, doc["rel_path"], data):
            return None
        marked = True
    if marked:
        cache_put(state, doc["cache_key"], pages)
    return pages


def unread_summary(docs, pages):
    """Fichiers non lus d'un dossier pour le journal (3.40.1) : chaque nom une fois, avec le nombre d'exemplaires et la
    raison (avant : « X.pdf, X.pdf » sans raison, quand le même fichier était rattaché deux fois)."""
    seen = {}
    for d in docs:
        p = pages.get(d["id"])
        if isinstance(p, dict):
            key = (os.path.basename(d["rel_path"]), p.get("erreur") or "raison inconnue")
            seen[key] = seen.get(key, 0) + 1
    return " ; ".join(f"{name}{f' (× {n})' if n > 1 else ''} : {why}" for (name, why), n in seen.items())


def _set_read_error(db, ck, why):
    """Erreur de lecture mémorisée pour chaque pièce de ce contenu (affichée sur la fiche, 3.5.3)."""
    with db.tx() as c:
        for r in c.execute("SELECT id FROM document WHERE cache_key=?", (ck,)).fetchall():
            c.execute("INSERT INTO reserve_read_error(document_id, error, at) VALUES (?,?,?) ON CONFLICT(document_id) "
                      "DO UPDATE SET error=excluded.error, at=excluded.at", (r["id"], why, now_iso()))


def _clear_read_error(db, ck):
    with db.tx() as c:
        c.execute("DELETE FROM reserve_read_error WHERE document_id IN (SELECT id FROM document WHERE cache_key=?)", (ck,))


# ----------------------------------------------------------------------- périmètre
def default_workers():
    from .ocr_speed import advised_workers
    return advised_workers()


def eligible_teachers(db):
    """Enseignants actifs, hors « Permanent » (D-029)."""
    from .si_import import is_permanent
    return [t for t in db.q("SELECT id, statut_si FROM teacher WHERE status='actif'") if not is_permanent(t["statut_si"])]


def proposed_scope(db):
    """Nouveaux (jamais traités), modifiés (SI ou pièces changés depuis le dernier traitement) et incomplets."""
    out = {"nouveaux": [], "modifiés": [], "incomplets": []}
    last_imp = db.one("SELECT id FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    changed = set()
    if last_imp:
        changed = {r["teacher_id"] for r in db.q("SELECT DISTINCT teacher_id FROM si_change WHERE import_id=? "
                                                 "AND kind IN ('modifié','réintégré')", (last_imp["id"],))}
    for t in eligible_teachers(db):
        tid = t["id"]
        r = db.one("SELECT computed_at, score, notes_json, n_files FROM result WHERE teacher_id=? AND is_current=1",
                   (tid,))
        if r is None:
            out["nouveaux"].append(tid)
            continue
        docs = bundles.teacher_documents(db, tid)
        newer = any((d["created_at"] or "") > (r["computed_at"] or "") for d in docs) or len(docs) != (r["n_files"] or 0)
        if tid in changed or newer:
            out["modifiés"].append(tid)
            continue
        notes = loads(r["notes_json"], [])
        if (r["score"] or 0) < C.SCORE_THRESHOLD or any(n.startswith(("Pièces manquantes", "AUCUN FICHIER"))
                                                        for n in notes):
            out["incomplets"].append(tid)
    return out


def create_job(state, scope="proposition", teacher_ids=None):
    db = state.db
    if db.one("SELECT id FROM ocr_job WHERE state IN ('en attente','en cours','en pause')"):
        raise ValueError("Un traitement est déjà en cours : attendez sa fin, ou annulez-le.")
    if scope == "tout":
        ids = [t["id"] for t in eligible_teachers(db)]
    elif scope == "période":                 # vacataires actifs de la période en cours (listes d'activité)
        from . import activity
        from . import periods as P
        act = activity.active_ids(db, P.current_year(db), current=True)
        ids = [t["id"] for t in eligible_teachers(db) if t["id"] in act]
    elif scope == "recalcul":                # après un changement de référentiel : dossiers déjà traités (cache = rapide)
        done = {r["teacher_id"] for r in db.q("SELECT teacher_id FROM result WHERE is_current=1")}
        ids = [t["id"] for t in eligible_teachers(db) if t["id"] in done]
    elif scope == "sélection":
        elig = {t["id"] for t in eligible_teachers(db)}
        ids = [i for i in (teacher_ids or []) if i in elig]
    else:
        p = proposed_scope(db)
        ids = p["nouveaux"] + p["modifiés"] + p["incomplets"]
    if not ids:
        raise ValueError("Aucun dossier à traiter pour ce choix.")
    # 3.25 (D-134) : les dossiers relancés (cycle en cours) sont lus en premier
    from .relances import priority_ids
    first = priority_ids(db)
    ids = [i for i in ids if i in first] + [i for i in ids if i not in first]
    files_total = 0
    with db.tx() as c:
        c.execute("INSERT INTO ocr_job(created_at, scope, state, total) VALUES (?,?, 'en cours', ?)",
                  (now_iso(), scope, len(ids)))
        jid = c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
        for tid in ids:
            docs = bundles.teacher_documents(db, tid)
            todo = sum(1 for d in docs if not os.path.exists(cache_path(d["cache_key"])))
            files_total += todo
            c.execute("INSERT INTO ocr_task(job_id, teacher_id, n_files) VALUES (?,?,?)", (jid, tid, len(docs)))
        c.execute("UPDATE ocr_job SET files_total=? WHERE id=?", (files_total, jid))
        # un traitement a été lancé : le dernier import SI ne peut plus être annulé
        c.execute("UPDATE si_import SET processing_started=1 WHERE id=(SELECT max(id) FROM si_import "
                  "WHERE state='validé')")
    if state.ocr:
        state.ocr.wake()
    return jid


# ----------------------------------------------------------------------- moteur de la file
class OcrRunner:
    """Fil unique qui alimente le pool de processus de lecture."""

    def __init__(self, state, tessdata, workers=None):
        self.state = state
        self.tessdata = tessdata
        self.workers = workers or default_workers()
        self._evt = threading.Event()
        self._stop = False
        self._thread = None
        self._pool = None
        self.done_times = []              # instants des dernières lectures terminées de ce traitement
        self.speed = None                 # mesures du traitement en cours (temps restant, D-156)
        self._resize = False              # nombre de lectures changé : réserve de processus à reconstruire
        from .awake import Awake
        self.awake = Awake(lambda: state.db.get_setting("ocr_sans_veille") is not False)       # oui par défaut (D-157)
        self._reserve_read = set()        # fichiers en réserve déjà lus (évite de retester le cache)

    # -- cycle de vie
    def start(self):
        db = self.state.db
        with db.tx() as c:                 # reprise après coupure : rien n'est perdu
            c.execute("UPDATE ocr_task SET state='en attente' WHERE state IN ('lecture','analyse')")
            # 3.5.4 : échecs dus au chemin des dictionnaires (accents) → ces fichiers seront relus
            c.execute("DELETE FROM reserve_read_error WHERE error LIKE '%tessdata%' OR error LIKE '%Failed to init API%'")
        try:                               # fichiers restant à lire, à jour (ex. lectures v1.8 reprises entre-temps)
            recount(self.state)
        except Exception:
            log.exception("recalcul des fichiers restants")
        from . import authorizations  # dossiers traités avant la v2.1 : historique depuis le cache
        authorizations.start_backfill(self.state)
        if self._thread is None or not self._thread.is_alive():
            self._stop = False
            self._thread = threading.Thread(target=self._loop, name="ocr-runner", daemon=True)
            self._thread.start()

    def stop(self, wait=False):
        """wait=True : attend la fin des processus de lecture (déplacement du dossier des données)."""
        self._stop = True
        self._evt.set()
        if self._thread:
            self._thread.join(timeout=30)
        if self._pool:
            pool, self._pool = self._pool, None
            procs = list((getattr(pool, "_processes", None) or {}).values())
            pool.shutdown(wait=wait, cancel_futures=True)
            if not wait:
                # 3.40.2 (D-161) : une lecture en cours ne retient plus le programme après l'arrêt (elle reprendra au
                # prochain lancement) ; avant, les processus de lecture restaient visibles « Python » dans le gestionnaire
                for p in procs:
                    try:
                        if p.is_alive():
                            p.terminate()
                    except Exception:
                        pass

    def wake(self):
        self._evt.set()

    def set_workers(self, n):
        """Nouveau nombre de lectures en parallèle, pris en compte tout de suite : les lectures en cours se terminent, puis
        la réserve de processus est reconstruite (3.38). Appelé depuis l'interface ; appliqué par le fil de la file."""
        if n != self.workers:
            self.workers = n
            self._resize = True
            self.wake()

    def _apply_resize(self):
        """Seulement quand aucune lecture n'est en cours."""
        if self._resize:
            self._resize = False
            pool, self._pool = self._pool, None
            if pool:
                pool.shutdown(wait=False)

    def _plan(self, jid):
        """Fichiers que ce traitement doit encore lire. Un même contenu présent dans deux dossiers n'est lu qu'une fois."""
        from .ocr_speed import Speed
        db, left = self.state.db, {}
        for t in db.q("SELECT teacher_id FROM ocr_task WHERE job_id=? AND state='en attente'", (jid,)):
            for d in bundles.teacher_documents(db, t["teacher_id"]):
                if d["cache_key"] not in left and not os.path.exists(cache_path(d["cache_key"])):
                    left[d["cache_key"]] = (d["ext"], d["size"])
        self.done_times = []
        self.speed = Speed(jid, left)
        with db.tx() as c:
            c.execute("UPDATE ocr_job SET files_total=files_done+? WHERE id=?", (len(left), jid))

    def _files_total(self, jid, delta):
        with self.state.db.tx() as c:
            c.execute("UPDATE ocr_job SET files_total=files_total+? WHERE id=?", (delta, jid))

    def _get_pool(self):
        if self._pool is None:
            import multiprocessing as mp
            # Tesseract à un seul fil par processus : plusieurs lectures en parallèle ne se disputent plus les cœurs
            # (≈ 30 % plus rapide mesuré, résultats identiques à l'octet près — D-054). Hérité par les processus.
            os.environ["OMP_THREAD_LIMIT"] = "1"
            # « spawn » partout : même comportement que sous Windows
            from . import ocr_worker
            self._pool = cf.ProcessPoolExecutor(max_workers=self.workers, initializer=ocr_worker.worker_init,
                                                initargs=(self.tessdata,), mp_context=mp.get_context("spawn"))
        return self._pool

    def _reset_pool(self):
        """Un processus de lecture s'est arrêté brutalement (fichier difficile, mémoire) : toute la réserve de processus
        est alors inutilisable. On la reconstruit (3.5.3, D-104) au lieu d'échouer sur toutes les lectures suivantes."""
        log.warning("processus de lecture arrêté : réserve de processus reconstruite")
        try:
            if self._pool:
                self._pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        self._pool = None

    def _grade_table(self):
        from . import referentials  # table courante (Paramètres), versionnée
        return referentials.grade_table(self.state.db)

    # -- commandes
    def pause(self, jid):
        self._set_state(jid, "en pause", ("en cours",))

    def resume(self, jid):
        self._set_state(jid, "en cours", ("en pause",))
        self.wake()

    def cancel(self, jid):
        db = self.state.db
        with db.tx() as c:
            c.execute("UPDATE ocr_task SET state='annulé' WHERE job_id=? AND state='en attente'", (jid,))
            c.execute("UPDATE ocr_job SET state='annulé', finished_at=? WHERE id=? AND state IN "
                      "('en cours','en pause','en attente')", (now_iso(), jid))
        self.wake()

    def _set_state(self, jid, new, from_states):
        db = self.state.db
        q = ",".join("?" * len(from_states))
        with db.tx() as c:
            c.execute(f"UPDATE ocr_job SET state=? WHERE id=? AND state IN ({q})", (new, jid, *from_states))

    # -- boucle principale
    def _loop(self):
        while not self._stop:
            try:
                job = self.state.db.one("SELECT * FROM ocr_job WHERE state='en cours' ORDER BY id LIMIT 1")
                if job:
                    from . import operations as OPS  # journal : un traitement = une opération annulable
                    scope = {"proposition": "dossiers proposés", "tout": "tous les dossiers", "période": "période en cours",
                             "sélection": "sélection", "recalcul": "recalcul des dossiers traités"}.get(job["scope"],
                                                                                                         job["scope"])
                    label = f"Traitement OCR ({scope}, {job['total']} dossier(s))"
                    if job["started_at"]:
                        label += " – reprise"
                    with OPS.operation(self.state.db, "traitement", label, {"job_id": job["id"]}):
                        self._run_job(job["id"])
                    continue
                if self._reserve_tick():          # sinon : lecture de fond des fichiers en réserve (3.4)
                    continue
            except Exception:
                log.exception("file OCR")
                time.sleep(2)
            self.awake.update(False)
            self._evt.wait(2)
            self._evt.clear()

    def _reserve_tick(self):
        """Lit quelques fichiers en réserve (jamais pendant un traitement), puis les rapproche des enseignants.
        Renvoie True si quelque chose a été lu."""
        from . import ocr_worker, reserve
        from . import operations as OPS
        if not self.state.keys:
            return False
        self._apply_resize()
        docs = reserve.backlog(self.state, limit=self.workers, known_read=self._reserve_read)
        if not docs:
            return False
        futs = {}
        for d in docs:
            try:
                data = bundles.read_piece(self.state, d)
            except Exception as e:
                log.warning("réserve : pièce %s introuvable dans les données (%s)", d["id"], type(e).__name__)
                reserve.mark_read_error(self.state.db, d["id"], "pièce introuvable dans les données")
                continue
            futs[self._get_pool().submit(ocr_worker.read_job, d["rel_path"], data)] = d
        read = []
        while futs and not self._stop:
            self.awake.update(True)
            done, _ = cf.wait(list(futs), timeout=1, return_when=cf.FIRST_COMPLETED)
            for fut in done:
                d = futs.pop(fut)
                try:
                    cache_put(self.state, d["cache_key"], fut.result())
                    self._reserve_read.add(d["id"])
                    read.append(d)
                except Exception as e:
                    log.warning("réserve : lecture impossible (%s)", type(e).__name__)
                    if isinstance(e, BrokenProcessPool):
                        self._reset_pool()          # 3.5.3 : ne casse plus les lectures suivantes
                    why = ("le processus de lecture s'est arrêté sur ce fichier" if isinstance(e, BrokenProcessPool)
                           else f"fichier illisible ({type(e).__name__})")
                    reserve.mark_read_error(self.state.db, d["id"], why)
        if read:
            try:
                with OPS.operation(self.state.db, "reserve_auto",
                                   f"Réserve : rapprochement après lecture de {len(read)} fichier(s)"):
                    reserve.detect(self.state, [d for d in reserve.reserved_docs(self.state.db)
                                                if d["id"] in {x["id"] for x in read}])
            except Exception:
                log.exception("réserve : rapprochement")
        return True

    def _job_state(self, jid):
        return self.state.db.val("SELECT state FROM ocr_job WHERE id=?", (jid,))

    def _run_job(self, jid):
        db = self.state.db
        if not db.val("SELECT started_at FROM ocr_job WHERE id=?", (jid,)):
            with db.tx() as c:
                c.execute("UPDATE ocr_job SET started_at=? WHERE id=?", (now_iso(), jid))
        self._plan(jid)
        retried = {}          # cache_key -> relectures après arrêt d'un processus (3.5.3)
        open_tasks = {}       # task_id -> {"teacher", "docs", "pages": {doc_id: pages}}
        inflight = {}         # future -> (cache_key, doc_name, t0)
        waiting = {}          # cache_key -> [(task_id, doc_id)]
        pending = [r["id"] for r in db.q("SELECT id FROM ocr_task WHERE job_id=? AND state='en attente' ORDER BY id",
                                         (jid,))]
        while not self._stop:
            st = self._job_state(jid)
            self.speed.tick(time.time(), st == "en cours")
            self.awake.update(st == "en cours" or bool(inflight))
            if not inflight:
                self._apply_resize()
            accepting = st == "en cours" and not self._resize
            if st == "annulé":
                for f in inflight:
                    f.cancel()
            # ouvre de nouveaux dossiers tant que le pool a de la place
            while accepting and pending and len(inflight) < self.workers * 2:
                tid_task = pending.pop(0)
                if self.state.db.val("SELECT state FROM ocr_task WHERE id=?", (tid_task,)) != "en attente":
                    continue
                self._open_task(jid, tid_task, open_tasks, inflight, waiting)
            self._finish_ready(jid, open_tasks)
            if not inflight:
                if st == "annulé" or (not pending and not open_tasks):
                    break
                if open_tasks:                     # sécurité : un fichier sans réponse ne bloque jamais la file
                    for ot in open_tasks.values():
                        for d in ot["docs"]:
                            ot["pages"].setdefault(d["id"], {"erreur": "lecture interrompue"})
                    self._finish_ready(jid, open_tasks)
                if st == "en pause":
                    self._evt.wait(1)
                    self._evt.clear()
                continue
            done, _ = cf.wait(list(inflight), timeout=0.5, return_when=cf.FIRST_COMPLETED)
            for fut in [f for f in done if not f.cancelled() and isinstance(f.exception(), BrokenProcessPool)]:
                # 3.5.3 : un processus s'est arrêté → réserve reconstruite, le fichier est relu une fois
                ck, name, t0 = inflight[fut]
                if self._pool is not None and getattr(fut, "_cd_pool", None) is self._pool:
                    self._reset_pool()
                if retried.get(ck, 0) >= 1:
                    continue                     # second échec : traité plus bas comme fichier illisible
                retried[ck] = retried.get(ck, 0) + 1
                doc = db.one("SELECT * FROM document WHERE cache_key=? AND replaced_by IS NULL LIMIT 1", (ck,))
                try:
                    from . import ocr_worker
                    nf = self._get_pool().submit(ocr_worker.timed_read, name, bundles.read_piece(self.state, doc))
                    nf._cd_pool = self._pool
                    inflight.pop(fut)
                    inflight[nf] = (ck, name, time.time())
                except Exception:
                    log.exception("relecture après arrêt d'un processus")
            for fut in done:
                if fut not in inflight:
                    continue
                ck, name, t0 = inflight.pop(fut)
                secs = None
                try:
                    pages = fut.result()
                    if isinstance(pages, dict):
                        pages, secs = pages["pages"], pages["secs"]
                    cache_put(self.state, ck, pages)
                    self.done_times = (self.done_times + [time.time()])[-40:]
                    _clear_read_error(db, ck)
                except cf.CancelledError:
                    pages = {"erreur": "lecture annulée"}
                except Exception as e:
                    log.warning("lecture impossible : %s (%s)", name, type(e).__name__)
                    why = ("le processus de lecture s'est arrêté sur ce fichier (deux essais)"
                           if isinstance(e, BrokenProcessPool)
                           else f"fichier illisible ({type(e).__name__}{': ' + str(e)[:120] if str(e) else ''})")
                    pages = {"erreur": why}
                    _set_read_error(db, ck, why)
                    if isinstance(e, BrokenProcessPool) and getattr(fut, "_cd_pool", None) is self._pool:
                        self._reset_pool()
                self.speed.read(ck, secs)
                for task_id, doc_id in waiting.pop(ck, []):
                    if task_id in open_tasks:
                        open_tasks[task_id]["pages"][doc_id] = pages
                with db.tx() as c:
                    c.execute("UPDATE ocr_job SET files_done=files_done+1 WHERE id=?", (jid,))
            self._finish_ready(jid, open_tasks)
        # fin du travail
        st = self._job_state(jid)
        if st == "annulé":
            with db.tx() as c:
                c.execute("UPDATE ocr_task SET state='annulé' WHERE job_id=? AND state IN ('lecture','en attente')",
                          (jid,))
        elif st == "en cours" and not pending and not open_tasks:
            with db.tx() as c:
                c.execute("UPDATE ocr_job SET state='terminé', finished_at=? WHERE id=?", (now_iso(), jid))
            _snapshot(db, "Fin de lecture OCR")

    def _open_task(self, jid, task_id, open_tasks, inflight, waiting):
        db = self.state.db
        task = db.one("SELECT * FROM ocr_task WHERE id=?", (task_id,))
        docs = bundles.teacher_documents(db, task["teacher_id"])
        with db.tx() as c:
            c.execute("UPDATE ocr_task SET state='lecture', started_at=?, n_files=? WHERE id=?",
                      (now_iso(), len(docs), task_id))
        ot = {"teacher": task["teacher_id"], "docs": docs, "pages": {}}
        open_tasks[task_id] = ot
        for d in docs:
            pages = fresh_pages(self.state, d)          # 3.13 : relit aussi les scans à couche invisible
            if pages is not None:
                ot["pages"][d["id"]] = pages
                if self.speed.skip(d["cache_key"]):            # lu entre-temps
                    self._files_total(jid, -1)
                continue
            ck = d["cache_key"]
            if ck in waiting:                         # même fichier déjà en lecture pour un autre dossier
                waiting[ck].append((task_id, d["id"]))
                continue
            try:
                data = bundles.read_piece(self.state, d)
            except Exception as e:
                log.warning("pièce %s introuvable dans les données (%s)", d["id"], type(e).__name__)
                ot["pages"][d["id"]] = {"erreur": "pièce introuvable dans les données (réimportez le ZIP)"}
                if self.speed.skip(ck):
                    self._files_total(jid, -1)
                continue
            if ck not in self.speed.left:                      # déjà lu, mais à relire (règles de lecture plus récentes)
                self.speed.left[ck] = (d["ext"], d["size"])
                self._files_total(jid, 1)
            waiting[ck] = [(task_id, d["id"])]
            from . import ocr_worker
            fut = self._get_pool().submit(ocr_worker.timed_read, d["rel_path"], data)
            fut._cd_pool = self._pool
            inflight[fut] = (ck, d["rel_path"], time.time())

    def _finish_ready(self, jid, open_tasks):
        for task_id in [k for k, v in open_tasks.items() if len(v["pages"]) == len(v["docs"])]:
            ot = open_tasks.pop(task_id)
            self.speed.dossiers += 1
            try:
                analyse_and_store(self.state, ot["teacher"], ot["docs"], ot["pages"], jid, self._grade_table())
                err = unread_summary(ot["docs"], ot["pages"])
                msg = [("Fichier(s) non lu(s) : " + err)] if err else []
                twins = bundles.same_name_versions(ot["docs"])
                if twins:                            # 3.40.1 (D-159) : même nom, contenus différents
                    msg.append("Même nom, contenu différent : " + ", ".join(f"{n} ({k} versions)" for n, k in twins.items())
                               + " — choisissez la bonne pièce sur la fiche")
                with self.state.db.tx() as c:
                    c.execute("UPDATE ocr_task SET state='terminé', n_done=n_files, finished_at=?, error=? WHERE id=?",
                              (now_iso(), " | ".join(msg) or None, task_id))
                    c.execute("UPDATE ocr_job SET done=done+1, errors=errors+? WHERE id=?", (1 if err else 0, jid))
            except Exception as e:
                log.exception("analyse enseignant %s", ot["teacher"])
                with self.state.db.tx() as c:
                    c.execute("UPDATE ocr_task SET state='erreur', error=?, finished_at=? WHERE id=?",
                              (f"Analyse impossible ({type(e).__name__})", now_iso(), task_id))
                    c.execute("UPDATE ocr_job SET done=done+1, errors=errors+1 WHERE id=?", (jid,))

    def eta_seconds(self, job):
        """Temps restant : mesures du traitement en cours (`ocr_speed`, D-156) ; à défaut, fichiers restants / débit observé.
        (La v2.0.3 mesurait la durée depuis l'envoi dans la file, attente comprise : estimation trop haute.)"""
        if self.speed and self.speed.job_id == job.get("id"):
            return self.speed.eta(max(0, (job["total"] or 0) - (job["done"] or 0)))
        left = max(0, (job["files_total"] or 0) - (job["files_done"] or 0))
        t = self.done_times
        if not left or len(t) < 3 or t[-1] <= t[0]:
            return None
        rate = (len(t) - 1) / (t[-1] - t[0])
        return int(left / rate)


# ----------------------------------------------------------------------- analyse + enregistrement
def _si_rib(db, teacher_id):
    """RIB du dernier extrait SI (3.28, D-137 : seconde lecture du RIB) ; ignoré s'il a perdu ses chiffres (Excel)."""
    from .formatting import rib_is_scientific
    r = db.one("SELECT mapped_json FROM si_record WHERE teacher_id=? ORDER BY import_id DESC LIMIT 1", (teacher_id,))
    v = (loads(r["mapped_json"], {}) or {}).get("rib") if r else None
    return None if not v or rib_is_scientific(v) else str(v)


def analyse_and_store(state, teacher_id, docs, pages_by_doc, job_id, gtable, today=None):
    db = state.db
    t = db.one("SELECT * FROM teacher WHERE id=?", (teacher_id,))
    from . import pages as PG  # 3.33 (D-147) : les pages retirées ne comptent plus dans le dossier
    gone = PG.removed(db, [d["id"] for d in docs])
    pages_by_doc = {k: PG.kept(pg, gone.get(k)) for k, pg in pages_by_doc.items()}
    files_pages = [(d["rel_path"], pages_by_doc[d["id"]]) for d in docs]
    possible = bundles.teacher_possible(db, teacher_id)
    from .reclass import forced_classification  # types de page imposés à la main (D-087)
    with forced_classification(db, docs, pages_by_doc):
        vals, doubtful, notes, detail = engine.analyse_teacher(t["nom"] or "", t["prenom"] or "", files_pages, possible,
                                                               today or dt.date.today(), t["grade_si"] or "", gtable,
                                                               si_rib=_si_rib(db, teacher_id))
    ts = now_iso()
    typ_of = {(f, p): lab for f, p, lab, *_ in detail}
    label_to_typ = {v: k for k, v in C.DOC_LABEL.items()}
    with db.tx() as c:
        c.execute("UPDATE result SET is_current=0 WHERE teacher_id=? AND is_current=1", (teacher_id,))
        c.execute("INSERT INTO result(teacher_id, job_id, computed_at, engine_version, values_json, doubtful_json, "
                  "notes_json, detail_json, score, grade_etat, contrat_etat, banque_etat, rib_score, n_files, "
                  "is_current) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                  (teacher_id, job_id, ts, C.VERSION, dumps(vals), dumps(sorted(doubtful)), dumps(notes),
                   dumps(detail), vals.get("score"), vals.get("_grade_etat"), vals.get("_contrat_etat"),
                   vals.get("_banque_etat"), vals.get("rib_score"), len(docs)))
        result_id = c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
        for d in docs:
            for n in gone.get(d["id"], ()):
                c.execute("UPDATE page SET typ=NULL, sig_json=NULL WHERE document_id=? AND page_no=?", (d["id"], n))
            pg = pages_by_doc.get(d["id"])
            if not isinstance(pg, list):
                continue
            for p in pg:
                lab = typ_of.get((d["rel_path"], p.get("page")), "")
                lab = lab.split(" – ")[0]
                c.execute("INSERT INTO page(document_id, page_no, typ, method, conf, rot, script, sig_json, zones_json) "
                          "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(document_id, page_no) DO UPDATE SET typ=excluded.typ, "
                          "method=excluded.method, conf=excluded.conf, rot=excluded.rot, script=excluded.script, "
                          "sig_json=excluded.sig_json, zones_json=excluded.zones_json",
                          (d["id"], p.get("page"), label_to_typ.get(lab, lab), p.get("method"), p.get("conf"),
                           p.get("rot"), p.get("script"), dumps(p.get("sig")), dumps(p.get("zones"))))
    # historique des autorisations (règle A13) : lu dans les pages classées « Autorisation » par le moteur
    from . import authorizations
    authorizations.store(db, teacher_id, result_id, authorizations.extract_history(docs, pages_by_doc, detail))
    # date de naissance et sexe lus sur la carte (contrôle croisé SI ↔ pièces), puis anomalies du dossier
    from . import anomalies
    anomalies.store_extra(db, result_id, anomalies.page_info(docs, pages_by_doc, detail))
    anomalies.compute(db, [teacher_id])
    return vals, doubtful, notes, detail


def recount(state):
    """Recalcule les fichiers restant à lire du traitement en cours (ex. après reprise des lectures v1.8)."""
    db = state.db
    job = db.one("SELECT * FROM ocr_job WHERE state IN ('en cours','en pause','en attente') ORDER BY id LIMIT 1")
    if not job:
        return
    left = 0
    for t in db.q("SELECT teacher_id FROM ocr_task WHERE job_id=? AND state='en attente'", (job["id"],)):
        left += sum(1 for d in bundles.teacher_documents(db, t["teacher_id"])
                    if not os.path.exists(cache_path(d["cache_key"])))
    with db.tx() as c:
        c.execute("UPDATE ocr_job SET files_total=files_done+? WHERE id=?", (left, job["id"]))


def job_status(state):
    db = state.db
    job = db.one("SELECT * FROM ocr_job ORDER BY id DESC LIMIT 1")
    if not job:
        return None
    out = dict(job)
    out["eta_seconds"] = state.ocr.eta_seconds(out) if job["state"] == "en cours" and state.ocr else None
    out["current"] = [dict(r) for r in db.q(
        "SELECT k.teacher_id, t.nom, t.prenom, k.n_files FROM ocr_task k JOIN teacher t ON t.id=k.teacher_id "
        "WHERE k.job_id=? AND k.state IN ('lecture','analyse') LIMIT 8", (job["id"],))]
    out["workers"] = state.ocr.workers if state.ocr else None
    out["awake"] = bool(state.ocr and state.ocr.awake.held)
    return out


def job_errors(db, jid):
    return db.q("SELECT k.teacher_id, t.nom, t.prenom, k.state, k.error, k.finished_at FROM ocr_task k "
                "JOIN teacher t ON t.id=k.teacher_id WHERE k.job_id=? AND k.error IS NOT NULL ORDER BY t.nom", (jid,))


def _snapshot(db, event):
    """Instantané du tableau de bord (jamais bloquant pour la lecture)."""
    try:
        from . import dashboard
        dashboard.snapshot(db, event)
    except Exception:
        import logging
        logging.getLogger("cd").exception("instantané du tableau de bord")
