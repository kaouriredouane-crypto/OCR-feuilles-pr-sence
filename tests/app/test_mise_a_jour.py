"""3.21 (D-130) : mise à jour en un clic — vérification du ZIP (structure, version, empreintes), préparation à côté du
programme, sauvegarde, lancement de l'installeur, message après redémarrage, nettoyage, exclusion de la surveillance.
L'échange des dossiers et le retour arrière (lanceur Go) sont vérifiés sous Wine et sur Windows (CI)."""
import json
import os
import sys
import time
import zipfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "build", "ci"))
import manifeste  # noqa: E402


def _pkg(tmp_path, version, extra=None, name="src"):
    pkg = tmp_path / name / "ControleDossiers"
    files = {"ControleDossiers.exe": b"MZ lanceur fictif", "app/main.py": b"print('ok')\n",
             "app/server/paths.py": f'VERSION = "{version}"\n'.encode(), "runtime/python.txt": b"x" * 5000}
    files.update(extra or {})
    for rel, data in files.items():
        p = pkg / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    manifeste.write(str(pkg), version)
    return pkg


def _zip(tmp_path, version, name=None, **kw):
    pkg = _pkg(tmp_path, version, name=f"src-{version}-{os.urandom(3).hex()}", **kw)
    out = tmp_path / (name or f"ControleDossiers-{version}.zip")
    manifeste.zip_dir(str(pkg), str(out))
    return str(out), pkg


def test_verification_du_zip(tmp_path):
    from server.services import update as U
    z, _ = _zip(tmp_path, "9.0.0")
    m = U.check_structure(z, current="3.21.0")
    assert m["version"] == "9.0.0" and m["root"] == "ControleDossiers" and m["total"] > 5000
    with pytest.raises(ValueError, match="déjà installée"):
        U.check_structure(z, current="9.0.0")
    with pytest.raises(ValueError, match="plus ancienne"):
        U.check_structure(z, current="9.1.0")
    assert U.vtuple("3.21.0") < U.vtuple("3.21.1") < U.vtuple("3.22.0") and U.vtuple("2.3.0-phase3") == (2, 3, 0)

    # fichier en trop (absent du manifeste) → refusé
    bad = tmp_path / "trop.zip"
    with zipfile.ZipFile(z) as src, zipfile.ZipFile(bad, "w") as dst:
        for zi in src.infolist():
            dst.writestr(zi, src.read(zi))
        dst.writestr("ControleDossiers/app/intrus.py", b"x")
    with pytest.raises(ValueError, match="1 en trop"):
        U.check_structure(str(bad), current="3.21.0")

    # chemin qui sort du dossier → refusé
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(z) as src, zipfile.ZipFile(evil, "w") as dst:
        for zi in src.infolist():
            dst.writestr(zi, src.read(zi))
        dst.writestr("ControleDossiers/../hors.txt", b"x")
    with pytest.raises(ValueError):
        U.check_structure(str(evil), current="3.21.0")

    # pas un ZIP de l'application (ZIP de pièces, ZIP sans manifeste, fichier abîmé)
    other = tmp_path / "pieces.zip"
    with zipfile.ZipFile(other, "w") as zf:
        zf.writestr("Dossier/cin.pdf", b"%PDF")
    with pytest.raises(ValueError, match="fichier de contrôle absent"):
        U.read_manifest(str(other))
    cut = tmp_path / "coupe.zip"
    raw = open(z, "rb").read()
    cut.write_bytes(raw[: len(raw) // 2])
    with pytest.raises(ValueError, match="incomplet"):
        U.read_manifest(str(cut))


def test_fichier_altere_refuse_et_rien_ne_reste(tmp_path):
    from server.services import update as U
    pkg = _pkg(tmp_path, "9.0.0")
    (pkg / "app" / "main.py").write_bytes(b"print('KO')\n")     # même taille, contenu différent du manifeste
    z = manifeste.zip_dir(str(pkg), str(tmp_path / "ControleDossiers-9.0.0.zip"))
    m = U.check_structure(z, current="3.21.0")                  # la structure est bonne…
    dest = str(tmp_path / "staging")
    with pytest.raises(ValueError, match="altéré"):             # … mais l'empreinte ne l'est pas
        U.extract_verified(z, m, dest)
    assert not os.path.exists(dest)


def test_zip_trouve_dans_telechargements(tmp_path, monkeypatch):
    from server import paths
    from server.services import update as U
    dl = tmp_path / "Downloads"
    dl.mkdir()
    monkeypatch.setattr(paths, "downloads_dir", lambda: str(dl))
    old = time.time() - 3600
    for v, name in (("9.0.0", "ControleDossiers-9.0.0.zip"), ("9.1.0", "ControleDossiers-9.1.0 (1).zip"),
                    ("1.0.0", "ControleDossiers-1.0.0.zip")):
        z, _ = _zip(tmp_path, v, name=f"Downloads/{name}")
        os.utime(z, (old, old))
    (dl / "ControleDossiers-abime.zip").write_bytes(b"pas un zip")
    os.utime(dl / "ControleDossiers-abime.zip", (old, old))
    c = U.candidates()
    assert [x["version"] for x in c] == ["9.1.0", "9.0.0"]       # plus récentes que la version installée seulement
    assert U.is_update_zip("ControleDossiers-3.21.0 (2).zip") and not U.is_update_zip("pieces_vacataires.zip")


def test_preparation_sauvegarde_et_installeur(unlocked, tmp_path, monkeypatch):
    from server import paths
    from server.services import update as U
    st = unlocked
    prog = tmp_path / "Programmes à accents" / "ControleDossiers"
    prog.mkdir(parents=True)
    monkeypatch.setattr(paths, "ROOT_DIR", str(prog))
    z, _ = _zip(tmp_path, "9.0.0")
    launched = []
    r = U.start(st, z, spawn=launched.append)
    assert r == {"version": "9.0.0", "from": paths.VERSION}
    for _ in range(200):
        j = U.job_status()
        if j["state"] != "en cours":
            break
        time.sleep(0.05)
    assert j["state"] == "terminé", j
    staged = str(prog) + ".nouvelle-9.0.0"
    assert open(os.path.join(staged, "app", "main.py"), encoding="utf-8").read() == "print('ok')\n"
    assert os.path.isfile(os.path.join(staged, "MANIFEST.json"))
    a = launched[0]
    assert os.path.basename(a[0]) == "installeur-9.0.0.exe" and os.path.isfile(a[0])
    assert os.path.commonpath([a[0], str(prog)]) != str(prog)    # installeur HORS du dossier du programme
    opt = dict(zip(a[2::2], a[3::2], strict=True))
    assert opt["--cible"] == str(prog) and opt["--nouveau"] == staged and opt["--version"] == "9.0.0"
    assert opt["--ancienne-version"] == paths.VERSION and opt["--base"] == st.db.path
    assert os.path.isfile(opt["--sauvegarde"]) and "avant-maj-9.0.0" in opt["--sauvegarde"]
    assert st.db.one("SELECT 1 FROM audit_log WHERE action='mise à jour lancée'")
    assert os.path.isfile(z)                                    # ZIP choisi dans Téléchargements : gardé

    # traitement en cours : refusé, rien n'est préparé
    with st.db.tx() as c:
        c.execute("INSERT INTO ocr_job(created_at, scope, state, total) VALUES ('2026-12-19','tout','en cours',1)")
    with pytest.raises(ValueError, match="traitement OCR est en cours"):
        U.start(st, z, spawn=launched.append)


def test_echec_de_preparation_ne_change_rien(unlocked, tmp_path, monkeypatch):
    from server import paths
    from server.services import update as U
    prog = tmp_path / "ControleDossiers"
    prog.mkdir()
    monkeypatch.setattr(paths, "ROOT_DIR", str(prog))
    z, _ = _zip(tmp_path, "9.0.0")

    def boom(_args):
        raise OSError("installeur absent")
    U.start(unlocked, z, spawn=boom)
    for _ in range(200):
        j = U.job_status()
        if j["state"] != "en cours":
            break
        time.sleep(0.05)
    assert j["state"] == "erreur" and "rien n'a été changé" in j["error"]
    assert not os.path.exists(str(prog) + ".nouvelle-9.0.0")


def test_message_apres_redemarrage_et_nettoyage(unlocked, tmp_path, monkeypatch):
    from server import paths
    from server.services import update as U
    prog = tmp_path / "ControleDossiers"
    prog.mkdir()
    monkeypatch.setattr(paths, "ROOT_DIR", str(prog))
    old = tmp_path / "ControleDossiers (ancienne 3.20.0)"
    (old / "app").mkdir(parents=True)
    keep = tmp_path / "ControleDossiers (ancienne 1.0.0)"      # non nommé dans le résultat : jamais supprimé
    keep.mkdir()
    with open(U.result_path(), "w", encoding="utf-8") as fh:
        json.dump({"ok": True, "version": "3.21.0", "ancienne": "3.20.0", "a_supprimer": [str(old), str(prog)]}, fh)
    open(os.path.join(U.maj_dir(), "installeur-3.21.0.exe"), "wb").close()
    U.cleanup()
    assert not old.exists() and prog.exists() and keep.exists()
    assert not os.path.exists(os.path.join(U.maj_dir(), "installeur-3.21.0.exe"))
    n = U.take_notice(unlocked.db)
    assert n["ok"] and n["version"] == "3.21.0"
    assert U.take_notice(unlocked.db) is None                   # une seule fois
    assert unlocked.db.one("SELECT 1 FROM audit_log WHERE action='mise à jour installée'")


def test_surveillance_ignore_les_zip_de_l_application(unlocked, tmp_path, monkeypatch):
    from server import paths
    from server.services import watch as W
    dl = tmp_path / "Downloads"
    dl.mkdir()
    monkeypatch.setattr(paths, "downloads_dir", lambda: str(dl))
    old = time.time() - 3600
    for n in ("ControleDossiers-9.0.0.zip", "pieces.zip"):
        with zipfile.ZipFile(dl / n, "w") as zf:
            zf.writestr("a/b.txt", b"x")
        os.utime(dl / n, (old, old))
    s = W.settings(unlocked.db)
    s.update(downloads=True, zips_since="2000-01-01T00:00:00")
    assert [z["name"] for z in W.scan_zips(unlocked.db, s)] == ["pieces.zip"]


def test_api(client, data_dir, tmp_path):
    from .conftest import login_client
    h = login_client(client)
    u = client.get("/api/update").json()
    from server import paths
    assert u["version"] == paths.VERSION and u["can_install"] is False and u["candidates"] == []
    r = client.post("/api/update/install", headers=h, json={"path": str(tmp_path / "absent.zip")})
    assert r.status_code == 400 and "introuvable" in r.json()["detail"]
    z, _ = _zip(tmp_path, "9.0.0")
    r = client.post("/api/update/install", headers=h, json={"path": z})
    assert r.status_code == 400 and "programme Windows" in r.json()["detail"]
    assert client.post("/api/update/notice", headers=h).json() == {"notice": None}
