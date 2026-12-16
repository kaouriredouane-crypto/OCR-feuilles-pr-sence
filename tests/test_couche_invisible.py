"""3.13 (D-121) : un PDF scanné par un copieur porte souvent une couche de texte INVISIBLE (sa propre lecture, peu
fiable). Elle est ignorée : la page est lue par l'OCR comme une page scannée. Le texte VISIBLE d'un PDF numérique
reste lu tel quel (fiable à 100 %)."""
import io
import os
import sys

import pytest

from conftest import TESSDATA

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "qualite_ocr"))

MAUVAISE_LECTURE = ("R0YAUME DU MAR0C CARTF NATI0NALE D lDENTlTE FlCTlF Y0USSEF Ne le 12 O3 198O "
                    "lDMARZZ1OOOO1<<<<<< 8OO312SM3OO1O1MAR<<<<<<< F1CT1F<<Y0USSEF<<<<<")


def _pdf_scanne(texte_invisible=None, texte_visible=None):
    import fitz
    import corpus as K
    im = K.rendre(["ROYAUME DU MAROC", "CARTE NATIONALE D'IDENTITE", "FICTIF YOUSSEF", "N° ZZ100001"],
                  K.mrz("ZZ100001", "FICTIF", "YOUSSEF", "M"))
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=90)
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_image(pg.rect, stream=b.getvalue())
    if texte_invisible:
        pg.insert_textbox(fitz.Rect(40, 40, 555, 400), texte_invisible, fontsize=11, render_mode=3)
    if texte_visible:
        pg.insert_textbox(fitz.Rect(40, 420, 555, 800), texte_visible, fontsize=11)
    return doc.tobytes()


def test_couche_invisible_detectee_texte_visible_non():
    import fitz
    from ocr_dossiers import reader
    inv = fitz.open(stream=_pdf_scanne(texte_invisible=MAUVAISE_LECTURE), filetype="pdf")[0]
    vis = fitz.open(stream=_pdf_scanne(texte_visible=MAUVAISE_LECTURE), filetype="pdf")[0]
    assert reader.invisible_layer(inv) is True
    assert reader.invisible_layer(vis) is False


@pytest.mark.ocr
def test_scan_de_copieur_relu_par_ocr():
    from ocr_dossiers import extract, reader
    reader.set_tessdata(TESSDATA)
    p = reader.read_pdf(_pdf_scanne(texte_invisible=MAUVAISE_LECTURE))[0]
    assert p["method"] == "ocr"                       # la lecture du copieur n'est pas reprise
    assert "R0YAUME" not in p["text"] and "ROYAUME" in p["text"]
    m = extract.parse_mrz(p["text"])
    assert m and m["brut"] == "ZZ100001"              # n° lu sur l'image (illisible dans la couche du copieur)


def test_texte_visible_toujours_lu_tel_quel():
    from ocr_dossiers import reader
    p = reader.read_pdf(_pdf_scanne(texte_visible="Attestation de travail fictive " * 4))[0]
    assert p["method"] == "texte" and p["txtv"] == reader.TEXT_VERSION


def test_ancien_cache_texte_verifie_sans_ocr():
    """Lu avant la règle : le PDF est rouvert ; couche invisible → relu, sinon simplement marqué à jour."""
    from ocr_dossiers import engine, reader

    def vieux():
        return [{"text": "x" * 50, "method": "texte", "page": 1, "sigv": reader.SIG_VERSION, "ribv": reader.RIB_VERSION}]
    assert engine.text_layer_stale(vieux(), "scan.pdf", _pdf_scanne(texte_invisible=MAUVAISE_LECTURE))
    p = vieux()
    assert not engine.text_layer_stale(p, "attestation.pdf", _pdf_scanne(texte_visible="Attestation fictive " * 4))
    assert p[0]["txtv"] == reader.TEXT_VERSION
    assert not engine._needs_sig(vieux())             # le cache reste utilisable ailleurs (historique, réserve…)
