"""Version 3.1 : journal des opérations — annuler, rétablir, dépendances, modifier. Données fictives."""
import os
import threading
import time

import pytest

from .conftest import CONTRATS, login_client, make_si_xlsx, make_zip, si_row
from .test_fiche import _result


@pytest.fixture
def app(client, tmp_path):
    hd = login_client(client)
    from server.state import get_state
    db = get_state().db

    def si(rows, name="si.xlsx"):
        with open(make_si_xlsx(tmp_path / name, rows), "rb") as fh:
            iid = client.post("/api/si-imports", files={"file": (name, fh.read())}, headers=hd).json()["id"]
        r = client.post(f"/api/si-imports/{iid}/commit", headers=hd)
        assert r.status_code == 200, r.text
        return iid
    return client, hd, db, si


def _ops(client, **q):
    return client.get("/api/operations", params=q).json()["rows"]


def _undo(client, hd, oid):
    p = client.get(f"/api/operations/{oid}/plan").json()
    r = client.post(f"/api/operations/{oid}/undo", json={"ids": p["ids"]}, headers=hd)
    assert r.status_code == 200, r.text
    return p, r.json()["id"]


def test_correction_annuler_retablir(app):
    client, hd, db, si = app
    si([si_row("FICTIF", "Annule", "ZZ800001")])
    tid = db.val("SELECT id FROM teacher")
    _result(db, tid)
    r = client.post(f"/api/teachers/{tid}/overrides", json={"field": "secteur", "value": "Privé", "comment": "essai"},
                    headers=hd)
    assert r.status_code == 200
    op = _ops(client)[0]
    assert op["kind"] == "correction" and op["label"] == "Correction « Privé/public » – FICTIF Annule"
    assert op["teachers"] == [tid] and op["modifiable"] and op["open"] == f"#/fiche?id={tid}"
    assert client.get(f"/api/teachers/{tid}").json()["values"]["secteur"] == "Privé"
    p, nid = _undo(client, hd, op["id"])
    assert p["dependents"] == []
    assert client.get(f"/api/teachers/{tid}").json()["values"]["secteur"] == "Public"
    rows = _ops(client)
    assert rows[0]["kind"] == "annulation" and rows[1]["state"] == "annulée" and rows[1]["undone_by"] == nid
    # rétablir = annuler l'annulation
    _undo(client, hd, nid)
    assert client.get(f"/api/teachers/{tid}").json()["values"]["secteur"] == "Privé"
    assert _ops(client)[0]["label"].startswith("Rétablissement")
    assert next(o for o in _ops(client) if o["id"] == op["id"])["state"] == "active"


def test_dependances_validation_et_cascade(app):
    client, hd, db, si = app
    si([si_row("FICTIF", "Cascade", "ZZ800002")])
    tid = db.val("SELECT id FROM teacher")
    _result(db, tid)
    client.post(f"/api/teachers/{tid}/overrides", json={"field": "secteur", "value": "Privé"}, headers=hd)
    corr = _ops(client)[0]
    client.post(f"/api/teachers/{tid}/validation", json={"comment": "vu"}, headers=hd)
    val = _ops(client)[0]
    assert val["kind"] == "validation"
    p = client.get(f"/api/operations/{corr['id']}/plan").json()
    assert [d["id"] for d in p["dependents"]] == [val["id"]]          # validation faite après la correction
    # liste confirmée périmée : refus
    r = client.post(f"/api/operations/{corr['id']}/undo", json={"ids": [corr["id"]]}, headers=hd)
    assert r.status_code == 400 and "relisez" in r.json()["detail"]
    _undo(client, hd, corr["id"])
    f = client.get(f"/api/teachers/{tid}").json()
    assert f["values"]["secteur"] == "Public"
    assert not db.one("SELECT 1 FROM validation WHERE teacher_id=? AND active=1", (tid,))
    assert {o["id"]: o["state"] for o in _ops(client)}[val["id"]] == "annulée"


def test_import_si_annule_avec_dossiers_dependants(app):
    client, hd, db, si = app
    si([si_row("FICTIF", "Ancien", "ZZ800010")], "si1.xlsx")
    si([si_row("FICTIF", "Ancien", "ZZ800010", dep="Pharmacie"), si_row("FICTIF", "Nouveau", "ZZ800011")], "si2.xlsx")
    imp2 = _ops(client, kind="import_si")[0]
    assert "1 nouveau(x), 1 modifié(s)" in imp2["label"]
    new = db.val("SELECT id FROM teacher WHERE prenom='Nouveau'")
    from server.services import operations as OPS
    with OPS.operation(db, "traitement", "Traitement OCR (essai)"):          # comme le fait la file OCR
        _result(db, new)
    client.post(f"/api/teachers/{new}/overrides", json={"field": "secteur", "value": "Privé"}, headers=hd)
    corr = _ops(client)[0]
    p = client.get(f"/api/operations/{imp2['id']}/plan").json()
    assert corr["id"] in [d["id"] for d in p["dependents"]]           # correction d'un enseignant créé par l'import
    _undo(client, hd, imp2["id"])
    assert db.val("SELECT count(*) FROM teacher") == 1
    assert db.val("SELECT departement FROM teacher") == "Médecine"
    assert db.val("SELECT state FROM si_import WHERE id=?", (imp2["details"]["import_id"],)) == "brouillon"
    # rétablir : l'import et la correction reviennent
    nid = _ops(client)[0]["id"]
    _undo(client, hd, nid)
    assert db.val("SELECT count(*) FROM teacher") == 2
    assert db.one("SELECT 1 FROM override WHERE teacher_id=? AND active=1", (new,))


def test_modifier_correction_puis_plus_modifiable(app):
    client, hd, db, si = app
    si([si_row("FICTIF", "Modif", "ZZ800020")])
    tid = db.val("SELECT id FROM teacher")
    _result(db, tid)
    client.post(f"/api/teachers/{tid}/overrides", json={"field": "secteur", "value": "Privé", "comment": "a"}, headers=hd)
    op = _ops(client)[0]
    f = client.get(f"/api/operations/{op['id']}/form").json()
    assert [x["name"] for x in f["fields"]] == ["value", "comment"] and f["fields"][0]["value"] == "Privé"
    r = client.post(f"/api/operations/{op['id']}/modify", json={"values": {"value": "Public", "comment": "b"}}, headers=hd)
    assert r.status_code == 200
    assert client.get(f"/api/teachers/{tid}").json()["values"]["secteur"] == "Public"
    rows = _ops(client)
    assert rows[0]["kind"] == "modification" and rows[0]["label"].startswith("Modification : Correction")
    assert not next(o for o in rows if o["id"] == op["id"])["modifiable"]     # remplacée par une plus récente
    assert client.get(f"/api/operations/{op['id']}/form").status_code == 400
    # la modification s'annule aussi
    _undo(client, hd, rows[0]["id"])
    assert client.get(f"/api/teachers/{tid}").json()["values"]["secteur"] == "Privé"


def test_actions_irreversibles_et_referentiel(app):
    client, hd, db, si = app
    si([si_row("FICTIF", "Export", "ZZ800030")])
    client.post("/api/exports/custom", json={"fields": ["nom"], "format": "csv"}, headers=hd)
    ex = _ops(client)[0]
    assert ex["kind"] == "export" and not ex["reversible"] and "quitté" in ex["reason"]
    r = client.get(f"/api/operations/{ex['id']}/plan")
    assert r.status_code == 400 and "ne peut pas être annulée" in r.json()["detail"]
    from ocr_dossiers import config as C
    client.put("/api/referentials/thresholds", json={"content": {"score_threshold": 60}}, headers=hd)
    assert C.SCORE_THRESHOLD == 60
    ref = _ops(client)[0]
    _undo(client, hd, ref["id"])
    assert C.SCORE_THRESHOLD == 80                                     # moteur remis à jour après l'annulation
    client.put("/api/appearance", json={"theme": "sombre"}, headers=hd)
    _undo(client, hd, _ops(client)[0]["id"])
    assert client.get("/api/appearance").json()["theme"] == "clair"


def test_exclusion_et_partage(app):
    client, hd, db, si = app
    si([si_row("FICTIF", "Garde", "ZZ800040"), si_row(".", ".", "")])
    sus = db.val("SELECT id FROM teacher WHERE nom='.'")
    client.post(f"/api/si-quality/{sus}/exclude", json={"reason": "ligne vide"}, headers=hd)
    assert db.val("SELECT status FROM teacher WHERE id=?", (sus,)) == "exclu"
    op = _ops(client)[0]
    assert op["modifiable"]
    client.post(f"/api/operations/{op['id']}/modify", json={"values": {"reason": "ligne de test"}}, headers=hd)
    assert db.val("SELECT reason FROM si_exclusion WHERE teacher_id=? AND active=1", (sus,)) == "ligne de test"
    _undo(client, hd, op["id"])                                        # annule l'exclusion et sa modification
    assert db.val("SELECT status FROM teacher WHERE id=?", (sus,)) != "exclu"
    client.post("/api/shares", json={"recipient": "Fictif", "sections": ["liste"]}, headers=hd)
    sh = _ops(client)[0]
    _undo(client, hd, sh["id"])
    assert db.val("SELECT count(*) FROM share") == 0


def test_import_pieces_annule(app, tmp_path):
    client, hd, db, si = app
    si([si_row("FICTIF", "Youssef", "ZZ100001")])
    z = make_zip(tmp_path / "p.zip", {"FICTIF Youssef/Contrat_FICTIF_Youssef_both.pdf":
                                      os.path.join(CONTRATS, "Contrat_FICTIF_Youssef_both.pdf")})
    with open(z, "rb") as fh:
        bid = client.put("/api/bundles/upload?name=p.zip", content=fh.read(), headers=hd).json()["id"]
    for _ in range(100):
        if db.val("SELECT state FROM source_bundle WHERE id=?", (bid,)) != "en cours":
            break
        time.sleep(0.1)
    op = _ops(client, kind="import_pieces")[0]
    assert "1 fichier(s)" in op["label"] and db.val("SELECT count(*) FROM document_link WHERE active=1") == 1
    _undo(client, hd, op["id"])
    assert db.val("SELECT count(*) FROM document") == 0 and db.val("SELECT state FROM source_bundle") == "annulé"
    _undo(client, hd, _ops(client)[0]["id"])
    assert db.val("SELECT count(*) FROM document_link WHERE active=1") == 1


def test_ecritures_d_un_autre_fil_non_enregistrees(unlocked):
    from server.services import operations as OPS
    db = unlocked.db
    started, release = threading.Event(), threading.Event()

    def background():
        started.wait(5)
        with db.tx() as c:                                             # ex. : traitement en arrière-plan
            c.execute("INSERT INTO settings(key, value_json) VALUES ('fond', '1')")
        release.set()
    t = threading.Thread(target=background)
    t.start()
    with OPS.operation(db, "parametre", "essai") as op:
        db.set_setting("premier_plan", 1)
        started.set()
        release.wait(5)
    t.join()
    keys = [r["after_json"] for r in db.q("SELECT after_json FROM op_change WHERE op_id=?", (op["id"],))]
    assert len(keys) == 1 and "premier_plan" in keys[0]


def test_fiche_historique_filtre_par_enseignant(app):
    client, hd, db, si = app
    si([si_row("FICTIF", "Un", "ZZ800050"), si_row("FICTIF", "Deux", "ZZ800051")])
    a, b = [r["id"] for r in db.q("SELECT id FROM teacher ORDER BY id")]
    for t, rib, cin in ((a, "007450000012345678901285", "ZZ800050"), (b, "007450000012345678909918", "ZZ800051")):
        _result(db, t, rib=rib, cin=cin)                               # RIB/CIN fictifs distincts (D-133)
    client.post(f"/api/teachers/{a}/validation", json={"comment": ""}, headers=hd)
    client.post(f"/api/teachers/{b}/overrides", json={"field": "secteur", "value": "Privé"}, headers=hd)
    ra = _ops(client, teacher_id=a)
    assert [o["kind"] for o in ra] == ["validation", "import_si"]


def test_annulation_impossible_sans_rien_modifier(app):
    """Donnée créée hors journal (avant la 3.1) qui dépend de l'opération : refus clair, aucune modification."""
    client, hd, db, si = app
    si([si_row("FICTIF", "Solo", "ZZ800060")])
    tid = db.val("SELECT id FROM teacher")
    _result(db, tid)                                                   # résultat sans opération (ancienne version)
    imp = _ops(client, kind="import_si")[0]
    p = client.get(f"/api/operations/{imp['id']}/plan").json()
    r = client.post(f"/api/operations/{imp['id']}/undo", json={"ids": p["ids"]}, headers=hd)
    assert r.status_code == 400 and "Rien n'a été modifié" in r.json()["detail"]
    assert db.val("SELECT count(*) FROM teacher") == 1 and _ops(client)[0]["state"] == "active"

