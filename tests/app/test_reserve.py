"""Version 3.4 : réserve des fichiers non attribués (enseignant absent de l'extrait SI), rapprochement aux imports SI
suivants et après lecture du contenu (CIN → rattaché ; nom et prénom → proposé). Données fictives."""
import pytest

from .conftest import login_client, make_si_xlsx, si_row


def _import_si(client, hd, tmp_path, rows, name="si.xlsx"):
    with open(make_si_xlsx(tmp_path / name, rows), "rb") as fh:
        iid = client.post("/api/si-imports", files={"file": (name, fh.read())}, headers=hd).json()["id"]
    r = client.post(f"/api/si-imports/{iid}/commit", headers=hd)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def lot(client, tmp_path):
    hd = login_client(client)
    from server.db import now_iso
    from server.services import bundles
    from server.state import get_state
    st = get_state()
    db = st.db
    _import_si(client, hd, tmp_path, [si_row("FICTIF", "Present", "ZZ900010")])
    names = ["Scans/INCONNU Absent.pdf", "Scans/AUTRE Futur.pdf", "Scans/scan_0003.pdf", "Scans/scan_0004.pdf"]
    ids = {}
    with db.tx() as c:
        bid = c.execute("INSERT INTO source_bundle(imported_at, filename, state) VALUES (?, 'fictif.zip', 'terminé')",
                        (now_iso(),)).lastrowid
        for i, n in enumerate(names):
            ids[n.split("/")[1].split(".")[0]] = c.execute(
                "INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, created_at) VALUES "
                "(?,?,?,?, 1000, '.pdf', ?)", (bid, n, f"ck-reserve-{i}", f"sha-reserve-{i}", now_iso())).lastrowid
    bundles.rematch(db)
    return client, hd, st, ids


def _unassigned(client):
    return {d["rel_path"] for d in client.get("/api/documents/unassigned").json()}


def _undo_last(client, hd):
    op = client.get("/api/operations").json()["rows"][0]
    p = client.get(f"/api/operations/{op['id']}/plan").json()
    r = client.post(f"/api/operations/{op['id']}/undo", json={"ids": p["ids"]}, headers=hd)
    assert r.status_code == 200, r.text
    return op


def test_mise_en_reserve_retour_et_annulation(lot):
    client, hd, st, ids = lot
    assert len(_unassigned(client)) == 4
    r = client.post("/api/reserve", json={"doc_ids": [ids["INCONNU Absent"], ids["AUTRE Futur"]],
                                         "motif": "absents de l'extrait SI"}, headers=hd)
    assert r.status_code == 200 and r.json()["reserved"] == 2
    assert _unassigned(client) == {"Scans/scan_0003.pdf", "Scans/scan_0004.pdf"}
    res = client.get("/api/reserve").json()
    assert res["total"] == 2 and res["to_read"] == 2
    assert {x["read"] for x in res["rows"]} == {"à lire"} and res["rows"][0]["motif"] == "absents de l'extrait SI"
    op = client.get("/api/operations").json()["rows"][0]
    assert op["kind"] == "reserve" and op["label"] == "2 fichiers mis en réserve"
    # remettre un fichier dans la liste des non attribués
    client.post("/api/reserve/release", json={"doc_ids": [ids["AUTRE Futur"]]}, headers=hd)
    assert "Scans/AUTRE Futur.pdf" in _unassigned(client) and client.get("/api/reserve").json()["total"] == 1
    _undo_last(client, hd)                                             # annule le retour
    assert client.get("/api/reserve").json()["total"] == 2
    # annuler la mise en réserve : les deux fichiers reviennent dans la liste
    ops = client.get("/api/operations").json()["rows"]
    mise = next(o for o in ops if o["kind"] == "reserve" and o["state"] == "active")
    p = client.get(f"/api/operations/{mise['id']}/plan").json()
    assert client.post(f"/api/operations/{mise['id']}/undo", json={"ids": p["ids"]}, headers=hd).status_code == 200
    assert len(_unassigned(client)) == 4 and client.get("/api/reserve").json()["total"] == 0


def test_contenu_lu_cin_rattache_nom_propose(lot):
    client, hd, st, ids = lot
    from server.services import bundles
    from server.services import reserve as RSV
    from server.services.ocr_queue import cache_put
    db = st.db
    tid = db.val("SELECT id FROM teacher")
    cache_put(st, "ck-reserve-2", [{"page": 1, "text": "ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\nN° ZZ 900010",
                                    "method": "ocr", "conf": 90.0}])
    cache_put(st, "ck-reserve-3", [{"page": 1, "text": "ATTESTATION\nNous attestons que Monsieur FICTIF Present "
                                    "a enseigné", "method": "ocr", "conf": 90.0}])
    r = client.post("/api/reserve", json={"doc_ids": [ids["scan_0003"], ids["scan_0004"]]}, headers=hd).json()
    assert r["reserved"] == 2 and r["auto"] == 1 and r["proposals"] == 1
    # CIN de l'extrait trouvé dans le contenu : rattaché directement (lien « contenu »)
    assert ids["scan_0003"] in {d["id"] for d in bundles.teacher_documents(db, tid)}
    assert db.val("SELECT kind FROM document_link WHERE document_id=? AND active=1", (ids["scan_0003"],)) == "contenu"
    res = client.get("/api/reserve").json()
    assert res["total"] == 1 and res["read"] == 1
    prop = res["rows"][0]["proposals"][0]
    assert res["rows"][0]["id"] == ids["scan_0004"] and prop["teacher_id"] == tid and prop["reason"] == RSV.R_NAME
    assert res["recent"][0]["reason"] == RSV.R_CIN
    # confirmer la proposition → rattaché ; la réserve est vide ; annuler → la proposition revient
    assert client.post(f"/api/reserve/matches/{prop['id']}", json={"accept": True}, headers=hd).status_code == 200
    assert client.get("/api/reserve").json()["total"] == 0
    assert ids["scan_0004"] in {d["id"] for d in bundles.teacher_documents(db, tid)}
    _undo_last(client, hd)
    res = client.get("/api/reserve").json()
    assert res["total"] == 1 and res["rows"][0]["proposals"][0]["id"] == prop["id"]
    # rejeter : plus jamais reproposé, même après une nouvelle recherche
    client.post(f"/api/reserve/matches/{prop['id']}", json={"accept": False}, headers=hd)
    assert client.get("/api/reserve").json()["rows"][0]["proposals"] == []
    client.post("/api/reserve/scan", headers=hd)
    assert client.get("/api/reserve").json()["rows"][0]["proposals"] == []
    # une proposition déjà tranchée ne peut plus être décidée
    assert client.post(f"/api/reserve/matches/{prop['id']}", json={"accept": True}, headers=hd).status_code == 400


def test_import_si_suivant_rattache_et_propose(lot, tmp_path):
    client, hd, st, ids = lot
    from server.services import bundles
    from server.services import reserve as RSV
    db = st.db
    client.post("/api/reserve", json={"doc_ids": [ids["INCONNU Absent"], ids["AUTRE Futur"]]}, headers=hd)
    imp = _import_si(client, hd, tmp_path, [si_row("FICTIF", "Present", "ZZ900010"),
                                            si_row("INCONNU", "Absent", "ZZ900011"),
                                            si_row("AUTRE", "Different", "ZZ900012")], name="si2.xlsx")
    assert imp["reserve"] == {"auto": 1, "proposals": 1}
    t_absent = db.val("SELECT id FROM teacher WHERE nom='INCONNU'")
    t_autre = db.val("SELECT id FROM teacher WHERE nom='AUTRE'")
    assert ids["INCONNU Absent"] in {d["id"] for d in bundles.teacher_documents(db, t_absent)}
    res = client.get("/api/reserve").json()
    assert res["total"] == 1 and res["rows"][0]["id"] == ids["AUTRE Futur"]
    assert [(p["teacher_id"], p["reason"]) for p in res["rows"][0]["proposals"]] == [(t_autre, RSV.R_POSSIBLE)]
    assert res["recent"][0]["reason"] == RSV.R_FILE and res["recent"][0]["teacher_id"] == t_absent
    op = next(o for o in client.get("/api/operations").json()["rows"] if o["kind"] == "import_si")
    assert "réserve : 1 fichier(s) rattaché(s)" in op["label"]


def test_cin_dans_un_texte():
    from server.services.reserve import cins_in
    assert cins_in("CIN : ZZ 900010 – né le 01/01/1980") == {"ZZ900010"}
    assert "AB123456" in cins_in("IDMAR<<AB123456<<<<") and cins_in("page 12, 2026") == set()


def test_lecture_de_fond_puis_rapprochement(lot, monkeypatch):
    """La file OCR lit les fichiers en réserve quand elle est libre, puis les rapproche (opération du journal)."""
    client, hd, st, ids = lot
    import concurrent.futures as cf

    from server.services import bundles
    from server.services import ocr_queue as Q
    client.post("/api/reserve", json={"doc_ids": [ids["scan_0003"]]}, headers=hd)

    class Pool:
        def submit(self, fn, name, data):
            f = cf.Future()
            f.set_result([{"page": 1, "text": "CARTE NATIONALE ZZ900010", "method": "ocr", "conf": 90.0}])
            return f
    monkeypatch.setattr(bundles, "read_piece", lambda state, d: b"%PDF fictif")
    runner = Q.OcrRunner(st, tessdata=None, workers=1)
    runner._pool = Pool()
    assert runner._reserve_tick() is True
    assert runner._reserve_tick() is False                              # tout est lu : rien à faire
    tid = st.db.val("SELECT id FROM teacher WHERE nom='FICTIF'")
    assert ids["scan_0003"] in {d["id"] for d in bundles.teacher_documents(st.db, tid)}
    assert client.get("/api/operations").json()["rows"][0]["kind"] == "reserve_auto"
