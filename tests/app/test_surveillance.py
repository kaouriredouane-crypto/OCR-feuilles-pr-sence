"""3.19 (D-128) : surveillance du dossier Drive synchronisé et des nouveaux ZIP de « Téléchargements ».
La vérification ne lit que noms, tailles et dates ; rien n'est importé sans « Importer et lire »."""
import os
import time
import zipfile

import pytest

from .conftest import CONTRATS, make_zip
from .test_bundles_ocr_export import ZIP_ENTRIES, _setup


def _copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(src, "rb") as a, open(dst, "wb") as b:      # pas de shutil.copy2 (Wine)
        b.write(a.read())


def _folder(tmp_path, entries, prefix=""):
    root = tmp_path / "drive"
    for rel, src in entries.items():
        _copy(os.path.join(CONTRATS, src), str(root / prefix / rel))
    return str(root)


def _wait_import(st, bid):
    for _ in range(600):
        b = st.db.one("SELECT * FROM source_bundle WHERE id=?", (bid,))
        if b["state"] != "en cours":
            break
        time.sleep(0.2)
    for t in __import__("threading").enumerate():         # suite de l'import (lecture) terminée
        if t.name == f"bundle-{bid}":
            t.join(60)
    b = st.db.one("SELECT * FROM source_bundle WHERE id=?", (bid,))
    assert b["state"] == "terminé", b["error"]
    return b


def _actifs(db):
    return sorted(r["rel_path"] for r in db.q("SELECT rel_path FROM document WHERE replaced_by IS NULL"))


def test_dossier_identique_rien_a_signaler_puis_changements(unlocked, tmp_path):
    from server.services import watch as W
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    folder = _folder(tmp_path, ZIP_ENTRIES)
    W.save_settings(db, {"folder": folder, "downloads": False})
    r = W.scan(db)["folder"]
    assert r["ok"] and r["n_files"] == 8 and (r["n_new"], r["n_modified"], r["n_removed"]) == (0, 0, 0)
    time.sleep(1.1)
    _copy(os.path.join(CONTRATS, "Contrat_ESSAI_Omar_ar.pdf"), os.path.join(folder, "Nouveaux", "Contrat_ESSAI_Omar_ar.pdf"))
    with open(os.path.join(folder, "Contrat_EXEMPLE_Salma_inst.pdf"), "ab") as fh:
        fh.write(b"\n% version modifiee\n")                   # même chemin, contenu changé
    os.remove(os.path.join(folder, "Contrat_MODELE_Hind_vac_black.pdf"))
    r = W.scan(db)["folder"]
    assert r["new"] == ["Nouveaux/Contrat_ESSAI_Omar_ar.pdf"]
    assert r["modified"] == ["Contrat_EXEMPLE_Salma_inst.pdf"]
    assert r["removed"] == ["Contrat_MODELE_Hind_vac_black.pdf"]
    assert W.pending(W.scan(db)) == 3
    assert len(_actifs(db)) == 8                                   # rien n'est importé sans clic


def test_importer_et_lire_puis_plus_rien(unlocked, tmp_path, monkeypatch):
    from server.services import watch as W
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    folder = _folder(tmp_path, ZIP_ENTRIES)
    W.save_settings(db, {"folder": folder, "downloads": False})
    time.sleep(1.1)
    with open(os.path.join(folder, "Contrat_EXEMPLE_Salma_inst.pdf"), "ab") as fh:
        fh.write(b"\n% version modifiee\n")
    os.utime(os.path.join(folder, "Contrat_ESSAI_Omar_ar.pdf"))   # date changée, contenu identique
    os.remove(os.path.join(folder, "Contrat_MODELE_Hind_vac_black.pdf"))
    r = W.scan(db)["folder"]
    assert sorted(r["modified"]) == ["Contrat_ESSAI_Omar_ar.pdf", "Contrat_EXEMPLE_Salma_inst.pdf"]
    st.watch = W.WatchRunner(st)
    from ocr_dossiers import engine
    lus = []
    real = engine.Source.read
    monkeypatch.setattr(engine.Source, "read", lambda self, k: (lus.append(os.path.basename(k)), real(self, k))[1])
    bid = W.import_and_read(st, "folder")
    b = _wait_import(st, bid)
    assert sorted(lus) == ["Contrat_ESSAI_Omar_ar.pdf", "Contrat_EXEMPLE_Salma_inst.pdf"]   # les autres ne sont pas relus
    assert b["n_files"] == 7
    assert b["n_new_files"] == 1 and b["n_absent"] == 1              # nouvelle version ; absent signalé (D-119)
    assert len(_actifs(db)) == 8                                      # pas de doublon
    assert db.val("SELECT absent_since FROM document WHERE rel_path='Contrat_MODELE_Hind_vac_black.pdf'")
    note = st.watch.last_import
    assert note["bundle_id"] == bid and note["teachers"] == 1        # seul le dossier de Salma est relu
    job = db.one("SELECT * FROM ocr_job WHERE id=?", (note["job_id"],))
    assert job["scope"] == "sélection" and job["total"] == 1
    r = W.scan(db)["folder"]
    assert (r["n_new"], r["n_modified"], r["n_removed"]) == (0, 0, 0)   # la date seule ne revient plus
    with pytest.raises(ValueError, match="Rien de nouveau"):
        W.import_and_read(st, "folder")


def test_prefixe_du_zip_reconnu(unlocked, tmp_path):
    """Imports précédents par un ZIP qui contenait le dossier « Pièces vacataires/… » : le dossier synchronisé donne
    les mêmes chemins sans ce préfixe — rien de nouveau, et l'import garde les mêmes chemins (pas de doublon)."""
    from server.services import bundles as B
    from server.services import watch as W
    st = unlocked
    from server.services import si_import as S

    from .conftest import make_si_xlsx, si_row
    from .test_bundles_ocr_export import TEACHERS
    p = make_si_xlsx(tmp_path / "si.xlsx", [si_row(n, p_, c) for n, p_, c in TEACHERS])
    with open(p, "rb") as fh:
        S.commit(st.db, S.create_draft(st.db, "si.xlsx", fh.read()))
    z = make_zip(tmp_path / "Drive.zip", {"Pièces vacataires/" + k: os.path.join(CONTRATS, v) for k, v in ZIP_ENTRIES.items()})
    _bid, th = B.start_import(st, z)
    th.join(120)
    folder = _folder(tmp_path, ZIP_ENTRIES)
    W.save_settings(st.db, {"folder": folder, "downloads": False})
    r = W.scan(st.db)["folder"]
    assert r["prefix"] == "Pièces vacataires/" and (r["n_new"], r["n_modified"], r["n_removed"]) == (0, 0, 0)
    _copy(os.path.join(CONTRATS, "Contrat_ESSAI_Omar_ar.pdf"), os.path.join(folder, "Omar", "CIN.pdf"))
    assert W.scan(st.db)["folder"]["new"] == ["Omar/CIN.pdf"]
    bid = W.import_and_read(st, "folder")
    _wait_import(st, bid)
    act = _actifs(st.db)
    assert "Pièces vacataires/Omar/CIN.pdf" in act and len(act) == 9 and all(a.startswith("Pièces vacataires/") for a in act)


def test_nouveaux_zip_dans_telechargements(unlocked, tmp_path, monkeypatch):
    from server import paths
    from server.services import watch as W
    st = unlocked
    db = st.db
    dl = tmp_path / "Téléchargements"
    dl.mkdir()
    monkeypatch.setattr(paths, "downloads_dir", lambda: str(dl))
    old = make_zip(dl / "ancien.zip", {"a.pdf": os.path.join(CONTRATS, "Contrat_ESSAI_Omar_ar.pdf")})
    os.utime(old, (time.time() - 7200, time.time() - 7200))         # déjà là avant l'activation : ignoré
    W.save_settings(db, {"downloads": True})
    s = W.settings(db)
    s["zips_since"] = W._iso(time.time() - 3600)
    db.set_setting(W.KEY, s)
    z = make_zip(dl / "Pièces Drive.zip", {"a.pdf": os.path.join(CONTRATS, "Contrat_ESSAI_Omar_ar.pdf")})
    os.utime(z, (time.time() - 60, time.time() - 60))
    with zipfile.ZipFile(dl / "en_cours.zip", "w") as zz:            # téléchargement en cours (très récent)
        zz.writestr("x.pdf", b"%PDF-1.4")
    zs = W.scan(db)["zips"]
    assert [x["name"] for x in zs] == ["Pièces Drive.zip"]
    W.ignore_zip(db, zs[0]["name"], zs[0]["size"])
    assert W.scan(db)["zips"] == []
    with pytest.raises(ValueError, match="plus proposé"):
        W.import_and_read(st, "zip", zs[0]["path"])


def test_dossier_refuse_et_api(client, data_dir, tmp_path):
    from server import paths

    from .conftest import login_client
    h = login_client(client)
    r = client.put("/api/watch/settings", headers=h, json={"folder": paths.data_dir()})
    assert r.status_code == 400 and "pas celui de l'application" in r.json()["detail"]
    r = client.put("/api/watch/settings", headers=h, json={"folder": str(tmp_path / "absent")})
    assert r.status_code == 400 and "introuvable" in r.json()["detail"]
    (tmp_path / "drive").mkdir()
    r = client.put("/api/watch/settings", headers=h, json={"folder": str(tmp_path / "drive"), "interval": 15,
                                                            "downloads": False})
    assert r.status_code == 200
    j = r.json()
    assert j["settings"]["folder"].endswith("drive") and j["result"]["folder"]["ok"] and j["pending"] == 0
    assert client.put("/api/watch/settings", headers=h, json={"interval": 2}).status_code == 400
    assert client.get("/api/watch").json()["settings"]["interval"] == 15


def test_dossier_recopie_apres_import_pas_signale(unlocked, tmp_path):
    """Dossier synchronisé (ou recopié) après l'import : dates récentes, contenu identique — rien à signaler."""
    from server.services import watch as W
    st = unlocked
    _setup(st, tmp_path)
    time.sleep(1.1)
    folder = _folder(tmp_path, ZIP_ENTRIES)                    # fichiers datés d'après l'import
    W.save_settings(st.db, {"folder": folder, "downloads": False})
    r = W.scan(st.db)["folder"]
    assert (r["n_new"], r["n_modified"], r["n_removed"]) == (0, 0, 0)


# ---- 3.28.2 (D-139) : date du fichier et arrivée sur ce PC
def _dates_folder(st, tmp_path, monkeypatch, created):
    """Dossier surveillé à jour ; `created` = {nom de fichier : date de création « Windows » simulée}."""
    from server.services import watch as W
    _setup(st, tmp_path)
    folder = _folder(tmp_path, ZIP_ENTRIES)
    real = W._listing
    monkeypatch.setattr(W, "_listing", lambda f: {n: (v[0], v[1], created.get(os.path.basename(n)))
                                                  for n, v in real(f).items()})
    W.save_settings(st.db, {"folder": folder, "downloads": False})
    return W, folder


def test_dates_des_nouveaux_fichiers_gardees_a_l_import(unlocked, tmp_path, monkeypatch):
    from server.db import now_iso
    st, created = unlocked, {}
    W, folder = _dates_folder(st, tmp_path, monkeypatch, created)
    db = st.db
    st.watch = W.WatchRunner(st)
    st.watch.check_now()
    rel = "FICTIF Youssef/Depot_FICTIF_Youssef.pdf"
    full = os.path.join(folder, *rel.split("/"))
    _copy(os.path.join(CONTRATS, "Contrat_FICTIF_Youssef_both_NB.pdf"), full)
    os.utime(full, (1_700_000_000, 1_700_000_000))               # fichier préparé bien avant le dépôt
    created["Depot_FICTIF_Youssef.pdf"] = arrivee = now_iso()
    f = st.watch.check_now()["folder"]
    assert f["new"] == [rel]
    assert f["dates"][rel] == {"file_date": "2023-11-14T22:13:20+00:00", "arrived_at": arrivee, "exact": True}
    bid = W.import_and_read(st, "folder")
    _wait_import(st, bid)
    d = db.one("SELECT file_date, arrived_at FROM document WHERE rel_path=?", (rel,))
    assert d == {"file_date": "2023-11-14T22:13:20+00:00", "arrived_at": arrivee}
    from server.services import import_report as IR
    rep = IR.report(db, bid)
    p = rep["teachers"][0]["pieces"][0]
    assert (p["file_date"], p["arrived_at"]) == (d["file_date"], d["arrived_at"])
    from openpyxl import load_workbook
    out = str(tmp_path / "cr.xlsx")
    IR.to_xlsx(rep, out)
    txt = " ".join(str(c.value) for r in load_workbook(out).worksheets[0].iter_rows() for c in r if c.value)
    assert "fichier du " in txt and "arrivé sur ce PC le " in txt
    assert st.watch.check_now()["folder"]["n_new"] == 0
    assert db.get_setting(W.KEY_SEEN)["files"] == {}             # mémoire vidée après l'import


def test_date_de_creation_d_origine_non_retenue(unlocked, tmp_path, monkeypatch):
    """La synchronisation a recopié une date de création ancienne : heure de la vérification, qui ne bouge plus."""
    st, created = unlocked, {"Ancien.pdf": "2020-01-01T00:00:00+00:00"}
    W, folder = _dates_folder(st, tmp_path, monkeypatch, created)
    r0 = W.scan(st.db)
    _copy(os.path.join(CONTRATS, "Contrat_FICTIF_Youssef_both_NB.pdf"), os.path.join(folder, "Ancien.pdf"))
    r1 = W.scan(st.db, r0)
    d1 = r1["folder"]["dates"]["Ancien.pdf"]
    assert d1["exact"] is False and d1["arrived_at"] >= r0["checked_at"]
    time.sleep(1.1)
    n = st.db.changes
    assert W.scan(st.db, r1)["folder"]["dates"]["Ancien.pdf"] == d1
    assert st.db.changes == n                                    # rien d'écrit : pas de sauvegarde inutile


def test_arrivee_non_connue_a_la_premiere_verification(unlocked, tmp_path, monkeypatch):
    st = unlocked
    W, folder = _dates_folder(st, tmp_path, monkeypatch, {"Deja_la.pdf": "2020-01-01T00:00:00+00:00"})
    _copy(os.path.join(CONTRATS, "Contrat_FICTIF_Youssef_both_NB.pdf"), os.path.join(folder, "Deja_la.pdf"))
    d = W.scan(st.db)["folder"]["dates"]["Deja_la.pdf"]
    assert d["arrived_at"] is None and d["file_date"]


def test_plus_recents_d_abord(unlocked, tmp_path, monkeypatch):
    st, created = unlocked, {}
    W, folder = _dates_folder(st, tmp_path, monkeypatch, created)
    W.scan(st.db)
    for nom, jour in (("A.pdf", "2999-01-01"), ("B.pdf", "2999-01-03"), ("C.pdf", "2999-01-02")):
        _copy(os.path.join(CONTRATS, "Contrat_FICTIF_Youssef_both_NB.pdf"), os.path.join(folder, nom))
        created[nom] = jour + "T08:00:00+00:00"
    monkeypatch.setattr(W, "now_iso", lambda: "2999-02-01T00:00:00+00:00")
    assert W.scan(st.db)["folder"]["new"] == ["B.pdf", "C.pdf", "A.pdf"]


def test_dates_import_zip_et_dossier_du_navigateur(unlocked, tmp_path):
    from server.services import bundles as B
    st = unlocked
    _setup(st, tmp_path)
    src = os.path.join(CONTRATS, "Contrat_FICTIF_Youssef_both_NB.pdf")
    z = str(tmp_path / "daté.zip")
    with open(src, "rb") as fh, zipfile.ZipFile(z, "w") as zf:
        data = fh.read()
        zf.writestr(zipfile.ZipInfo("Z/date.pdf", (2026, 12, 1, 10, 30, 0)), data)
        zf.writestr(zipfile.ZipInfo("Z/sans_date.pdf"), data + b"\n%")
    B.start_import(st, z)[1].join(120)
    d = st.db.one("SELECT file_date, arrived_at FROM document WHERE rel_path='Z/date.pdf'")
    import datetime as dt
    assert dt.datetime.fromisoformat(d["file_date"]).timestamp() == dt.datetime(2026, 12, 1, 10, 30).timestamp()
    assert d["arrived_at"] is None
    assert st.db.val("SELECT file_date FROM document WHERE rel_path='Z/sans_date.pdf'") is None
    envoi = tmp_path / "envoi"
    envoi.mkdir()
    (envoi / "copie.pdf").write_bytes(data + b"\n%%")
    B.start_import(st, str(envoi), delete_after=True)[1].join(120)
    assert st.db.one("SELECT file_date FROM document WHERE rel_path='copie.pdf'") == {"file_date": None}


def test_liste_refaite_avant_d_etre_reaffichee(client, tmp_path, monkeypatch):
    """3.30 (D-142) : pendant l'import et la nouvelle vérification, l'ancienne liste n'est plus proposée ; aucun doublon."""
    import threading

    from server.services import watch as W
    from server.state import get_state

    from .conftest import login_client
    hd = login_client(client)
    st = get_state()
    _setup(st, tmp_path)
    folder = _folder(tmp_path, ZIP_ENTRIES)
    W.save_settings(st.db, {"folder": folder, "downloads": False})
    client.get("/api/watch")
    _copy(os.path.join(CONTRATS, "Contrat_ESSAI_Omar_ar.pdf"), os.path.join(folder, "Nouveaux", "Contrat_ESSAI_Omar_ar.pdf"))
    assert client.post("/api/watch/check", headers=hd).json()["pending"] == 1
    porte, real = threading.Event(), W.scan
    monkeypatch.setattr(W, "scan", lambda *a: (porte.wait(60), real(*a))[1])      # dossier lent à revérifier
    bid = client.post("/api/watch/import", json={"what": "folder"}, headers=hd).json()["id"]
    for _ in range(300):
        if st.db.val("SELECT state FROM source_bundle WHERE id=?", (bid,)) == "terminé":
            break
        time.sleep(0.1)
    time.sleep(0.3)
    w = client.get("/api/watch").json()                                          # import fini, vérification pas encore
    assert w["updating"] and w["pending"] == 0
    r = client.post("/api/watch/import", json={"what": "folder"}, headers=hd)
    assert r.status_code == 400 and "déjà en cours" in r.json()["detail"]
    porte.set()
    _wait_import(st, bid)
    w = client.get("/api/watch").json()
    assert not w["updating"] and w["pending"] == 0 and w["result"]["folder"]["n_new"] == 0
    assert w["last_import"]["bundle_id"] == bid
    n = len(_actifs(st.db))
    r = client.post("/api/watch/import", json={"what": "folder"}, headers=hd)      # second clic : refusé, rien en double
    assert r.status_code == 400 and "Rien de nouveau" in r.json()["detail"] and len(_actifs(st.db)) == n
