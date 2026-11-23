"""Fichier Excel : colonnes retrouvées par leur titre, « Departement d'attache » jamais touchée,
validation (NOTE / VALIDATION) jamais écrasée mais changement signalé, sauvegardes (v1.0 → v1.6)."""
import os, shutil
from openpyxl import load_workbook
from conftest import HERE, TODAY

TEMPLATE = os.path.join(HERE, "..", "referentiels", "Template_OCR.xlsx")


def _wb(tmp_path):
    p = tmp_path / "controle.xlsx"
    wb = load_workbook(TEMPLATE); ws = wb.active
    ws.unmerge_cells("N1:R1"); ws.insert_cols(3); ws["C2"] = " Departement d'attache"
    ws["V2"] = "RIB"; ws["W2"] = "Score RIB"; ws["X2"] = "Banque"
    ws["A3"], ws["B3"], ws["C3"], ws["D3"] = "FICTIF", "Youssef", "Médecine", "Doctorat en médecine et pharmacie"
    wb.save(p)
    return str(p)


def _res(**over):
    vals = {"grade_check": "Conforme", "_grade_etat": "OK", "etab": "CHU Mohammed VI", "diplomes": "2010 Doctorat",
            "specialite": "Pédiatrie", "cin": "ZZ999999", "secteur": "Public", "piece_i": "Non", "contrat": "Non",
            "diplome_ok": "Oui", "cv": "Oui", "attest_m": "Non", "date": None, "total_h": None, "h_sem": None,
            "semaines": None, "annee": None, "score": 60, "rib": "007450000012345678901234", "rib_score": 100,
            "banque": "Attijariwafa bank", "_banque_etat": "OK"}
    vals.update(over)
    return {3: {"vals": vals, "doubtful": set(), "notes": ["note test"]}}


def test_colonnes_par_titre_et_departement_intact(tmp_path):
    from ocr_dossiers import excel_io
    p = _wb(tmp_path)
    excel_io.write_results(p, _res(), {}, [], TODAY)
    ws = load_workbook(p).worksheets[0]
    col = excel_io.resolve_columns(ws)
    assert col["departement"] == "C" and col["grade"] == "D"
    assert ws["C3"].value == "Médecine" and ws["D3"].value == "Doctorat en médecine et pharmacie"
    assert ws[f"{col['rib']}3"].value == "007450000012345678901234" and ws[f"{col['banque']}3"].value == "Attijariwafa bank"
    assert ws[f"{col['etab']}3"].value == "CHU Mohammed VI"


def test_validation_jamais_ecrasee_et_changement_signale(tmp_path):
    from ocr_dossiers import excel_io
    p = _wb(tmp_path)
    excel_io.write_results(p, _res(), {}, [], TODAY)
    wb = load_workbook(p); ws = wb.worksheets[0]; col = excel_io.resolve_columns(ws)
    ws[f"{col['note']}3"] = "Validé RK"; wb.save(p)
    excel_io.write_results(p, _res(), {}, [], TODAY)                      # rien n'a changé : ligne intacte
    ws = load_workbook(p).worksheets[0]
    assert "MIS À JOUR" not in str(ws[f"{col['obs']}3"].value)
    changed, _ = excel_io.write_results(p, _res(specialite="Cardiologie"), {}, [], TODAY)
    ws = load_workbook(p).worksheets[0]
    assert changed == ["FICTIF Youssef"]
    assert ws[f"{col['note']}3"].value == "Validé RK"
    assert "MIS À JOUR" in ws[f"{col['obs']}3"].value and "Cardiologie" in ws[f"{col['obs']}3"].value
    assert (ws[f"{col['etab']}3"].fill.fgColor.rgb or "").endswith("DDEBF7")    # ligne bleue


def test_cinq_sauvegardes_maximum(tmp_path):
    from ocr_dossiers import excel_io
    p = _wb(tmp_path)
    for i in range(7):
        excel_io.write_results(p, _res(score=50 + i), {}, [], TODAY)
    assert len(os.listdir(tmp_path / "Sauvegardes")) == 5
