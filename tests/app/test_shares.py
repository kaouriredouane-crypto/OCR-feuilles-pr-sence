"""Phase 3 : partages (lien réseau local en lecture seule, révocation, masquage, journal) et instantané protégé.

Le serveur de partage est lancé sur 127.0.0.1 pendant les tests (CD_SHARE_HOST) : rien n'écoute le réseau local.
"""
import base64
import datetime as dt
import hashlib
import json
import re
import socket
import urllib.error
import urllib.request

import pytest

from .conftest import login_client
from .test_dashboard import _three


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _get(url, method="GET"):
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def test_jeton_hache_expiration_revocation(unlocked, tmp_path):
    from server.services import shares as SH
    db = unlocked.db
    _three(db, tmp_path)
    with pytest.raises(ValueError):
        SH.create(db, "", ["liste"], {})
    with pytest.raises(ValueError):
        SH.create(db, "X", [], {})
    with pytest.raises(ValueError):
        SH.create(db, "X", ["liste"], {}, expires_at="2001-01-01")
    sid, tok = SH.create(db, "Chef de département (fictif)", ["fiches"], {"departement": "Pharmacie", "evil": 1})
    assert len(tok) >= 43
    row = db.one("SELECT * FROM share WHERE id=?", (sid,))
    assert row["token_hash"] == hashlib.sha256(tok.encode()).hexdigest() and tok not in json.dumps(dict(row))
    assert json.loads(row["sections_json"]) == ["liste", "fiches"] and json.loads(row["filters_json"]) == {"departement": "Pharmacie"}
    assert SH.resolve(db, tok)["id"] == sid and SH.resolve(db, tok + "x") is None
    # expiration : le lendemain de la date, le lien ne fonctionne plus
    with db.tx() as c:
        c.execute("UPDATE share SET expires_at=? WHERE id=?", ((dt.date.today() - dt.timedelta(days=1)).isoformat(), sid))
    assert SH.resolve(db, tok) is None and SH.list_shares(db)[0]["status"] == "expiré"
    with db.tx() as c:
        c.execute("UPDATE share SET expires_at=NULL WHERE id=?", (sid,))
    SH.revoke(db, sid)
    assert SH.resolve(db, tok) is None and SH.list_shares(db)[0]["status"] == "révoqué"


def test_donnees_filtrees_et_masquees(unlocked, tmp_path):
    from server.services import shares as SH
    db = unlocked.db
    ids = _three(db, tmp_path)
    d = SH.list_data(db, {"departement": "Pharmacie"}, False, False)
    assert {r["prenom"] for r in d["rows"]} == {"Beta", "Gamma"}
    alpha = SH.list_data(db, {}, False, False)["rows"]
    a = next(r for r in alpha if r["prenom"] == "Alpha")
    assert a["cin"] == "••••0001" and a["rib"].endswith("1234") and a["rib"].startswith("•")
    assert "si" not in a and set(a) <= set(SH.LIST_FIELDS) | {"id", "_st", "_row"}
    a2 = next(r for r in SH.list_data(db, {}, True, True)["rows"] if r["prenom"] == "Alpha")
    assert a2["cin"] == "ZZ100001" and a2["rib"] == "007450000012345678901234"
    sid, _t = SH.create(db, "X", ["liste", "fiches"], {"departement": "Pharmacie"})
    share = db.one("SELECT * FROM share WHERE id=?", (sid,))
    with pytest.raises(LookupError):
        SH.fiche_data(db, share, ids["Alpha"])           # hors périmètre
    from server.db import dumps
    with db.tx() as c:
        c.execute("UPDATE result SET notes_json=? WHERE teacher_id=? AND is_current=1",
                  (dumps(["RIB 007450000012345678901234 illisible", "fichier(s) possible(s) à vérifier : Autre_Nom.pdf"]),
                   ids["Beta"]))
    obs = next(r for r in SH.list_data(db, {}, False, False)["rows"] if r["prenom"] == "Beta")["obs"]
    assert "Autre_Nom" not in obs and "007450000012345678901234" not in obs and obs.endswith("illisible")
    f = SH.fiche_data(db, share, ids["Beta"])
    assert "Autre_Nom" not in f["values"]["obs"]
    assert f["values"]["contrat"] == "Non signé par le vacataire" and f["documents"] == []


def test_serveur_lan_lecture_seule_revocation_journal(client, tmp_path, monkeypatch):
    monkeypatch.setenv("CD_SHARE_HOST", "127.0.0.1")
    hd = login_client(client)
    from server.state import get_state
    st = get_state()
    ids = _three(st.db, tmp_path)
    port = _free_port()
    r = client.post("/api/shares", json={"recipient": "Collègue fictif", "sections": ["tableau", "liste", "fiches"],
                                         "filters": {"departement": "Pharmacie"}}, headers=hd)
    assert r.status_code == 200
    url = r.json()["urls"][0]
    tok = re.search(r"/s/([^/]+)/", url).group(1)
    base = f"http://127.0.0.1:{port}/s/{tok}/"
    # partage désactivé : rien n'écoute
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
    d = client.put("/api/shares/active", json={"active": True, "port": port}, headers=hd).json()
    assert d["running"] and d["active"]
    try:
        code, body, hdrs = _get(base)
        assert code == 200 and b"Lecture seule" in body and "default-src 'none'" in hdrs["Content-Security-Policy"]
        code, body, _h = _get(base + "api/list")
        rows = json.loads(body)["rows"]
        assert code == 200 and {r["prenom"] for r in rows} == {"Beta", "Gamma"}
        assert all("ZZ20000" not in json.dumps(r) for r in rows)                   # CIN masquées
        assert _get(base + f"api/teacher/{ids['Alpha']}")[0] == 404              # hors périmètre
        assert _get(base + f"api/teacher/{ids['Beta']}")[0] == 200
        assert _get(base + f"api/teacher/{ids['Beta']}/doc/1/page/1")[0] == 403  # pièces non autorisées
        assert _get(base + "api/dashboard")[0] == 200
        assert _get(base + "api/list", method="POST")[0] == 405                  # lecture seule
        assert _get(f"http://127.0.0.1:{port}/api/session")[0] == 404           # l'application n'est pas exposée
        assert _get(f"http://127.0.0.1:{port}/s/static/chart.umd.min.js")[0] == 200
        assert _get(f"http://127.0.0.1:{port}/s/static/..%2Fapp.js")[0] == 404
        assert _get(f"http://127.0.0.1:{port}/s/{'x' * 43}/")[0] == 404
        sid = client.get("/api/shares").json()["shares"][0]["id"]
        acc = client.get(f"/api/shares/{sid}/accesses").json()
        assert {a["section"] for a in acc} >= {"accueil", "Liste des enseignants", "Fiches enseignants", "Tableau de bord"}
        assert all(tok not in a["path"] for a in acc) and acc[0]["ip"] == "127.0.0.1"
        # révocation : effet immédiat
        assert client.post(f"/api/shares/{sid}/revoke", headers=hd).status_code == 200
        assert _get(base + "api/list")[0] == 404 and _get(base)[0] == 404
    finally:
        client.put("/api/shares/active", json={"active": False}, headers=hd)
    assert not client.get("/api/shares").json()["running"]
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
    log = [e["action"] for e in client.get("/api/audit").json()["rows"]]
    assert {"partage créé", "partage activé", "partage révoqué", "partage désactivé"} <= set(log)


def test_port_occupe(client, monkeypatch):
    monkeypatch.setenv("CD_SHARE_HOST", "127.0.0.1")
    hd = login_client(client)
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    try:
        r = client.put("/api/shares/active", json={"active": True, "port": s.getsockname()[1]}, headers=hd)
        assert r.status_code == 400 and "déjà utilisé" in r.json()["detail"]
    finally:
        s.close()


def test_instantane_chiffre(client, tmp_path):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    hd = login_client(client)
    from server.state import get_state
    _three(get_state().db, tmp_path)
    exp = (dt.date.today() + dt.timedelta(days=7)).isoformat()
    body = {"title": "Point <fictif>", "sections": ["tableau", "liste"], "password": "mot de passe instantané",
            "confirm": "mot de passe instantané", "expires_at": exp}
    assert client.post("/api/snapshots", json=dict(body, password="court", confirm="court"), headers=hd).status_code == 400
    assert client.post("/api/snapshots", json=dict(body, confirm="autre chose 123"), headers=hd).status_code == 400
    assert client.post("/api/snapshots", json=dict(body, expires_at=None), headers=hd).status_code == 400
    r = client.post("/api/snapshots", json=body, headers=hd)
    assert r.status_code == 200
    html = r.text
    assert "Point &lt;fictif&gt;" in html and "Beta" not in html and "ZZ2000" not in html and "<script src" not in html
    assert "http://" not in html and "https://" not in html                     # aucune ressource externe
    blob = json.loads(re.search(r"const BLOB = (\{.*?\});\n", html).group(1))
    meta = json.loads(blob["meta"])
    assert meta["expires"] == exp and meta["iter"] == 600_000
    key = hashlib.pbkdf2_hmac("sha256", "mot de passe instantané".encode(), base64.b64decode(blob["salt"]), 600_000, 32)
    plain = json.loads(AESGCM(key).decrypt(base64.b64decode(blob["iv"]), base64.b64decode(blob["ct"]), blob["meta"].encode()))
    assert plain["dashboard"]["total"] == 3 and {r["prenom"] for r in plain["list"]["rows"]} == {"Alpha", "Beta", "Gamma"}
    cins = [r["cin"] for r in plain["list"]["rows"] if r["cin"]]
    assert len(cins) == 2 and all(c.startswith("•") for c in cins)
    # date d'expiration modifiée dans le fichier : le déchiffrement échoue (donnée associée)
    from cryptography.exceptions import InvalidTag
    with pytest.raises(InvalidTag):
        AESGCM(key).decrypt(base64.b64decode(blob["iv"]), base64.b64decode(blob["ct"]),
                            blob["meta"].replace(exp, "2099-12-31").encode())
