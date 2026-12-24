"""Règle A3 du 24/12/2026 (D-143) : une déclaration sur l'honneur n'est jamais une autorisation. Textes fictifs."""
import pytest
from ocr_dossiers.extract import classify

DOSSIER = "Autorisations et DSH 26-27/Déclarations sur l'honneur 2026-2027/"
DSH = "UNIVERSITE FICTIVE\nDÉCLARATION SUR L’HONNEUR\nJe soussigné FICTIF Un "
AUT = "UNIVERSITE FICTIVE\nAUTORISATION D'ENSEIGNER\nLe Doyen : FICTIF Un est autorisé à assurer des vacations."


@pytest.mark.parametrize("texte, fichier, attendu", [
    (DSH + "déclare exercer dans le privé.", DOSSIER + "FICTIF Un DSH.pdf", "ENGAGEMENT"),
    (DSH + "est autorisé ; autorisation jointe, heures supplémentaires.", DOSSIER + "FICTIF Un DSH.pdf", "ENGAGEMENT"),
    (DSH + "ne pas dépasser l'autorisation.", "FICTIF Un.pdf", "ENGAGEMENT"),
    ("تصريح بالشرف\nأنا الموقع أسفله", "FICTIF Un.pdf", "ENGAGEMENT"),
    ("xx", DOSSIER + "FICTIF Un DSH.pdf", "ENGAGEMENT"),                  # scan illisible : le nom du fichier décide
    (AUT, DOSSIER.split("/")[0] + "/Autorisations 2026-2027/FICTIF Un AUTORISATION.pdf", "AUTORISATION"),
    (AUT + "\nVu la déclaration sur l'honneur de l'intéressé", "FICTIF Un.pdf", "AUTORISATION"),
    (AUT, "FICTIF Un AUTORISATION DSH.pdf", "AUTORISATION"),              # fichier mixte : page par page
    (DSH, "FICTIF Un AUTORISATION DSH.pdf", "ENGAGEMENT"),
    ("Carte nationale d'identité\nvaleur jusqu'au\nI<MAR<<<<<\nidmar valable jusqu'au", "FICTIF Un DSH.pdf", "CIN"),
    ("xx", DOSSIER + "FICTIF Un.pdf", "AUTORISATION"),                    # inchangé : indice du dossier parent
])
def test_classement(texte, fichier, attendu):
    assert classify(texte, fichier)[0] == attendu
