"""Qualité de l'extrait SI (demande du 26/11/2026, D-067) : lignes suspectes, exclusion définitive mémorisée pour
les imports suivants, confirmation « vrai vacataire », réintégration. Données fictives."""
import pytest

from .conftest import login_client, make_si_xlsx, si_row
from .test_fiche import _si


@pytest.mark.parametrize("nom,prenom,niveau", [
    (".", ".", "identité invalide"), ("-", "", "identité invalide"), ("123", "456", "identité invalide"),
    ("FICTIF", "", "identité invalide"), ("TEST", "Test", "ligne de test probable"), ("Xxxx", "Yasmine", "ligne de test probable"),
    ("A", "Karim", "ligne de test probable"), ("INCONNU", "Prof", "ligne de test probable"),
])
def test_detection_des_lignes_suspectes(nom, prenom, niveau):
    from server.services import si_quality as Q
    assert niveau in [g for g, _t in Q.reasons({"nom": nom, "prenom": prenom, "grade": "Médecin"})]


def test_vraies_lignes_non_suspectes():
    from server.services import si_quality as Q
    for nom, pre in (("EL FICTIF", "Youssef"), ("Ben Exemple", "Salma"), ("عبار", "محمد"), ("O'Fictif", "Lina")):
        assert Q.reasons({"nom": nom, "prenom": pre, "cin": "ZZ1", "grade": "PES"}) == []
    assert [g for g, _ in Q.reasons({"nom": "FICTIF", "prenom": "Ali"})] == ["fiche incomplète"]


def test_exclusion_definitive_memorisee_pour_les_imports_suivants(unlocked, tmp_path):
    from server.services import anomalies as AN
    from server.services import results as R
    from server.services import si_import as S
    from server.services import si_quality as Q
    db = unlocked.db
    rows = [si_row("FICTIF", "Youssef", "ZZ100001"), si_row(".", ".", ""), si_row("TEST", "Test", "ZZ900009")]
    _si(db, tmp_path, rows)
    AN.compute(db)
    sus = Q.suspects(db)
    assert [s["niveau"] for s in sus] == ["identité invalide", "ligne de test probable"]
    assert {a["type"] for a in db.q("SELECT type FROM anomaly")} >= {"si_suspect"}
    with pytest.raises(ValueError, match="motif"):
        Q.exclude(db, sus[0]["id"], "")
    for s in sus:
        Q.exclude(db, s["id"], "ligne invalide du SI")
    assert [r["nom"] for r in R.grid_rows(db, {"status": "tous"})] == ["FICTIF"]           # disparues partout
    assert not db.q("SELECT * FROM anomaly WHERE teacher_id IN (?,?)", (sus[0]["id"], sus[1]["id"]))
    # import suivant : les mêmes lignes sont ignorées automatiquement (même si la CIN de test change de casse)
    rows2 = [si_row("FICTIF", "Youssef", "ZZ100001"), si_row(".", ".", ""), si_row("Test", "TEST", "zz900009")]
    with open(make_si_xlsx(tmp_path / "b.xlsx", rows2), "rb") as fh:
        iid = S.create_draft(db, "b.xlsx", fh.read())
    pv = S.preview(db, iid)
    assert pv["n_exclues"] == 2 and pv["counts"]["nouveaux"] == 0 and pv["counts"]["absents"] == 0
    assert all("exclue définitivement" in x["reason"] for x in pv["ignorées"])
    S.commit(db, iid)
    assert db.val("SELECT count(*) FROM teacher WHERE status='actif'") == 1
    # réintégration (erreur de décision) : la fiche revient et n'est plus ignorée
    Q.reintegrate(db, sus[1]["id"])
    assert db.one("SELECT status FROM teacher WHERE id=?", (sus[1]["id"],))["status"] == "actif"
    with open(make_si_xlsx(tmp_path / "c.xlsx", rows2), "rb") as fh:
        iid = S.create_draft(db, "c.xlsx", fh.read())
    assert S.preview(db, iid)["n_exclues"] == 1


def test_vrai_vacataire_plus_jamais_propose(unlocked, tmp_path):
    from server.services import anomalies as AN
    from server.services import si_quality as Q
    db = unlocked.db
    _si(db, tmp_path, [si_row("A", "Karim", "ZZ1")])
    tid = db.val("SELECT id FROM teacher")
    AN.compute(db)
    assert Q.suspects(db) and db.one("SELECT state FROM anomaly WHERE type='si_suspect'")["state"] == "ouverte"
    Q.keep(db, tid)
    AN.compute(db)
    assert Q.suspects(db) == []
    assert db.one("SELECT state FROM anomaly WHERE type='si_suspect'")["state"] == "résolue automatiquement"


def test_nouvelles_lignes_suspectes_signalees_au_recapitulatif(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    with open(make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Youssef", "ZZ1"), si_row("xxx", "xxx", "")]), "rb") as fh:
        iid = S.create_draft(db, "a.xlsx", fh.read())
    pv = S.preview(db, iid)
    assert pv["counts"]["suspectes"] == 1 and pv["suspectes"][0]["nom"] == "xxx"


def test_api_qualite(client, tmp_path):
    h = login_client(client)
    p = make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Youssef", "ZZ1"), si_row(".", ".", "")])
    with open(p, "rb") as fh:
        iid = client.post("/api/si-imports", files={"file": ("si.xlsx", fh.read())}, headers=h).json()["id"]
    client.post(f"/api/si-imports/{iid}/commit", headers=h)
    sus = client.get("/api/si-quality/suspects").json()
    assert len(sus) == 1
    assert client.post("/api/si-quality/exclude", json={"ids": [sus[0]["id"]], "reason": "ligne vide"}, headers=h).status_code == 200
    ex = client.get("/api/si-quality/exclusions").json()
    assert ex[0]["reason"] == "ligne vide" and "nom_brut" in ex[0]["cles"]
    assert len(client.get("/api/teachers?status=tous").json()) == 1
    assert client.post(f"/api/si-quality/{sus[0]['id']}/reintegrate", headers=h).status_code == 200
    assert client.get("/api/si-quality/exclusions").json() == []
