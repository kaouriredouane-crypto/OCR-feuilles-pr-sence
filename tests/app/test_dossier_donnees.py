"""3.15 (D-123) : place occupée par l'application et déplacement du dossier des données sur un autre disque.

Le déplacement copie tout, vérifie, rouvre la base au nouvel endroit, puis efface l'ancienne copie. Un échec avant la
bascule laisse les données intactes à l'ancien endroit. Données fictives uniquement.
"""
import json
import os
import time

import pytest

from .conftest import login_client, make_si_xlsx, si_row

PW = "mot de passe fictif 123"


def _pdf(path, text="CONTRAT FICTIF"):
    import fitz
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), text)
    doc.save(str(path))
    doc.close()


def _dossier(st, tmp_path):
    from server.services import bundles as B
    from server.services import si_import as S
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Salma", "ZZ200001")]), "rb") as fh:
        S.commit(st.db, S.create_draft(st.db, "si.xlsx", fh.read()))
    src = tmp_path / "src"
    src.mkdir()
    _pdf(src / "FICTIF_Salma_contrat.pdf")
    _bid, th = B.start_import(st, str(src))
    th.join(60)
    return st.db.val("SELECT id FROM teacher WHERE nom='FICTIF'")


def _wait(client=None, timeout=60):
    from server.services import datadir
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get("/api/data-location/status").json() if client else datadir.status()
        if s["state"] in ("terminé", "erreur"):
            return s
        time.sleep(0.1)
    raise AssertionError("déplacement trop long")


@pytest.fixture(autouse=True)
def _status_reset():
    from server.services import datadir
    datadir.STATUS.clear()
    datadir.STATUS["state"] = "inactif"
    yield
    datadir.STATUS.clear()
    datadir.STATUS["state"] = "inactif"


def test_place_occupee_par_rubrique(unlocked, tmp_path):
    from server import paths
    from server.services import datadir, diagnostic
    _dossier(unlocked, tmp_path)
    os.makedirs(paths.sub("sauvegardes"), exist_ok=True)
    with open(os.path.join(paths.sub("sauvegardes"), "auto-fictive.bin"), "wb") as fh:
        fh.write(b"0" * 300_000)
    u = datadir.usage(unlocked.db)
    ids = {p["id"]: p["bytes"] for p in u["parts"]}
    assert ids["sauvegardes"] == 300_000
    assert ids["pieces"] > 0 and ids["data"] > 0
    assert u["total"] == sum(ids.values()) and not u["moved"]
    item = diagnostic._check_data_dir(unlocked)
    assert "L'application y occupe" in item["detail"] and "sauvegardes" in item["detail"]


def test_destinations_refusees(unlocked, tmp_path):
    from server import paths
    from server.services import datadir
    bad = {
        "": "Indiquez",
        "relatif/dossier": "chemin complet",
        str(paths.data_dir()): "déjà dans ce dossier",
        os.path.join(paths.data_dir(), "sous-dossier"): "ni le contenir",
        str(tmp_path / "OneDrive - Université" / "Donnees"): "synchronisé",
        os.path.join(paths.ROOT_DIR, "donnees"): "dossier du programme",
    }
    plein = tmp_path / "plein"
    plein.mkdir()
    (plein / "autre.txt").write_text("x")
    bad[str(plein)] = "pas vide"
    for target, msg in bad.items():
        with pytest.raises(ValueError, match=msg):
            datadir.check(target)
    ok = datadir.check(str(tmp_path / "D" / "ControleDossiers"))
    assert ok["needed"] > 0 and not os.path.exists(tmp_path / "D" / "ControleDossiers")


def test_deplacement_aller_retour(client, tmp_path):
    from server import paths
    from server.services import bundles as B
    from server.state import get_state
    hdr = login_client(client, PW)
    st = get_state()
    tid = _dossier(st, tmp_path)
    home = paths.home_dir()
    doc = B.teacher_documents(st.db, tid)[0]
    piece = B.read_piece(st, doc)
    n_before = st.db.val("SELECT COUNT(*) FROM teacher")
    with open(paths.home_sub("server.json"), "w") as fh:          # lu par le lanceur : ne bouge jamais
        fh.write("{}")

    os.makedirs(paths.sub("tmp"), exist_ok=True)                  # fichiers temporaires : effacés, jamais copiés
    dest = tmp_path / "D" / "ControleDossiers"
    r = client.post("/api/data-location/move", json={"target": str(dest)}, headers=hdr)
    assert r.status_code == 200, r.text
    s = _wait(client)
    assert s["state"] == "terminé", s
    assert paths.data_dir() == str(dest)
    assert json.load(open(os.path.join(home, paths.POINTER), encoding="utf-8"))["data_dir"] == str(dest)
    assert sorted(os.listdir(home)) == sorted(["server.json", paths.POINTER] +
                                              (["journaux"] if os.path.isdir(os.path.join(home, "journaux")) else []))
    assert not os.path.exists(os.path.join(home, "data")) and os.path.isfile(dest / "data" / "app.db")
    assert not os.path.exists(os.path.join(home, "tmp"))
    os.makedirs(os.path.join(home, "tmp"))                         # recréé par un autre outil : le retour reste possible
    # la session continue, la base et les pièces sont lisibles au nouvel endroit
    assert st.db.val("SELECT COUNT(*) FROM teacher") == n_before
    assert client.get(f"/api/teachers/{tid}", headers=hdr).status_code == 200
    assert B.read_piece(st, B.teacher_documents(st.db, tid)[0]) == piece
    loc = client.get("/api/data-location").json()
    assert loc["moved"] and loc["path"] == str(dest)

    r = client.post("/api/data-location/move", json={"target": home}, headers=hdr)
    assert r.status_code == 200, r.text
    assert _wait(client)["state"] == "terminé"
    assert paths.data_dir() == home and not os.path.exists(os.path.join(home, paths.POINTER))
    assert not os.path.exists(dest)
    assert st.db.val("SELECT COUNT(*) FROM teacher") == n_before
    # mot de passe toujours valable (trousseau déplacé avec les données)
    from server.state import reset_state
    reset_state()
    get_state().login(PW)


def test_echec_de_copie_rien_n_est_perdu(unlocked, tmp_path, monkeypatch):
    from server import paths
    from server.services import datadir
    _dossier(unlocked, tmp_path)
    src = paths.data_dir()
    n = unlocked.db.val("SELECT COUNT(*) FROM teacher")
    real = datadir._copy_tree

    def broken(a, b, names):
        real(a, b, names[:1])
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(datadir, "_copy_tree", broken)
    dest = tmp_path / "D" / "ControleDossiers"
    datadir.start_move(unlocked, str(dest))
    s = _wait()
    assert s["state"] == "erreur" and "ancien emplacement" in s["message"]
    assert paths.data_dir() == src and not os.path.exists(dest)
    assert not os.path.exists(os.path.join(paths.home_dir(), paths.POINTER))
    assert unlocked.db.val("SELECT COUNT(*) FROM teacher") == n


def test_pendant_le_deplacement_l_application_attend(client):
    from server.services import datadir
    hdr = login_client(client, PW)
    datadir.STATUS.update(state="copie", done=5, total=10, message="Copie des données…")
    r = client.get("/api/teachers", headers=hdr)
    assert r.status_code == 503 and r.json()["code"] == "moving"
    assert client.get("/api/data-location/status").json()["done"] == 5
    assert client.get("/api/health").status_code == 200


def test_refus_si_lecture_ocr_en_cours(unlocked, tmp_path):
    from server.services import datadir
    with unlocked.db.tx() as c:
        c.execute("INSERT INTO ocr_job(scope, state, created_at) VALUES ('tout','en cours','2026-12-17T10:00:00')")
    with pytest.raises(ValueError, match="lecture OCR est en cours"):
        datadir.start_move(unlocked, str(tmp_path / "D" / "ControleDossiers"))


def test_disque_introuvable_au_demarrage(data_dir, tmp_path):
    from server import paths, runner
    home = paths.home_dir()
    with open(os.path.join(home, paths.POINTER), "w", encoding="utf-8") as fh:
        json.dump({"data_dir": str(tmp_path / "Z" / "ControleDossiers")}, fh)
    paths.reset_cache()
    with pytest.raises(paths.DataDirMissing):
        paths.data_dir()
    assert runner.serve() is None
    log = open(os.path.join(home, "journaux", "app.log"), encoding="utf-8").read()
    assert "introuvable" in log and paths.POINTER in log
    os.remove(os.path.join(home, paths.POINTER))
    paths.reset_cache()


def test_reste_de_l_ancienne_copie_efface_au_demarrage(data_dir, tmp_path):
    from server import paths
    from server.services import datadir
    home = paths.home_dir()
    old = tmp_path / "ancien"
    (old / "pieces").mkdir(parents=True)
    (old / "pieces" / "x.bin").write_bytes(b"1")
    datadir._write_pointer(home, None, cleanup=str(old))
    datadir.finish_cleanup()
    assert not old.exists()
    assert not os.path.exists(os.path.join(home, paths.POINTER))


def test_journal_technique_suit_les_donnees(unlocked, tmp_path):
    import logging

    from server import paths
    from server.logs import setup_logging
    from server.services import datadir
    root = logging.getLogger()
    setup_logging()
    try:
        dest = tmp_path / "D" / "ControleDossiers"
        datadir.start_move(unlocked, str(dest))
        assert _wait()["state"] == "terminé"
        files = [h.baseFilename for h in root.handlers if getattr(h, "_cd", False)]
        assert files == [os.path.join(str(dest), "journaux", "app.log")]
        assert paths.data_dir() == str(dest)
    finally:
        datadir._close_log()
        datadir._LOG["had"] = False
