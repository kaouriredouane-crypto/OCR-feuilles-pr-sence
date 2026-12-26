"""Éclairage inégal corrigé avant lecture (3.36, D-154 ; accord de l'utilisateur du 26/12/2026). Documents FICTIFS."""
import io
import os
import sys

import pytest
from conftest import HERE, TESSDATA
from PIL import Image, ImageDraw
from test_lecture_rib_heures import _tessdata_ascii

sys.path.insert(0, os.path.join(HERE, "qualite_ocr"))
import corpus  # noqa: E402


def _jpeg(niveau, nom="RIB.jpg", ident=1):
    lg, m = corpus.pieces(corpus.IDENTITES[ident])[nom]
    return corpus.image(lg, m, niveau, 5)


def _lire(data):
    from ocr_dossiers import reader
    reader.set_tessdata(_tessdata_ascii(TESSDATA))          # Windows : Tesseract refuse un chemin avec accents (D-107)
    return reader.read_file("piece.jpg", data)[0]


def _pdf(data):
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=data)
    return doc.tobytes()


@pytest.mark.parametrize("niveau", [n for n in corpus.NIVEAUX if n != "photo_ombre"])
def test_page_eclairee_normalement_non_touchee(niveau):
    from ocr_dossiers import reader
    data = _jpeg(niveau)
    assert reader.even_light(reader._prepare(Image.open(io.BytesIO(data)))) is None
    assert not reader.shaded("piece.jpg", data, [1])


def test_ombre_reconnue_en_image_et_en_pdf():
    from ocr_dossiers import engine, reader
    data = _jpeg("photo_ombre")
    img = reader._prepare(Image.open(io.BytesIO(data)))
    assert reader.even_light(img).size == img.size                       # même repère : zones surlignées au bon endroit
    # lecture d'avant la 3.36, même très « confiante » : le fichier est à relire
    for nom, contenu in (("piece.jpg", data), ("piece.pdf", _pdf(data))):
        assert engine.light_stale([{"method": "ocr", "conf": 95.0, "page": 1}], nom, contenu)
    # sans ombre : marquée à jour, jamais relue ; déjà lue par la 3.36 : pas même regardée
    pages = [{"method": "ocr", "conf": 40.0, "page": 1}]
    assert not engine.light_stale(pages, "piece.jpg", _jpeg("scan")) and pages[0]["lightv"] == reader.LIGHT_VERSION
    assert not engine.light_stale([{"method": "ocr", "page": 1, "lightv": reader.LIGHT_VERSION}], "piece.jpg", data)
    # fichier illisible ici : on garde la lecture existante
    assert not engine.light_stale([{"method": "ocr", "page": 1}], "piece.jpg", b"abc")


@pytest.mark.ocr
def test_rib_a_l_ombre_lu_juste_et_visionneuse_dans_le_meme_repere():
    from ocr_dossiers import reader
    ident, data = corpus.IDENTITES[1], _jpeg("photo_ombre")
    p = _lire(data)
    assert p["light"] and p["lightv"] == reader.LIGHT_VERSION and "flat" not in p
    assert corpus.rib(ident[4], ident[5]) in p["text"].replace(" ", "")
    assert corpus.rib(ident[4], ident[5]) in p["rib_text"].replace(" ", "")          # la relecture ciblée aussi
    assert corpus.rib(ident[4], ident[5]) in p["alt_text"].replace(" ", "")          # et la contre-lecture
    assert p["image"].mode == "RGB"                                                 # couleur gardée (encre, signatures)
    vue = reader._rotate(reader._straighten(reader._prepare(Image.open(io.BytesIO(data))), p["skew"]), p["rot"])
    assert list(vue.size) == p["img_size"]


@pytest.mark.ocr
def test_bandeau_fonce_en_tete_jamais_perdu():
    """Un en-tête blanc sur bandeau de couleur ressemble à une ombre : la lecture sans correction est gardée."""
    from ocr_dossiers import reader
    lg, m = corpus.pieces(corpus.IDENTITES[2])["Attestation_travail.jpg"]
    im = Image.new("RGB", (corpus.W, corpus.H), "white")
    im.paste(corpus.rendre(lg[3:], m), (0, 400))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, corpus.W, 400), fill=(25, 60, 120))
    for i, t in enumerate(lg[:3]):
        d.text((150, 80 + i * 80), t, fill="white", font=corpus._font("DejaVuSans-Bold.ttf", 44))
    assert reader.even_light(im) is not None
    p = _lire(corpus._jpeg(im, 85))
    assert "Cadi Ayyad" in p["text"] and "light" not in p and p["lightv"] == reader.LIGHT_VERSION
