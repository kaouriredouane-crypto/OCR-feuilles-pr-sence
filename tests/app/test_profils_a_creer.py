"""3.31 (D-144) : profils proposés à partir des fichiers importés, création, export Excel. Noms fictifs."""
import io

import openpyxl
import pytest

from .conftest import login_client, si_row
from .test_profils import _si, _tid


def _docs(db, *paths):
    ids = []
    with db.tx() as c:
        bid = c.execute("INSERT INTO source_bundle(imported_at, filename, state) VALUES ('2026-12-01T09:00:00+00:00', "
                        "'f.zip', 'terminé')").lastrowid
        for p in paths:
            ids.append(c.execute("INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, created_at) VALUES "
                                 "(?,?,?,?,10,'.pdf','2026-12-01')", (bid, p, "ck-" + p, "sha-" + p)).lastrowid)
    from server.services import bundles
    bundles.rematch(db)
    return bid, ids


@pytest.fixture()
def app(client, tmp_path):
    hd = login_client(client)
    from server.state import get_state
    _si(client, hd, tmp_path, [si_row("FICTIF", "Youssef", "ZZ800001"), si_row("ESSAI", "Omar", "ZZ800002"),
                               si_row("MODELE", "Hind", "ZZ800003")])
    return client, hd, get_state()


@pytest.mark.parametrize("chemin, attendu, sur", [
    ("Autorisations et DSH 26-27/Déclarations sur l'honneur/NOUVEL Karim DSH.pdf", ("NOUVEL", "Karim"), True),
    ("RIB/Karim NOUVEL_RIB_2026.pdf", ("NOUVEL", "Karim"), True),
    ("NOUVEL Karim/CIN recto.pdf", ("NOUVEL", "Karim"), True),                      # nom du dossier
    ("Dr EL NOUVEL Karim Amine - contrat signé.pdf", ("EL NOUVEL", "Karim Amine"), True),
    ("DSH-NOUVEL-Karim.pdf", ("NOUVEL", "Karim"), True),
    ("MODELE YOUSSEF.pdf", ("MODELE", "Youssef"), True),                            # nom et prénom déjà connus
    ("YOUSSEF MODELE.pdf", ("MODELE", "Youssef"), True),
    ("el nouvel karim.pdf", ("EL NOUVEL", "Karim"), False),                          # ordre à vérifier
    ("NOUVELLE Samira DSH.pdf", ("NOUVELLE", "Samira"), True),                       # mot descriptif, mais nom possible
    ("MODELE Karim/nouvelle carte.pdf", ("MODELE", "Karim"), True),
    ("Médecine/scan 0012.pdf", None, None),
    ("Ajouts manuels/11/Attestation.pdf", None, None),                              # dossier interne, pas une personne
    ("Ajouts manuels/11/RIB NOUVEL Karim.pdf", ("NOUVEL", "Karim"), True),
    ("Divers/Nouvelle carte finale.pdf", None, None),
    ("attestation_2026_10.pdf", None, None),
])
def test_nom_trouve_dans_le_chemin(app, chemin, attendu, sur):
    from server.services import newprofiles as NP
    names = NP.Names(app[2].db)
    w = NP.person_words(chemin, names.noise)
    if attendu is None:
        assert w is None
    else:
        assert names.split(w) == (*attendu, sur)


def test_groupes_remarques_et_creation(app):
    client, hd, st = app
    db = st.db
    bid, ids = _docs(db, "RIB/NOUVEL Karim.pdf", "CIN/Karim NOUVEL cin.pdf", "ESSAY Omar.pdf", "FICTIF Youssef rib.pdf",
                     "scan 1.pdf")
    r = client.get("/api/new-profiles").json()
    assert r["unnamed"] == 1
    g = {x["nom"]: x for x in r["groups"]}
    assert set(g) == {"NOUVEL", "ESSAY"} and [f["id"] for f in g["NOUVEL"]["files"]] == [ids[1], ids[0]]
    assert g["ESSAY"]["near"][0]["nom"] == "ESSAI" and "très proche" in g["ESSAY"]["remarks"][0]
    assert client.get(f"/api/import-reports/{bid}").json()["n_new_profiles"] == 2
    todo = {t["key"]: t["n"] for t in client.get("/api/home").json()["todo"]}
    assert todo["profils"] == 2
    # nom et prénom seulement ; fichiers rattachés même si le nom est corrigé à la main
    r = client.post("/api/new-profiles", json={"items": [{"nom": "Nouvelle", "prenom": "Karim", "doc_ids": ids[:2]}]}, headers=hd).json()
    tid = r["ids"][0]
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    assert (t["nom"], t["prenom"], t["cin_si"], t["identity_kind"], t["origin"]) == ("NOUVELLE", "Karim", None, "nom", "manuel")
    from server.services import bundles
    assert {d["id"] for d in bundles.teacher_documents(db, tid)} == set(ids[:2])
    assert {x["nom"] for x in client.get("/api/new-profiles").json()["groups"]} == {"ESSAY"}
    # annulable : le profil disparaît, les fichiers sont de nouveau proposés
    op = next(o for o in client.get("/api/operations").json()["rows"] if o["kind"] == "profil")
    assert client.post(f"/api/operations/{op['id']}/undo", json={"ids": [op["id"]]}, headers=hd).status_code == 200
    assert {x["nom"] for x in client.get("/api/new-profiles").json()["groups"]} == {"ESSAY", "NOUVEL"}


def test_sans_identifiant_puis_extrait_si(app, tmp_path):
    client, hd, st = app
    db = st.db
    r = client.post("/api/teachers", json={"nom": "NOUVEL", "prenom": "Karim", "departement": "Département neuf",
                                           "specialite": "Spécialité neuve"}, headers=hd)
    tid = r.json()["id"]
    opt = client.get("/api/profile-options").json()
    assert "Département neuf" in opt["departements"] and "Spécialité neuve" in opt["specialites"] and opt["grades"]
    assert client.get(f"/api/teachers/{tid}").json()["values"]["specialite"] == "Spécialité neuve"
    assert client.post("/api/teachers", json={"nom": "X", "prenom": "Y", "grade_si": "Inventé"}, headers=hd).status_code == 400
    _si(client, hd, tmp_path, [si_row("NOUVEL", "Karim", "ZZ800009")], "si2.xlsx")
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    assert t["cin_si"] == "ZZ800009" and t["origin"] is None
    assert db.val("SELECT count(*) FROM teacher WHERE nom='NOUVEL'") == 1


def test_homonyme_confirme_et_lot_tout_ou_rien(app):
    client, hd, st = app
    db = st.db
    n = db.val("SELECT count(*) FROM teacher")
    r = client.post("/api/teachers", json={"nom": "Essai", "prenom": "Omar"}, headers=hd).json()
    assert r["id"] is None and r["homonyms"][0]["id"] == _tid(db, "ESSAI")
    r = client.post("/api/new-profiles", json={"items": [{"nom": "LOT", "prenom": "Un"}, {"nom": "Omar", "prenom": "Essai"}]}, headers=hd).json()
    assert r["ids"] == [] and len(r["homonyms"]) == 1
    # une ligne fausse : aucun profil créé
    for bad in ({"nom": "LOT", "prenom": ""}, {"nom": "LOT", "prenom": "Deux", "cin": "ZZ1111"}):
        r = client.post("/api/new-profiles", json={"items": [{"nom": "LOT", "prenom": "Un", "cin": "ZZ1111"}, bad]}, headers=hd)
        assert r.status_code == 400
    assert db.val("SELECT count(*) FROM teacher") == n
    assert client.post("/api/teachers", json={"nom": "Essai", "prenom": "Omar", "confirm_homonym": True}, headers=hd).json()["id"]


def test_reserve_cin_lue_et_excel_sans_numero(app):
    client, hd, st = app
    db = st.db
    from server.services import ocr_queue as Q
    _bid, ids = _docs(db, "=NOUVEL Karim ZZ123456.pdf", "AUTRUI Sara.pdf")
    Q.cache_put(st, "ck-=NOUVEL Karim ZZ123456.pdf", [{"page": 1, "method": "ocr", "conf": 90.0, "text":
                "CARTE NATIONALE D'IDENTITE\nN° ZZ123456\nvaleur jusqu'au 01/01/2030"}])
    assert client.post("/api/reserve", json={"doc_ids": [ids[0]], "motif": ""}, headers=hd).status_code == 200
    g = client.get("/api/new-profiles").json()["groups"]
    assert [x["nom"] for x in g] == ["AUTRUI", "NOUVEL"] and g[1]["files"][0]["reserve"]
    assert client.post("/api/new-profiles/read-info", json={"doc_ids": [ids[0]]}, headers=hd).json()["cin"] == "ZZ123456"
    r = client.post("/api/new-profiles/excel", json={}, headers=hd)
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    head = [c.value for c in ws[4]]
    rows = [dict(zip(head, [c.value for c in x], strict=True)) for x in ws.iter_rows(min_row=5)]
    assert [x["Nom"] for x in rows] == ["AUTRUI", "NOUVEL"] and rows[1]["CIN lue"] == "oui" and rows[0]["CIN lue"] == "non"
    assert not rows[1]["N° de CIN"] and rows[1]["Pièces reconnues"] not in ("pas encore lues", "non reconnues")
    assert rows[0]["Pièces reconnues"] == "pas encore lues"
    assert "ZZ123456" not in str([[c.value for c in x] for x in ws.iter_rows()])
    assert all(c.data_type != "f" for x in ws.iter_rows() for c in x)
    r = client.post("/api/new-profiles/excel", json={"keys": [g[0]["key"]]}, headers=hd)
    assert openpyxl.load_workbook(io.BytesIO(r.content)).active.max_row == 5
    # création : le fichier sort de la réserve
    client.post("/api/new-profiles", json={"items": [{"nom": "NOUVEL", "prenom": "Karim", "doc_ids": [ids[0]]}]}, headers=hd)
    assert not db.val("SELECT count(*) FROM document_reserve WHERE active=1")


def test_rien_avant_l_extrait_si(client):
    login_client(client)
    from server.state import get_state
    _docs(get_state().db, "NOUVEL Karim.pdf")
    assert client.get("/api/new-profiles").json() == {"groups": [], "unnamed": 0}


def test_profil_complete_ensuite_mais_jamais_celui_du_si(app):
    client, hd, st = app
    db = st.db
    tid = client.post("/api/teachers", json={"nom": "NOUVEL", "prenom": "Karim"}, headers=hd).json()["id"]
    from server.services import payment as PAY
    from server.services import referentials
    assert "grade non renseigné" in str(PAY.build(db)["excluded"]) and PAY.preview(db)["grades_sans_taux"] == ["Médecin"]
    grade = referentials.current(db, "grades")[0]["fr"]
    body = {"nom": "NOUVEL", "prenom": "Karim", "cin": "ZZ800010", "departement": "Médecine", "grade_si": grade}
    assert client.put(f"/api/teachers/{tid}/profile", json=body, headers=hd).status_code == 200
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    assert (t["cin_si"], t["departement"], t["grade_si"], t["identity_kind"]) == ("ZZ800010", "Médecine", grade, "cin")
    assert client.put(f"/api/teachers/{tid}/profile", json=dict(body, pole="P"), headers=hd).status_code == 200    # sa propre CIN
    assert client.put(f"/api/teachers/{tid}/profile", json=dict(body, cin="ZZ800001"), headers=hd).status_code == 400
    si = _tid(db, "FICTIF")
    before = dict(db.one("SELECT * FROM teacher WHERE id=?", (si,)))
    assert client.put(f"/api/teachers/{si}/profile", json=dict(body, cin=""), headers=hd).status_code == 400
    assert dict(db.one("SELECT * FROM teacher WHERE id=?", (si,))) == before


def test_nom_cite_dans_une_piece_n_est_pas_une_piste(app, tmp_path):
    """3.33 (D-146) : un enseignant seulement cité dans la pièce n'est proposé que si le nom du fichier lui ressemble."""
    client, hd, st = app
    db = st.db
    from server.services import ocr_queue as Q
    from server.services import reserve as R
    with db.tx() as c:
        c.execute("INSERT INTO teacher(nom, prenom, status, name_key) VALUES ('XY', 'XY', 'actif', 'xy xy')")
    _bid, ids = _docs(db, "NOUVEL Karim.pdf", "MODELLE H.pdf/MODELLE Hinda.pdf")
    text = "Attestation signée par Monsieur ESSAI Omar et Madame MODELE Hind, service xy"
    for p in ("NOUVEL Karim.pdf", "MODELLE H.pdf/MODELLE Hinda.pdf"):
        Q.cache_put(st, "ck-" + p, [{"page": 1, "method": "ocr", "conf": 90.0, "text": text}])
    client.post("/api/reserve", json={"doc_ids": ids, "motif": ""}, headers=hd)
    with db.tx() as c:                                                   # ancienne proposition sur un nom d'un seul mot
        c.execute("INSERT INTO reserve_match(document_id, teacher_id, reason, state) VALUES (?, ?, ?, 'proposé')",
                  (ids[0], _tid(db, "XY"), R.R_NAME))
    R.detect(st)
    who = {r["teacher_id"] for r in db.q("SELECT teacher_id FROM reserve_match WHERE state='proposé'")}
    assert who == {_tid(db, "ESSAI"), _tid(db, "MODELE")}                # jamais « XY XY »
    g = {x["nom"]: x for x in client.get("/api/new-profiles").json()["groups"]}
    assert g["NOUVEL"]["near"] == []
    assert [t["nom"] for t in g["MODELLE"]["near"]] == ["MODELE"]


def test_exemplaires_identiques_affiches_une_fois_mais_tous_rattaches(app):
    client, hd, st = app
    _bid, ids = _docs(st.db, "A/NOUVEL Karim.pdf", "B/NOUVEL Karim.pdf", "C/NOUVEL Karim.pdf")
    with st.db.tx() as c:
        c.execute("UPDATE document SET cache_key='pareil' WHERE id IN (?,?)", ids[:2])
    f = client.get("/api/new-profiles").json()["groups"][0]["files"]
    assert [x["same_as"] for x in f] == [None, ids[0], None]
    r = client.post("/api/new-profiles", json={"items": [{"nom": "NOUVEL", "prenom": "Karim", "doc_ids": ids}]}, headers=hd).json()
    from server.services import bundles
    assert len(bundles.teacher_documents(st.db, r["ids"][0])) == 3


def test_rattacher_au_profil_existant_reconnu(app):
    """3.33 : deux lignes du même enseignant (nom écrit autrement) rattachées d'un coup, en une opération annulable."""
    client, hd, st = app
    _b, ids = _docs(st.db, "RIB/FICTOF Youssef.pdf", "CV/FICTAF Youssef.pdf")
    tid = _tid(st.db, "FICTIF")
    gs = [g for g in client.get("/api/new-profiles").json()["groups"] if any(t["id"] == tid for t in g["near"])]
    assert sorted(f["id"] for g in gs for f in g["files"]) == sorted(ids)
    items = [{"teacher_id": tid, "doc_ids": [f["id"] for f in g["files"]]} for g in gs]
    r = client.post("/api/new-profiles/attach", json={"items": items}, headers=hd)
    assert r.status_code == 200 and r.json() == {"ids": [tid], "files": 2}, r.text
    assert sorted(d["id"] for d in client.get(f"/api/teachers/{tid}").json()["documents"]) == sorted(ids)
    assert not client.get("/api/new-profiles").json()["groups"]
    assert client.post("/api/new-profiles/attach", json={"items": items}, headers=hd).status_code == 400   # déjà fait
    op = client.get("/api/operations").json()["rows"][0]
    p = client.get(f"/api/operations/{op['id']}/plan").json()
    client.post(f"/api/operations/{op['id']}/undo", json={"ids": p["ids"]}, headers=hd)
    assert client.get(f"/api/teachers/{tid}").json()["documents"] == []
