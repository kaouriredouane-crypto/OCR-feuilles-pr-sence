"""Version 2.1 (demandes du 25/11/2026) : téléphones +212, RIB scientifiques, périodes et semestres, listes
d'activité (compléter / remplacer), contrôle des autorisations par année universitaire. Données fictives."""
import datetime as dt

import pytest

from .conftest import SI_HEADERS, make_si_xlsx, si_row


# ----------------------------------------------------------------------- téléphones et RIB
@pytest.mark.parametrize("brut,attendu", [
    ("0663049596", "+212 6 63 04 95 96"), ("663049596", "+212 6 63 04 95 96"),       # 0 perdu par Excel
    ("06 63 04 95 96", "+212 6 63 04 95 96"), ("+212663049596", "+212 6 63 04 95 96"),
    ("00212 6 63 04 95 96", "+212 6 63 04 95 96"), ("212663049596", "+212 6 63 04 95 96"),
    ("0524123456", "+212 5 24 12 34 56"), ("+33612345678", "+33612345678"), ("12345", "12345"), ("", ""),
])
def test_telephone_format_international(brut, attendu):
    from server.services.formatting import phone_intl
    assert phone_intl(brut) == attendu


def test_rib_notation_scientifique_signale():
    from server.services.formatting import display_si, rib_is_scientific
    assert rib_is_scientific("1,45E+23") and rib_is_scientific("1.45e+23") and not rib_is_scientific("0074500000123")
    out = display_si({"RIB": "1,45E+23", "GSM": "663049596", "Nom": "X"}, {"RIB": "rib", "GSM": "telephone", "Nom": "nom"})
    assert out["RIB"].startswith("⚠ illisible") and out["GSM"] == "+212 6 63 04 95 96" and out["Nom"] == "X"


# ----------------------------------------------------------------------- périodes
def test_annees_et_semestres():
    from server.services import periods as P
    assert P.year_of(dt.date(2026, 9, 1)) == "2026-2027" and P.year_of(dt.date(2027, 8, 31)) == "2026-2027"
    for v in ("2026-2027", "2026/2027", "26-27", "2026", " 2026 – 2027 "):
        assert P.norm_year(v) == "2026-2027", v
    assert P.norm_year("2026-2028") is None and P.norm_year("abc") is None
    assert [P.norm_semester(v) for v in ("S1", "1", "Semestre 1", "premier", "S2", "2ème", "annuel", "")] == \
        ["S1", "S1", "S1", "S1", "S2", "S2", "", ""]
    assert P.norm_semester("trimestre") is None


def test_semestre_en_cours_par_departement(unlocked):
    from server.services import periods as P
    db = unlocked.db
    assert P.current_semester(db, "Médecine", dt.date(2026, 11, 25)) == "S1"
    assert P.current_semester(db, "Médecine", dt.date(2027, 1, 31)) == "S1"           # S1 chevauche le 1er janvier
    assert P.current_semester(db, "Médecine", dt.date(2027, 2, 1)) == "S2"
    assert P.current_semester(db, "Médecine", dt.date(2027, 8, 15)) == ""             # hors semestre
    db.set_setting("semestres", {"defaut": P.DEFAULT_BOUNDS,
                                 "departements": {"Pharmacie": {"S1": ["10-01", "02-28"], "S2": ["03-01", "07-15"]}}})
    assert P.current_semester(db, "Pharmacie", dt.date(2027, 2, 15)) == "S1"
    assert P.current_semester(db, "Médecine", dt.date(2027, 2, 15)) == "S2"
    with pytest.raises(ValueError, match="MM-JJ"):
        P.check_bounds({"S1": ["9-1", "01-31"], "S2": ["02-01", "07-31"]})


# ----------------------------------------------------------------------- listes d'activité
def _si(db, tmp_path, rows):
    from server.services import si_import as S
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))


def _liste(db, tmp_path, name, headers, rows, mode="compléter", annee="2026-2027", semestre="S1"):
    from server.services import activity as A
    p = make_si_xlsx(tmp_path / name, [dict(zip(headers, r, strict=True)) for r in rows], headers)
    with open(p, "rb") as fh:
        iid = A.create_draft(db, name, fh.read())
    info = A.draft_info(db, iid)
    A.set_options(db, iid, info["mapping"], mode, annee, semestre)
    pv = A.preview(db, iid)
    A.commit(db, iid)
    return iid, pv


def _ids(db, *noms):
    return {db.val("SELECT id FROM teacher WHERE nom=?", (n,)) for n in noms}


@pytest.fixture
def base(unlocked, tmp_path):
    db = unlocked.db
    _si(db, tmp_path, [si_row("FICTIF", "Youssef", "ZZ100001", dep="Médecine"),
                       si_row("EXEMPLE", "Salma", "ZZ100002", dep="Pharmacie"),
                       si_row("TESTEUR", "Karim", "ZZ100003", dep="Médecine"),
                       si_row("MODELE", "Hind", "ZZ100004", dep="Médecine dentaire")])
    return db


def test_liste_completer_puis_remplacer(base, tmp_path):
    from server.services import activity as A
    db = base
    # liste minimale : seulement la CIN, période choisie à l'import
    _i, pv = _liste(db, tmp_path, "l1.xlsx", ["N° CIN"], [["ZZ100001"], ["zz 100002"]])
    assert pv["periodes"][0]["ajoutes"] == 2 and pv["periodes"][0]["label"] == "2026-2027 S1"
    assert A.active_ids(db, "2026-2027", "S1") == _ids(db, "FICTIF", "EXEMPLE")
    # compléter : Karim ajouté, Youssef déjà présent (pas de doublon)
    _i, pv = _liste(db, tmp_path, "l2.xlsx", ["Nom", "Prénom"], [["Testeur", "KARIM"], ["fictif", "youssef"]])
    assert (pv["periodes"][0]["ajoutes"], pv["periodes"][0]["deja"]) == (1, 1)
    assert A.active_ids(db, "2026-2027", "S1") == _ids(db, "FICTIF", "EXEMPLE", "TESTEUR")
    # remplacer : la nouvelle liste exhaustive écrase l'ancienne (historique conservé)
    iid3, pv = _liste(db, tmp_path, "l3.xlsx", ["N CNIE"], [["ZZ100004"]], mode="remplacer")
    assert pv["periodes"][0]["retires"] == 3 and pv["periodes"][0]["ajoutes"] == 1
    assert A.active_ids(db, "2026-2027", "S1") == _ids(db, "MODELE")
    assert db.val("SELECT count(*) FROM activity WHERE active=0") == 3                 # rien n'est supprimé
    # annulation de la dernière liste : retour à l'état précédent
    A.cancel(db, iid3)
    assert A.active_ids(db, "2026-2027", "S1") == _ids(db, "FICTIF", "EXEMPLE", "TESTEUR")


def test_periodes_lues_dans_le_fichier_et_annuelles(base, tmp_path):
    from server.services import activity as A
    db = base
    h = ["CIN", "Année universitaire", "Semestre", "Pôle"]
    _i, pv = _liste(db, tmp_path, "l.xlsx", h, [["ZZ100001", "2025/2026", "S2", "Santé"],
                                                 ["ZZ100002", "2026-2027", "Semestre 1", "Santé"],
                                                 ["ZZ100003", "2026-2027", "annuel", "Santé"],
                                                 ["ZZ100004", "2026-2027", "", "Ingénierie"],
                                                 ["ZZ999999", "26-27", "S1", ""],
                                                 ["ZZ100001", "trente", "S1", ""]], annee=None, semestre="")
    labels = {p["label"]: p for p in pv["periodes"]}
    assert set(labels) == {"2025-2026 S2", "2026-2027 S1", "2026-2027 (année)"}
    assert pv["n_erreurs"] == 1 and "année" in pv["erreurs"][0]["reason"]
    assert labels["2026-2027 S1"]["non_reconnus"] == 1                                   # ZZ999999 absent du SI
    # une ligne « toute l'année » rend actif sur chaque semestre
    assert A.active_ids(db, "2026-2027", "S2") == _ids(db, "TESTEUR", "MODELE")
    assert A.active_ids(db, "2026-2027") == _ids(db, "EXEMPLE", "TESTEUR", "MODELE")
    k = A.kpis(db, "2026-2027", "S1")
    assert k["actifs"] == 3 and k["non_reconnus"] == 1 and k["par_pole"] == {"Ingénierie": 1, "Santé": 2}
    k2 = A.kpis(db, "2026-2027", "S1")
    assert k2["periode_precedente"] == "2025-2026 S2" and k2["nouveaux"] == 3 and k2["sortants"] == 1


def test_personne_non_reconnue_rattachee_au_prochain_import_si(base, tmp_path):
    from server.services import activity as A
    db = base
    _liste(db, tmp_path, "l.xlsx", ["Nom", "Prénom", "CIN"], [["NOUVEAU", "Prof", "ZZ200001"]])
    assert len(A.unmatched(db)) == 1
    _si(db, tmp_path, [si_row("FICTIF", "Youssef", "ZZ100001"), si_row("NOUVEAU", "Prof", "ZZ200001")])
    assert A.rematch(db) == 1 and A.unmatched(db) == []


def test_liste_sans_identification_refusee(base, tmp_path):
    from server.services import activity as A
    from server.services.si_import import ImportErrorFR
    p = make_si_xlsx(tmp_path / "x.xlsx", [{"Matière": "Anatomie"}], ["Matière"])
    with open(p, "rb") as fh:
        iid = A.create_draft(base, "x.xlsx", fh.read())
    with pytest.raises(ImportErrorFR, match="identification"):
        A.set_options(base, iid, {"Matière": "matieres"}, "compléter", "2026-2027", "S1")


def test_filtre_periode_dans_la_grille(base, tmp_path):
    from server.services import results as R
    db = base
    db.set_setting("annee_courante", "2026-2027")
    _liste(db, tmp_path, "l.xlsx", ["CIN"], [["ZZ100001"], ["ZZ100002"]], semestre="S1")
    _liste(db, tmp_path, "l2.xlsx", ["CIN"], [["ZZ100003"]], semestre="S2")
    noms = lambda f: sorted(r["nom"] for r in R.grid_rows(db, f))          # noqa: E731
    assert noms({"periode": "S:2026-2027:S1"}) == ["EXEMPLE", "FICTIF"]
    assert noms({"periode": "A:2026-2027"}) == ["EXEMPLE", "FICTIF", "TESTEUR"]
    assert len(noms({})) == 4
    row = next(r for r in R.grid_rows(db, {}) if r["nom"] == "FICTIF")
    assert row["periodes"] == "2026-2027 S1"


# ----------------------------------------------------------------------- autorisations (règle A13)
def _page(text, n=1):
    return {"text": text, "method": "texte", "conf": 100, "page": n, "zones": {}}


def test_historique_et_verdict_des_autorisations():
    from server.services import authorizations as AU
    docs = [{"id": 1, "rel_path": "a.pdf"}, {"id": 2, "rel_path": "b.pdf"}]
    pages = {1: [_page("Autorisation d'enseigner pour l'année universitaire 2026-2027, faite le 15/09/2026"),
                 _page("Curriculum vitae", 2)],
             2: [_page("Autorisation de vacation, faite à Rabat le 10/10/2025, volume horaire 40 heures")]}
    detail = [("a.pdf", 1, "Autorisation", "Texte du PDF", 100), ("a.pdf", 2, "CV", "Texte du PDF", 100),
              ("b.pdf", 1, "Autorisation", "Texte du PDF", 100)]
    h = AU.extract_history(docs, pages, detail)
    assert len(h) == 2
    a, b = sorted(h, key=lambda e: e["file"])
    assert (a["annee"], a["annee_source"], a["date"]) == ("2026-2027", "lue", "2026-09-15")
    assert (b["annee"], b["annee_source"]) == ("2025-2026", "à vérifier")     # déduite de la date (règle du moteur)
    assert AU.verdict(h, "2026-2027") == ("Autorisation 2026-2027 présente", "ok")
    assert AU.verdict([b], "2026-2027") == ("Autorisation d'une année antérieure seulement (2025-2026)", "ko")
    assert AU.verdict([b], "2025-2026")[1] == "av"                               # année déduite : à vérifier
    assert AU.verdict([], "2026-2027") == ("Aucune autorisation", "ko")
    assert AU.verdict(None, "2026-2027") == (None, None)                           # jamais traité
    sans_annee = [{**b, "annee": None, "annee_source": None}]
    assert AU.verdict(sans_annee, "2026-2027") == ("Autorisation présente – année illisible", "av")
    assert AU.years_summary(h) == "2026-2027, 2025-2026"


def test_encadrant_sans_volume_horaire_conforme():
    from server.services import authorizations as AU
    docs = [{"id": 1, "rel_path": "a.pdf"}]
    pages = {1: [_page("Autorisation d'encadrement des stagiaires, année universitaire 2026-2027")]}
    h = AU.extract_history(docs, pages, [("a.pdf", 1, "Autorisation", "", 100)])
    assert h[0]["encadrement"] and h[0]["total_h"] is None
    assert AU.verdict(h, "2026-2027")[1] == "ok"


def test_rattrapage_depuis_le_cache_pour_les_dossiers_deja_traites(base, tmp_path):
    """Dossiers traités avant la v2.1 : historique reconstitué sans relecture OCR."""
    from server.db import dumps
    from server.services import authorizations as AU
    from server.services import bundles as B
    from server.services import ocr_queue as Q
    db = base
    st = __import__("server.state", fromlist=["get_state"]).get_state()
    d = tmp_path / "src"
    d.mkdir()
    (d / "FICTIF_Youssef_autorisation.docx").write_bytes(b"fictif")
    bid, th = B.start_import(st, str(d))
    th.join(30)
    tid = db.val("SELECT id FROM teacher WHERE nom='FICTIF'")
    doc = B.teacher_documents(db, tid)[0]
    Q.cache_put(st, doc["cache_key"], [_page("Autorisation année universitaire 2026-2027")])
    with db.tx() as c:                       # résultat « ancien » (v2.0) : historique pas encore calculé
        c.execute("INSERT INTO result(teacher_id, computed_at, values_json, detail_json, is_current, aut_scanned) "
                  "VALUES (?, '2026-11-24', '{}', ?, 1, 0)", (tid, dumps([[doc["rel_path"], 1, "Autorisation", "", 100]])))
    assert AU.by_teacher(db, tid) is None
    assert AU.backfill(st) == 1
    h = AU.by_teacher(db, tid)
    assert h[0]["annee"] == "2026-2027" and AU.verdict(h, "2026-2027")[1] == "ok"
    assert AU.backfill(st) == 0                                                    # une seule fois


def test_rapport_par_annee(base, tmp_path):
    from server.services import authorizations as AU
    db = base
    y = db.val("SELECT id FROM teacher WHERE nom='FICTIF'")
    k = db.val("SELECT id FROM teacher WHERE nom='TESTEUR'")
    with db.tx() as c:
        for tid in (y, k):
            c.execute("INSERT INTO result(teacher_id, computed_at, values_json, is_current, aut_scanned) "
                      "VALUES (?, '2026-11-25', '{}', 1, 1)", (tid,))
    AU.store(db, y, None, [{"file": "a.pdf", "page": 1, "annee": "2026-2027", "annee_source": "lue", "date": None,
                            "total_h": None, "h_sem": None, "semaines": None, "encadrement": False}])
    AU.store(db, k, None, [{"file": "b.pdf", "page": 1, "annee": "2024-2025", "annee_source": "lue", "date": None,
                            "total_h": None, "h_sem": None, "semaines": None, "encadrement": False}])
    rep = AU.year_report(db, "2026-2027")
    assert rep["counts"] == {"ok": 1, "av": 0, "ko": 1, "non_traite": 2} and rep["total"] == 4
    assert rep["rows"][0]["nom"] == "TESTEUR"                                       # les problèmes d'abord
    assert AU.year_report(db, "2024-2025")["counts"]["ok"] == 1                     # historique par année


def test_api_periodes(client, tmp_path):
    from .conftest import login_client
    h = login_client(client)
    s = client.get("/api/periods/settings").json()
    assert s["defaut"] == {"S1": ["09-01", "01-31"], "S2": ["02-01", "07-31"]}
    r = client.put("/api/periods/settings", json={"annee_courante": "2026/2027",
                                                  "departements": {"Pharmacie": {"S1": ["10-01", "02-28"],
                                                                                 "S2": ["03-01", "07-15"]}}}, headers=h)
    assert r.status_code == 200 and r.json()["annee_courante"] == "2026-2027"
    assert client.put("/api/periods/settings", json={"annee_courante": "2026-2029"}, headers=h).status_code == 400
    p = make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Youssef", "ZZ1")])
    with open(p, "rb") as fh:
        iid = client.post("/api/si-imports", files={"file": ("si.xlsx", fh.read())}, headers=h).json()["id"]
    client.post(f"/api/si-imports/{iid}/commit", headers=h)
    lp = make_si_xlsx(tmp_path / "l.xlsx", [{"CIN": "ZZ1"}], ["CIN"])
    with open(lp, "rb") as fh:
        info = client.post("/api/activity-imports", files={"file": ("l.xlsx", fh.read())}, headers=h).json()
    assert info["mapping"] == {"CIN": "cin"} and not info["has_period_columns"]
    client.put(f"/api/activity-imports/{info['id']}/options", json={"mapping": info["mapping"], "mode": "compléter",
                                                                   "annee": "2026-2027", "semestre": "S1"}, headers=h)
    assert client.get(f"/api/activity-imports/{info['id']}/preview").json()["periodes"][0]["ajoutes"] == 1
    assert client.post(f"/api/activity-imports/{info['id']}/commit", headers=h).status_code == 200
    k = client.get("/api/periods/kpis?annee=2026-2027").json()
    assert k["S1"]["actifs"] == 1 and k["annee"]["actifs"] == 1
    assert client.get("/api/teachers?periode=S:2026-2027:S1").json()[0]["nom"] == "FICTIF"
    rep = client.get("/api/authorizations/year?annee=2026-2027").json()
    assert rep["counts"]["non_traite"] == 1
    d = client.get(f"/api/teachers/{client.get('/api/teachers').json()[0]['id']}").json()
    assert d["activite"][0]["semestre"] == "S1" and d["autorisations"]["annee_courante"] == "2026-2027"
    assert SI_HEADERS
