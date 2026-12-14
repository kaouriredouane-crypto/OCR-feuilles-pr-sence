"""Chaque version a ses notes (publication automatique, D-117) : la section de VERSION existe en tête des notes."""
import os
import re
import sys

from conftest import HERE

ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "build", "ci"))


def _version():
    src = open(os.path.join(ROOT, "app", "server", "paths.py"), encoding="utf-8").read()
    return re.search(r'VERSION = "([^"]+)"', src)[1]


def test_notes_de_la_version_courante_en_tete():
    import notes_version
    notes = open(os.path.join(ROOT, "docs", "NOTES_DE_VERSION.md"), encoding="utf-8").read()
    premiere = next(lg for lg in notes.splitlines() if lg.startswith("## "))
    assert premiere[3:].split(" ")[0] == _version(), "ajoutez la section de la nouvelle version en tête des notes"
    texte = notes_version.section(_version(), notes)
    assert texte.startswith("- ") and "ControleDossiers-" + _version() + ".zip" in texte
