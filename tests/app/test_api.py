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


def _wait_bundle(client, bid):
    import time
    for _ in range(200):
        b = client.get(f"/api/bundles/{bid}").json()
        if b["state"] != "en cours":
            return b
        time.sleep(0.1)
    return b


def test_envoi_zip_en_flux_puis_extrait_si_rattache_automatiquement(client, tmp_path):
    import os

    from .conftest import CONTRATS, make_zip
    h = login_client(client)
    z = make_zip(tmp_path / "p.zip", {"FICTIF Nadia/Convention_UPM_FICTIF_Nadia_complet.pdf":
                                      os.path.join(CONTRATS, "Convention_UPM_FICTIF_Nadia_complet.pdf")})
    r = client.put("/api/bundles/upload?name=p.zip", content=open(z, "rb").read(), headers=h)
    assert r.status_code == 200, r.text
    b = _wait_bundle(client, r.json()["id"])
    assert b["state"] == "terminé" and b["n_files"] == 1
    assert len(client.get("/api/documents/unassigned").json()) == 1          # pas encore d'extrait SI
    p = make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Nadia", "ZZ1")])
    with open(p, "rb") as fh:
        iid = client.post("/api/si-imports", files={"file": ("si.xlsx", fh.read())}, headers=h).json()["id"]
    client.post(f"/api/si-imports/{iid}/commit", headers=h)
    assert client.get("/api/documents/unassigned").json() == []              # rattaché à la validation
    from server.state import get_state
    tmp = os.path.join(os.environ["CD_DATA_DIR"], "tmp")
    assert not [f for f in os.listdir(tmp) if f.startswith("upload-")]       # copie temporaire supprimée
    assert get_state().db.val("SELECT count(*) FROM document_link WHERE kind='auto' AND active=1") == 1


def test_envoi_zip_refuse_si_pas_zip(client):
    h = login_client(client)
    r = client.put("/api/bundles/upload?name=x.pdf", content=b"x", headers=h)
    assert r.status_code == 400 and ".zip" in r.json()["detail"]


def test_envoi_dossier_et_chemins_pieges(client, tmp_path):
    import os

    from .conftest import CONTRATS
    h = login_client(client)
    tok = client.post("/api/bundles/folder", headers=h).json()["token"]
    data = open(os.path.join(CONTRATS, "Contrat_MODELE_Hind_vac_black.pdf"), "rb").read()
    assert client.put(f"/api/bundles/folder/{tok}?path=MODELE Hind/contrat.pdf", content=data,
                      headers=h).status_code == 200
    # tentative de sortir du dossier temporaire : neutralisée
    client.put(f"/api/bundles/folder/{tok}?path=../../evil.pdf", content=b"x", headers=h)
    assert not os.path.exists(os.path.join(os.environ["CD_DATA_DIR"], "evil.pdf"))
    r = client.put(f"/api/bundles/folder/{tok}?path=C:/Windows/x.pdf", content=b"x", headers=h)
    assert r.status_code == 400
    bid = client.post(f"/api/bundles/folder/{tok}/finish", json={"name": "Pieces"}, headers=h).json()["id"]
    b = _wait_bundle(client, bid)
    assert b["state"] == "terminé" and b["n_files"] == 2 and b["filename"] == "Pieces"
    paths = sorted(d["rel_path"] for d in client.get("/api/documents/unassigned").json())
    assert paths == ["MODELE Hind/contrat.pdf", "evil.pdf"]
    tmp = os.path.join(os.environ["CD_DATA_DIR"], "tmp")
    assert not [f for f in os.listdir(tmp) if f.startswith("dossier-")]     # dossier temporaire supprimé


def test_erreur_inattendue_donne_une_reference_sans_donnee(client, monkeypatch):
    h = login_client(client)
    from server.services import si_import as S

    def boom(*a, **k):
        raise KeyError("ZZ123456 donnée fictive")
    monkeypatch.setattr(S, "history", boom)
    r = client.get("/api/si-imports", headers=h)
    assert r.status_code == 500
    d = r.json()["detail"]
    assert "référence : KeyError" in d and "ZZ123456" not in d


def test_journal_masque_cin_et_rib_meme_dans_les_traces():
    import logging

    from server.logs import MaskFormatter
    try:
        raise ValueError("CIN ZZ123456 RIB 007450000012345678901234")
    except ValueError:
        rec = logging.LogRecord("x", logging.ERROR, __file__, 1, "erreur", (), __import__("sys").exc_info())
    out = MaskFormatter("%(message)s").format(rec)
    assert "ZZ123456" not in out and "007450000012345678901234" not in out and "3456" in out


def test_arret_pour_mise_a_jour_exige_l_identifiant_d_instance(client):
    from server.state import get_state
    h = client.get("/api/health").json()
    assert h["app_dir"] and h["instance"]
    r = client.post("/api/system/stop", json={"instance": "faux"}, headers={"X-Requested-With": "cd"})
    assert r.status_code == 400
    assert client.post("/api/system/stop", json={"instance": h["instance"]}).status_code == 403   # sans en-tête
    r = client.post("/api/system/stop", json={"instance": get_state().instance_id}, headers={"X-Requested-With": "cd"})
    assert r.status_code == 200


def test_interface_toujours_revalidee(client):
    assert client.get("/js/app.js").headers["cache-control"] == "no-cache"


def test_ecrans_servis_sous_la_version(client):
    from server import paths
    html = client.get("/").text
    pre = f"/v/{paths.VERSION}/"
    assert f'src="{pre}js/app.js"' in html and f'href="{pre}css/app.css"' in html
    assert client.get(pre + "js/views/imports.js").status_code == 200


def test_recherche_rapide_par_nom_cin_ou_matricule(client, tmp_path):
    """Recherche rapide Ctrl K (3.7) : nom, ou CIN à partir de 4 caractères ; seuls les 4 derniers du CIN sont renvoyés."""
    h = login_client(client)
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("RAPIDE", "Fictive", "ZZ914273"), si_row("AUTRE", "Fictif", "ZZ100001")]), "rb") as fh:
        iid = client.post("/api/si-imports", files={"file": ("si.xlsx", fh.read())}, headers=h).json()["id"]
    assert client.post(f"/api/si-imports/{iid}/commit", headers=h).status_code == 200
    r = client.get("/api/teachers/lookup?q=rapide").json()
    assert [x["nom"] for x in r] == ["RAPIDE"] and r[0]["cin_tail"] == "4273"
    assert all("cin_si" not in x for x in r)
    r = client.get("/api/teachers/lookup?q=914273").json()
    assert [x["nom"] for x in r] == ["RAPIDE"]
    assert client.get("/api/teachers/lookup?q=ZZ9").json() == []          # moins de 4 caractères : pas de recherche par CIN
