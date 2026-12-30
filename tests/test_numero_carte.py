"""3.40.3 (D-162, anomalie signalée le 30/12/2026) : recto net de la carte d'identité récente, n° imprimé en bas à
droite sans « N° » : la lecture de la page entière le laissait de côté et la fiche affichait « Oui ». Carte FICTIVE."""
import os

import pytest
from conftest import HERE, TESSDATA
from PIL import Image, ImageDraw, ImageFont
from test_lecture_rib_heures import _tessdata_ascii

FONT = os.path.join(HERE, "qualite_ocr", "polices", "DejaVuSans.ttf")   # police du dépôt (aussi sur Windows)


def _carte():
    im = Image.new("RGB", (1800, 1100), (236, 240, 236))
    d = ImageDraw.Draw(im)
    big, mid = ImageFont.truetype(FONT, 64), ImageFont.truetype(FONT, 52)
    for y, t in ((60, "ROYAUME DU MAROC"), (150, "CARTE NATIONALE D'IDENTITE"), (330, "SALMA"), (470, "FICTIVE"),
                 (580, "Née le 01.01.1990"), (700, "à FICTIVEVILLE"), (810, "Valable jusqu'au 01.01.2030")):
        d.text((60, y), t, fill=(40, 40, 70), font=big if y < 200 else mid)
    d.rectangle((1250, 300, 1700, 820), fill=(150, 140, 135))             # photo
    d.text((1180, 880), "ZZ123456", fill=(20, 20, 20), font=big)
    return im


def test_numero_du_recto_relu():
    from ocr_dossiers import reader
    if not os.path.isfile(os.path.join(TESSDATA, "fra.traineddata")):
        pytest.skip("tessdata absent")
    reader.set_tessdata(_tessdata_ascii(TESSDATA))
    r = {"text": "ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\nSALMA\nFICTIVE\n", "image": _carte()}
    reader._add_card(r)
    assert r["card_no"] == "ZZ123456" and r["text"].rstrip().endswith("ZZ123456") and r["cardv"] == reader.CARD_VERSION


def test_relecture_seulement_si_le_numero_manque():
    from ocr_dossiers import engine
    sans = {"method": "ocr", "text": "ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\nSALMA"}
    avec = dict(sans, text=sans["text"] + "\nZZ123456")
    assert engine._needs_sig([sans]) and not engine._needs_sig([avec])
    from ocr_dossiers.reader import CARD_VERSION
    assert not engine._needs_sig([dict(sans, cardv=CARD_VERSION)])           # déjà relu : pas de nouvelle relecture


def test_numero_confirme_par_le_recto_et_le_verso(analyse):
    """Carte récente : pas de zone MRZ au verso (code-barres), mais le n° y est imprimé (« N° … ») : même n° sur deux
    pages = n° certain. Un 5 lu « S » au verso est corrigé."""
    from conftest import page
    recto = page("ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\nSALMA\nFICTIVE\nNée le 01.01.1990\nZZ523456", 1)
    verso = page("N° ZZS23456\nValable jusqu'au 01.01.2030\nFille de FICTIF\nN° état civil 000 A 1/1990", 2)
    v, c, _, _ = analyse([("CIN_X.pdf", [recto, verso])], None, "FICTIVE", "Salma")
    assert v["cin"] == "ZZ523456"
    # règle de l'utilisateur du 30/12/2026 : une seule lecture de la carte suffit (dossier avec le recto seul)
    assert analyse([("CIN_X.pdf", [recto])], None, "FICTIVE", "Salma")[0]["cin"] == "ZZ523456"
    assert analyse([("CIN_X.pdf", [verso])], None, "FICTIVE", "Salma")[0]["cin"] == "ZZ523456"


def test_deux_lectures_differentes_a_verifier(analyse):
    from conftest import page
    recto = page("ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\nSALMA\nFICTIVE\nZZ523456", 1)
    verso = page("N° ZZ528456\nValable jusqu'au 01.01.2030\nFille de FICTIF", 2)
    v, doubt, _, _ = analyse([("CIN_X.pdf", [recto, verso])], None, "FICTIVE", "Salma")
    assert v["cin"] in ("ZZ523456", "ZZ528456") and "cin" in doubt


ORDRE = ("ORDRE NATIONAL DES MEDECINS DENTISTES\nATTESTATION\nJe soussigné, le Président du Conseil Régional, atteste "
         "que Dr FICTIVE Salma est inscrite au Tableau de l'Ordre des Médecins Dentistes et autorisée à exercer la "
         "médecine dentaire à titre privé à FICTIVEVILLE.")
DSH = ("A l'Université Privée de Marrakech\nObjet : Déclaration sur l'honneur\nJe soussigné(e) Madame FICTIVE Salma, "
       "titulaire du diplôme Doctorat en Médecine Dentaire, déclare sur l'honneur mon non appartenance à aucun "
       "établissement d'enseignement supérieur public.\nFait pour servir et valoir ce que de droit.")
CHU = ("CENTRE HOSPITALIER UNIVERSITAIRE FICTIF\nATTESTATION DE TRAVAIL\nLe Directeur atteste que Dr FICTIVE Salma "
       "exerce au Centre Hospitalier Universitaire en qualité de médecin dentiste.\nFait le 10/09/2025")
PES = ("ATTESTATION DE TRAVAIL\nLe Doyen de la Faculté atteste que\nPr. FICTIVE Salma\n"
       "Professeur de l'Enseignement Supérieur\nest en fonction à ce jour.\nFait le 12/09/2025")


def _secteur(analyse, *pieces):
    from conftest import page
    files = [(f"P{i}_X.pdf", [page(t)]) for i, t in enumerate(pieces)]
    return analyse(files, "Dentiste", "FICTIVE", "Salma")


@pytest.mark.parametrize("pieces, attendu", [
    ((ORDRE,), "Privé"),                               # « à titre privé » n'était pas reconnu
    ((DSH,), "Privé"),                                 # règle du 30/12/2026 : la déclaration suffit à elle seule
    ((ORDRE, DSH), "Privé"),
    ((ORDRE, CHU), "Privé"),                           # l'Ordre l'emporte (ancien poste public), à vérifier
    ((DSH, CHU), "Public"),                            # la déclaration seule ne contredit pas un poste public
], ids=["ordre", "declaration", "les_deux", "ordre_et_chu", "declaration_et_chu"])
def test_secteur_prive(analyse, pieces, attendu):
    v, _, notes, _ = _secteur(analyse, *pieces)
    assert v["secteur"] == attendu, (v["secteur"], notes)
    if pieces == (ORDRE, CHU):
        assert any("à titre privé » retenue" in n for n in notes)


def test_professeur_passe_au_prive_garde_son_grade(analyse):
    """Le statut Privé (attestation de l'Ordre) n'empêche pas le grade de professeur que ses pièces justifient."""
    v, _, _, _ = _secteur(analyse, ORDRE, PES)
    assert v["secteur"] == "Privé"
    assert v["grade_check"].startswith("Non conforme → proposé : Professeur de l'enseignement supérieur - médecin dentiste")
