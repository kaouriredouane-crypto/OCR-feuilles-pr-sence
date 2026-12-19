"""Revue rapide par lot (3.17, D-126) : files par champ, ordre, acceptation = correction historisée. Données fictives."""
import pytest

from .conftest import login_client, make_si_xlsx, si_row


def _result(db, tid, doubtful, score, **vals):
    from server.db import dumps
    base = {"grade_check": "Conforme", "_grade_etat": "OK", "cin": "ZZ300001", "contrat": "Oui – signé et légalisé",
            "_contrat_etat": "OK", "rib": "007450000012345678901234", "rib_score": 100, "secteur": "Public",
            "score": score}
    base.update(vals)
    with db.tx() as c:
        c.execute("UPDATE result SET is_current=0 WHERE teacher_id=?", (tid,))
        c.execute("INSERT INTO result(teacher_id, computed_at, values_json, doubtful_json, notes_json, detail_json, "
                  "score, is_current, aut_scanned, extra_json) VALUES (?, datetime('now'), ?, ?, '[]', '[]', ?, 1, 1,"
                  " '{}')", (tid, dumps(base), dumps(doubtful), score))


@pytest.fixture
def trois(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    rows = [si_row("FICTIF", "Amal", "ZZ300001"), si_row("FICTIF", "Badr", "ZZ300002"), si_row("FICTIF", "Chama", "ZZ300003")]
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    ids = {r["prenom"]: r["id"] for r in db.q("SELECT id, prenom FROM teacher")}
    _result(db, ids["Amal"], ["cin", "annee"], 60, annee="2026-2027")
    _result(db, ids["Badr"], ["cin"], 95, cin="ZZ300002")
    _result(db, ids["Chama"], [], 80, contrat="Signé – légalisation à vérifier", _contrat_etat="AV")
    return db, ids


def test_files_par_champ_et_ordre_les_plus_complets_dabord(trois):
    from server.services import review as RV
    db, ids = trois
    s = {x["field"]: x["count"] for x in RV.summary(db)}
    assert s == {"cin": 2, "contrat": 1, "annee": 1}
    q = RV.queue(db, "cin")
    assert [x["teacher_id"] for x in q] == [ids["Badr"], ids["Amal"]]          # score 95 avant 60
    with pytest.raises(ValueError):
        RV.queue(db, "nom")


def test_accepter_puis_annuler_au_journal(trois):
    from server.api.fiche import apply_correction
    from server.services import operations as OPS
    from server.services import review as RV
    db, ids = trois
    apply_correction(db, ids["Badr"], "cin", "ZZ300002", "vérifié (revue rapide)")
    assert [x["teacher_id"] for x in RV.queue(db, "cin")] == [ids["Amal"]]
    o = db.one("SELECT * FROM override WHERE teacher_id=? AND active=1", (ids["Badr"],))
    assert o["field"] == "cin" and o["comment"] == "vérifié (revue rapide)"
    op = db.one("SELECT id FROM operation ORDER BY id DESC LIMIT 1")
    OPS.undo(db, op["id"])
    assert len(RV.queue(db, "cin")) == 2                                    # annulée : le dossier revient dans la file


def test_dossier_valide_exclu(trois):
    from server.services import overrides as OV
    from server.services import review as RV
    db, ids = trois
    OV.validate(db, ids["Badr"], "fictif")
    assert [x["teacher_id"] for x in RV.queue(db, "cin")] == [ids["Amal"]]


def test_api_revue(client, data_dir, tmp_path):
    h = login_client(client)
    from server.services import si_import as S
    from server.state import get_state
    db = get_state().db
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Driss", "ZZ300004")]), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    tid = db.val("SELECT id FROM teacher")
    _result(db, tid, [], 70, contrat="Signature à vérifier", _contrat_etat="AV")
    assert client.get("/api/review/summary").json() == [{"field": "contrat", "label": "Contrat", "count": 1}]
    q = client.get("/api/review/contrat").json()
    assert q["choices"][0] == "Oui – signé et légalisé" and q["items"][0]["teacher_id"] == tid
    assert client.get(f"/api/review/contrat/source/{tid}").json() is None          # aucune pièce fictive rattachée
    r = client.post("/api/review", headers=h, json={"teacher_id": tid, "field": "contrat",
                                                     "value": "Oui – signé et légalisé", "changed": True})
    assert r.status_code == 200
    assert client.get("/api/review/summary").json() == []
    r = client.post("/api/review", headers=h, json={"teacher_id": tid, "field": "contrat", "value": "Signé",
                                                     "changed": False})
    assert r.status_code == 400 and "verdict" in r.json()["detail"]                 # verdict hors liste refusé
    r = client.post("/api/review", headers=h, json={"teacher_id": tid, "field": "rib", "value": "123", "changed": True})
    assert r.status_code == 400 and "24 chiffres" in r.json()["detail"]
