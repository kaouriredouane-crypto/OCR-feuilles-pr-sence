"""Préférences non sensibles lisibles AVANT la connexion (la base chiffrée n'est pas encore ouverte) : port local.

Fichier `preferences.json` dans le dossier des données ; aucune donnée personnelle.
"""
import json
import os

from . import paths
from .fileio import atomic_write


def _file():
    return os.path.join(paths.data_dir(), "preferences.json")


def load():
    try:
        with open(_file(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(**kw):
    d = load()
    d.update(kw)
    atomic_write(_file(), json.dumps(d, ensure_ascii=False).encode("utf-8"))
    return d


def local_port():
    p = load().get("port")
    return int(p) if isinstance(p, int) and 1024 <= p <= 65535 else None
