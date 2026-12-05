"""Phase 4 : durcissement — aucun appel réseau sortant, en-têtes, cookies, limites de taille, archives piégées."""
import io
import os
import re
import socket
import zipfile

import pytest

from .conftest import login_client, make_si_xlsx, si_row

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


@pytest.fixture
def sans_reseau(monkeypatch):
    """Toute connexion TCP hors 127.0.0.1 (et toute résolution DNS d'un nom) fait échouer le test."""
    tentatives = []
    real_connect = socket.socket.connect

    def connect(self, addr):
        host = addr[0] if isinstance(addr, tuple) else addr
        if self.type == socket.SOCK_STREAM and host not in ("127.0.0.1", "localhost", "::1"):
            tentatives.append(addr)
            raise OSError("connexion sortante interdite pendant le test")
        return real_connect(self, addr)

    real_gai = socket.getaddrinfo

    def gai(host, *a, **k):
        if host not in (None, "127.0.0.1", "localhost", "::1", "0.0.0.0", "testserver") and not re.fullmatch(r"[\d.]+", str(host)):
            tentatives.append(("dns", host))
            raise OSError("résolution DNS interdite pendant le test")
        return real_gai(host, *a, **k)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", gai)
    yield tentatives
    assert tentatives == [], tentatives


def test_parcours_api_sans_aucun_appel_reseau(client, tmp_path, sans_reseau, monkeypatch):
    monkeypatch.setenv("CD_SHARE_HOST", "127.0.0.1")
    hd = login_client(client)
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Réseau", "ZZ700001")]), "rb") as fh:
        r = client.post("/api/si-imports", files={"file": ("si.xlsx", fh.read())}, headers=hd)
    assert r.status_code == 200
    iid = r.json()["id"]
    assert client.post(f"/api/si-imports/{iid}/commit", headers=hd).status_code == 200
    for path in ("/api/dashboard", "/api/teachers", "/api/referentials/grades", "/api/exports/custom/catalog", "/api/shares",
                 "/api/backups", "/api/audit", "/api/appearance"):
        assert client.get(path).status_code == 200, path
    assert client.post("/api/exports/custom", json={"fields": ["nom", "prenom"], "format": "pdf"}, headers=hd).status_code == 200
    assert client.post("/api/snapshots", json={"sections": ["tableau", "liste"], "password": "0123456789ab",
                                               "confirm": "0123456789ab", "expires_at": "2099-12-31"}, headers=hd).status_code == 200
    assert client.post("/api/backups/now", headers=hd).status_code == 200


def test_aucune_ressource_externe_dans_l_interface():
    web = os.path.join(ROOT, "app", "web")
    for dp, _dn, fns in os.walk(web):
        if os.sep + "vendor" in dp:
            continue
        for fn in fns:
            if fn.endswith((".html", ".js", ".css")):
                with open(os.path.join(dp, fn), encoding="utf-8") as fh:
                    txt = fh.read()
                assert not re.search(r"(https?:)?//[a-z0-9.-]+\.[a-z]{2,}/", txt.replace("http://${ip}", "")), fn
    # bibliothèques copiées : aucun appel réseau dans leur code
    for lib in ("vendor/chartjs/chart.umd.min.js", "vendor/tabulator/tabulator.min.js"):
        with open(os.path.join(web, lib), encoding="utf-8") as fh:
            txt = fh.read()
        assert "XMLHttpRequest(" not in txt.replace("new XMLHttpRequest", "") or lib.endswith("tabulator.min.js")
        assert not re.search(r"fetch\(\s*['\"]https?://", txt), lib


def test_entetes_et_cookie(client):
    r = client.get("/")
    csp = r.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    s = client.get("/api/session").json()
    url = "/api/auth/login" if s["initialized"] else "/api/auth/setup"
    body = {"password": "mot de passe fictif 123", "confirm": "mot de passe fictif 123"}
    r = client.post(url, json=body, headers={"X-Requested-With": "cd"})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert client.get("/api/session").headers["cache-control"] == "no-store"
    # hôte et origine étrangers refusés (« DNS rebinding », requêtes d'autres sites)
    assert client.get("/api/session", headers={"Host": "evil.example"}).status_code == 400
    assert client.post("/api/auth/logout", headers={"Origin": "http://evil.example"}).status_code == 403


def test_tailles_et_archives_piegees(client, tmp_path):
    from server.fileio import check_table_upload, check_zip_file
    hd = login_client(client)
    # corps trop gros (hors envoi des pièces) : 413 sans lire le corps
    r = client.post("/api/si-imports", content=b"x", headers={**hd, "Content-Length": str(200 * 2**20),
                                                               "Content-Type": "application/octet-stream"})
    assert r.status_code == 413
    with pytest.raises(ValueError, match="trop volumineux"):
        check_table_upload(b"0" * (61 * 2**20))
    # « bombe » : 100 Mo de zéros compressés en ~100 Ko
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", b"\0" * (100 * 2**20))
    with pytest.raises(ValueError, match="anormalement compressé"):
        check_table_upload(buf.getvalue(), "fichier de l'extrait SI")
    p = tmp_path / "pieces.zip"
    p.write_bytes(buf.getvalue())
    with pytest.raises(ValueError, match="anormalement compressé"):
        check_zip_file(str(p))
    bad = tmp_path / "faux.zip"
    bad.write_bytes(b"pas un zip")
    with pytest.raises(ValueError, match="endommagé"):
        check_zip_file(str(bad))
    # un vrai .xlsx passe
    with open(make_si_xlsx(tmp_path / "ok.xlsx", [si_row("FICTIF", "Ok")]), "rb") as fh:
        assert check_table_upload(fh.read())


def test_journaux_sans_cin_ni_rib(client, tmp_path):
    hd = login_client(client)
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Journal", "ZZ712345", RIB="007450000012345678901234")]),
              "rb") as fh:
        iid = client.post("/api/si-imports", files={"file": ("si.xlsx", fh.read())}, headers=hd).json()["id"]
    client.post(f"/api/si-imports/{iid}/commit", headers=hd)
    import logging

    from server.logs import setup_logging
    root = logging.getLogger()
    before = list(root.handlers)
    setup_logging()
    try:
        logging.getLogger("cd").warning("essai CIN ZZ712345 RIB 007450000012345678901234")
        for hd_ in root.handlers:
            hd_.flush()
    finally:
        for hd_ in root.handlers[:]:
            if hd_ not in before:
                root.removeHandler(hd_)
                hd_.close()
    from server import paths
    txt = ""
    jdir = paths.sub("journaux")
    for fn in os.listdir(jdir):
        with open(os.path.join(jdir, fn), encoding="utf-8", errors="replace") as fh:
            txt += fh.read()
    assert "essai CIN" in txt                                  # le journal technique a bien été écrit
    audit = str(client.get("/api/audit").json())
    for secret in ("ZZ712345", "007450000012345678901234"):
        assert secret not in audit
        assert secret not in txt


def test_dictionnaires_tesseract_chemin_sans_accent(tmp_path, monkeypatch):
    """3.5.4 : application placée dans un dossier dont le chemin a des accents (OneDrive « Université Privé… ») :
    Tesseract (Windows) refuse ce chemin ; les dictionnaires sont utilisés depuis un dossier au chemin sans accent."""
    import importlib

    src = tmp_path / "OneDrive - Université Privé (essai)" / "tessdata"
    src.mkdir(parents=True)
    for n in ("fra.traineddata", "ara.traineddata", "osd.traineddata"):
        (src / n).write_bytes(b"dictionnaire fictif " + n.encode())
    data = tmp_path / "donnees"
    monkeypatch.setenv("CD_TESSDATA", str(src))
    monkeypatch.setenv("CD_DATA_DIR", str(data))
    from server import paths
    importlib.reload(paths)
    td = paths.tessdata_dir()
    td.encode("ascii")                                                   # chemin sans accent
    import os
    with open(os.path.join(td, "fra.traineddata"), "rb") as fh:          # dictionnaires accessibles
        assert fh.read() == b"dictionnaire fictif fra.traineddata"
    if paths._short_path(str(src)) is None:                              # pas de nom court (Linux) : copie locale
        assert td == str(data / "tessdata")
    assert paths.tessdata_dir() == td                                    # décidé une seule fois
    paths._short_path = lambda p: None                                   # Windows sans nom court : copie locale
    paths._TESS.clear()
    assert paths.tessdata_dir() == str(data / "tessdata")
    importlib.reload(paths)
