"""3.28.1 (D-138) : compte rendu d'import — enseignants concernés, pièces reçues, effet de la lecture."""
import json

from .test_bundles_ocr_export import ZIP_ENTRIES, _setup, _tid
from .test_dossier_partage import _import

AVANT, APRES = "2000-01-01T00:00:00+00:00", "2999-01-01T00:00:00+00:00"


def _result(db, tid, at, missing, current, **vals):
    notes = [f"Pièces manquantes : {', '.join(missing)}"] if missing else []
    v = {"rib_score": 0, "_contrat_etat": "AV", "_grade_etat": "OK", "total_h": None, "annee": None, **vals}
    with db.tx() as c:
        if current:
            c.execute("UPDATE result SET is_current=0 WHERE teacher_id=?", (tid,))
        c.execute("INSERT INTO result(teacher_id, computed_at, values_json, doubtful_json, notes_json, detail_json, "
                  "score, rib_score, is_current) VALUES (?,?,?,?,?,?,?,?,?)",
                  (tid, at, json.dumps(v), "[]", json.dumps(notes, ensure_ascii=False), "[]", 50, v["rib_score"],
                   1 if current else 0))


def _second_import(st, tmp_path):
    e = dict(ZIP_ENTRIES)
    e["Contrat_EXEMPLE_Salma_inst.pdf"] = "Contrat_EXEMPLE_Salma_inst_gris.pdf"     # nouvelle version (contenu changé)
    e["FICTIF Youssef/Contrat_FICTIF_Youssef_both_NB.pdf"] = "Contrat_FICTIF_Youssef_both_NB.pdf"   # nouvelle pièce
    e["Inconnu/Contrat_numerique_esign.pdf"] = "Contrat_numerique_esign.pdf"        # sans enseignant
    del e["Contrat_ESSAI_Omar_ar.pdf"]                                             # disparue du dossier
    return _import(st, tmp_path, "pieces2.zip", e)


def _row(rep, tid):
    return next(r for r in rep["teachers"] if r["teacher_id"] == tid)


def test_compte_rendu_pieces_et_effets(unlocked, tmp_path):
    from server.services import import_report as IR
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    salma, youssef, omar = _tid(db, "EXEMPLE", "Salma"), _tid(db, "FICTIF", "Youssef"), _tid(db, "ESSAI", "Omar")
    _result(db, salma, AVANT, ["CIN", "RIB"], current=True)
    b = _second_import(st, tmp_path)
    _result(db, salma, APRES, ["RIB"], current=True, rib_score=0, _contrat_etat="OK")
    rep = IR.report(db, b["id"])
    ids = {r["teacher_id"] for r in rep["teachers"]}
    assert {salma, youssef, omar} <= ids
    assert _tid(db, "TESTEUR", "Karim") not in ids                     # rien reçu : pas dans le compte rendu
    s = _row(rep, salma)
    assert [p["kind"] for p in s["pieces"]] == ["nouvelle version"]
    textes = [e["texte"] for e in s["effets"]]
    assert "pièce reçue : CIN" in textes and "contrat : à vérifier → conforme" in textes
    assert all(e["sens"] > 0 for e in s["effets"]) and not s["recul"]
    assert s["etat"] == "incomplet" and s["manquantes"] == ["RIB"]
    y = _row(rep, youssef)
    assert y["etat"] == "en_attente" and [p["kind"] for p in y["pieces"]] == ["nouvelle"]
    o = _row(rep, omar)
    assert [p["kind"] for p in o["pieces"]] == ["disparue"] and rep["n_gone"] == 1
    assert [d["file"] for d in rep["unassigned"]] == ["Inconnu/Contrat_numerique_esign.pdf"]
    assert rep["counts"]["en_attente"] >= 1 and rep["counts"]["incomplet"] == 1


def test_devenu_complet_et_recul(unlocked, tmp_path):
    from server.services import import_report as IR
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    salma, youssef = _tid(db, "EXEMPLE", "Salma"), _tid(db, "FICTIF", "Youssef")
    _result(db, salma, AVANT, ["CV"], current=True, rib_score=70)
    _result(db, youssef, AVANT, [], current=True, rib_score=100)
    b = _second_import(st, tmp_path)
    _result(db, salma, APRES, [], current=True, rib_score=100)
    _result(db, youssef, APRES, ["Diplôme"], current=True, rib_score=70)
    rep = IR.report(db, b["id"])
    s, y = _row(rep, salma), _row(rep, youssef)
    assert s["etat"] == "devenu_complet" and not s["recul"]
    assert {"pièce reçue : CV", "RIB : 70 % → 100 %"} <= {e["texte"] for e in s["effets"]}
    assert y["recul"] and y["etat"] == "incomplet"
    assert {"pièce devenue manquante : Diplôme", "RIB : 100 % → 70 %"} <= {e["texte"] for e in y["effets"]
                                                                          if e["sens"] < 0}
    assert rep["teachers"][0]["teacher_id"] == youssef                 # les reculs en premier
    assert rep["counts"]["recul"] == 1 and rep["counts"]["devenu_complet"] == 1


def test_export_excel_sans_numero(unlocked, tmp_path):
    from openpyxl import load_workbook
    from server.services import import_report as IR
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    b = _second_import(st, tmp_path)
    out = tmp_path / "cr.xlsx"
    IR.to_xlsx(IR.report(db, b["id"]), out)
    wb = load_workbook(out)
    cells = [str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None]
    assert any("FICTIF" in c for c in cells) and "Non attribués" in wb.sheetnames
    assert not any("ZZ1000" in c for c in cells)                       # aucun n° de CIN


def test_api_compte_rendu(client, tmp_path):
    from .conftest import login_client
    login_client(client)
    r = client.get("/api/import-reports")
    assert r.status_code == 200 and r.json() == []
    assert client.get("/api/import-reports/999").status_code >= 400
