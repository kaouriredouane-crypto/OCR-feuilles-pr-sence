"""Contrôles de cohérence entre dossiers (3.24, D-133) : même RIB, même CIN, même fichier, heures. Données fictives."""
import pytest

from .conftest import make_si_xlsx, si_row
from .test_relances import _result

RIB_A, RIB_B = "007450000012345678901201", "007450000012345678901202"


@pytest.fixture
def trois(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    rows = [si_row("FICTIF", "Amina", "ZZ700001", grade="Docteur"), si_row("FICTIF", "Omar", "ZZ700002", grade="Docteur"),
            si_row("FICTIF", "Sara", "ZZ700003", grade="Docteur")]
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    ids = {r["prenom"]: r["id"] for r in db.q("SELECT id, prenom FROM teacher")}
    _result(db, ids["Amina"], [], rib=RIB_A, cin="ZZ700001", total_h="40", h_sem="4", semaines="10")
    _result(db, ids["Omar"], [], rib=RIB_A, cin="ZZ700002", total_h="40", h_sem="4", semaines="10")   # même RIB
    _result(db, ids["Sara"], [], rib=RIB_B, cin="ZZ700001", total_h="250", h_sem="4", semaines="10")   # CIN d'Amina
    return db, ids


def _open(db, typ=None):
    from server.services import anomalies as AN
    AN.compute(db)
    return {(a["teacher_id"], a["type"]) for a in db.q("SELECT * FROM anomaly WHERE state='ouverte'")
            if typ is None or a["type"] == typ}


def test_rib_cin_heures(trois):
    db, ids = trois
    got = _open(db)
    assert (ids["Amina"], "rib_partage") in got and (ids["Omar"], "rib_partage") in got
    assert (ids["Sara"], "rib_partage") not in got
    assert (ids["Amina"], "cin_partagee") in got and (ids["Sara"], "cin_partagee") in got
    assert (ids["Omar"], "cin_partagee") not in got
    h = [a for a in db.q("SELECT * FROM anomaly WHERE type='heures_incoherentes' AND state='ouverte'")]
    assert {a["teacher_id"] for a in h} == {ids["Sara"]} and len(h) == 2          # calcul faux + plafond 200 h
    msg = db.one("SELECT message FROM anomaly WHERE type='rib_partage' AND teacher_id=?", (ids["Amina"],))["message"]
    assert "FICTIF Omar" in msg and RIB_A not in msg and "1201" in msg             # RIB masqué dans le message


def test_correction_referme_les_deux_cotes(trois):
    from server.services import overrides as OV
    db, ids = trois
    _open(db)
    OV.correct(db, ids["Omar"], "rib", "007450000012345678909918")   # clé RIB valide (fictif)
    from server.services import anomalies as AN
    AN.compute(db, [ids["Omar"]])                     # calcul partiel après une correction : Amina aussi
    st = {(a["teacher_id"]): a["state"] for a in db.q("SELECT * FROM anomaly WHERE type='rib_partage'")}
    assert st == {ids["Amina"]: "résolue automatiquement", ids["Omar"]: "résolue automatiquement"}


def test_plafond_reglable(trois):
    from server.services import referentials as RF
    db, ids = trois
    RF.save(db, "thresholds", {"score_threshold": 70, "plafond_heures": 300})
    _open(db)
    open_h = db.q("SELECT message FROM anomaly WHERE type='heures_incoherentes' AND state='ouverte'")
    assert len(open_h) == 1 and "× 10 semaines" in open_h[0]["message"]           # plus de dépassement du plafond
    with pytest.raises(ValueError):
        RF.save(db, "thresholds", {"score_threshold": 70, "plafond_heures": 0})


def test_meme_fichier_deux_dossiers():
    from server.services import coherence as CO

    class Db:
        def q(self, sql, *a):
            return [{"document_id": 9, "teacher_id": 1, "rel_path": "x/CIN_fictive.pdf"},
                    {"document_id": 9, "teacher_id": 2, "rel_path": "x/CIN_fictive.pdf"}]
    items = [{"id": 1, "nom": "FICTIF", "prenom": "A", "departement": "D"}, {"id": 2, "nom": "FICTIF", "prenom": "B"}]
    got = CO.find(Db(), items, plafond=200)
    assert {v[0] for v in got.values()} == {1, 2} and all(v[1] == "fichier_partage" for v in got.values())
    assert "CIN_fictive.pdf" in next(iter(got.values()))[3]


def test_bloque_le_paiement_tant_quouverte(trois):
    from server.services import anomalies as AN
    from server.services import overrides as OV
    from server.services import payment as PAY
    db, ids = trois
    db.set_setting("annee_courante", "2026-2027")
    with db.tx() as c:
        for t in ids.values():
            c.execute("INSERT INTO authorization_doc(teacher_id, annee, annee_source, created_at) "
                      "VALUES (?, '2026-2027', 'lue', datetime('now'))", (t,))
    OV.validate(db, ids["Omar"])
    PAY.save_settings(db, {"taux": {"Docteur": 100}})
    why = {e["prenom"]: e["raisons"] for e in PAY.build(db)["excluded"]}
    assert why["Omar"] == ["anomalie à traiter : même rib qu'un autre enseignant"]
    _open(db)
    a = db.one("SELECT id FROM anomaly WHERE type='rib_partage' AND teacher_id=?", (ids["Omar"],))
    AN.set_state(db, a["id"], "ignorée", "comptes joints fictifs, vérifié")
    assert [x["prenom"] for x in PAY.build(db)["lines"]] == ["Omar"]
