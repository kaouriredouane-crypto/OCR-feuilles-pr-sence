"""File OCR : pause, reprise, annulation, reprise automatique après coupure (sans attendre une vraie lecture)."""
import time

from .conftest import make_si_xlsx, si_row


def _fake_runner(st, monkeypatch, delay=0.3):
    """Lecture simulée (rapide, déterministe) à la place du pool de processus."""
    import concurrent.futures as cf

    from server.services import ocr_queue as Q

    class FakePool:
        def __init__(self):
            self.ex = cf.ThreadPoolExecutor(2)

        def submit(self, fn, name, data):
            return self.ex.submit(lambda: (time.sleep(delay), [{"text": "texte fictif " * 5, "method": "texte",
                                                               "conf": 100, "page": 1, "zones": {}}])[1])

        def shutdown(self, **kw):
            self.ex.shutdown(wait=False, cancel_futures=True)
    r = Q.OcrRunner(st, "/inexistant", workers=1)
    monkeypatch.setattr(r, "_get_pool", lambda: r.__dict__.setdefault("_fp", FakePool()))
    return r


def _prepare(st, tmp_path, n=6):
    from server.services import bundles as B
    from server.services import si_import as S
    rows = [si_row(f"NOMFICTIF{i}", f"Prenom{i}", f"ZZ{i:06d}") for i in range(n)]
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(st.db, S.create_draft(st.db, "si.xlsx", fh.read()))
    d = tmp_path / "src"
    d.mkdir()
    for i in range(n):
        (d / f"NOMFICTIF{i}_Prenom{i}_cv.docx").write_bytes(f"fictif {i}".encode())
    bid, th = B.start_import(st, str(d))
    th.join(60)


def _wait(st, jid, states, timeout=30):
    for _ in range(int(timeout / 0.1)):
        s = st.db.val("SELECT state FROM ocr_job WHERE id=?", (jid,))
        if s in states:
            return s
        time.sleep(0.1)
    return s


def test_pause_reprise_et_fin(unlocked, tmp_path, monkeypatch):
    from server.services import ocr_queue as Q
    st = unlocked
    _prepare(st, tmp_path)
    st.ocr = _fake_runner(st, monkeypatch)
    st.ocr.start()
    jid = Q.create_job(st, "tout")
    time.sleep(0.5)
    st.ocr.pause(jid)
    time.sleep(1.0)
    done_paused = st.db.val("SELECT done FROM ocr_job WHERE id=?", (jid,))
    time.sleep(1.0)
    assert st.db.val("SELECT done FROM ocr_job WHERE id=?", (jid,)) == done_paused < 6   # plus rien ne démarre
    st.ocr.resume(jid)
    assert _wait(st, jid, {"terminé"}) == "terminé"
    assert st.db.val("SELECT count(*) FROM result WHERE is_current=1") == 6


def test_annulation(unlocked, tmp_path, monkeypatch):
    from server.services import ocr_queue as Q
    st = unlocked
    _prepare(st, tmp_path)
    st.ocr = _fake_runner(st, monkeypatch, delay=0.5)
    st.ocr.start()
    jid = Q.create_job(st, "tout")
    time.sleep(0.3)
    st.ocr.cancel(jid)
    assert _wait(st, jid, {"annulé"}) == "annulé"
    time.sleep(1.5)
    assert st.db.val("SELECT count(*) FROM ocr_task WHERE job_id=? AND state IN ('en attente','lecture')", (jid,)) == 0


def test_reprise_automatique_apres_coupure(unlocked, tmp_path, monkeypatch):
    from server.services import ocr_queue as Q
    st = unlocked
    _prepare(st, tmp_path)
    st.ocr = _fake_runner(st, monkeypatch, delay=0.4)
    st.ocr.start()
    jid = Q.create_job(st, "tout")
    time.sleep(0.6)
    st.ocr.stop()                                      # « coupure » au milieu du traitement
    done = st.db.val("SELECT done FROM ocr_job WHERE id=?", (jid,))
    assert done < 6
    st.ocr = _fake_runner(st, monkeypatch)             # redémarrage de l'application
    st.ocr.start()
    assert _wait(st, jid, {"terminé"}) == "terminé"
    assert st.db.val("SELECT count(*) FROM ocr_task WHERE job_id=? AND state='terminé'", (jid,)) == 6


def test_un_seul_traitement_a_la_fois_et_import_non_annulable(unlocked, tmp_path, monkeypatch):
    import pytest
    from server.services import ocr_queue as Q
    from server.services import si_import as S
    st = unlocked
    _prepare(st, tmp_path)
    st.ocr = _fake_runner(st, monkeypatch, delay=1)
    st.ocr.start()
    Q.create_job(st, "tout")
    with pytest.raises(ValueError, match="déjà en cours"):
        Q.create_job(st, "tout")
    iid = st.db.val("SELECT max(id) FROM si_import WHERE state='validé'")
    with pytest.raises(S.ImportErrorFR):
        S.cancel(st.db, iid)


def test_temps_restant_selon_le_debit_reel(unlocked):
    """Retour utilisateur du 24/11/2026 : 35 h affichées au lieu du temps réel (attente dans la file comptée)."""
    from server.services import ocr_queue as Q
    r = Q.OcrRunner(unlocked, "/inexistant", workers=3)
    r.done_times = [100.0, 110.0, 120.0, 130.0, 140.0]          # 1 fichier toutes les 10 s
    assert r.eta_seconds({"files_total": 1281, "files_done": 31}) == 1250 * 10
    r.done_times = [100.0]
    assert r.eta_seconds({"files_total": 10, "files_done": 0}) is None   # pas encore assez de mesures


def test_recalcul_des_fichiers_restants_apres_reprise_v18(unlocked, tmp_path, monkeypatch):
    from server.services import bundles as B
    from server.services import ocr_queue as Q
    st = unlocked
    _prepare(st, tmp_path, n=4)
    st.ocr = _fake_runner(st, monkeypatch, delay=5)
    jid = Q.create_job(st, "tout")                  # file pas démarrée : tout reste « en attente »
    pairs = [(t["teacher_id"], d["cache_key"]) for t in st.db.q("SELECT teacher_id FROM ocr_task WHERE job_id=?", (jid,))
             for d in B.teacher_documents(st.db, t["teacher_id"])]
    assert st.db.val("SELECT files_total FROM ocr_job WHERE id=?", (jid,)) == len(pairs)
    cached = {d["cache_key"] for d in st.db.q("SELECT * FROM document")[:3]}   # reprise v1.8 de 3 fichiers
    for ck in cached:
        Q.cache_put(st, ck, [{"text": "x", "method": "texte", "conf": 100, "page": 1}])
    Q.recount(st)
    assert st.db.val("SELECT files_total FROM ocr_job WHERE id=?", (jid,)) == sum(ck not in cached for _t, ck in pairs)
    assert B is not None


def test_tesseract_un_seul_fil_par_processus(unlocked, monkeypatch):
    """D-054 : OMP_THREAD_LIMIT=1 transmis aux processus de lecture (plus rapide, résultats identiques)."""
    import os

    from server.services import ocr_queue as Q
    monkeypatch.delenv("OMP_THREAD_LIMIT", raising=False)
    r = Q.OcrRunner(unlocked, "/inexistant", workers=1)
    pool = r._get_pool()
    try:
        assert os.environ["OMP_THREAD_LIMIT"] == "1"
        assert pool.submit(os.getenv, "OMP_THREAD_LIMIT").result(timeout=60) == "1"
    finally:
        r.stop()


def test_processus_de_lecture_arrete_reserve_reconstruite(client, tmp_path, monkeypatch):
    """3.5.3 : un processus de lecture qui s'arrête brutalement ne casse plus toutes les lectures suivantes : la réserve
    de processus est reconstruite et le fichier relu ; un second arrêt marque le fichier « illisible » (raison affichée)."""
    import concurrent.futures as cf
    from concurrent.futures.process import BrokenProcessPool

    from .conftest import login_client, make_si_xlsx, si_row
    from server.services import ocr_queue as Q
    from server.services import reclass as RC
    from server.state import get_state
    hd = login_client(client)
    st = get_state()
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Arret", "ZZ800001")]), "rb") as fh:
        iid = client.post("/api/si-imports", files={"file": ("si.xlsx", fh.read())}, headers=hd).json()["id"]
    client.post(f"/api/si-imports/{iid}/commit", headers=hd)
    tid = st.db.val("SELECT id FROM teacher")
    d1 = RC.add_document(st, tid, "bon.pdf", b"%PDF fictif bon", "auto")
    d2 = RC.add_document(st, tid, "difficile.pdf", b"%PDF fictif difficile", "auto")
    calls = {"bon.pdf": 0, "difficile.pdf": 0}
    pools = []

    class Pool:
        def __init__(self):
            pools.append(self)

        def submit(self, fn, name, data):
            base = name.split("/")[-1]
            calls[base] += 1
            f = cf.Future()
            if base == "difficile.pdf" or (base == "bon.pdf" and calls[base] == 1):
                f.set_exception(BrokenProcessPool("arrêt brutal"))     # le premier arrêt casse aussi « bon.pdf »
            else:
                f.set_result([{"page": 1, "text": "CURRICULUM VITAE fictif", "method": "texte", "conf": 100.0}])
            return f

        def shutdown(self, **k):
            pass
    runner = Q.OcrRunner(st, tessdata=None, workers=1)
    monkeypatch.setattr(runner, "_get_pool", lambda: runner._pool or setattr(runner, "_pool", Pool()) or runner._pool)
    jid = Q.create_job(st, "sélection", [tid])
    runner._run_job(jid)
    assert calls == {"bon.pdf": 2, "difficile.pdf": 2} and len(pools) >= 2      # relu une fois sur une réserve neuve
    f = client.get(f"/api/teachers/{tid}/fiche").json()
    by = {d["rel_path"].split("/")[-1]: d for d in f["documents"]}
    assert by["bon.pdf"]["read"] is True and by["difficile.pdf"]["read"] is False
    assert "arrêté" in by["difficile.pdf"]["read_error"] and f["unread"] == 1
