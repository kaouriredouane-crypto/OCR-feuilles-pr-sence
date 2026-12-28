"""Scans de mauvaise qualité (3.40, D-158 ; demande de l'utilisateur du 28/12/2026) : une page lue avec une confiance
faible est relue après nettoyage de l'image ; un nombre de la lecture nettoyée que rien ne confirme devient « ? ».
Documents FICTIFS (tests/qualite_ocr/corpus.py)."""
import io
import os
import re
import sys

import pytest
from conftest import HERE, TESSDATA
from PIL import Image, ImageDraw, ImageFont
from test_lecture_rib_heures import _tessdata_ascii

sys.path.insert(0, os.path.join(HERE, "qualite_ocr"))
import corpus  # noqa: E402
import mesurer  # noqa: E402


def _piece(niveau, nom, ident=0):
    lg, m = corpus.pieces(corpus.IDENTITES[ident])[nom]
    niveaux = list(corpus.NIVEAUX_DIFFICILES if niveau in corpus.NIVEAUX_DIFFICILES else corpus.NIVEAUX)
    j = list(corpus.pieces(corpus.IDENTITES[ident])).index(nom)
    return corpus.image(lg, m, niveau, 1000 * ident + 10 * j + niveaux.index(niveau)), corpus.texte_de(lg, m)


def _lire(data, relecture=True):
    from ocr_dossiers import reader
    reader.set_tessdata(_tessdata_ascii(TESSDATA))          # Windows : Tesseract refuse un chemin avec accents (D-107)
    weak = reader.weak
    if not relecture:
        reader.weak = lambda conf: False
    try:
        return reader.read_file("piece.jpg", data)[0]
    finally:
        reader.weak = weak


def test_nombre_non_confirme_masque():
    from ocr_dossiers import reader
    keep = {"16", "2025-2026"}
    assert reader._mask("pendant 16 semaines, année 2025-2026, le 06/11/2023", keep) == \
        "pendant 16 semaines, année 2025-2026, le ??/??/????"
    # un RIB (24 chiffres) a sa propre clé de contrôle : jamais masqué
    assert reader._mask("RIB : 007450000012345678901285", set()) == "RIB : 007450000012345678901285"


def test_lecture_nettoyee_verifiee_par_la_lecture_brute():
    from ocr_dossiers import reader
    words = [{"t": "le", "b": None, "c": 90}, {"t": "06/11/2023", "b": None, "c": 91}]
    best = {"text": "Fait le 06/11/2023 pour 16 semaines", "lines": [{"bbox": None, "words": words}], "conf": 74.0}
    # la lecture brute lit autre chose : date masquée, mot correspondant sans confiance, la page le signale
    out = reader._confirm_numbers(best, {"text": "Fat le 08/11/2074 pour 16 semaines"})
    assert out["text"] == "Fait le ??/??/???? pour 16 semaines" and out["doubt"] == "chiffres"
    assert out["lines"][0]["words"][1] == {"t": "??/??/????", "b": None, "c": 0}
    assert out["lines"][0]["words"][0] is words[0]
    # la lecture brute lit la même date : rien ne change
    assert reader._confirm_numbers(best, {"text": "Fat le 06/11/2023 pour 16 semaines"}) is best


def test_pages_deja_lues_relues_une_fois_si_faibles():
    from ocr_dossiers import engine, reader
    assert reader.weak(reader.QUAL_CONF - 1) and not reader.weak(reader.QUAL_CONF)
    assert engine.qual_stale([{"method": "ocr", "conf": 52.0, "page": 1}])
    # bien lue : marquée à jour, jamais relue ; déjà relue par la 3.40 : laissée telle quelle même si faible
    pages = [{"method": "ocr", "conf": 91.0, "page": 1}, {"method": "texte", "conf": 100.0, "page": 2}]
    assert not engine.qual_stale(pages) and pages[0]["qualv"] == reader.QUAL_VERSION and "qualv" not in pages[1]
    assert not engine.qual_stale([{"method": "ocr", "conf": 40.0, "page": 1, "qualv": reader.QUAL_VERSION}])


def test_chiffres_d_une_zone_en_couleur():
    """ocr_digits sur une image en couleur : la fonction de l'encre bleue était masquée par celle des signatures
    (même nom) et la lecture échouait (AttributeError) ; les zones manuscrites en couleur n'étaient pas lues."""
    from ocr_dossiers import reader
    reader.set_tessdata(_tessdata_ascii(TESSDATA))
    if not os.path.isfile(os.path.join(TESSDATA, "eng.traineddata")):
        pytest.skip("tessdata absent")
    im = Image.new("RGB", (260, 70), "white")
    ImageDraw.Draw(im).text((12, 8), "12/14", fill=(20, 40, 200),
                            font=ImageFont.truetype(os.path.join(corpus.POL, "DejaVuSans.ttf"), 44))
    assert any("12/14" in c for c in reader.ocr_digits(im))


@pytest.mark.ocr
@pytest.mark.parametrize("niveau", ["propre", "scan", "photo_ombre"])
def test_page_bien_lue_non_touchee(niveau):
    data, _ = _piece(niveau, "Autorisation.jpg")
    p = _lire(data)
    assert "clean" not in p and "doubt" not in p and p["qualv"] == 1
    assert p["text"] == _lire(data, relecture=False)["text"]          # même lecture qu'avant la 3.40


@pytest.mark.ocr
def test_fax_relu_nettoye_plus_de_mots_et_aucun_nombre_faux():
    data, verite = _piece("fax", "Autorisation.jpg")
    avant, apres = _lire(data, relecture=False), _lire(data)
    assert apres.get("clean") == "debruite"
    lus_avant, total = mesurer.mots_lus(verite, avant["text"])
    lus_apres, _ = mesurer.mots_lus(verite, apres["text"])
    assert lus_apres > lus_avant and lus_apres >= 0.9 * total
    vrais = set(re.findall(r"\d(?:[\d/.\-]*\d)?", verite))
    assert all(n in vrais for n in re.findall(r"\d(?:[\d/.\-]*\d)?", apres["text"]) if "?" not in n)
