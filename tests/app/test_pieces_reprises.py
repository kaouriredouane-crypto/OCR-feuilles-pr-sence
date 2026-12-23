"""3.29 (D-140) : pièces reprises d'une année sur l'autre, attestations de plus de 2 ans. Données fictives."""
import datetime as dt

import pytest

from .test_bundles_ocr_export import _setup, _tid
from .test_relances import _result

T = dt.date(2026, 12, 23)
CLO = [{"annee": "2026-2027", "nouvelle": "2027-2028", "at": "2027-07-10T10:00:00+00:00"}]


def _att(text, page=1, doc=1, rel="Att.pdf"):
    return {"id": doc, "rel_path": rel}, {"page": page, "text": text}


def test_date_d_attestation_la_plus_recente_date_passee():
    from server.services import carryover as CO
    doc, p = _att("Né le 12/04/1983, recruté le 01/09/2010. Validité jusqu'au 31/12/2030. Fait le 15 novembre 2024")
    det = [("Att.pdf", 1, "Attestation de travail – OCR"), ("Att.pdf", 2, "Attestation de travail"), ("Att.pdf", 3, "CV")]
    pages = {1: [p, {"page": 2, "text": "suite sans date"}, {"page": 3, "text": "2026 : fait le 01/12/2026"}]}
    assert CO.attestation_dates([doc], pages, det, T) == [{"file": "Att.pdf", "typ": "ATT_TRAVAIL", "date": "2024-11-15"}]
    assert CO.attestation_dates([doc], {1: {"erreur": "illisible"}}, det, T) == []
    assert CO.attestation_dates([doc], {1: [{"page": 1, "text": "aucune"}]}, det, T)[0]["date"] is None


@pytest.mark.parametrize("dates, vieux", [
    (["2024-12-22"], True), (["2024-12-23"], False), (["2020-01-01", "2026-01-01"], False),
    (["2020-01-01", None], False), ([], False), (["2020-01-01", "2021-01-01"], True)])
def test_plus_de_deux_ans(dates, vieux):
    from server.services import carryover as CO
    extra = {"attestations": [{"file": f"{i}.pdf", "typ": "ATT_ORDRE", "date": d} for i, d in enumerate(dates)]}
    assert bool(CO.old_attestation(extra, T)) is vieux


def test_29_fevrier():
    from server.services import carryover as CO
    assert CO.is_old("2024-02-29", dt.date(2026, 3, 1)) and not CO.is_old("2024-02-29", dt.date(2026, 2, 28))


def test_annee_de_reception():
    from server.services import carryover as CO
    assert CO.year_received("2026-12-01T10:00:00+00:00", []) == "2026-2027"
    assert CO.year_received("2027-07-20T10:00:00+00:00", CLO) == "2027-2028"      # après la clôture de juillet
    assert CO.year_received("2027-07-01T10:00:00+00:00", CLO) == "2026-2027"
    tard = [{**CLO[0], "at": "2027-10-15T10:00:00+00:00"}]                         # clôture faite en octobre
    assert CO.year_received("2027-09-20T10:00:00+00:00", tard) == "2026-2027"


def _dossier(st, tmp_path, secteur="Public"):
    """Un contrat, une attestation ancienne et une autorisation, reçus en 2026-2027."""
    from server.db import dumps
    _setup(st, tmp_path)
    db = st.db
    tid = _tid(db, "FICTIF", "Youssef")
    db.set_setting("annee_courante", "2026-2027")
    did = db.val("SELECT id FROM document WHERE rel_path LIKE 'FICTIF Youssef/%'")
    rel = db.val("SELECT rel_path FROM document WHERE id=?", (did,))
    _result(db, tid, [], rib_score=100, secteur=secteur)
    with db.tx() as c:
        c.execute("UPDATE document SET created_at='2026-11-02T09:00:00+00:00', arrived_at=NULL WHERE id=?", (did,))
        c.execute("DELETE FROM page WHERE document_id=?", (did,))
        for n, typ in enumerate(("CONTRAT", "ATT_TRAVAIL", "AUTORISATION", "AUTRE"), 1):
            c.execute("INSERT INTO page(document_id, page_no, typ) VALUES (?,?,?)", (did, n, typ))
        c.execute("INSERT INTO authorization_doc(teacher_id, file, page, annee, annee_source, created_at) "
                  "VALUES (?,?,3,'2026-2027','lue',datetime('now'))", (tid, rel))
        c.execute("UPDATE result SET extra_json=? WHERE teacher_id=? AND is_current=1",
                  (dumps({"attestations": [{"file": rel, "typ": "ATT_TRAVAIL", "date": "2020-03-01"}]}), tid))
    return db, tid, did


def test_fiche_avant_et_apres_changement_d_annee(unlocked, tmp_path):
    from server.api.fiche import fiche
    db, tid, did = _dossier(unlocked, tmp_path)
    c = fiche(db, tid)["pieces_reprises"]
    rows = {r["typ"]: r for r in c["rows"] if r["document_id"] == did}
    assert set(rows) == {"CONTRAT", "ATT_TRAVAIL", "AUTORISATION"} and c["n_reprises"] == 0
    assert rows["AUTORISATION"]["etat"] == "ok" and rows["ATT_TRAVAIL"]["etat"] == "av"
    assert "01/03/2020" in rows["ATT_TRAVAIL"]["texte"]
    db.set_setting("annee_courante", "2027-2028")
    c = fiche(db, tid)["pieces_reprises"]
    rows = {r["typ"]: r for r in c["rows"] if r["document_id"] == did}
    assert all(r["reprise"] and r["annee"] == "2026-2027" for r in rows.values())
    assert rows["AUTORISATION"]["etat"] == "ko" and "à renouveler" in rows["AUTORISATION"]["texte"]
    with db.tx() as c:                                    # l'autorisation de l'année est là : l'ancienne n'alerte plus
        c.execute("INSERT INTO authorization_doc(teacher_id, file, page, annee, annee_source, created_at) "
                  "VALUES (?,'autre.pdf',1,'2027-2028','lue',datetime('now'))", (tid,))
    r = next(r for r in fiche(db, tid)["pieces_reprises"]["rows"] if r["typ"] == "AUTORISATION")
    assert r["etat"] is None and r["texte"] == "Pour 2026-2027"


def test_dispense_rien_a_renouveler(unlocked, tmp_path):
    from server.api.fiche import fiche
    db, tid, _did = _dossier(unlocked, tmp_path, secteur="Privé")
    db.set_setting("annee_courante", "2027-2028")
    r = next(r for r in fiche(db, tid)["pieces_reprises"]["rows"] if r["typ"] == "AUTORISATION")
    assert r["etat"] is None and r["texte"] == "Pour 2026-2027"


def test_attestation_ancienne_signalee_sans_etre_redemandee(unlocked, tmp_path):
    from server.api.fiche import fiche
    from server.db import dumps
    from server.services import anomalies as AN
    db, tid, _did = _dossier(unlocked, tmp_path)
    avant = fiche(db, tid)
    AN.compute(db, [tid])
    a = db.one("SELECT * FROM anomaly WHERE teacher_id=? AND type='attestation_ancienne'", (tid,))
    assert a["state"] == "ouverte" and a["severity"] == "à vérifier" and "01/03/2020" in a["message"]
    f = fiche(db, tid)
    assert f["relances"]["a_fournir"] == avant["relances"]["a_fournir"] and "attestation" not in f["relances"]["a_fournir"]
    assert f["notes"] == avant["notes"] and f["score"] == avant["score"]
    AN.set_state(db, a["id"], "ignorée", "vérifiée par téléphone (fictif)")
    AN.compute(db)
    assert db.val("SELECT state FROM anomaly WHERE id=?", (a["id"],)) == "ignorée"
    with db.tx() as c:                                    # nouvelle attestation reçue : plus rien à signaler
        c.execute("UPDATE result SET extra_json=? WHERE teacher_id=? AND is_current=1", (dumps({"attestations": [
            {"file": "a.pdf", "typ": "ATT_TRAVAIL", "date": "2020-03-01"},
            {"file": "b.pdf", "typ": "ATT_ORDRE", "date": dt.date.today().isoformat()}]}), tid))
        c.execute("UPDATE anomaly SET state='ouverte' WHERE id=?", (a["id"],))
    AN.compute(db)
    assert db.val("SELECT state FROM anomaly WHERE id=?", (a["id"],)) == "résolue automatiquement"


def test_piece_deplacee_garde_sa_date(unlocked, tmp_path):
    from server.services import carryover as CO
    db, _tid_, did = _dossier(unlocked, tmp_path)
    d = db.one("SELECT * FROM document WHERE id=?", (did,))
    with db.tx() as c:
        c.execute("INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, piece_path, created_at) "
                  "VALUES (?,?,?,?,?,?,?,?)", (d["bundle_id"], "Ailleurs/x.pdf", d["cache_key"], d["sha256"], d["size"],
                                             d["ext"], d["piece_path"], "2028-01-01T00:00:00+00:00"))
        new = c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
        c.execute("UPDATE document SET replaced_by=? WHERE id=?", (new, did))
    assert CO._first_seen(db, db.one("SELECT * FROM document WHERE id=?", (new,))) == "2026-11-02T09:00:00+00:00"


def test_dossiers_deja_traites_completes_depuis_le_cache(unlocked, tmp_path, monkeypatch):
    from server.db import dumps, loads
    from server.services import carryover as CO
    from server.services import ocr_queue as Q
    db, tid, did = _dossier(unlocked, tmp_path)
    rel = db.val("SELECT rel_path FROM document WHERE id=?", (did,))
    with db.tx() as c:
        c.execute("UPDATE result SET extra_json=?, detail_json=? WHERE teacher_id=? AND is_current=1",
                  (dumps({"sexe": "M"}), dumps([[rel, 1, "Attestation de l'Ordre"]]), tid))
    monkeypatch.setattr(Q, "cached_pages", lambda _s, _k: [{"page": 1, "text": "Fait le 02/02/2021"}])
    assert CO.backfill(unlocked) >= 1
    x = loads(db.val("SELECT extra_json FROM result WHERE teacher_id=? AND is_current=1", (tid,)))
    assert x["sexe"] == "M" and x["attestations"] == [{"file": rel, "typ": "ATT_ORDRE", "date": "2021-02-02"}]
    assert CO.backfill(unlocked) == 0                     # une seule fois
