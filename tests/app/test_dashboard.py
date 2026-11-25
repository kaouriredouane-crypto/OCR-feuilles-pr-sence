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
    assert len(doc[0].get_images()) == 1
    assert client.post("/api/dashboard/pdf", json={"charts": [{"png": "javascript:x"}]}, headers=hd).status_code == 400
