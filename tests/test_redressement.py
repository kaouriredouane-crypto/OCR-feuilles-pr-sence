"""Redressement des pages légèrement de travers (3.9, D-115 ; accord de l'utilisateur). Documents FICTIFS."""
import io
import os
import sys

import pytest
from conftest import HERE, TESSDATA
from PIL import Image

sys.path.insert(0, os.path.join(HERE, "qualite_ocr"))
import corpus  # noqa: E402


def _page(nom="RIB.jpg", ident=0):
    lg, m = corpus.pieces(corpus.IDENTITES[ident])[nom]
    return corpus.rendre(lg, m)


def test_page_droite_non_touchee():
    from ocr_dossiers import reader
    assert reader.skew_angle(_page()) == 0.0
    assert reader.skew_angle(Image.new("RGB", (800, 1100), "white")) == 0.0          # page blanche
    assert reader.skew_angle(_page().rotate(90, expand=True)) == 0.0                 # quart de tour : affaire de l'OSD


@pytest.mark.parametrize("angle", [-6.0, -3.0, 2.0, 4.5])
def test_inclinaison_retrouvee(angle):
    from ocr_dossiers import reader
    a = reader.skew_angle(_page().rotate(angle, fillcolor="white", resample=Image.BICUBIC))
    assert abs(a + angle) <= 0.6, a


@pytest.mark.ocr
def test_page_de_travers_lue_juste_et_visionneuse_dans_le_meme_repere():
    from ocr_dossiers import reader
    reader.set_tessdata(TESSDATA)
    ident = corpus.IDENTITES[4]
    im = _page(ident=4).rotate(4.5, fillcolor="white", resample=Image.BICUBIC)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    p = reader.read_file("RIB.jpg", buf.getvalue())[0]
    assert abs(p["skew"] + 4.5) <= 0.6
    assert corpus.rib(ident[4], ident[5]) in p["text"].replace(" ", "")
    # la visionneuse recalcule l'image lue (services/viewer.py::_render) : même taille → zones au bon endroit
    vue = reader._rotate(reader._straighten(reader._prepare(Image.open(io.BytesIO(buf.getvalue()))), p["skew"]), p["rot"])
    assert list(vue.size) == p["img_size"]
