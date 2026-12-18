"""D-124 : dispense d'autorisation appliquée aux valeurs AFFICHÉES (corrections comprises), confirmation manuelle.
Données fictives."""
import pytest

from .conftest import make_si_xlsx, si_row


def _result(db, tid, notes, **vals):
    from server.db import dumps
    base = {"grade_check": "Conforme", "_grade_etat": "OK", "cin": "ZZ300001", "contrat": "Oui – signé et légalisé",
            "_contrat_etat": "OK", "rib": "007450000012345678901234", "rib_score": 100, "secteur": "Public",
            "piece_i": "Non", "score": 90}
    base.update(vals)
    with db.tx() as c:
        c.execute("UPDATE result SET is_current=0 WHERE teacher_id=?", (tid,))
        c.execute("INSERT INTO result(teacher_id, computed_at, values_json, doubtful_json, notes_json, detail_json, "
                  "score, is_current, aut_scanned, extra_json) VALUES (?, datetime('now'), ?, '[]', ?, '[]', 90, 1, 1,"
                  " '{}')", (tid, dumps(base), dumps(notes)))


@pytest.fixture
def one(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Amal", "ZZ300001")]), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    return db, db.val("SELECT id FROM teacher")


def _aut(db, tid):
    from server.api.fiche import fiche
    f = fiche(db, tid)
    return f["autorisations"], f["notes"]


def test_public_sans_autorisation_puis_secteur_corrige_en_prive(one):
    from server.services import anomalies as AN
    from server.services import overrides as OV
    db, tid = one
    _result(db, tid, ["Pièces manquantes : CV, Autorisation"])
    a, notes = _aut(db, tid)
    assert a["etat"] == "ko" and notes == ["Pièces manquantes : CV, Autorisation"]
    OV.correct(db, tid, "secteur", "Privé")
    a, notes = _aut(db, tid)
    assert a["verdict"] == "Autorisation non requise (secteur privé)" and a["etat"] == "ok"
    assert notes == ["Pièces manquantes : CV"]
    AN.compute(db, [tid])
    assert not db.q("SELECT id FROM anomaly WHERE teacher_id=? AND type='autorisation' AND state='ouverte'", (tid,))


def test_prive_corrige_en_militaire_redevient_exige(one):
    from server.services import overrides as OV
    db, tid = one
    _result(db, tid, [], secteur="Privé")
    assert _aut(db, tid)[0]["etat"] == "ok"
    OV.correct(db, tid, "secteur", "Militaire")
    a, notes = _aut(db, tid)
    assert a["etat"] == "ko" and notes == ["Pièces manquantes : Autorisation"]


def test_ordre_seul_a_confirmer_puis_confirme(one):
    from server.api.fiche import DispenseIn, set_dispense
    from server.services import anomalies as AN
    from server.state import get_state
    db, tid = one
    _result(db, tid, ["Autorisation non requise ? (attestation de l'ordre) – à confirmer"],
            piece_i="Attestation de l'Ordre")
    a, _n = _aut(db, tid)
    assert a["etat"] == "av" and "à confirmer" in a["verdict"] and a["dispense"]["code"] == "a_confirmer"
    AN.compute(db, [tid])
    assert db.q("SELECT id FROM anomaly WHERE teacher_id=? AND type='autorisation' AND state='ouverte'", (tid,))
    assert get_state().db is db
    f = set_dispense(tid, DispenseIn(confirm=True, comment="démission vérifiée (fictif)"))
    a = f["autorisations"]
    assert a["etat"] == "ok" and a["verdict"] == "Autorisation non requise (attestation de l'ordre, confirmé)"
    assert not any(n.startswith("Autorisation non requise ?") for n in f["notes"])
    assert not db.q("SELECT id FROM anomaly WHERE teacher_id=? AND type='autorisation' AND state='ouverte'", (tid,))
    assert any("Autorisation non requise : confirmé" in e["text"] for e in f["history"])
    # la confirmation survit à une nouvelle analyse (relance OCR)
    _result(db, tid, [], piece_i="Attestation de l'Ordre")
    assert _aut(db, tid)[0]["etat"] == "ok"
    f = set_dispense(tid, DispenseIn(confirm=False))
    assert f["autorisations"]["etat"] == "av"


def test_rien_a_confirmer_refuse(one):
    from server.services import overrides as OV
    db, tid = one
    _result(db, tid, [], piece_i="Attestation de retraite")
    assert _aut(db, tid)[0]["verdict"] == "Autorisation non requise (retraité)"
    with pytest.raises(OV.CorrectionError, match="Rien à confirmer"):
        OV.set_dispense(db, tid, True)


def test_grille_et_tableau_de_bord(one):
    from server.services import results as R
    db, tid = one
    _result(db, tid, ["Pièces manquantes : Autorisation"], piece_i="Démission acceptée", secteur="Militaire")
    row = next(r for r in R.grid_rows(db, {"status": "tous"}) if r["id"] == tid)
    assert row["aut_verdict"] == "Autorisation non requise (démission acceptée)" and row["_st"]["aut_verdict"] == "ok"
    assert "Pièces manquantes" not in row["obs"]


def test_militaire_compatible_avec_somme_du_si(one):
    from server.services.anomalies import crosscheck
    out = crosscheck({"n_somme": "1234567"}, {"secteur": "Militaire"}, {})
    assert not [o for o in out if o[0] == "Privé/public"]
    out = crosscheck({"n_cnss": "123"}, {"secteur": "Militaire"}, {})
    assert [o for o in out if o[0] == "Privé/public"]
