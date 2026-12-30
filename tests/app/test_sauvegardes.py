"""Sauvegardes (D-017) : automatiques si changement, rétention, restauration ; sauvegarde complète .cdsave
restaurable avec le mot de passe ou le code de secours, y compris sur un autre PC. Données fictives."""
import datetime as dt
import os
import time

import pytest

PW = "mot de passe fictif 123"


def test_sauvegarde_automatique_seulement_si_changement(unlocked):
    """Fil automatique (intervalle réduit à 1 s pour le test) : rien sans modification, une copie après."""
    from server.services import backups as BK
    st = unlocked
    st.db.changes = 0
    r = BK.BackupRunner(st, interval_s=1)
    r.start()
    try:
        time.sleep(2.5)
        assert BK.list_auto(st.db) == []                       # aucune modification : aucune sauvegarde
        st.db.set_setting("essai", 1)
        for _ in range(50):
            if BK.list_auto(st.db):
                break
            time.sleep(0.1)
        assert len(BK.list_auto(st.db)) == 1 and st.db.changes == 0
        time.sleep(2.2)
        assert len(BK.list_auto(st.db)) == 1                   # pas de nouvelle modification : pas de nouvelle copie
    finally:
        r.stop()


def test_sauvegarde_auto_reelle_chiffree_et_compteur_remis_a_zero(unlocked):
    from server.services import backups as BK
    st = unlocked
    st.db.set_setting("essai", "VALEUR-FICTIVE-SAUVEGARDE")
    p = BK.make_auto(st)
    assert os.path.exists(p) and st.db.changes == 0
    raw = open(p, "rb").read()
    assert b"VALEUR-FICTIVE-SAUVEGARDE" not in raw and b"SQLite format" not in raw
    assert BK.list_auto(st.db)[0]["name"] == os.path.basename(p)


def test_une_seule_sauvegarde_ordinaire_et_la_derniere_de_chaque_etape():
    """3.40.2 (D-160, demande de l'utilisateur du 29/12/2026) : chaque sauvegarde automatique remplace la précédente.
    Avant : 48 dernières + 1 par heure, jour et semaine (jusqu'à ~120 copies), et les copies « avant-maj-3.x » jamais
    effacées. Restent la dernière ordinaire et la dernière de chaque étape de moins de 6 mois."""
    from server.services import backups as BK
    now = dt.datetime(2026, 12, 29, 12, 0)
    names = [(now - dt.timedelta(hours=h)).strftime("%Y-%m-%d_%Hh%Mm%S") + ".cdb" for h in range(24 * 200)]
    etapes = ["2026-12-28_14h39m00_avant-maj-3.40.0.cdb", "2026-12-29_11h55m00_avant-maj-3.40.1.cdb",
              "2026-12-20_10h00m00_avant-restauration.cdb", "2026-12-27_09h00m00_manuelle.cdb",
              "2026-12-29_10h00m00_remplacement.cdb", "2026-03-01_10h00m00_avant-cloture-2024-2025.cdb"]
    keep = BK.retention_keep(names + etapes, now)
    assert keep == {names[0], "2026-12-29_11h55m00_avant-maj-3.40.1.cdb", "2026-12-20_10h00m00_avant-restauration.cdb",
                    "2026-12-27_09h00m00_manuelle.cdb"}     # avant clôture de plus de 6 mois : effacée (D-136)
    assert BK.family("2026-12-29_11h55m00_avant-maj-3.40.1.cdb") == "avant-maj" and BK._when(etapes[0])
    # « remplacement » est une sauvegarde ordinaire : plus récente, c'est elle qui reste
    assert BK.retention_keep([names[5], etapes[4]], now) == {etapes[4]}


def test_restauration_d_une_sauvegarde_automatique(unlocked):
    from server.services import backups as BK
    st = unlocked
    st.db.set_setting("valeur", "avant")
    name = os.path.basename(BK.make_auto(st))
    st.db.set_setting("valeur", "après")
    BK.restore_auto(st, name)
    assert st.db is None                                        # reconnexion demandée
    st.login(PW)
    assert st.db.get_setting("valeur") == "avant"
    assert any(b["tag"] == "avant restauration" for b in BK.list_auto(st.db))   # état précédent sauvegardé


def test_sauvegarde_complete_restauree_sur_un_autre_pc_avec_le_code_de_secours(data_dir, tmp_path, monkeypatch):
    from server import state as S
    from server.services import backups as BK
    from server.services import bundles as B
    st = S.get_state()
    code = st.setup(PW)
    st.db.set_setting("marqueur", "PC-1")
    d = tmp_path / "src"
    d.mkdir()
    (d / "FICTIF_Youssef.docx").write_bytes(b"piece fictive")
    _bid, th = B.start_import(st, str(d))
    th.join(30)
    out = str(tmp_path / "s.cdsave")
    m = BK.export_full(st, out, with_pieces=True)
    assert m["with_pieces"] and m["documents"] == 1
    # « autre PC » : dossier de données vide, nouvelle installation avec un autre mot de passe
    monkeypatch.setenv("CD_DATA_DIR", str(tmp_path / "pc2"))
    S.reset_state()
    st2 = S.get_state()
    st2.setup("autre mot de passe 2")
    with pytest.raises(ValueError, match="incorrect"):
        BK.restore_full(st2, out, "mauvais secret !!")
    assert st2.db.get_setting("marqueur") is None               # rien n'a changé
    BK.restore_full(st2, out, code)                              # code de secours valable à la date de la sauvegarde
    st2.login(PW)                                               # le mot de passe de la sauvegarde
    assert st2.db.get_setting("marqueur") == "PC-1"
    doc = st2.db.one("SELECT * FROM document")
    assert B.read_piece(st2, doc) == b"piece fictive"           # pièces restaurées et lisibles
    S.reset_state()


def test_fichier_qui_n_est_pas_une_sauvegarde(unlocked, tmp_path):
    from server.services import backups as BK
    p = tmp_path / "x.cdsave"
    p.write_bytes(b"pas un zip")
    with pytest.raises(ValueError, match=".cdsave"):
        BK.inspect(str(p))


def test_api_sauvegardes(client):
    from .conftest import login_client
    h = login_client(client)
    assert client.post("/api/backups/now", headers=h).status_code == 200
    lst = client.get("/api/backups").json()
    assert lst["auto"] and lst["interval_minutes"] == 3                # 3 minutes depuis la v3.4.1 (demande du 27/11/2026)
    r = client.post("/api/backups/export", json={"with_pieces": False}, headers=h)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    time.sleep(0.2)


def test_intervalle_3_minutes_et_ecrasement(unlocked):
    """v3.4.1 : sauvegarde automatique toutes les 3 minutes (si changement). 3.40.2 (D-160) : chaque nouvelle remplace la
    précédente, qui n'est effacée qu'une fois la nouvelle écrite en entier."""
    import time

    from server.services import backups as BK
    assert BK.DEFAULT_INTERVAL == 180 and BK.BackupRunner(unlocked).interval == 180
    first = BK.make_auto(unlocked)
    time.sleep(1.1)
    unlocked.db.set_setting("essai", 1)
    second = BK.make_auto(unlocked)
    assert first != second and not os.path.exists(first) and os.path.exists(second)
    assert [b["name"] for b in BK.list_auto(unlocked.db)] == [os.path.basename(second)]


def test_anciennes_sauvegardes_nettoyees_au_demarrage(unlocked):
    """3.40.2 (D-160) : après la mise à jour, les copies en trop sont effacées dès le démarrage, sans attendre la prochaine
    sauvegarde ; un fichier temporaire d'une écriture interrompue depuis plus d'une heure aussi."""
    import time

    from server.services import backups as BK
    d = BK.backup_dir(unlocked.db)
    now = dt.datetime.now()
    old = [(now - dt.timedelta(minutes=3 * i)).strftime("%Y-%m-%d_%Hh%Mm%S") + ".cdb" for i in range(1, 60)]
    for n in old + ["2026-12-28_14h39m00_avant-maj-3.40.0.cdb", "2026-12-29_11h55m00_avant-maj-3.40.1.cdb"]:
        with open(os.path.join(d, n), "wb") as fh:
            fh.write(b"x")
    tmp = os.path.join(d, old[-1] + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(b"x")
    os.utime(tmp, (time.time() - 7200, time.time() - 7200))
    BK.BackupRunner(unlocked).cleanup()
    left = sorted(n for n in os.listdir(d) if ".cdb" in n)
    assert left == ["2026-12-29_11h55m00_avant-maj-3.40.1.cdb", old[0]]
    assert {b["tag"] for b in BK.list_auto(unlocked.db)} == {"", "avant mise à jour"}


def test_export_complet_en_arriere_plan_avec_pieces(client, monkeypatch):
    """3.5.2 : la sauvegarde complète est préparée en arrière-plan dans le dossier des sauvegardes (progression),
    puis téléchargée en flux (GET) ; l'espace disque est vérifié avant de commencer."""
    import io
    import zipfile

    from server.services import backups as BK
    from server.services import reclass as RC
    from server.state import get_state

    from .conftest import login_client
    h = login_client(client)
    st = get_state()
    with st.db.tx() as c:
        tid = c.execute("INSERT INTO teacher(nom, prenom, status, origin) VALUES ('FICTIF','Export','actif','manuel')").lastrowid
    for i in range(3):
        RC.add_document(st, tid, f"piece{i}.pdf", b"%PDF fictif " + bytes([65 + i]) * 5000, "auto")
    tok = client.post("/api/backups/export/start", json={"with_pieces": True}, headers=h).json()["token"]
    for _ in range(100):
        j = client.get(f"/api/backups/export/{tok}").json()
        if j["state"] != "en cours":
            break
        time.sleep(0.1)
    assert j["state"] == "terminé" and j["total"] == 3 and j["done"] == 3, j
    assert os.path.dirname(j["path"]) == BK.backup_dir(st.db) and os.path.exists(j["path"])
    r = client.get(f"/api/backups/export/{tok}/file")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert "manifest.json" in z.namelist() and len([n for n in z.namelist() if n.startswith("pieces/")]) == 3
    assert BK.inspect(j["path"])["with_pieces"] is True
    # espace disque insuffisant : refus clair, rien n'est écrit
    import shutil
    monkeypatch.setattr(shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(100, 100, 10))
    r = client.post("/api/backups/export/start", json={"with_pieces": True}, headers=h)
    assert r.status_code == 400 and "Espace disque insuffisant" in r.json()["detail"]


def test_dossier_synchronise_ecriture_d_un_coup_et_aucun_reste(unlocked, tmp_path, monkeypatch):
    """3.40.2 (D-160) : dossier des sauvegardes hors du dossier local (OneDrive…) : la copie est écrite sur le PC puis
    posée d'un coup. Si la pose échoue (fichier tenu par la synchronisation), rien ne reste et la précédente est intacte.
    Les restes d'écritures coupées par une version précédente (.cdb.tmp, -journal, .part) sont effacés."""
    from server.services import backups as BK
    cloud = tmp_path / "OneDrive - Exemple" / "Sauvegardes"
    cloud.mkdir(parents=True)
    unlocked.db.set_setting("backup_dir", str(cloud))
    first = BK.make_auto(unlocked)
    assert os.listdir(cloud) == [os.path.basename(first)]
    old = (dt.datetime.now() - dt.timedelta(days=3)).strftime("%Y-%m-%d_%Hh%Mm%S") + ".cdb"
    for suffix in (".tmp", ".tmp-journal", ".part"):
        p = cloud / (old + suffix)
        p.write_bytes(b"x")
        os.utime(p, (0, 0))

    def locked(src, dest, tries=6):
        raise PermissionError("fichier tenu par la synchronisation")
    real = BK._replace
    monkeypatch.setattr(BK, "_replace", locked)
    import time
    time.sleep(1.1)
    unlocked.db.set_setting("essai", 2)
    try:
        BK.make_auto(unlocked)
        raise AssertionError("la pose aurait dû échouer")
    except PermissionError:
        pass
    assert sorted(n for n in os.listdir(cloud) if not n.startswith(old)) == [os.path.basename(first)]
    staged = os.path.dirname(BK.paths.home_sub("sauvegarde_en_cours", "x"))
    assert not [n for n in os.listdir(staged) if n.endswith((".tmp", ".tmp-journal"))]
    monkeypatch.setattr(BK, "_replace", real)
    BK.BackupRunner(unlocked).cleanup()
    assert os.listdir(cloud) == [os.path.basename(first)]


def test_modification_pendant_la_copie_comptee_pour_la_suivante(unlocked, monkeypatch):
    """3.40.3 : une modification faite pendant l'écriture de la copie (base de plusieurs centaines de Mo) remettait le
    compteur à zéro avec la copie : la sauvegarde suivante était sautée jusqu'à la modification d'après."""
    from server.services import backups
    st = unlocked
    real = backups._backup_to

    def slow(state, dest):
        state.db.changes += 1                       # modification arrivée pendant la copie
        return real(state, dest)
    monkeypatch.setattr(backups, "_backup_to", slow)
    st.db.changes = 3
    backups.make_auto(st)
    assert st.db.changes == 1
