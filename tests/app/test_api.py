"""API : connexion, sécurité (CSRF, hôte, origine, en-têtes), parcours import SI, aucune sortie réseau."""
import socket

from .conftest import login_client, make_si_xlsx, si_row


def test_premiere_connexion_code_de_secours_puis_session(client):
    s = client.get("/api/session").json()
    assert s == {**s, "initialized": False, "authenticated": False}
    r = client.post("/api/auth/setup", json={"password": "court", "confirm": "court"}, headers={"X-Requested-With": "cd"})
    assert r.status_code == 400 and "12 caractères" in r.json()["detail"]
    r = client.post("/api/auth/setup", json={"password": "phrase fictive 123", "confirm": "phrase fictive 123"},
                    headers={"X-Requested-With": "cd"})
    assert r.status_code == 200 and len(r.json()["recovery_code"]) == 29
    assert client.get("/api/session").json()["authenticated"] is True
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()


def test_api_refusee_sans_session(client):
    r = client.get("/api/teachers")
    assert r.status_code == 401 and r.json()["code"] == "auth"


def test_csrf_obligatoire_sur_les_modifications(client):
    h = login_client(client)
    r = client.post("/api/jobs", json={"scope": "tout"})
    assert r.status_code == 403 and r.json()["code"] == "csrf"
    r = client.post("/api/jobs", json={"scope": "tout"}, headers=h)
    assert r.status_code == 400                       # passé la sécurité : « Aucun dossier à traiter »


def test_hote_et_origine_etrangers_refuses(client):
    assert client.get("/api/health", headers={"Host": "pirate.example"}).status_code == 400
    assert client.get("/api/health", headers={"Origin": "http://pirate.example"}).status_code == 403
    r = client.post("/api/auth/login", json={"password": "x" * 12})          # sans X-Requested-With
    assert r.status_code == 403


def test_en_tetes_de_securite(client):
    r = client.get("/api/health")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY" and r.headers["cache-control"] == "no-store"
    assert r.json()["app"] == "ControleDossiers"


def test_mauvais_mot_de_passe_puis_verrouillage(client):
    login_client(client)
    client.post("/api/auth/logout", headers={"X-Requested-With": "cd"})
    from server.state import get_state
    get_state().sessions.clear()
    for _ in range(5):
        r = client.post("/api/auth/login", json={"password": "mauvais mot de passe"}, headers={"X-Requested-With": "cd"})
        assert r.status_code == 401 and "incorrect" in r.json()["detail"]
    r = client.post("/api/auth/login", json={"password": "mot de passe fictif 123"}, headers={"X-Requested-With": "cd"})
    assert r.status_code == 429 and "minute" in r.json()["detail"]


def test_parcours_import_si_par_api(client, tmp_path):
    h = login_client(client)
    p = make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Youssef", "ZZ1"), si_row("EXEMPLE", "Salma", "ZZ2",
                                                                                      statut="Permanent")])
    with open(p, "rb") as fh:
        r = client.post("/api/si-imports", files={"file": ("si.xlsx", fh.read())}, headers=h)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["mapping"]["N CNIE"] == "cin"
    pv = client.get(f"/api/si-imports/{info['id']}/preview").json()
    assert pv["counts"]["nouveaux"] == 2
    assert client.post(f"/api/si-imports/{info['id']}/commit", headers=h).status_code == 200
    rows = client.get("/api/teachers").json()
    assert [r["nom"] for r in rows] == ["FICTIF"]                        # permanents masqués par défaut (D-029)
    assert "Nouveau" in rows[0]["badges"]
    assert len(client.get("/api/teachers?segment=tous").json()) == 2
    assert client.get("/api/jobs/proposal").json()["tout"] == 1          # permanents jamais proposés à l'OCR
    cols = client.get("/api/teachers/columns").json()
    assert {"field": "si.N CNIE", "title": "SI – N CNIE", "si": True, "sensitive": True,
            "si_field": "N° CIN / CNIE"} in cols
    hist = client.get("/api/si-imports").json()
    assert hist[0]["n_new"] == 2
    audit = get_audit()
    assert any(a["action"] == "import SI validé" for a in audit)


def get_audit():
    from server.state import get_state
    return get_state().db.q("SELECT * FROM audit_log")


def test_aucun_appel_reseau_sortant(client, tmp_path, monkeypatch):
    real = socket.socket.connect

    def guard(self, addr):
        host = addr[0] if isinstance(addr, tuple) else addr
        if host not in ("127.0.0.1", "localhost", "::1") and not str(host).startswith("/"):
            raise AssertionError(f"connexion sortante interdite : {addr}")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", guard)
    test_parcours_import_si_par_api(client, tmp_path)
