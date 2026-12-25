"""3.34.3 (D-151) : même numéro pour plusieurs personnes dans l'extrait SI. Données fictives."""
import json

import pytest

from .conftest import login_client, make_si_xlsx, si_row
from .test_extrait_telecharge import _import


@pytest.fixture()
def web(unlocked, client):
    client.headers.update(login_client(client))
    return client


def _names(db):
    return sorted(t["nom"] for t in db.q("SELECT nom FROM teacher WHERE status='actif'"))


@pytest.mark.parametrize("cin", ["XXXX", "ZZ100009"])
def test_meme_numero_chacun_garde_sa_fiche(unlocked, tmp_path, cin):
    db = unlocked.db
    people = [("FICTIF", "Youssef"), ("EXEMPLE", "Salma"), ("TESTEUR", "Karim")]
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row(*people[0], cin)]))
    first = db.val("SELECT id FROM teacher")
    for i, order in enumerate((people, people[::-1], people)):       # l'ordre des lignes ne change rien
        _import(db, make_si_xlsx(tmp_path / f"b{i}.xlsx", [si_row(*p, cin) for p in order]))
        assert _names(db) == ["EXEMPLE", "FICTIF", "TESTEUR"]
        assert db.val("SELECT nom FROM teacher WHERE id=?", (first,)) == "FICTIF"
        assert not db.q("SELECT 1 FROM duplicate_candidate")
        assert not db.val("SELECT count(*) FROM teacher WHERE cin_si IS NOT NULL")     # le numéro n'est à personne
    # numéro corrigé ensuite dans le SI : même fiche
    _import(db, make_si_xlsx(tmp_path / "c.xlsx", [si_row(*people[0], "ZZ100001"), *(si_row(*p, cin) for p in people[1:])]))
    assert db.val("SELECT cin_si FROM teacher WHERE id=?", (first,)) == "ZZ100001" and len(_names(db)) == 3


def test_apercu_compte_rendu_et_vrai_double(unlocked, web, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("PREMIER", "Test", "ZZ1")]))
    path = make_si_xlsx(tmp_path / "b.xlsx", [si_row("FICTIF", "Youssef", "ZZ100009"), si_row("EXEMPLE", "Salma", "ZZ100009"),
                                              si_row("SEULE", "Nadia", "ZZ100002"), si_row("SEULE", "Nadja", "ZZ100002")])
    with open(path, "rb") as fh:
        iid = S.create_draft(db, "b.xlsx", fh.read())
    pv = web.get(f"/api/si-imports/{iid}/preview").json()
    assert pv["counts"]["nouveaux"] == 3 and pv["counts"]["doublons"] == 0
    assert [x["reason"] for x in pv["ignorées"]] == ["« SEULE Nadja » : même personne que la ligne 4"]
    g, = pv["partagés"]
    assert g["valeur"] == "•••0009" and [p["nom"] for p in g["personnes"]] == ["FICTIF", "EXEMPLE"]
    assert "ZZ100009" not in json.dumps(pv)
    assert web.post(f"/api/si-imports/{iid}/commit").status_code == 200
    assert web.get(f"/api/si-reports/{iid}").json()["shared"] == pv["partagés"]
    assert web.get(f"/api/si-reports/{iid}/excel").status_code == 200


def test_numero_passe_a_une_autre_personne(unlocked, tmp_path):
    """Le n° de FICTIF est saisi par erreur sur une autre personne, FICTIF est toujours dans l'extrait : aucun renommage."""
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Youssef", "ZZ100001")]))
    tid = db.val("SELECT id FROM teacher")
    _import(db, make_si_xlsx(tmp_path / "b.xlsx", [si_row("EXEMPLE", "Salma", "ZZ100001"), si_row("FICTIF", "Youssef", "")]))
    assert _names(db) == ["EXEMPLE", "FICTIF"] and db.val("SELECT nom FROM teacher WHERE id=?", (tid,)) == "FICTIF"


def test_exclusion_d_un_numero_de_remplissage(unlocked, tmp_path):
    from server.services import si_quality as Q
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("TEST", "Test", "XXXX")]))
    Q.exclude(db, db.val("SELECT id FROM teacher"), "ligne de test")
    _import(db, make_si_xlsx(tmp_path / "b.xlsx", [si_row("TEST", "Test", "XXXX"), si_row("FICTIF", "Youssef", "XXXX")]))
    assert _names(db) == ["FICTIF"]


def test_personnes_perdues_par_un_ancien_import(unlocked, web, tmp_path):
    """Lignes laissées par une version antérieure : personne manquante nommée, lignes sans objet masquées, réimport qui répare."""
    db = unlocked.db
    path = make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Youssef", "ZZ100009")])
    imp = _import(db, path)
    tid = db.val("SELECT id FROM teacher")
    with db.tx() as c:
        for nom, prenom, b in (("FICTIF", "Youssef", None), ("EXEMPLE", "Salma", None), ("EXEMPLE", "Salma", None),
                               ("TESTEUR", "Karim", tid)):
            c.execute("INSERT INTO duplicate_candidate(import_id, teacher_a, teacher_b, reason, details_json) VALUES (?,?,?,?,?)",
                      (imp["id"], tid, b, "même CIN, noms différents", json.dumps({"nom": nom, "prenom": prenom, "details": {}})))
    todo = [(d["todo"], d.get("nom")) for d in web.get("/api/duplicates").json()]
    assert sorted(todo, key=str) == [("renommé", None), ("écarté", "EXEMPLE")]
    assert web.get(f"/api/si-reports/{imp['id']}").json()["duplicates"] == 0
    _import(db, make_si_xlsx(tmp_path / "b.xlsx", [si_row("FICTIF", "Youssef", "ZZ100009"), si_row("EXEMPLE", "Salma", "ZZ100009")]))
    assert [d["todo"] for d in web.get("/api/duplicates").json()] == ["renommé"] and _names(db) == ["EXEMPLE", "FICTIF"]


def test_meme_personne_sur_deux_lignes_orthographe_differente(unlocked, web, tmp_path):
    """3.35 : nom ET prénom écrits un peu autrement, même numéro : une fiche, aucune « personne non importée »."""
    db = unlocked.db
    path = make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIFADI", "Abdelhakim", "ZZ100001"), si_row("FICTIFFADI", "Abdelhakime", "ZZ100001"),
                                              si_row("EXEMPLE", "Salma", "ZZ100002")])
    for _ in range(3):
        imp = _import(db, path)
        assert web.get("/api/duplicates").json() == []
        assert _names(db) == ["EXEMPLE", "FICTIFADI"]
    # avertissement déjà enregistré par une version antérieure : masqué sans nouvel import
    with db.tx() as c:
        c.execute("INSERT INTO duplicate_candidate(import_id, teacher_a, reason, details_json) VALUES (?,?,?,?)",
                  (imp["id"], db.val("SELECT id FROM teacher WHERE nom='FICTIFADI'"), "même CIN, noms différents",
                   json.dumps({"nom": "FICTIFFADI", "prenom": "Abdelhakime", "details": {}})))
    assert web.get("/api/duplicates").json() == []
