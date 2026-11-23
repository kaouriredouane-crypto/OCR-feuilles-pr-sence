"""Configuration commune des tests de non-régression des règles métier.

Variables d'environnement :
  OCR_ENGINE_DIR : dossier contenant le paquet ocr_dossiers (défaut : ../moteur)
  TESSDATA_DIR   : modèles Tesseract fra/ara/eng/osd (défaut : ../moteur/tessdata) — requis pour les tests « ocr »
"""
import os, sys, datetime as dt
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.environ.get("OCR_ENGINE_DIR", os.path.join(HERE, "..", "moteur"))
sys.path.insert(0, os.path.abspath(ENGINE))
TESSDATA = os.environ.get("TESSDATA_DIR", os.path.join(ENGINE, "tessdata"))
FIXTURES = os.path.join(HERE, "fixtures")
TODAY = dt.date(2026, 11, 23)


def pytest_configure(config):
    config.addinivalue_line("markers", "ocr: nécessite Tesseract + tessdata (lent)")


def pytest_collection_modifyitems(config, items):
    if not os.path.isfile(os.path.join(TESSDATA, "fra.traineddata")):
        skip = pytest.mark.skip(reason="tessdata absent : définir TESSDATA_DIR")
        for it in items:
            if "ocr" in it.keywords:
                it.add_marker(skip)


@pytest.fixture(scope="session")
def table():
    from ocr_dossiers import grades
    return grades.GradeTable.load(os.path.join(HERE, "..", "referentiels", "Table_grades_FR_AR.xlsx"))


def page(text, n=1, method="ocr", conf=85, typ=None, **kw):
    p = {"text": text, "method": method, "conf": conf, "page": n, "zones": {}}
    p.update(kw)
    return p


@pytest.fixture
def analyse(table):
    from ocr_dossiers import engine
    def run(files, si_grade=None, nom="X", prenom="Y"):
        return engine.analyse_teacher(nom, prenom, files, [], TODAY, si_grade, table)
    return run
