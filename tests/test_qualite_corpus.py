"""Le corpus de mesure de la lecture (tests/qualite_ocr, D-115) reste juste : sur le TEXTE exact de chaque dossier
fictif, le moteur retrouve toutes les valeurs attendues. Sinon la mesure comparerait des images à une référence fausse."""
import datetime as dt
import os
import sys

import pytest
from conftest import HERE, TODAY

sys.path.insert(0, os.path.join(HERE, "qualite_ocr"))
import corpus  # noqa: E402


@pytest.mark.parametrize("ident", corpus.IDENTITES, ids=[i[0] for i in corpus.IDENTITES])
def test_reference_texte_complete(table, ident):
    from ocr_dossiers import config as C
    from ocr_dossiers import engine
    nom, prenom, _s, cin, code, suite, rang, spec, hs, sem, annee, date = ident
    files = [(f, [{"text": corpus.texte_de(lg, m), "method": "ocr", "conf": 90, "page": 1, "zones": {}}])
             for f, (lg, m) in corpus.pieces(ident).items()]
    v, _d, _n, det = engine.analyse_teacher(nom, prenom, files, [], TODAY, corpus.GRADE_SI[rang], table)
    assert v["cin"] == cin
    assert v["rib"] == corpus.rib(code, suite) and v["banque"] == C.BANK_CODES[code]
    assert v["grade_check"] == "Conforme" and v["specialite"] == spec
    assert (v["h_sem"], v["semaines"], v["annee"]) == (hs, sem, annee)
    assert v["date"] == dt.datetime.strptime(date, "%d/%m/%Y").date()
    assert {d[0]: d[2] for d in det} == {"CIN.jpg": "Carte d'identité", "RIB.jpg": "RIB",
                                         "Attestation_travail.jpg": "Attestation de travail",
                                         "Autorisation.jpg": "Autorisation"}


def test_images_deterministes():
    lg, m = corpus.pieces(corpus.IDENTITES[0])["RIB.jpg"]
    for n in corpus.NIVEAUX:
        assert corpus.image(lg, m, n, 3) == corpus.image(lg, m, n, 3)
