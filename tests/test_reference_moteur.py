"""Instantané de référence du moteur (phase 3, D-114) : toute la sortie de `analyse_teacher`
(valeurs, cellules douteuses, notes, détail par page) sur le corpus FICTIF est figée dans
`fixtures/reference_moteur.json`. Un nettoyage du code ne doit RIEN y changer.

Régénérer (uniquement après une évolution de règle métier VALIDÉE par l'utilisateur) :
    CD_REGENERER_REFERENCE=1 TESSDATA_DIR=... python -m pytest -q test_reference_moteur.py
"""
import json
import os

import pytest
from conftest import FIXTURES, TESSDATA, TODAY, page

REF = os.path.join(FIXTURES, "reference_moteur.json")

_RIB = "0074500000123456789012" + f"{97 - (74500000123456789012 * 100 % 97):02d}"   # RIB fictif, clé valide
_IBAN = f"MA{98 - int(_RIB + '221000') % 97:02d}{_RIB}"

# Dossier complet en texte (pages déjà « lues ») : couvre CIN/MRZ, grade, diplômes, RIB, autorisation, attestation.
DOSSIER_TEXTE = [
    ("CIN_X.jpg", [page("ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\nFICTIVE Samira\nValable jusqu'au 01.01.2030\n"
                        "IDMARZZ9999991<<<<<<<<<<<<<<<\n9001012F3001017MAR<<<<<<<<<<<6\nFICTIVE<<SAMIRA<<<<<<<<<<<<<<<")]),
    ("CV_X.pdf", [page("Curriculum vitae\nFICTIVE Samira\nFormation\nExpériences professionnelles")]),
    ("Licence_X.pdf", [page("ROYAUME DU MAROC\nMinistère de la Santé\nInstitut Supérieur des Professions Infirmières et "
                            "Techniques de Santé ISPITS Marrakech\nDIPLOME DE LICENCE\nFilière : Soins infirmiers - Option : "
                            "Infirmier polyvalent\nest délivré à Mme FICTIVE Samira\nFait à Marrakech le 10/07/2015")]),
    ("Master_X.pdf", [page("Université Cadi Ayyad\nFaculté de Médecine et de Pharmacie de Marrakech\nDIPLOME DE MASTER "
                           "SPECIALISE\nSciences infirmières - Soins infirmiers en santé communautaire\nLe Doyen\nPr. AUTRE "
                           "Karim\nProfesseur de l'Enseignement Supérieur\ndélivré à FICTIVE Samira le 15/07/2019")]),
    ("Autorisation_X.pdf", [page("Royaume du Maroc\nMinistère de la Santé\nAUTORISATION\nMme FICTIVE Samira, Infirmière "
                                 "polyvalente de grade 2, est autorisée à assurer des heures d'enseignement\nau titre de "
                                 "l'année universitaire 2025-2026\nà raison de 4 heures par semaine pendant 12 semaines\n"
                                 "Fait à Marrakech le 01/10/2025")]),
    ("RIB_X.pdf", [page("Relevé d'identité bancaire\nTitulaire : Mme FICTIVE Samira\n"
                        f"RIB : {_RIB}\nIBAN : {_IBAN}")]),
    ("Attestation_doctorat_X.pdf", [page("Université Cadi Ayyad\nCentre d'Etudes Doctorales Sciences de la Santé\n"
                                         "ATTESTATION D'INSCRIPTION\nLe Directeur du CEDoc atteste que Mme FICTIVE Samira\n"
                                         "est régulièrement inscrite en 3ème année du cycle de Doctorat\nFormation doctorale : "
                                         "Sciences infirmières et santé\nFait à Marrakech le 02/10/2025")]),
]


def _norm(x):
    """Rend la sortie comparable en JSON (ensembles triés, tuples → listes)."""
    if isinstance(x, dict):
        return {str(k): _norm(v) for k, v in sorted(x.items(), key=lambda kv: str(kv[0]))}
    if isinstance(x, (set, frozenset)):
        return sorted(_norm(v) for v in x)
    if isinstance(x, (list, tuple)):
        return [_norm(v) for v in x]
    if isinstance(x, float):
        return round(x, 6)
    return x if x is None or isinstance(x, (str, int, bool)) else str(x)


def _sortie(files, nom, prenom, table):
    from ocr_dossiers import engine
    v, d, n, det = engine.analyse_teacher(nom, prenom, files, [], TODAY, "Infirmier (Bac+3)", table)
    return _norm({"valeurs": v, "douteuses": d, "notes": n, "detail": det})


def _calculer(table):
    from ocr_dossiers import reader
    reader.set_tessdata(TESSDATA)
    out = {}
    for f in sorted(os.listdir(os.path.join(FIXTURES, "contrats"))):
        path = os.path.join(FIXTURES, "contrats", f)
        with open(path, "rb") as fh:
            pages = [{k: v for k, v in p.items() if k not in ("image", "lines")}
                     for p in reader.read_file(path, fh.read())]
        out[f] = {"pages": _norm([{k: p.get(k) for k in ("page", "method", "text")} for p in pages]),
                  "analyse": _sortie([(f, pages)], "FICTIF" if "Convention" in f else "X", "Nadia", table)}
    out["dossier_texte"] = {"analyse": _sortie(DOSSIER_TEXTE, "FICTIVE", "Samira", table)}
    return out


@pytest.mark.ocr
def test_sortie_moteur_identique_a_la_reference(table):
    actuel = _calculer(table)
    if os.environ.get("CD_REGENERER_REFERENCE") == "1" or not os.path.exists(REF):
        with open(REF, "w", encoding="utf-8") as fh:
            json.dump(actuel, fh, ensure_ascii=False, indent=1, sort_keys=True)
        pytest.skip("référence (re)générée : relancer sans CD_REGENERER_REFERENCE")
    with open(REF, encoding="utf-8") as fh:
        attendu = json.load(fh)
    assert sorted(actuel) == sorted(attendu)
    for k in attendu:
        assert actuel[k] == attendu[k], f"sortie du moteur modifiée pour {k}"
