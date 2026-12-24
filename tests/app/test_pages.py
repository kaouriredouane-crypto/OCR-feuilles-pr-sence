"""3.33 (D-147) : pages retirées d'un PDF ou envoyées dans un autre dossier ; extraction telle que modifiée. Fictif."""
import hashlib
import io
import os
import zipfile

import fitz
import pytest

from .conftest import login_client, si_row
from .test_profils import _si, _tid

DIPLOME = "UNIVERSITE FICTIVE\nDIPLOME DE DOCTORAT EN MEDECINE\nLe Doyen atteste que le diplome est delivre a FICTIF Youssef"
TEXTS = ["CURRICULUM VITAE\nFICTIF Youssef\nFormation\nExperience professionnelle", DIPLOME, "Annexe motcache divers"]


def _pdf(texts):
    pdf = fitz.open()
    for t in texts:
        pdf.new_page().insert_text((60, 80), t.split("\n"))
    return pdf.tobytes()


def _texts(data):
    return [p.get_text() for p in fitz.open(stream=data, filetype="pdf")]


def _piece(st, name, texts, tid=None, read=True):
    from ocr_dossiers import engine
    from server.db import now_iso
    from server.services import bundles, verification
    from server.services.ocr_queue import cache_put
    data = _pdf(texts)
    sha = hashlib.sha256(data).hexdigest()
    verification.store_piece(st, sha, data)
    ck = engine._cache_key(data)
    with st.db.tx() as c:
        bid = c.execute("INSERT INTO source_bundle(imported_at, filename, state) VALUES (?, 'f.zip', 'terminé')",
                        (now_iso(),)).lastrowid
        did = c.execute("INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, piece_path, created_at) "
                        "VALUES (?,?,?,?,?,'.pdf',?,?)", (bid, name, ck, sha, len(data), bundles.piece_path(sha),
                                                          now_iso())).lastrowid
    if read:
        from ocr_dossiers.reader import TEXT_VERSION
        cache_put(st, ck, [{"page": i, "text": t, "method": "texte", "conf": 95.0, "txtv": TEXT_VERSION}
                           for i, t in enumerate(texts, 1)])
    if tid:
        bundles.assign(st.db, did, tid)
        from server.services.reclass import reanalyse_now
        reanalyse_now(st, tid)
    return did


@pytest.fixture()
def app(client, tmp_path):
    hd = login_client(client)
    from server.state import get_state
    _si(client, hd, tmp_path, [si_row("FICTIF", "Youssef", "ZZ800001"), si_row("ESSAI", "Omar", "ZZ800002")])
    st = get_state()
    tid = _tid(st.db, "FICTIF")
    return client, hd, st, tid, _piece(st, "Scans/dossier.pdf", TEXTS, tid)


def _do(app, did, action, pages, **kw):
    return app[0].post(f"/api/documents/{did}/pages/{action}", json={"pages": pages, **kw}, headers=app[1])


def _nos(app, did):
    r = app[0].get(f"/api/documents/{did}/pages").json()
    return [p["page_no"] for p in r["pages"]], r["removed"]


def _values(app, tid):
    return app[0].get(f"/api/teachers/{tid}").json()["values"]


def _export(app, tid, ids):
    r = app[0].post(f"/api/teachers/{tid}/documents/export", json={"doc_ids": ids}, headers=app[1])
    assert r.status_code == 200, r.text
    return r


def _undo_last(app):
    c, hd = app[0], app[1]
    oid = next(o["id"] for o in c.get("/api/operations").json()["rows"] if o["kind"] in ("pages_piece", "annulation"))
    p = c.get(f"/api/operations/{oid}/plan").json()
    r = c.post(f"/api/operations/{oid}/undo", json={"ids": p["ids"]}, headers=hd)
    assert r.status_code == 200, r.text


def test_page_supprimee_recalcul_extraction_annulation(app):
    c, hd, st, tid, did = app
    assert _values(app, tid)["diplome_ok"] == "Oui"
    original = _export(app, tid, [did]).content
    assert len(_texts(original)) == 3
    r = _do(app, did, "remove", [2])
    assert r.status_code == 200 and not r.json()["reading"], r.text
    assert _values(app, tid)["diplome_ok"] != "Oui"                            # la page ne compte plus
    assert _nos(app, did) == ([1, 3], [2])
    fiche = c.get(f"/api/teachers/{tid}/fiche").json()["documents"][0]
    assert [p["page_no"] for p in fiche["pages"]] == [1, 3] and fiche["removed"] == [2]
    assert not [s for s in c.get(f"/api/teachers/{tid}/sources?field=diplome_ok").json() if s["page"] == 2]
    out = _export(app, tid, [did]).content                                       # sort telle que modifiée
    assert len(_texts(out)) == 2 and not any("DOCTORAT" in t for t in _texts(out))
    assert b"DOCTORAT" not in b"".join(fitz.open(stream=out, filetype="pdf").xref_stream(x) or b""
                                       for x in range(1, fitz.open(stream=out, filetype="pdf").xref_length()))
    _undo_last(app)
    assert _values(app, tid)["diplome_ok"] == "Oui" and _nos(app, did) == ([1, 2, 3], [])
    assert _export(app, tid, [did]).content == original                         # fichier d'origine intact
    _undo_last(app)                                                             # rétablir
    assert _values(app, tid)["diplome_ok"] != "Oui"
    assert _do(app, did, "restore", [2]).status_code == 200
    assert _values(app, tid)["diplome_ok"] == "Oui" and _nos(app, did) == ([1, 2, 3], [])


def test_zip_extrait_sans_les_pages_supprimees(app):
    c, hd, st, tid, did = app
    other = _piece(st, "Scans/autre.pdf", ["Lettre une", "Lettre deux"], tid)
    _do(app, did, "remove", [1, 3])
    z = zipfile.ZipFile(io.BytesIO(_export(app, tid, [did, other]).content))
    n = {os.path.basename(i): len(_texts(z.read(i))) for i in z.namelist()}
    assert n == {"dossier.pdf": 1, "autre.pdf": 2}


def test_refus(app):
    did = app[4]
    assert "aucune page" in _do(app, did, "remove", [1, 2, 3]).text
    assert _do(app, did, "remove", []).status_code == 400
    assert _do(app, did, "remove", [9]).status_code == 400
    assert _do(app, did, "move", [1]).status_code == 400
    assert _do(app, did, "move", [1], teacher_id=app[3]).status_code == 400      # déjà son dossier
    _do(app, did, "remove", [1, 2])
    assert "aucune page" in _do(app, did, "remove", [3]).text
    with app[2].db.tx() as c:
        c.execute("UPDATE document SET ext='.jpg' WHERE id=?", (did,))
    assert "PDF" in _do(app, did, "remove", [3]).text


def test_pages_deplacees_vers_un_autre_enseignant(app):
    c, hd, st, tid, did = app
    omar = _tid(st.db, "ESSAI")
    c.put(f"/api/documents/{did}/pages/3/type", json={"typ": "CV", "scope": "page", "teacher_id": tid}, headers=hd)
    r = _do(app, did, "move", [2, 3], teacher_id=omar)
    assert r.status_code == 200, r.text
    new = r.json()["document_id"]
    assert not r.json()["reading"]                                              # déjà lues : pas de nouvelle lecture
    d = c.get(f"/api/teachers/{omar}/fiche").json()["documents"]
    assert [x["id"] for x in d] == [new] and d[0]["rel_path"].endswith("dossier (p. 2-3).pdf")
    assert [p["typ"] for p in d[0]["pages"]] == ["DIPLOME", "CV"]               # type imposé repris
    assert _values(app, omar)["diplome_ok"] == "Oui" and _values(app, tid)["diplome_ok"] != "Oui"
    assert len(_texts(_export(app, omar, [new]).content)) == 2
    assert _nos(app, did) == ([1], [2, 3])
    _undo_last(app)
    assert c.get(f"/api/teachers/{omar}/fiche").json()["documents"] == []
    assert _nos(app, did) == ([1, 2, 3], []) and _values(app, tid)["diplome_ok"] == "Oui"


def test_fichier_non_attribue_et_recherche(app):
    c, hd, st, tid, did = app
    libre = _piece(st, "Scans/scan 0012.pdf", ["Page une zebulon", "Page deux motrare"])
    st.search.flush() if hasattr(st.search, "flush") else None
    from server.services import textsearch as T
    idx = T.get(st)
    from server.services.ocr_queue import cache_get
    ck = st.db.val("SELECT cache_key FROM document WHERE id=?", (libre,))
    idx._add(ck, cache_get(st, ck), "x")
    assert T.search(st, "motrare")["total"] == 1
    assert _do(app, libre, "remove", [2]).status_code == 200
    assert T.search(st, "motrare")["total"] == 0 and T.search(st, "zebulon")["rows"][0]["pages"] == [1]
    from server.services import reserve
    assert "motrare" not in reserve._doc_text(st, st.db.one("SELECT * FROM document WHERE id=?", (libre,)))
    _undo_last(app)
    assert _nos(app, libre) == ([1, 2], [])


def test_copies_identiques_renommage_et_reclassement(app):
    c, hd, st, tid, did = app
    copie = _piece(st, "Copie/dossier.pdf", TEXTS, tid)
    # même contenu exactement (la date interne du PDF peut différer d'une seconde à l'autre)
    with st.db.tx() as cx:
        cx.execute("UPDATE document SET (cache_key, sha256, piece_path) = (SELECT cache_key, sha256, piece_path FROM document "
                   "WHERE id=?) WHERE id=?", (did, copie))
    _do(app, did, "remove", [2])
    assert _nos(app, copie)[1] == [2] and _values(app, tid)["diplome_ok"] != "Oui"
    c.put(f"/api/documents/{did}/pages/1/type", json={"typ": "auto", "scope": "document", "teacher_id": tid}, headers=hd)
    assert _nos(app, did)[1] == [2]                                             # reclasser la pièce ne remet pas la page
    from server.services import pages as PG
    libre = _piece(st, "Renomme/dossier.pdf", TEXTS)
    with st.db.tx() as cx:
        PG.carry_over(cx, did, libre)
    assert _nos(app, libre)[1] == [2]


def test_partage_sans_la_page_supprimee(app):
    c, hd, st, tid, did = app
    from server.services import pages as PG
    from server.services import shares as SH
    _do(app, did, "remove", [2])
    share = {"filters_json": "{}", "show_cin": 0, "show_rib": 0, "allow_pieces": 1}
    assert SH.fiche_data(st.db, share, tid)["documents"][0]["page_nos"] == [1, 3]
    assert c.get(f"/api/documents/{did}/pages/2/thumb").content.startswith(b"\x89PNG")
    assert PG.label([2, 3, 4, 7]) == "2-4, 7"
