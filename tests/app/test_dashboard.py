"""Phase 3 : tableau de bord (indicateurs cliquables, graphiques, priorités, évolution, PDF). Données fictives."""
from .conftest import login_client, make_si_xlsx, si_row
from .test_fiche import _result, _si


def _three(db, tmp_path):
    _si(db, tmp_path, [si_row("FICTIF", "Alpha", "ZZ200001", dep="Médecine"),
                       si_row("FICTIF", "Beta", "ZZ200002", dep="Pharmacie"),
                       si_row("FICTIF", "Gamma", "ZZ200003", dep="Pharmacie")])
    ids = {r["prenom"]: r["id"] for r in db.q("SELECT id, prenom FROM teacher")}
    _result(db, ids["Alpha"])
    _result(db, ids["Beta"], contrat="Non signé par le vacataire", _contrat_etat="KO", rib_score=0, rib=None,
            score=40, _notes=["Pièces manquantes : CV, RIB"])
    return ids


def test_indicateurs_et_filtre_kpi(unlocked, tmp_path):
    from server.services import dashboard as D
    from server.services import results as R
    db = unlocked.db
    ids = _three(db, tmp_path)
    d = D.compute(db, {"status": "actif", "segment": "vacataires"})
    k = d["kpis"]
    assert d["total"] == 3 and k["actifs"]["value"] == 3 and k["nouveaux"]["value"] == 3
    assert k["non_traites"]["value"] == 1 and k["complets"]["value"] == 1 and k["incomplets"]["value"] == 1
    assert k["complets"]["pct"] == 50
    assert k["contrat_non_signe"]["value"] == 1 and k["contrat_ok"]["value"] == 1
    assert k["rib_100"]["value"] == 1 and k["rib_0"]["value"] == 1
    # cliquer un indicateur = la liste exacte des enseignants comptés
    rows = D.filter_rows(db, R.grid_rows(db, {"with_si": False}), "contrat_non_signe")
    assert [r["id"] for r in rows] == [ids["Beta"]]
    # filtre global (département) appliqué aux indicateurs
    d2 = D.compute(db, {"departement": "Pharmacie"})
    assert d2["total"] == 2 and d2["kpis"]["non_traites"]["value"] == 1
    # graphiques
    assert dict(d["charts"]["pieces_manquantes"]) == {"CV": 1, "RIB": 1}
    assert dict(d["charts"]["validation"])["Pas encore traités"] == 1
    # priorités : Beta (non signé + RIB absent) avant Gamma (non traité)
    assert d["priorites"][0]["id"] == ids["Beta"] and d["priorites"][0]["n"] >= 2
    raisons = {p["id"]: p["raisons"] for p in d["priorites"]}
    assert raisons[ids["Gamma"]] == ["Pas encore traités"] and raisons[ids["Alpha"]] == ["Sans autorisation de l'année"]


def test_instantanes_evolution(unlocked, tmp_path):
    from server.services import dashboard as D
    from server.services import si_import as S
    db = unlocked.db
    _three(db, tmp_path)
    assert db.val("SELECT count(*) FROM dashboard_snapshot WHERE event='Import SI'") == 1
    with open(make_si_xlsx(tmp_path / "si2.xlsx", [si_row("FICTIF", "Alpha", "ZZ200001"),
                                                  si_row("FICTIF", "Delta", "ZZ200004")]), "rb") as fh:
        S.commit(db, S.create_draft(db, "si2.xlsx", fh.read()))
    ev = D.compute(db, {})["charts"]["evolution"]
    assert [e["actifs"] for e in ev] == [3, 2] and ev[-1]["sortis"] == 2 and ev[-1]["nouveaux"] == 1


def test_api_criteres_kpi_et_pdf(client, tmp_path):
    import base64

    import fitz
    hd = login_client(client)
    from server.state import get_state
    db = get_state().db
    ids = _three(db, tmp_path)
    assert [r["id"] for r in client.get("/api/teachers?kpi=contrat_non_signe").json()] == [ids["Beta"]]
    assert client.get("/api/teachers?kpi=inconnu").status_code == 400
    assert client.put("/api/dashboard/criteria", json={"criteria": ["grade_ko"]}, headers=hd).status_code == 200
    d = client.get("/api/dashboard").json()
    assert d["n_priorites"] == 0 and [c["key"] for c in d["criteres"] if c["on"]] == ["grade_ko"]
    assert client.put("/api/dashboard/criteria", json={"criteria": ["xx"]}, headers=hd).status_code == 400
    # PDF : graphique (PNG fourni par le navigateur) + indicateurs
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 20), False)
    pix.clear_with(200)
    png = "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode()
    r = client.post("/api/dashboard/pdf", json={"filters": {"departement": "Pharmacie"}, "filter_label": "Pharmacie",
                                                "charts": [{"title": "Pièces manquantes", "png": png}]}, headers=hd)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    doc = fitz.open(stream=r.content, filetype="pdf")
    text = "".join(p.get_text() for p in doc)
    assert "Tableau de bord" in text and "Pharmacie" in text and "Pièces manquantes" in text
    assert sum(len(pg.get_images()) for pg in doc) == 1              # graphique sur la page « Analyses » (3.3)
    assert "Messages clés" in text and "Indicateurs phares" in text and "Matrice des départements" in text
    assert client.post("/api/dashboard/pdf", json={"charts": [{"png": "javascript:x"}]}, headers=hd).status_code == 400


def test_synthese_cabinet_pret_paiement_entonnoir_matrice_messages(unlocked, tmp_path):
    """3.3 : indicateurs phares, prêt pour paiement, entonnoir, Pareto, distribution, matrice, messages clés, tendances."""
    from server.services import dashboard as D
    db = unlocked.db
    ids = _three(db, tmp_path)
    from .test_fiche import _result
    _result(db, ids["Gamma"], _extra={})                                  # Gamma : contrat OK, RIB 100 %
    db.set_setting("annee_courante", "2026-2027")
    d = D.compute(db, {"status": "actif", "segment": "vacataires"})
    assert d["kpis"]["prets_paiement"]["value"] == 0                    # aucune autorisation de l'année
    hero = {h["kpi"]: h for h in d["hero"]}
    assert set(hero) == {"prets_paiement", "complets", "valides", "non_traites", "bloquants"}
    assert hero["prets_paiement"]["den"] == 3 and hero["non_traites"]["value"] == 100     # couverture OCR
    f = dict(d["charts"]["funnel"])
    assert f["Enseignants (SI)"] == 3 and f["Lus par l'OCR"] == 3
    assert [x[0] for x in d["charts"]["conformite"]] == ["Pièces complètes", "Contrat valide", "Grade conforme",
                                                        "RIB certain", "Autorisation de l'année"]
    assert d["charts"]["pareto"][-1][2] == 100                           # cumul en %
    assert sum(v for _l, v in d["charts"]["scores"]) == 3
    deps = {m["departement"]: m for m in d["departements"]}
    assert deps["Pharmacie"]["effectif"] == 2 and deps["Médecine"]["effectif"] == 1
    texts = " ".join(i["text"] for i in d["insights"])
    assert "prêts pour paiement" in texts and "autorisation de l'année" in texts
    # une autorisation de l'année fictive pour Alpha → prêt pour paiement, et tendance après instantané
    with db.tx() as c:
        c.execute("INSERT INTO authorization_doc(teacher_id, annee, annee_source, created_at) VALUES (?, '2026-2027', 'lue', datetime('now'))",
                  (ids["Alpha"],))
    D.snapshot(db, "essai")
    d2 = D.compute(db, {"status": "actif", "segment": "vacataires"})
    assert d2["kpis"]["prets_paiement"]["value"] == 1
    assert d2["scope"] == "tous" and len({h["kpi"]: h for h in d2["hero"]}["prets_paiement"]["trend"]) >= 1
    assert D.compute(db, {"departement": "Pharmacie"})["scope"] is None     # filtre non comparable : pas d'écart



def test_pdf_saut_de_page_sans_fonds_fantomes():
    """Un saut de page explicite démarre une nouvelle mise en page : les fonds d'entête de tableau de la page 1 ne sont pas
    redessinés sur la page 2 (défaut de MuPDF avec une seule « Story », traits bleus fantômes dans la note PDF)."""
    import fitz

    from server.services.pdf import PAGE_BREAK, html_to_pdf
    body = ("<h1>Titre</h1><table><tr><th>Entête A</th><th>Entête B</th></tr><tr><td>1</td><td>2</td></tr></table>"
            + PAGE_BREAK + "<h2>Suite</h2><p>texte seul, sans tableau</p>")
    doc = fitz.open("pdf", html_to_pdf(body))
    assert len(doc) == 2

    def fonds_entete(pg):
        return [dr for dr in pg.get_drawings() if dr.get("fill") and abs(dr["fill"][0] - 0xe8 / 255) < .02
                and abs(dr["fill"][2] - 0xf8 / 255) < .02]
    assert len(fonds_entete(doc[0])) == 2
    assert fonds_entete(doc[1]) == []
