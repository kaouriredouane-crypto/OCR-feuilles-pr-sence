"""3.40.3 (D-162, anomalie signalée le 30/12/2026) : recto net de la carte d'identité récente, n° imprimé en bas à
droite sans « N° » : la lecture de la page entière le laissait de côté et la fiche affichait « Oui ». Carte FICTIVE."""
import os

import pytest
from conftest import TESSDATA
from PIL import Image, ImageDraw, ImageFont
from test_lecture_rib_heures import _tessdata_ascii

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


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
    pages = n° certain (règle 3.11). Un 5 lu « S » au verso est corrigé, la comparaison reste stricte."""
    from conftest import page
    recto = page("ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\nSALMA\nFICTIVE\nNée le 01.01.1990\nZZ523456", 1)
    verso = page("N° ZZS23456\nValable jusqu'au 01.01.2030\nFille de FICTIF\nN° état civil 000 A 1/1990", 2)
    v, c, _, _ = analyse([("CIN_X.pdf", [recto, verso])], None, "FICTIVE", "Salma")
    assert v["cin"] == "ZZ523456"
    seul = analyse([("CIN_X.pdf", [recto])], None, "FICTIVE", "Salma")[0]
    assert seul["cin"] == "Oui"                                              # une seule lecture : jamais écrite


def test_prive_d_apres_l_attestation_de_l_ordre(analyse):
    from conftest import page
    ordre = page("ORDRE NATIONAL DES MEDECINS DENTISTES\nATTESTATION\nJe soussigné, le Président du Conseil Régional, "
                 "atteste que Dr FICTIVE Salma est inscrite au Tableau de l'Ordre des Médecins Dentistes et autorisée "
                 "à exercer la médecine dentaire à titre privé à FICTIVEVILLE.")
    v, _, _, _ = analyse([("Ordre_X.pdf", [ordre])], "Dentiste", "FICTIVE", "Salma")
    assert v["secteur"] == "Privé" and v["grade_check"].startswith("Conforme"), (v["secteur"], v["grade_check"])
