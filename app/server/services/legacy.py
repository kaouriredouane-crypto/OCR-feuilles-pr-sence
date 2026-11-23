"""Reprise de l'ancien cache OCR de la v1.x (décision D-018, Q5).

La v1.8 a laissé ses lectures EN CLAIR dans %LOCALAPPDATA%\\ControleDossiers\\cache\\<clé>.json, avec la même clé
(`engine._cache_key` : SHA-1 du fichier + version de lecture) que le nouveau cache. La reprise les chiffre dans
cache-v2 (aucune relecture OCR). La suppression de l'ancien dossier n'est faite qu'après confirmation.
"""
import json
import os
import re
import shutil

from .. import paths
from .ocr_queue import cache_path, cache_put

_KEY = re.compile(r"^[0-9a-f]{40}\.json$")


def legacy_dir():
    return os.path.join(paths.data_dir(), "cache")


def _files():
    d = legacy_dir()
    if not os.path.isdir(d):
        return []
    return [os.path.join(d, f) for f in os.listdir(d) if _KEY.match(f)]


def status():
    fs = _files()
    done = sum(1 for f in fs if os.path.exists(cache_path(os.path.basename(f)[:-5])))
    return {"present": bool(fs), "count": len(fs), "already": done,
            "size": sum(os.path.getsize(f) for f in fs), "path": legacy_dir()}


def import_all(state):
    n, bad = 0, 0
    for f in _files():
        ck = os.path.basename(f)[:-5]
        if os.path.exists(cache_path(ck)):
            continue
        try:
            with open(f, encoding="utf-8") as fh:
                pages = json.load(fh)
            if not isinstance(pages, list):
                raise ValueError
            cache_put(state, ck, pages)
            n += 1
        except Exception:
            bad += 1
    return {"imported": n, "unreadable": bad}


def delete():
    """Supprime l'ancien cache en clair (seulement si tout a été repris)."""
    st = status()
    if st["count"] and st["already"] < st["count"]:
        raise ValueError("Toutes les lectures n'ont pas encore été reprises : lancez d'abord la reprise.")
    shutil.rmtree(legacy_dir(), ignore_errors=True)
    return {"deleted": st["count"]}
