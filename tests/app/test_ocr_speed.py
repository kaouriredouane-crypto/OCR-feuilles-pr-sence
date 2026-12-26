"""Temps restant et lectures en parallèle (3.38, D-156). Données fictives."""
import random
import time

import pytest

from .test_ocr_queue_control import _fake_runner, _prepare, _wait

GB = 1024 ** 3


def test_lectures_conseillees_selon_le_pc():
    from server.services.ocr_speed import advised_workers as A
    from server.services.ocr_speed import total_memory
    assert total_memory() > GB                                 # lue aussi sur le vrai Windows (contrôle GitHub)
    assert [A(c, 16 * GB) for c in (1, 2, 4, 6, 8, 12, 32)] == [1, 1, 3, 4, 6, 8, 8]
    assert A(16, 8 * GB) == 4 and A(16, 4 * GB) == 4          # peu de mémoire : jamais plus qu'avant, jamais moins non plus
    assert A(12, int(15.7 * GB)) == 8                         # 16 Go annoncés un peu moins par Windows


def test_les_gros_fichiers_restants_comptent_pour_leur_duree():
    """Petites pièces lues d'abord, gros PDF ensuite : le nombre de fichiers seul donnerait une estimation bien trop basse."""
    from server.services.ocr_speed import Speed
    left = {f"p{i}": (".jpg", 200_000) for i in range(40)} | {f"g{i}": (".pdf", 9_000_000) for i in range(20)}
    s, now = Speed(1, left), 0.0
    s.tick(now, True)
    assert s.eta() is None
    for k, sec in [(f"p{i}", 2.0) for i in range(30)] + [(f"g{i}", 40.0) for i in range(5)]:
        now += sec / 4                                         # 4 lectures de front
        s.tick(now, True)
        s.read(k, sec)
    vrai = (10 * 2.0 + 15 * 40.0) / 4
    assert s.eta() == pytest.approx(vrai, rel=0.15)
    assert (25 / 35) * now < vrai * 0.6                       # ancien calcul (fichiers restants / débit) : trop bas


def test_pause_et_veille_non_comptees():
    from server.services.ocr_speed import Speed
    s, now = Speed(1, {str(i): (".pdf", 500_000) for i in range(20)}), 0.0
    s.tick(now, True)
    for i in range(10):
        now += 5
        s.tick(now, True)
        s.read(str(i), 5.0)
    avant = s.eta()
    for _ in range(100):                                       # pause de 50 min
        now += 30
        s.tick(now, False)
    s.tick(now + 8 * 3600, True)                               # puis PC en veille une nuit
    assert avant == 50 and s.eta() <= avant * 1.7


def test_estimation_d_un_traitement_simule():
    """Dossiers variés, 4 lectures de front : après 10 % du travail, l'estimation reste à moins de 25 % de la réalité."""
    from server.services.ocr_speed import Speed
    rnd = random.Random(3)
    files = {}
    for i in range(600):
        pages = rnd.choice([1, 1, 1, 2, 3, 6, 12])
        files[str(i)] = (".pdf", pages * rnd.randint(200_000, 500_000), pages * rnd.uniform(1.2, 3.5))
    s = Speed(1, {k: v[:2] for k, v in files.items()})
    s.tick(0.0, True)
    end, t, busy = [], 0.0, [0.0] * 4
    for k, (_e, _s, sec) in files.items():
        j = busy.index(min(busy))
        busy[j] += sec
        end.append((busy[j], k, sec))
    total = max(busy)
    for t, k, sec in sorted(end):
        s.tick(t, True)
        s.read(k, sec)
        if 0.1 * total < t < 0.9 * total:
            assert s.eta() == pytest.approx(total - t, rel=0.25)


def test_mesures_remises_a_zero_et_doublon_compte_une_fois(unlocked, tmp_path, monkeypatch):
    from server.services import ocr_queue as Q
    st = unlocked
    _prepare(st, tmp_path, n=5)
    a, b = [d["id"] for d in st.db.q("SELECT id FROM document ORDER BY id LIMIT 2")]
    with st.db.tx() as c:                                      # même contenu dans deux dossiers
        c.execute("UPDATE document SET cache_key=(SELECT cache_key FROM document WHERE id=?) WHERE id=?", (a, b))
    st.ocr = _fake_runner(st, monkeypatch, delay=0.05)
    st.ocr.done_times = [time.time() - 900000, time.time() - 899000, time.time() - 898000]       # traitement d'il y a 10 jours
    jid = Q.create_job(st, "tout")
    st.ocr.start()
    assert _wait(st, jid, ("terminé",)) == "terminé"
    j = st.db.one("SELECT * FROM ocr_job WHERE id=?", (jid,))
    assert (j["files_done"], j["files_total"]) == (4, 4)
    assert st.ocr.speed.job_id == jid and min(st.ocr.done_times) > time.time() - 60


def test_nombre_de_lectures_change_sans_relancer(client):
    from server.services import ocr_queue as Q
    from server.state import get_state

    from .conftest import login_client
    hd = login_client(client)

    class Pool:
        closed = False

        def shutdown(self, **_k):
            self.closed = True
    r = get_state().ocr = Q.OcrRunner(get_state(), "/inexistant", workers=1)
    p = r._pool = Pool()
    assert client.put("/api/settings", json={"ocr_workers": 2}, headers=hd).status_code == 200
    assert r.workers == 2 and not p.closed                     # les lectures en cours ne sont pas coupées
    r._apply_resize()                                          # fait par la file dès qu'aucune lecture n'est en cours
    assert p.closed and r._pool is None
    get_state().ocr = None


def test_page_pdf_identique_sans_passer_par_un_png():
    import io

    import fitz
    from ocr_dossiers import reader
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (900, 1200), (240, 235, 220))
    ImageDraw.Draw(im).text((80, 90), "PIECE FICTIVE 2026", fill=(20, 20, 160))
    for mode, page_w in (("RGB", 595), ("L", 601), ("1", 433)):          # largeurs quelconques : lignes complétées ou non
        b = io.BytesIO()
        im.convert(mode).save(b, "PNG")
        d = fitz.open()
        p = d.new_page(width=page_w, height=842)
        p.insert_image(p.rect, stream=b.getvalue())
        for dpi in (150, 300):
            ref = Image.open(io.BytesIO(p.get_pixmap(dpi=dpi).tobytes("png")))
            new = reader._page_image(p, dpi)
            assert (ref.mode, ref.size, ref.tobytes()) == (new.mode, new.size, new.tobytes())
