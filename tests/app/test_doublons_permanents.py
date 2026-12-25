"""3.35 (D-153) : fiches en double cherchées parmi toutes les fiches, quel que soit l'import. Données fictives."""
import json

import pytest

from .conftest import login_client, make_si_xlsx, si_row
from .test_extrait_telecharge import _import


@pytest.fixture()
def web(unlocked, client):
    client.headers.update(login_client(client))
    return client


def _pairs(web):
    return [(p["b"]["nom"], p["a"]["nom"], p["probable"], p["reason"]) for p in web.get("/api/duplicate-pairs").json()["pairs"]]


def test_doublon_ne_d_un_ancien_import(unlocked, web, tmp_path):
    db = unlocked.db
    other = si_row("AUTRE", "Nadia", "ZZ100001")
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [other, si_row("BEN FICTIF", "Driss", "ZZ100002")]))
    _import(db, make_si_xlsx(tmp_path / "b.xlsx", [other, si_row("BEN FICTIF", "Driss", "ZZ900009")]))
    with db.tx() as c:                                  # base d'un ancien import : rien n'avait été signalé
        c.execute("DELETE FROM duplicate_candidate")
    _import(db, make_si_xlsx(tmp_path / "c.xlsx", [other, si_row("BEN FICTIF", "Driss", "ZZ900009", grade="Médecin")]))
    assert _pairs(web) == [("BEN FICTIF", "BEN FICTIF", True, "même nom")]
    p, = web.get("/api/duplicate-pairs").json()["pairs"]
    assert "ZZ900009" not in json.dumps(p) and "ZZ100002" not in json.dumps(p)
    assert "dans le dernier extrait" in p["b"]["marks"] and "absente du dernier extrait" in p["a"]["marks"]
    grid = web.get("/api/teachers").json()
    assert sorted("Doublon probable" in r["badges"] for r in grid) == [False, True, True]
    assert len(web.get(f"/api/teachers/{p['a']['id']}/fiche").json()["doublons"]) == 1
    assert {t["key"]: t["n"] for t in web.get("/api/home").json()["todo"]}["doublons"] == 1
    couple = [p["a"]["id"], p["b"]["id"]]
    # personnes différentes : plus proposé, consultable, réversible
    web.post("/api/duplicates/decide", json={"pairs": [couple], "state": "personnes différentes"})
    d = web.get("/api/duplicate-pairs").json()
    assert not d["pairs"] and len(d["different"]) == 1
    assert not any("Doublon probable" in r["badges"] for r in web.get("/api/teachers").json())
    web.post("/api/duplicates/decide", json={"pairs": [couple], "state": "à confirmer"})
    assert len(_pairs(web)) == 1
    r = web.post("/api/duplicates/decide", json={"pairs": [couple, couple[::-1]], "state": "même personne"}).json()
    assert r["merged"] == 1 and r["kept"] == [p["b"]["id"]] and _pairs(web) == []
    op = web.get("/api/operations").json()["rows"][0]
    assert web.post(f"/api/operations/{op['id']}/undo", json={"ids": [op["id"]]}).status_code == 200
    assert len(_pairs(web)) == 1


def test_variantes_homonymes_et_trois_fiches(unlocked, web, tmp_path):
    db = unlocked.db
    rows = [si_row("BEN FICTIF", "Driss", "ZZ100001"), si_row("BENFICTIF", "Driss", "ZZ100002"),    # espace, 1 caractère
            si_row("EXEMPLE", "Salma", "ZZ111111"), si_row("Exemple", "SALMA", "AB987654"),          # homonymes
            si_row("ALAMI", "Karim", "ZZ300003"), si_row("ALAOUI", "Karima", "ZZ400004")]            # deux personnes
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", rows))
    assert [(b.upper(), ok) for b, _a, ok, _r in _pairs(web)] == [("BEN FICTIF", True), ("EXEMPLE", False)]
    # trois fiches de la même personne : une seule à la fin
    with db.tx() as c:
        c.execute("INSERT INTO teacher(nom, prenom, name_key, status, origin, created_at) "
                  "SELECT nom, prenom, name_key, 'actif', 'manuel', created_at FROM teacher WHERE nom='BEN FICTIF'")
    ps = [p for p in web.get("/api/duplicate-pairs").json()["pairs"] if p["probable"]]
    assert len(ps) == 3
    r = web.post("/api/duplicates/decide", json={"pairs": [[p["a"]["id"], p["b"]["id"]] for p in ps], "state": "même personne"})
    assert r.json()["merged"] == 2 and len(r.json()["kept"]) == 1
    assert db.val("SELECT count(*) FROM teacher WHERE status='actif'") == 5


def test_recherche_rapide_sur_4000_fiches(unlocked):
    import time

    from server.services import duplicates as DU
    from server.services.si_import import name_key
    db = unlocked.db
    with db.tx() as c:
        for i in range(4000):
            nom, pre = f"FICTIF{chr(65 + i % 26)}{i * 7919 % 10007}", f"Prénom{i % 50}"
            c.execute("INSERT INTO teacher(nom, prenom, name_key, status, last_seen_import_id) VALUES (?,?,?,'actif',?)",
                      (nom, pre, name_key(nom, pre), 0 if i % 20 else None))
    t = time.monotonic()
    DU.pairs(db)
    assert time.monotonic() - t < 6
