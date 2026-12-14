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


def test_retention_48_puis_1_par_jour_puis_1_par_semaine():
    from server.services import backups as BK
    now = dt.datetime(2026, 11, 26, 12, 0)
    names = []
    for h in range(24 * 200):                                  # une sauvegarde par heure pendant 200 jours
        w = now - dt.timedelta(hours=h)
        names.append(w.strftime("%Y-%m-%d_%Hh%Mm%S") + ".cdb")
    keep = BK.retention_keep(names, now)
    assert set(names[:48]) <= keep                              # les 48 dernières
    days = {BK._when(n).date() for n in keep}
    assert all((now.date() - dt.timedelta(days=d)) in days for d in range(31))      # une par jour sur 30 jours
    old = [BK._when(n) for n in keep if (now - BK._when(n)).days > 31]
    assert old and all((now - w).days <= 183 for w in old)       # au-delà : une par semaine, 6 mois maximum
    assert len({w.isocalendar()[:2] for w in old}) == len(old)
    assert len(keep) < 48 + 31 + 27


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


def test_intervalle_3_minutes_et_palier_horaire(unlocked):
    """v3.4.1 : sauvegarde automatique toutes les 3 minutes (si changement). La rétention garde aussi une sauvegarde par
    heure sur 24 heures : une journée entière de points de retour, malgré l'intervalle court."""
    from server.services import backups as BK
    assert BK.DEFAULT_INTERVAL == 180 and BK.BackupRunner(unlocked).interval == 180
    now = dt.datetime(2026, 11, 27, 12, 0)
    names = [(now - dt.timedelta(minutes=3 * i)).strftime("%Y-%m-%d_%Hh%Mm%S") + ".cdb" for i in range(20 * 24 * 3)]
    keep = BK.retention_keep(names, now)                         # 3 jours de sauvegardes toutes les 3 minutes
    assert set(names[:48]) <= keep                               # les 48 dernières (2 h 24)
    hours = {BK._when(n).replace(minute=0, second=0) for n in keep if now - BK._when(n) <= dt.timedelta(hours=24)}
    assert len(hours) >= 24                                       # au moins une par heure sur 24 heures
    assert {BK._when(n).date() for n in keep} >= {now.date() - dt.timedelta(days=d) for d in range(3)}
    assert len(keep) <= 48 + 25 + 3                               # pas d'accumulation : ~75 fichiers au plus ici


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
