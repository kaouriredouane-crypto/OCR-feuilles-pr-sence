"""Contrats : détection, signature du vacataire ET légalisation (v1.3 → v1.4). Documents FICTIFS (fixtures)."""
import os
import pytest
from conftest import FIXTURES, TESSDATA, TODAY

ATTENDU = {
    # modèle réel UPM reproduit fictivement
    "Convention_UPM_FICTIF_Nadia_complet.pdf": "Oui – signé et légalisé",
    "Convention_UPM_FICTIF_Nadia_sans_signature.pdf": "Non signé par le vacataire",
    "Convention_UPM_FICTIF_Nadia_sans_legalisation.pdf": "Signé – NON légalisé",
    "Convention_UPM_FICTIF_Nadia_aucun.pdf": "Non signé par le vacataire",
    # contrats génériques (sans légalisation : jamais validés)
    "Contrat_EXEMPLE_Salma_inst.pdf": "Non signé par le vacataire",
    "Contrat_EXEMPLE_Salma_inst_gris.pdf": "Non signé par le vacataire",
    "Contrat_EXEMPLE_Salma_inst_NB.pdf": "Non signé par le vacataire",
    "Contrat_TESTEUR_Karim_none.pdf": "Non signé par le vacataire",
    "Contrat_TESTEUR_Karim_none_NB.pdf": "Non signé par le vacataire",
    "Contrat_numerique_vide.pdf": "Non signé par le vacataire",
    "Contrat_MODELE_Hind_vac_black.pdf": "Signé – NON légalisé",
    "Contrat_numerique_esign.pdf": "Signé – NON légalisé",
}


@pytest.mark.ocr
@pytest.mark.parametrize("fichier,attendu", sorted(ATTENDU.items()))
def test_verdict_contrat(fichier, attendu):
    from ocr_dossiers import reader, engine
    reader.set_tessdata(TESSDATA)
    path = os.path.join(FIXTURES, "contrats", fichier)
    pages = [{k: v for k, v in p.items() if k not in ("image", "lines")}
             for p in reader.read_file(path, open(path, "rb").read())]
    nom = "FICTIF" if "Convention" in fichier else "X"
    v, _, _, _ = engine.analyse_teacher(nom, "Nadia", [(fichier, pages)], [], TODAY)
    assert v["contrat"] == attendu


@pytest.mark.ocr
@pytest.mark.parametrize("fichier", ["Contrat_FICTIF_Youssef_both.pdf", "Contrat_ESSAI_Omar_ar.pdf",
                                     "Contrat_FICTIF_Youssef_both_gris.pdf", "Contrat_FICTIF_Youssef_both_NB.pdf"])
def test_contrat_signe_sans_legalisation_jamais_valide(fichier):
    from ocr_dossiers import reader, engine
    reader.set_tessdata(TESSDATA)
    path = os.path.join(FIXTURES, "contrats", fichier)
    pages = [{k: v for k, v in p.items() if k not in ("image", "lines")}
             for p in reader.read_file(path, open(path, "rb").read())]
    v, _, _, _ = engine.analyse_teacher("X", "Y", [(fichier, pages)], [], TODAY)
    assert v["contrat"].startswith("Signé") and v["_contrat_etat"] in ("KO", "AV")


def test_classement_convention_upm():
    from ocr_dossiers import extract as E
    t = ("ENTRE-LES SOUSSIGNES :\nUPM PEDAGOGIQUE SA\nCi-après « Le Médecin »\nLa présente convention ...\n"
         "Toutes les parties de la convention doivent être paraphées par les deux parties")
    assert E.classify(t)[0] == "CONTRAT"
