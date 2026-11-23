"""Reprise de l'ancien cache en clair de la v1.x (D-018) : chiffré dans cache-v2, puis suppression confirmée."""
import json
import os

import pytest


def test_reprise_puis_suppression(unlocked, data_dir):
    from server.services import legacy
    from server.services.ocr_queue import cache_get
    old = data_dir / "cache"
    old.mkdir()
    ck = "a" * 40
    pages = [{"text": "texte fictif", "method": "texte", "conf": 100, "page": 1}]
    (old / f"{ck}.json").write_text(json.dumps(pages), encoding="utf-8")
    (old / "autre.txt").write_text("ignoré")
    s = legacy.status()
    assert s["present"] and s["count"] == 1 and s["already"] == 0
    with pytest.raises(ValueError):
        legacy.delete()                                   # rien n'est supprimé avant la reprise
    assert legacy.import_all(unlocked) == {"imported": 1, "unreadable": 0}
    assert cache_get(unlocked, ck) == pages
    blob = open(os.path.join(data_dir, "cache-v2", "aa", ck + ".bin"), "rb").read()
    assert blob[:4] == b"CDE1" and b"texte fictif" not in blob
    assert legacy.import_all(unlocked)["imported"] == 0    # idempotent
    assert legacy.delete() == {"deleted": 1}
    assert not old.exists()
