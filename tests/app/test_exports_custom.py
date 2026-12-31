"""Phase 3 : exports personnalisables (champs, ordre, filtres, formats, masquage, modèles). Données fictives."""
import csv
import io

from .conftest import login_client, make_si_xlsx, si_row
from .test_dashboard import _three


def test_champs_ordre_masquage_et_formats(unlocked, tmp_path):
    import fitz
    from openpyxl import load_workbook
    from server.services import export_custom as X
    db = unlocked.db
    _three(db, tmp_path)
    cat = {c["field"]: c for c in X.catalog(db)}
    assert cat["rib"]["sensitive"] and cat["si.N CNIE"]["sensitive"] and not cat["nom"]["sensitive"]
    assert cat["si.N CNIE"]["group"] == "Extrait SI" and cat["contrat"]["group"] == "Contrôle des pièces (OCR)"
    spec = {"fields": ["prenom", "sif:cin", "rib", "contrat", "score", "badges"], "filters": {"departement": "Pharmacie"},
            "mask": True}
    titles, rows = X.build(db, spec)
    assert titles[:2] == ["Prénom", "SI – N CNIE"]
    beta = next(r for r in rows if r[0][0] == "Beta")
    assert beta[0][1] == "••••0002" and beta[0][3] == "Non signé par le vacataire" and beta[0][4] == "40 %"
    assert beta[1][3] == "ko" and "Nouveau" in beta[0][5]
    assert len(rows) == 2
    # sans masquage : valeur complète
    _t, rows2 = X.build(db, dict(spec, mask=False))
    assert next(r for r in rows2 if r[0][0] == "Beta")[0][1] == "ZZ200002"
    # restriction à un indicateur
    _t, rows3 = X.build(db, dict(spec, filters={"kpi": "contrat_non_signe"}))
    assert [r[0][0] for r in rows3] == ["Beta"]
    # CSV : BOM, point-virgule
    data, ext, _m, n = X.render(db, dict(spec, format="csv"))
    assert data.startswith(b"\xef\xbb\xbf") and ext == "csv" and n == 2
    lines = list(csv.reader(io.StringIO(data.decode("utf-8-sig")), delimiter=";"))
    assert lines[0][0] == "Prénom" and len(lines) == 3
    # Excel : couleurs de la palette, légende
    data, ext, _m, _n = X.render(db, dict(spec, format="xlsx", name="Essai"))
    wb = load_workbook(io.BytesIO(data))
    ws = wb["Essai"]
    r = next(i for i in range(2, ws.max_row + 1) if ws.cell(i, 1).value == "Beta")
    assert ws.cell(r, 4).fill.fgColor.rgb.endswith("FFC7CE") and "Légende" in wb.sheetnames
    # PDF
    data, ext, _m, _n = X.render(db, dict(spec, format="pdf", name="Essai PDF"))
    text = fitz.open(stream=data, filetype="pdf")[0].get_text()
    assert "Essai PDF" in text and "Beta" in text and "ZZ200002" not in text


def test_modeles_seed_et_renommage_colonne_si(unlocked, tmp_path):
    from server.services import export_custom as X
    from server.services import si_import as S
    db = unlocked.db
    _three(db, tmp_path)
    names = [t["name"] for t in X.templates(db)]
    assert names == ["COMEX", "Dossiers incomplets", "Paie", "Écarts de grade"]     # 3.42.0 (D-168) : écarts de grade
    tid = X.save_template(db, "Mon export", ["nom", "si.N CNIE", "rib"], {"kpi": "incomplets", "x": 1}, "csv", True)
    t = next(t for t in X.templates(db) if t["id"] == tid)
    assert t["fields"] == ["nom", "si.N CNIE", "rib"] and t["filters"] == {"kpi": "incomplets"}
    assert db.val("SELECT fields_json FROM export_template WHERE id=?", (tid,)).count("sif:cin") == 1
    # nouvel extrait SI dont la colonne CIN s'appelle autrement : le modèle suit
    from .conftest import SI_HEADERS
    hdr = ["N° CIN" if h == "N CNIE" else h for h in SI_HEADERS]
    rows = [{("N° CIN" if k == "N CNIE" else k): v for k, v in si_row("FICTIF", "Alpha", "ZZ200001").items()}]
    with open(make_si_xlsx(tmp_path / "si3.xlsx", rows, hdr), "rb") as fh:
        S.commit(db, S.create_draft(db, "si3.xlsx", fh.read()))
    t = next(t for t in X.templates(db) if t["id"] == tid)
    assert t["fields"][1] == "si.N° CIN"
    titles, _r = X.build(db, {"fields": t["fields"], "filters": {"status": "tous"}})
    assert "SI – N° CIN" in titles
    # suppression : les modèles d'origine ne reviennent pas
    for t in X.templates(db):
        X.delete_template(db, t["id"])
    assert X.templates(db) == []


def test_api_export_et_modeles(client, tmp_path):
    hd = login_client(client)
    from server.state import get_state
    _three(get_state().db, tmp_path)
    c = client.get("/api/exports/custom/catalog").json()
    # 3.42.0 (D-168) : 4 modèles d'origine avec « Écarts de grade »
    assert len(c["templates"]) == 4 and any(f["field"] == "si.N CNIE" for f in c["fields"])
    r = client.post("/api/exports/custom", json={"name": "Liste été", "fields": ["nom", "prenom"], "format": "csv"}, headers=hd)
    assert r.status_code == 200 and "Liste_%C3%A9t%C3%A9_" in r.headers["content-disposition"]
    assert client.post("/api/exports/custom", json={"fields": [], "format": "csv"}, headers=hd).status_code == 400
    assert client.post("/api/exports/custom", json={"fields": ["nom"], "format": "doc"}, headers=hd).status_code == 400
    r = client.post("/api/exports/custom/templates", json={"name": "Paie", "fields": ["nom"]}, headers=hd)
    assert r.status_code == 400 and "déjà" in r.json()["detail"]
    tid = client.post("/api/exports/custom/templates", json={"name": "A", "fields": ["nom"]}, headers=hd).json()["id"]
    assert client.put(f"/api/exports/custom/templates/{tid}", json={"name": "B", "fields": ["nom"]}, headers=hd).status_code == 200
    assert client.delete(f"/api/exports/custom/templates/{tid}", headers=hd).status_code == 200
    assert client.delete(f"/api/exports/custom/templates/{tid}", headers=hd).status_code == 400
    log = client.get("/api/audit").json()
    assert any(e["action"] == "export personnalisé" for e in log["rows"])


def test_tableau_des_ecarts_de_grade(unlocked, tmp_path):
    """3.42.0 (D-168) : modèle « Écarts de grade » (ajouté une fois, aussi sur une base existante) et indicateur."""
    from server.services import dashboard as D
    from server.services import export_custom as X
    db = unlocked.db
    _three(db, tmp_path)
    db.set_setting("export_templates_seeded", True)            # base d'une version précédente : modèles déjà créés
    t = next(t for t in X.templates(db) if t["name"] == "Écarts de grade")
    assert t["filters"] == {"kpi": "grade_ecarts"} and "grade_check" in t["fields"] and "grade_si" in t["fields"]
    X.delete_template(db, t["id"])
    assert all(x["name"] != "Écarts de grade" for x in X.templates(db))       # supprimé : il ne revient pas
    rows = [{"grade_check": "Conforme"}, {"grade_check": "Non conforme → proposé : PES"},
            {"grade_check": "Non justifié – à vérifier"}]
    assert [D.KPIS["grade_ecarts"][2](r, {}) for r in rows] == [False, True, True]
