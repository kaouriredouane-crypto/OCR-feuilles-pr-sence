"""Règle A7 bis (D-124, validée le 18/12/2026) : statut Militaire et dispense d'autorisation. Données fictives.

- Privé : autorisation non exigée.
- Public ou Militaire avec attestation de retraite ou démission acceptée : non exigée.
- Public ou Militaire avec seulement un engagement sur l'honneur ou une attestation de l'Ordre : à confirmer.
- Autres, et secteur inconnu : autorisation exigée.
"""
import pytest
from conftest import TODAY, page
from ocr_dossiers import engine
from ocr_dossiers import extract as E


@pytest.mark.parametrize("secteur,pieces,attendu", [
    ("Privé", [], "non_requise"),
    ("Privé", ["Autorisation"], "non_requise"),
    ("Public", ["Attestation de retraite"], "non_requise"),
    ("Militaire", ["Démission acceptée"], "non_requise"),
    ("Militaire", ["ATT_RETRAITE"], "non_requise"),
    ("Public", ["Attestation de l'Ordre"], "a_confirmer"),
    ("Militaire", ["Engagement sur l'honneur"], "a_confirmer"),
    ("Public", ["Attestation de l'Ordre", "Attestation de retraite"], "non_requise"),
    ("Public", [], "requise"),
    ("Militaire", ["Autorisation"], "requise"),
    (None, ["Attestation de retraite"], "requise"),
    ("", [], "requise"),
])
def test_regle_de_dispense(secteur, pieces, attendu):
    assert E.autorisation_exigee(secteur, pieces)[0] == attendu


ATT_MIL = ("ATTESTATION DE TRAVAIL\nLe Médecin Colonel, Directeur de l'Hôpital Militaire d'Instruction Mohammed V, "
           "Forces Armées Royales, atteste que le Dr FICTIF Youssef exerce en qualité de médecin spécialiste.")
DEMISSION = ("ROYAUME DU MAROC - Ministère de la Santé\nDÉCISION\nLe Ministre accepte la démission présentée par "
             "M. FICTIF Youssef, médecin, à compter du 01/09/2025. Il est radié des cadres à cette date.")
ATT_PUB = ("ATTESTATION DE TRAVAIL\nLe Directeur du Centre Hospitalier Universitaire Mohammed VI atteste que "
           "le Dr FICTIF Youssef, PPR 1234567, exerce en qualité de médecin au CHU.")
ATT_PRIVE = ("ATTESTATION DE TRAVAIL\nLe gérant de la Clinique Les Palmiers (secteur privé) atteste que le "
             "Dr FICTIF Youssef exerce au sein de la clinique.")
ORDRE = ("CONSEIL NATIONAL DE L'ORDRE NATIONAL DES MEDECINS\nLe Dr FICTIF Youssef est inscrit au tableau de "
         "l'Ordre national des médecins.")


def _run(*docs):
    files = [(f"piece{i}.pdf", [page(t, method="texte")]) for i, t in enumerate(docs, 1)]
    v, _c, notes, det = engine.analyse_teacher("FICTIF", "Youssef", files, [], TODAY)
    miss = next((n for n in notes if n.startswith("Pièces manquantes")), "")
    return v, notes, miss, det


def test_classement_demission_acceptee():
    assert E.classify(DEMISSION, "decision.pdf")[0] == "ATT_DEMISSION"
    # un contrat qui prévoit le cas d'une démission reste un contrat
    contrat = ("CONTRAT DE VACATION\nEntre les soussignés : l'Université, ci-après dénommée, et le vacataire.\n"
               "Article 1 : objet. Article 5 : en cas de démission du vacataire, le présent contrat est résilié.\n"
               "Fait en deux exemplaires. Lu et approuvé.")
    assert E.classify(contrat, "contrat.pdf")[0] == "CONTRAT"


def test_secteur_militaire_reconnu():
    v, _n, miss, _d = _run(ATT_MIL)
    assert v["secteur"] == "Militaire"
    assert "Autorisation" in miss                         # militaire en poste : autorisation exigée


def test_militaire_ayant_demissionne_dispense():
    v, _n, miss, det = _run(ATT_MIL, DEMISSION)
    assert v["secteur"] == "Militaire"
    assert "Démission acceptée" in v["piece_i"]
    assert "Autorisation" not in miss
    assert any(d[2] == "Démission acceptée" for d in det)


def test_prive_sans_autorisation_ni_obligation():
    v, _n, miss, _d = _run(ATT_PRIVE)
    assert v["secteur"] == "Privé" and "Autorisation" not in miss


def test_public_en_poste_autorisation_exigee():
    v, _n, miss, _d = _run(ATT_PUB)
    assert v["secteur"] == "Public" and "Autorisation" in miss


def test_public_avec_ordre_seul_a_confirmer():
    v, notes, miss, _d = _run(ATT_PUB, ORDRE)
    assert v["secteur"] == "Public" and "Autorisation" not in miss
    assert any(n.startswith("Autorisation non requise ? (attestation de l'ordre) – à confirmer") for n in notes)


def test_dispense_hors_du_score():
    """Un dossier privé sans autorisation n'est plus pénalisé par les cases d'autorisation (date, heures, année)."""
    v_prive, *_ = _run(ATT_PRIVE)
    v_pub, *_ = _run(ATT_PUB.replace("PPR 1234567, ", "").replace("au CHU", "au Centre Hospitalier"))
    assert v_prive["score"] > v_pub["score"]
