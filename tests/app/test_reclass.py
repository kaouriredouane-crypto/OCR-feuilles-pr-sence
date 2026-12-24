"""Version 3.3 : reclasser une page (ex. CV lu comme diplôme) et ajouter une pièce sur un champ. Données fictives."""
import pytest

from .conftest import login_client, make_si_xlsx, si_row

DIPLOME_TXT = ("UNIVERSITE FICTIVE\\nDIPLOME DE DOCTORAT EN MEDECINE\\nLe Doyen atteste que le diplome est delivre a "
               "Monsieur FICTIF Reclasse\\nVu le dahir portant loi")


@pytest.fixture
def dossier(client, tmp_path):
    hd = login_client(client)
    from server.db import now_iso
    from server.services import bundles
    from server.services.ocr_queue import cache_put
    from server.state import get_state
    st = get_state()
    db = st.db
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Reclasse", "ZZ900001")]), "rb") as fh:
        iid = client.post("/api/si-imports", files={"file": ("si.xlsx", fh.read())}, headers=hd).json()["id"]
    client.post(f"/api/si-imports/{iid}/commit", headers=hd)
    tid = db.val("SELECT id FROM teacher")
    with db.tx() as c:
        bid = c.execute("INSERT INTO source_bundle(imported_at, filename, state) VALUES (?, 'fictif.zip', 'terminé')",
                        (now_iso(),)).lastrowid
        did = c.execute("INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, created_at) VALUES "
                        "(?, 'FICTIF Reclasse/piece_scannee.pdf', 'ck-reclasse', 'sha-reclasse', 1000, '.pdf', ?)",
                        (bid, now_iso())).lastrowid
    bundles.assign(db, did, tid)
    cache_put(st, "ck-reclasse", [{"page": 1, "text": DIPLOME_TXT.replace("\\\\n", "\\n"), "method": "texte", "conf": 95.0},
                                  {"page": 2, "text": "", "method": "texte", "conf": 0.0}])
    from server.services.reclass import reanalyse_now
    assert reanalyse_now(st, tid)
    return client, hd, db, tid, did


def _fiche(client, tid):
    return client.get(f"/api/teachers/{tid}").json()["values"]


def test_reclasser_une_page_en_cv_puis_annuler(dossier):
    client, hd, db, tid, did = dossier
    assert _fiche(client, tid)["cv"] == "Non"
    pages = client.get(f"/api/documents/{did}/pages").json()["pages"]
    assert pages[0]["typ"] == "DIPLOME" and pages[0]["forced"] is None
    r = client.put(f"/api/documents/{did}/pages/1/type", json={"typ": "CV", "scope": "page", "teacher_id": tid}, headers=hd)
    assert r.status_code == 200 and r.json()["reanalysed"]
    assert _fiche(client, tid)["cv"] == "Oui"                                   # la pièce compte désormais comme CV
    pages = client.get(f"/api/documents/{did}/pages").json()["pages"]
    assert pages[0]["typ"] == "CV" and pages[0]["forced"] == "CV"
    op = client.get("/api/operations").json()["rows"][0]
    assert op["kind"] == "reclassement" and "page 1" in op["label"] and "CV" in op["label"]
    p = client.get(f"/api/operations/{op['id']}/plan").json()
    client.post(f"/api/operations/{op['id']}/undo", json={"ids": p["ids"]}, headers=hd)
    assert _fiche(client, tid)["cv"] == "Non"
    pages = client.get(f"/api/documents/{did}/pages").json()["pages"]
    assert pages[0]["typ"] == "DIPLOME" and pages[0]["forced"] is None          # libellé de page recalculé
    # rétablir
    nid = client.get("/api/operations").json()["rows"][0]["id"]
    p = client.get(f"/api/operations/{nid}/plan").json()
    client.post(f"/api/operations/{nid}/undo", json={"ids": p["ids"]}, headers=hd)
    assert _fiche(client, tid)["cv"] == "Oui"


def test_toute_la_piece_et_retour_au_classement_automatique(dossier):
    client, hd, db, tid, did = dossier
    client.put(f"/api/documents/{did}/pages/1/type", json={"typ": "CV", "scope": "document", "teacher_id": tid}, headers=hd)
    pages = client.get(f"/api/documents/{did}/pages").json()["pages"]
    assert [p["forced"] for p in pages] == ["CV", "CV"]
    client.put(f"/api/documents/{did}/pages/1/type", json={"typ": "auto", "scope": "document", "teacher_id": tid}, headers=hd)
    assert _fiche(client, tid)["cv"] == "Non"
    assert client.put(f"/api/documents/{did}/pages/1/type", json={"typ": "XXX", "teacher_id": tid}, headers=hd).status_code == 400


def test_classement_du_moteur_inchange_hors_analyse(dossier):
    """L'interception n'existe que pendant l'analyse du dossier concerné."""
    client, hd, db, tid, did = dossier
    from ocr_dossiers import extract as E
    orig = E.classify
    client.put(f"/api/documents/{did}/pages/1/type", json={"typ": "CV", "scope": "page", "teacher_id": tid}, headers=hd)
    assert E.classify is orig and E.classify(DIPLOME_TXT.replace("\\\\n", "\\n"), "x.pdf")[0] == "DIPLOME"


def test_ajouter_une_piece_sur_le_champ_cv(dossier, tmp_path):
    client, hd, db, tid, did = dossier
    from server.services import bundles
    r = client.post(f"/api/teachers/{tid}/documents", data={"typ": "CV", "field": "cv"},
                    files={"file": ("cv_fictif.pdf", b"%PDF-1.4 fictif")}, headers=hd)
    assert r.status_code == 200, r.text
    d = r.json()
    new = d["document_id"]
    assert d["queued"] is True                                                  # lecture OCR lancée
    assert new in [x["id"] for x in bundles.teacher_documents(db, tid)]
    assert db.one("SELECT typ FROM page_type_override WHERE document_id=? AND active=1 AND page_no IS NULL", (new,))["typ"] == "CV"
    assert db.val("SELECT rel_path FROM document WHERE id=?", (new,)).startswith("Ajouts manuels/")
    op = [o for o in client.get("/api/operations").json()["rows"] if o["kind"] == "ajout_piece"][0]
    assert "cv_fictif.pdf" in op["label"] and "« CV »" in op["label"]
    r = client.post(f"/api/teachers/{tid}/documents", data={"typ": "CV"}, files={"file": ("x.exe", b"MZ")}, headers=hd)
    assert r.status_code == 400 and "Format" in r.json()["detail"]
    # annuler l'ajout : la pièce n'est plus rattachée
    from server.state import get_state
    st = get_state()
    if st.ocr:
        st.ocr.stop()
    with db.tx() as c:
        c.execute("UPDATE ocr_job SET state='annulé'")
    p = client.get(f"/api/operations/{op['id']}/plan").json()
    r = client.post(f"/api/operations/{op['id']}/undo", json={"ids": p["ids"]}, headers=hd)
    assert r.status_code == 200, r.text
    assert new not in [x["id"] for x in bundles.teacher_documents(db, tid)]


def test_types_proposes_par_champ(client):
    login_client(client)
    d = client.get("/api/doc-types").json()
    assert {"typ": "CV", "label": "CV"} in d["types"] and d["fields"]["cv"] == ["CV"]
    assert d["fields"]["attest_m"][0] == "ATT_TRAVAIL"


def test_declarations_reclassees_une_fois_sans_relecture(unlocked, tmp_path):
    """3.30 (D-143) : dossiers déjà lus corrigés depuis le cache ; type imposé à la main respecté."""
    from server.services import ocr_queue as Q
    from server.services import reclass as RC

    from .test_bundles_ocr_export import _setup, _tid
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    tid = _tid(db, "FICTIF", "Youssef")
    from server.services import bundles, referentials
    docs = bundles.teacher_documents(db, tid)
    d = docs[0]
    with db.tx() as c:
        c.execute("UPDATE document SET rel_path='Autorisations et DSH 26-27/FICTIF Youssef DSH.pdf' WHERE id=?", (d["id"],))
    pages = [{"page": 1, "method": "texte", "conf": 95.0,
              "text": "DECLARATION SUR L'HONNEUR\nautorisation 2026-2027, est autorisé"}]
    for x in docs:
        Q.cache_put(st, x["cache_key"], pages if x["id"] == d["id"] else [])
    docs = bundles.teacher_documents(db, tid)
    Q.analyse_and_store(st, tid, docs, {x["id"]: Q.cache_get(st, x["cache_key"]) for x in docs}, None,
                        referentials.grade_table(db))

    def typ():
        return db.val("SELECT typ FROM page WHERE document_id=? AND page_no=1", (d["id"],))

    def old():                                             # état laissé par une version précédente
        with db.tx() as c:
            c.execute("UPDATE page SET typ='AUTORISATION' WHERE document_id=?", (d["id"],))
            c.execute("DELETE FROM settings WHERE key=?", (RC.DSH_DONE,))
    assert typ() == "ENGAGEMENT"
    old()
    assert RC.fix_declarations(st) == 1 and typ() == "ENGAGEMENT"
    assert RC.fix_declarations(st) == 0                       # une seule fois
    assert not db.val("SELECT count(*) FROM authorization_doc WHERE teacher_id=?", (tid,))
    old()
    RC.set_page_type(db, d["id"], 1, "AUTORISATION")
    assert RC.fix_declarations(st) == 0 and typ() == "AUTORISATION"
