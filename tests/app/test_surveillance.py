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
