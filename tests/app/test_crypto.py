"""Chiffrement au repos (D-014) : trousseau, code de secours, verrouillage, fichiers et base chiffrés."""
import os

import pytest


def test_creation_deverrouillage_et_mauvais_mot_de_passe(data_dir):
    from server import crypto
    ks = crypto.Keystore(str(data_dir / "ks.json"))
    dek, code = ks.create("admin", "phrase de passe fictive")
    assert len(dek) == 32 and len(crypto.norm_recovery_code(code)) == 24
    raw = open(data_dir / "ks.json", encoding="utf-8").read()
    assert "phrase de passe" not in raw and code not in raw            # aucun secret en clair
    assert crypto.Keystore(str(data_dir / "ks.json")).unlock("admin", "phrase de passe fictive") == dek
    with pytest.raises(crypto.WrongSecret):
        ks.unlock("admin", "mauvais mot de passe !")


def test_mot_de_passe_trop_court(data_dir):
    from server import crypto
    with pytest.raises(ValueError, match="12 caractères"):
        crypto.Keystore(str(data_dir / "ks.json")).create("admin", "court")


def test_code_de_secours_redefinit_le_mot_de_passe_et_change_le_code(data_dir):
    from server import crypto
    ks = crypto.Keystore(str(data_dir / "ks.json"))
    dek, code = ks.create("admin", "phrase de passe fictive")
    dek2, code2 = ks.recover("admin", code.lower().replace("-", " "), "nouvelle phrase fictive")
    assert dek2 == dek and code2 != code
    assert ks.unlock("admin", "nouvelle phrase fictive") == dek
    with pytest.raises(crypto.WrongSecret):
        ks.unlock("admin", "phrase de passe fictive")
    with pytest.raises(crypto.WrongSecret):                             # l'ancien code ne sert plus
        ks.recover("admin", code, "encore une phrase fictive")


def test_verrouillage_apres_5_echecs(data_dir):
    from server import crypto
    ks = crypto.Keystore(str(data_dir / "ks.json"))
    ks.create("admin", "phrase de passe fictive")
    for _ in range(5):
        with pytest.raises(crypto.WrongSecret):
            ks.unlock("admin", "mauvais mot de passe !")
    with pytest.raises(crypto.Locked):
        ks.unlock("admin", "phrase de passe fictive")                  # même le bon est refusé pendant 5 min


def test_fichier_chiffre_altere_ou_echange_detecte(data_dir):
    from server import crypto
    k = os.urandom(32)
    blob = crypto.encrypt_bytes(k, b"contenu fictif", b"cache|a")
    assert crypto.decrypt_bytes(k, blob, b"cache|a") == b"contenu fictif"
    with pytest.raises(Exception):
        crypto.decrypt_bytes(k, blob, b"cache|b")                       # fichier échangé
    bad = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(Exception):
        crypto.decrypt_bytes(k, bad, b"cache|a")                         # fichier altéré


def test_base_sqlcipher_illisible_sans_la_cle(unlocked, data_dir):
    from server.db import Database
    db = unlocked.db
    db.set_setting("essai", "VALEUR-FICTIVE-SECRETE")
    db.conn.execute("PRAGMA wal_checkpoint(FULL)")
    blob = b"".join(open(os.path.join(data_dir, "data", f), "rb").read()
                    for f in os.listdir(data_dir / "data"))
    assert b"VALEUR-FICTIVE-SECRETE" not in blob and b"SQLite format" not in blob
    with pytest.raises(Exception):
        Database(str(data_dir / "data" / "app.db"), os.urandom(32))
