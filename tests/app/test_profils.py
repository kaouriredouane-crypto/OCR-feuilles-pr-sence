"""Version 3.5 : profil ajouté à la main (gardé puis fusionné au SI), nom / prénom saisis à la main, pièce changée
d'enseignant, extraction des pièces, statut actif / inactif imposé par période (conflit signalé), reclassement d'une
pièce jamais lue (lecture lancée). Données fictives."""
import io
import zipfile

from .conftest import login_client, make_si_xlsx, si_row


def _si(client, hd, tmp_path, rows, name="si.xlsx"):
    with open(make_si_xlsx(tmp_path / name, rows), "rb") as fh:
        iid = client.post("/api/si-imports", files={"file": (name, fh.read())}, headers=hd).json()["id"]
    r = client.post(f"/api/si-imports/{iid}/commit", headers=hd)
    assert r.status_code == 200, r.text
    return r.json()


def _tid(db, nom):
    return db.val("SELECT id FROM teacher WHERE nom=?", (nom,))


def _piece(st, tid, name, data, typ="auto"):
    from server.services import reclass as RC
    return RC.add_document(st, tid, name, data, typ)


def test_profil_manuel_garde_puis_fusionne_au_si(client, tmp_path):
    hd = login_client(client)
    from server.state import get_state
    db = get_state().db
    _si(client, hd, tmp_path, [si_row("FICTIF", "Present", "ZZ700001")])
    r = client.post("/api/teachers", json={"nom": "manuel", "prenom": "Ajoute", "cin": "zz 700002",
                                           "departement": "Médecine", "statut_si": "Vacataire"}, headers=hd)
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    assert t["nom"] == "MANUEL" and t["cin_si"] == "ZZ700002" and t["origin"] == "manuel" and t["status"] == "actif"
    row = next(x for x in client.get("/api/teachers").json() if x["id"] == tid)
    assert "Ajouté à la main" in row["badges"]
    from server.services import anomalies as AN
    AN.compute(db)
    assert not db.val("SELECT count(*) FROM anomaly WHERE teacher_id=? AND type='si_suspect' AND state='ouverte'", (tid,))
    # même CIN refusé ; prénom obligatoire (3.31, D-144 : l'identifiant ne l'est plus, à la demande de l'utilisateur)
    assert client.post("/api/teachers", json={"nom": "AUTRE", "prenom": "X", "cin": "ZZ700002"}, headers=hd).status_code == 400
    assert client.post("/api/teachers", json={"nom": "AUTRE", "prenom": ""}, headers=hd).status_code == 400
    # import SI qui l'ignore : gardé actif (pas « sorti »)
    _si(client, hd, tmp_path, [si_row("FICTIF", "Present", "ZZ700001")], "si2.xlsx")
    assert db.val("SELECT status FROM teacher WHERE id=?", (tid,)) == "actif"
    # import SI qui le contient (même CIN) : même fiche, devient celle du SI
    _si(client, hd, tmp_path, [si_row("FICTIF", "Present", "ZZ700001"),
                               si_row("MANUEL", "Ajoute", "ZZ700002", dep="Pharmacie")], "si3.xlsx")
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    assert t["origin"] is None and t["departement"] == "Pharmacie" and t["status"] == "actif"
    assert db.val("SELECT count(*) FROM teacher WHERE cin_si='ZZ700002'") == 1
    # annulable par le journal
    op = next(o for o in client.get("/api/operations").json()["rows"] if o["kind"] == "profil")
    assert "MANUEL Ajoute" in op["label"]


def test_nom_saisi_a_la_main_protege_des_imports_si(client, tmp_path):
    hd = login_client(client)
    from server.state import get_state
    db = get_state().db
    _si(client, hd, tmp_path, [si_row("AMINE", "Mohamed", "ZZ700010")])
    tid = _tid(db, "AMINE")
    assert client.put(f"/api/teachers/{tid}/identity", json={"nom": "AMINE", "prenom": "Mohammed"}, headers=hd).status_code == 200
    _si(client, hd, tmp_path, [si_row("AMINE", "Mohamed", "ZZ700010", dep="Pharmacie")], "si2.xlsx")
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    assert (t["nom"], t["prenom"], t["name_manual"], t["departement"]) == ("AMINE", "Mohammed", 1, "Pharmacie")
    assert client.put(f"/api/teachers/{tid}/identity", json={"nom": "", "prenom": "X"}, headers=hd).status_code == 400


def test_piece_changee_d_enseignant_et_extraction(client, tmp_path):
    hd = login_client(client)
    from server.services import bundles
    from server.state import get_state
    st = get_state()
    db = st.db
    _si(client, hd, tmp_path, [si_row("AMINE", "Mohamed", "ZZ700020"), si_row("LAKMICHI", "Mohamed Amine", "ZZ700021")])
    # le fichier du second enseignant a été rattaché au premier par son nom (« Mohamed Amine » contient AMINE Mohamed)
    with db.tx() as c:
        bid = c.execute("INSERT INTO source_bundle(imported_at, filename, state) VALUES ('2026-12-01', 'f.zip', 'terminé')").lastrowid
        did = c.execute("INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, created_at) VALUES "
                        "(?, 'RIB/LAKMICHI Mohamed Amine.pdf', 'ck-move', 'sha-move', 10, '.pdf', '2026-12-01')", (bid,)).lastrowid
    bundles.rematch(db)
    a, b = _tid(db, "AMINE"), _tid(db, "LAKMICHI")
    assert did in {d["id"] for d in bundles.teacher_documents(db, a)}
    r = client.post(f"/api/documents/{did}/move", json={"from_teacher": a, "to_teacher": b}, headers=hd)
    assert r.status_code == 200, r.text
    assert did not in {d["id"] for d in bundles.teacher_documents(db, a)}
    assert did in {d["id"] for d in bundles.teacher_documents(db, b)}
    bundles.rematch(db)                                    # le rattachement automatique ne le refait pas
    assert did not in {d["id"] for d in bundles.teacher_documents(db, a)}
    op = client.get("/api/operations").json()["rows"][0]
    assert op["kind"] == "deplacement_piece" and "AMINE Mohamed" in op["label"] and "LAKMICHI" in op["label"]
    # extraction : une pièce → le fichier d'origine ; plusieurs → ZIP
    d1 = _piece(st, b, "CV fictif.pdf", b"%PDF-1.4 cv fictif")
    d2 = _piece(st, b, "Diplome fictif.pdf", b"%PDF-1.4 diplome fictif")
    r = client.post(f"/api/teachers/{b}/documents/export", json={"doc_ids": [d1]}, headers=hd)
    assert r.status_code == 200 and r.content == b"%PDF-1.4 cv fictif" and "CV%20fictif.pdf" in r.headers["content-disposition"]
    r = client.post(f"/api/teachers/{b}/documents/export", json={"doc_ids": [d1, d2]}, headers=hd)
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(z.namelist()) == ["LAKMICHI Mohamed Amine/CV fictif.pdf", "LAKMICHI Mohamed Amine/Diplome fictif.pdf"]
    assert z.read("LAKMICHI Mohamed Amine/Diplome fictif.pdf") == b"%PDF-1.4 diplome fictif"
    assert client.post(f"/api/teachers/{a}/documents/export", json={"doc_ids": [d1]}, headers=hd).status_code == 400
    assert client.get("/api/operations").json()["rows"][0]["kind"] == "export"


def test_statut_par_periode_et_conflit_signale(client, tmp_path):
    hd = login_client(client)
    from server.services import activity as A
    from server.services import periods as P
    from server.state import get_state
    db = get_state().db
    _si(client, hd, tmp_path, [si_row("FICTIF", "Un", "ZZ700031"), si_row("FICTIF", "Deux", "ZZ700032")])
    un, deux = (db.val("SELECT id FROM teacher WHERE prenom=?", (p,)) for p in ("Un", "Deux"))
    year = P.current_year(db)
    # aucune liste : « Un » imposé actif sur S1 d'une année passée et sur l'année en cours
    past = f"{int(year[:4]) - 1}-{year[:4]}"
    for annee in (past, year):
        r = client.put(f"/api/teachers/{un}/periods", json={"annee": annee, "semestre": "S1", "is_active": True,
                                                            "motif": "vacations confirmées (fictif)"}, headers=hd)
        assert r.status_code == 200, r.text
    assert un in A.active_ids(db, past, "S1") and un in A.active_ids(db, past) and un not in A.active_ids(db, past, "S2")
    rows = {(x["annee"], x["semestre"]): x for x in client.get(f"/api/teachers/{un}/periods").json()}
    assert rows[(past, "S1")]["manuel"] is True and rows[(past, "S1")]["liste"] is False and rows[(past, "S1")]["retenu"]
    # liste importée pour S1 de l'année en cours avec « Deux » seulement : le choix manuel contredit → signalé
    liste = make_si_xlsx(tmp_path / "liste.xlsx", [{"N° CIN": "ZZ700032", "Semestre": "S1"}], ["N° CIN", "Semestre"])
    with open(liste, "rb") as fh:
        info = client.post("/api/activity-imports", files={"file": ("liste.xlsx", fh.read())}, headers=hd).json()
    iid = info["id"]
    client.put(f"/api/activity-imports/{iid}/options", json={"mapping": info["mapping"], "mode": "compléter",
                                                            "annee": year, "semestre": "S1"}, headers=hd)
    # « Deux » imposé inactif avant l'import (la liste le dira actif → conflit)
    client.put(f"/api/teachers/{deux}/periods", json={"annee": year, "semestre": "S1", "is_active": False}, headers=hd)
    r = client.post(f"/api/activity-imports/{iid}/commit", headers=hd)
    assert r.status_code == 200, r.text
    assert r.json()["conflits"] == 2                    # « Un » imposé actif mais absent de la liste ; « Deux » l'inverse
    conf = client.get("/api/activity/conflicts").json()
    assert sorted(c["prenom"] for c in conf) == ["Deux", "Un"]
    assert un in A.active_ids(db, year, "S1")                             # « Un » : le choix manuel reste appliqué
    conf = [c for c in conf if c["prenom"] == "Deux"]
    assert deux not in A.active_ids(db, year, "S1")                       # le choix manuel reste appliqué
    # trancher : appliquer la liste → actif ; le conflit disparaît
    assert client.post(f"/api/activity/conflicts/{conf[0]['id']}", json={"keep": False}, headers=hd).status_code == 200
    assert deux in A.active_ids(db, year, "S1") and [c["prenom"] for c in client.get("/api/activity/conflicts").json()] == ["Un"]
    # revenir aux listes pour « Un »
    client.put(f"/api/teachers/{un}/periods", json={"annee": past, "semestre": "S1", "is_active": None}, headers=hd)
    assert un not in A.active_ids(db, past, "S1")


def test_reclasser_une_piece_jamais_lue_lance_la_lecture(client, tmp_path):
    hd = login_client(client)
    from server.state import get_state
    st = get_state()
    db = st.db
    _si(client, hd, tmp_path, [si_row("FICTIF", "Nonlu", "ZZ700040")])
    tid = _tid(db, "FICTIF")
    did = _piece(st, tid, "scan.pdf", b"%PDF-1.4 jamais lue")
    f = client.get(f"/api/teachers/{tid}/fiche").json()
    assert f["unread"] == 1 and f["documents"][0]["read"] is False
    r = client.put(f"/api/documents/{did}/pages/1/type", json={"typ": "CV", "scope": "document", "teacher_id": tid}, headers=hd)
    assert r.status_code == 200 and r.json()["reanalysed"] is False and r.json()["queued"] is True and r.json()["unread"] == 1
    assert db.val("SELECT count(*) FROM ocr_task t JOIN ocr_job j ON j.id=t.job_id WHERE t.teacher_id=? "
                  "AND j.state='en cours'", (tid,)) == 1
    # un traitement est en cours : « Lire maintenant » l'explique
    r = client.post(f"/api/teachers/{tid}/read", headers=hd)
    assert r.status_code == 400 and "déjà en cours" in r.json()["detail"]


def test_rattachement_automatique_douteux_signale_puis_tranche(client, tmp_path):
    """3.5.1 : la règle (nom ET prénom présents, dans n'importe quel ordre) ne change pas ; un fichier où le prénom
    précède le nom (prénom composé d'une autre personne) est signalé « Rattachement automatique à vérifier »."""
    hd = login_client(client)
    from server.services import anomalies as AN
    from server.services import bundles
    from server.state import get_state
    db = get_state().db
    _si(client, hd, tmp_path, [si_row("AMINE", "Mohamed", "ZZ700050"), si_row("FICTIF", "Normal", "ZZ700051")])
    a = _tid(db, "AMINE")
    with db.tx() as c:
        bid = c.execute("INSERT INTO source_bundle(imported_at, filename, state) VALUES ('2026-12-01', 'f.zip', 'terminé')").lastrowid
        for k, path in enumerate(["RIB/LAKMICHI Mohamed Amine.pdf", "AMINE Mohamed/Contrat.pdf", "Contrat_FICTIF_Normal.pdf"]):
            c.execute("INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, created_at) VALUES "
                      "(?,?,?,?, 10, '.pdf', '2026-12-01')", (bid, path, f"ck-d{k}", f"sha-d{k}"))
    bundles.rematch(db)
    AN.compute(db)
    rows = db.q("SELECT teacher_id, field, message FROM anomaly WHERE type='rattachement' AND state='ouverte'")
    assert len(rows) == 1 and rows[0]["teacher_id"] == a and "LAKMICHI Mohamed Amine.pdf" in rows[0]["message"]
    f = client.get(f"/api/teachers/{a}/fiche").json()
    assert [x["rel_path"] for x in f["doubtful"]] == ["RIB/LAKMICHI Mohamed Amine.pdf"]
    home = {x["key"]: x["n"] for x in client.get("/api/home").json()["todo"]}
    assert home["rattachements"] == 1
    did = f["doubtful"][0]["document_id"]
    # « C'est bien lui » : plus signalé, même après un nouveau rapprochement
    assert client.post(f"/api/documents/{did}/confirm", json={"teacher_id": a}, headers=hd).status_code == 200
    bundles.rematch(db)
    AN.compute(db)
    assert client.get(f"/api/teachers/{a}/fiche").json()["doubtful"] == []
    assert db.val("SELECT state FROM anomaly WHERE type='rattachement'") == "résolue automatiquement"
    # annuler la confirmation → de nouveau signalé
    op = client.get("/api/operations").json()["rows"][0]
    p = client.get(f"/api/operations/{op['id']}/plan").json()
    client.post(f"/api/operations/{op['id']}/undo", json={"ids": p["ids"]}, headers=hd)
    AN.compute(db)
    assert len(client.get(f"/api/teachers/{a}/fiche").json()["doubtful"]) == 1


def test_suppression_piece_et_profil_annulables(client, tmp_path):
    """3.5.3 : supprimer une pièce ou un profil ; réversible depuis le journal des opérations."""
    hd = login_client(client)
    from server.services import bundles
    from server.state import get_state
    st = get_state()
    db = st.db
    _si(client, hd, tmp_path, [si_row("FICTIF", "Sup", "ZZ700060")])
    tid = _tid(db, "FICTIF")
    d1 = _piece(st, tid, "a.pdf", b"%PDF a")
    d2 = _piece(st, tid, "b.pdf", b"%PDF b")
    # pièce supprimée : absente de la fiche et des non attribués ; annulation → revient
    assert client.post(f"/api/documents/{d1}/delete", headers=hd).status_code == 200
    assert [d["id"] for d in client.get(f"/api/teachers/{tid}/fiche").json()["documents"]] == [d2]
    assert d1 not in {d["id"] for d in client.get("/api/documents/unassigned").json()}
    op = client.get("/api/operations").json()["rows"][0]
    assert op["kind"] == "suppression" and "a.pdf" in op["label"]
    p = client.get(f"/api/operations/{op['id']}/plan").json()
    client.post(f"/api/operations/{op['id']}/undo", json={"ids": p["ids"]}, headers=hd)
    assert sorted(d["id"] for d in client.get(f"/api/teachers/{tid}/fiche").json()["documents"]) == sorted([d1, d2])
    # profil (présent dans le SI) supprimé, pièces remises dans les non attribués ; écarté du SI suivant
    r = client.post(f"/api/teachers/{tid}/delete", json={"pieces": "detacher", "motif": "doublon (fictif)"}, headers=hd)
    assert r.status_code == 200, r.text
    assert tid not in {t["id"] for t in client.get("/api/teachers?status=tous").json()}
    assert {d1, d2} <= {d["id"] for d in client.get("/api/documents/unassigned").json()}
    _si(client, hd, tmp_path, [si_row("FICTIF", "Sup", "ZZ700060")], "si2.xlsx")
    assert db.val("SELECT count(*) FROM teacher WHERE cin_si='ZZ700060' AND status='actif'") == 0
    # profil ajouté à la main supprimé avec ses pièces
    m = client.post("/api/teachers", json={"nom": "MANUEL", "prenom": "Sup", "cin": "ZZ700061"}, headers=hd).json()["id"]
    d3 = _piece(st, m, "c.pdf", b"%PDF c")
    client.post(f"/api/teachers/{m}/delete", json={"pieces": "supprimer"}, headers=hd)
    assert db.val("SELECT status FROM teacher WHERE id=?", (m,)) == "supprimé"
    assert db.val("SELECT replaced_by FROM document WHERE id=?", (d3,)) == 0
    assert d3 not in {d["id"] for d in client.get("/api/documents/unassigned").json()}
    op = client.get("/api/operations").json()["rows"][0]
    p = client.get(f"/api/operations/{op['id']}/plan").json()
    client.post(f"/api/operations/{op['id']}/undo", json={"ids": p["ids"]}, headers=hd)
    assert db.val("SELECT status FROM teacher WHERE id=?", (m,)) == "actif"
    assert d3 in {d["id"] for d in bundles.teacher_documents(db, m)}


def test_import_de_pieces_en_vrac_sur_un_profil(client, tmp_path):
    """3.5.5 : plusieurs fichiers ou un ZIP rattachés d'un coup au dossier ; formats non pris en charge ignorés."""
    hd = login_client(client)
    from server.state import get_state
    db = get_state().db
    _si(client, hd, tmp_path, [si_row("FICTIF", "Vrac", "ZZ700070")])
    tid = _tid(db, "FICTIF")
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as z:
        z.writestr("dossier/rib.pdf", b"%PDF rib fictif")
        z.writestr("dossier/notes.txt", b"texte")
        z.writestr("__MACOSX/._rib.pdf", b"x")
    files = [("files", ("cv.pdf", b"%PDF cv fictif", "application/pdf")),
             ("files", ("diplome.jpg", b"\xff\xd8 jpeg fictif", "image/jpeg")),
             ("files", ("lot.zip", zbuf.getvalue(), "application/zip"))]
    r = client.post(f"/api/teachers/{tid}/documents/bulk", files=files, headers=hd)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["added"] == 3 and j["unread"] == 3 and "notes.txt" in j["ignored"]
    names = sorted(d["rel_path"].split("/")[-1] for d in client.get(f"/api/teachers/{tid}/fiche").json()["documents"])
    assert names == ["cv.pdf", "diplome.jpg", "rib.pdf"]
    op = client.get("/api/operations").json()["rows"][0]
    assert op["kind"] == "ajout_piece" and "3 pièce(s) importée(s) en vrac" in op["label"]
    # rien de lisible : refus clair
    r = client.post(f"/api/teachers/{tid}/documents/bulk", files=[("files", ("a.txt", b"x", "text/plain"))], headers=hd)
    assert r.status_code == 400 and "Aucune pièce lisible" in r.json()["detail"]
