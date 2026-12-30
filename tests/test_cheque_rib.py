"""3.41 (D-164, demande de l'utilisateur du 30/12/2026) : chèque barré ou annulé fourni à la place du RIB. Valeurs fictives :
RIB 022 780 0000123456789012 20 (clé exacte), n° de compte imprimé 012 34 567890 12."""
import os

import pytest
from conftest import HERE, TESSDATA, page
from ocr_dossiers import rib as B
from ocr_dossiers.extract import classify
from PIL import Image, ImageDraw, ImageFont
from test_lecture_rib_heures import _tessdata_ascii

RIB = "022780000012345678901220"
CHEQUE = ("SOCIETE GENERALE\nPAYEZ CONTRE CE CHEQUE\nA L'ORDRE DE\nPAYABLE A FICTIVEVILLE\n"
          "NUMERO DE COMPTE\n012 34 567890 12\nFICTIF Youssef\nCHEQUE SERIE AAB N° 0000001\n"
          "La signature ne doit pas atteindre la zone ci-dessous")
CMC7 = "s00s0000001A022s780A0000s1234567890s12k20s"           # séparateurs CMC-7 lus comme des lettres


def test_cheque_classe_rib():
    assert classify(CHEQUE, "Scan_X.pdf")[0] == "RIB"
    assert B.rib_valid(RIB)


def _analyse(analyse, texte, cmc7):
    return analyse([("Cheque_X.pdf", [page(texte, cmc7=cmc7)])], None, "FICTIF", "Youssef")


def test_rib_lu_sur_la_ligne_codee(analyse):
    v, _, notes, _ = _analyse(analyse, CHEQUE, [CMC7, "0000001 9 22780"])
    assert v["rib"] == RIB and v["rib_score"] == 100, (v["rib"], v["rib_score"], notes)    # ligne + n° imprimé
    assert v["banque"].startswith("Saham Bank")


def test_sans_numero_imprime_a_verifier(analyse):
    v, _, _, _ = _analyse(analyse, CHEQUE.replace("012 34 567890 12", "illisible"), [CMC7])
    assert v["rib"] == RIB and v["rib_score"] == 70


@pytest.mark.parametrize("texte", [CHEQUE.replace("SOCIETE GENERALE", "BANK OF AFRICA"),     # autre banque écrite
                                   CHEQUE.replace("SOCIETE GENERALE", "").replace("012 34 567890 12", "")])
def test_suite_a_cle_exacte_sans_appui_refusee(analyse, texte):
    v, _, _, _ = _analyse(analyse, texte, [CMC7])
    assert v["rib"] != RIB


def test_bande_du_bas_relue_en_chiffres():
    from ocr_dossiers import reader
    if not os.path.isfile(os.path.join(TESSDATA, "eng.traineddata")):
        pytest.skip("tessdata absent")
    reader.set_tessdata(_tessdata_ascii(TESSDATA))
    font = ImageFont.truetype(os.path.join(HERE, "qualite_ocr", "polices", "DejaVuSans.ttf"), 40)
    im = Image.new("RGB", (1800, 760), "white")
    d = ImageDraw.Draw(im)
    for y, t in ((40, "SOCIETE GENERALE"), (130, "PAYEZ CONTRE CE CHEQUE"), (220, "A L'ORDRE DE"),
                 (310, "NUMERO DE COMPTE 012 34 567890 12"), (400, "FICTIF Youssef"),
                 (520, "CHEQUE SERIE AAB N 0000001")):
        d.text((60, y), t, fill="black", font=font)
    d.text((60, 640), "0000001 022780 0000123456789012 20", fill="black", font=font)
    r = reader.ocr_image(im)
    reader._add_cheque(r)
    assert r["chequev"] == reader.CHEQUE_VERSION
    assert any(RIB in "".join(ch for ch in t if ch.isdigit()) for t in r["cmc7"]), r["cmc7"]


def test_ligne_codee_illisible_signalee(analyse):
    v, _, notes, _ = _analyse(analyse, CHEQUE, ["s00s0?0A0??k"])
    assert v["rib"] == "RIB illisible" and any("chèque fourni à la place du RIB" in n for n in notes)
