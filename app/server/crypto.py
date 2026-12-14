"""Chiffrement au repos (décision D-014).

Hiérarchie : mot de passe / code de secours --Argon2id--> clé d'enveloppe (KEK) --AES-GCM--> clé de données (DEK).
Sous-clés dérivées de la DEK par HKDF : base SQLCipher, cache OCR, pièces, sauvegardes.
Le trousseau `keystore.json` ne contient aucun secret en clair (sels, paramètres, clés enveloppées).
"""
import base64
import datetime as dt
import json
import os
import secrets
import time

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .fileio import atomic_write

KEYSTORE_VERSION = 1
FILE_MAGIC = b"CDE1"
RC_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"    # sans 0/O, 1/I/L : pas d'ambiguïté à la lecture
MIN_PASSWORD = 12
MAX_FAILURES = 5


class WrongSecret(Exception):
    """Mot de passe ou code de secours incorrect."""


class Locked(Exception):
    def __init__(self, seconds):
        super().__init__(seconds)
        self.seconds = seconds


def kdf_params():
    # CD_FAST_KDF : uniquement pour les tests automatiques (paramètres faibles, plus rapides)
    if os.environ.get("CD_FAST_KDF") == "1":
        return {"alg": "argon2id", "t": 1, "m": 8192, "p": 1}
    return {"alg": "argon2id", "t": 3, "m": 65536, "p": 4}


def _b64(b):
    return base64.b64encode(b).decode()


def _unb64(s):
    return base64.b64decode(s)


def derive_kek(secret: str, salt: bytes, p: dict) -> bytes:
    return hash_secret_raw(secret.encode("utf-8"), salt, time_cost=p["t"], memory_cost=p["m"],
                           parallelism=p["p"], hash_len=32, type=Type.ID)


def wrap(kek, dek, aad):
    n = os.urandom(12)
    return {"n": _b64(n), "c": _b64(AESGCM(kek).encrypt(n, dek, aad))}


def unwrap(kek, w, aad):
    from cryptography.exceptions import InvalidTag
    try:
        return AESGCM(kek).decrypt(_unb64(w["n"]), _unb64(w["c"]), aad)
    except InvalidTag:
        raise WrongSecret() from None


def subkey(dek: bytes, purpose: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=b"controle-dossiers/" + purpose.encode()).derive(dek)


def new_recovery_code():
    raw = "".join(secrets.choice(RC_ALPHABET) for _ in range(24))
    return "-".join(raw[i:i + 4] for i in range(0, 24, 4))


def norm_recovery_code(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


# ----------------------------------------------------------------------- fichiers chiffrés
def encrypt_bytes(key, data: bytes, aad: bytes) -> bytes:
    n = os.urandom(12)
    return FILE_MAGIC + n + AESGCM(key).encrypt(n, data, aad)


def decrypt_bytes(key, blob: bytes, aad: bytes) -> bytes:
    if blob[:4] != FILE_MAGIC:
        raise ValueError("fichier chiffré non reconnu")
    return AESGCM(key).decrypt(blob[4:16], blob[16:], aad)


def write_encrypted(path, key, data: bytes, aad: bytes):
    atomic_write(path, encrypt_bytes(key, data, aad))


def read_encrypted(path, key, aad: bytes) -> bytes:
    with open(path, "rb") as fh:
        return decrypt_bytes(key, fh.read(), aad)


# ----------------------------------------------------------------------- trousseau
class Keystore:
    """Trousseau des comptes (un seul compte « admin » pour l'instant, structure prête pour plusieurs)."""

    def __init__(self, path):
        self.path = path
        self.data = None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                self.data = json.load(fh)

    @property
    def initialized(self):
        return bool(self.data and self.data.get("accounts"))

    def _save(self):
        atomic_write(self.path, json.dumps(self.data, indent=1).encode("utf-8"))

    def _account(self, login):
        for a in (self.data or {}).get("accounts", []):
            if a["login"] == login:
                return a
        raise WrongSecret()

    @staticmethod
    def _aad(login, kind):
        return f"cd-dek-v1|{login}|{kind}".encode()

    def create(self, login, password):
        """Crée le compte et la clé de données. Renvoie (DEK, code de secours à afficher une seule fois)."""
        if self.initialized:
            raise ValueError("Un compte existe déjà.")
        check_password_policy(password)
        dek = os.urandom(32)
        code = new_recovery_code()
        p = kdf_params()
        acc = {"login": login, "kdf": p, "created": dt.datetime.now(dt.UTC).isoformat()}
        self.data = {"version": KEYSTORE_VERSION, "accounts": [acc], "lockout": {"failures": 0, "until": 0}}
        self._set_password(acc, password, dek)
        self._set_recovery(acc, code, dek)
        self._save()
        return dek, code

    def _set_password(self, acc, password, dek):
        salt = os.urandom(16)
        acc["pw_salt"] = _b64(salt)
        acc["pw_wrap"] = wrap(derive_kek(password, salt, acc["kdf"]), dek, self._aad(acc["login"], "pw"))

    def _set_recovery(self, acc, code, dek):
        salt = os.urandom(16)
        acc["rc_salt"] = _b64(salt)
        acc["rc_wrap"] = wrap(derive_kek(norm_recovery_code(code), salt, acc["kdf"]), dek,
                              self._aad(acc["login"], "rc"))

    # verrouillage après 5 échecs : 5 min, puis 15 min, puis 60 min
    def _check_lock(self):
        lk = self.data.setdefault("lockout", {"failures": 0, "until": 0})
        left = lk.get("until", 0) - time.time()
        if left > 0:
            raise Locked(int(left) + 1)

    def _fail(self):
        lk = self.data["lockout"]
        lk["failures"] = lk.get("failures", 0) + 1
        if lk["failures"] % MAX_FAILURES == 0:
            step = min(lk["failures"] // MAX_FAILURES, 3)
            lk["until"] = time.time() + {1: 300, 2: 900, 3: 3600}[step]
        self._save()

    def _success(self):
        if self.data["lockout"].get("failures"):
            self.data["lockout"] = {"failures": 0, "until": 0}
            self._save()

    def unlock(self, login, password):
        self._check_lock()
        acc = self._account(login)
        try:
            dek = unwrap(derive_kek(password, _unb64(acc["pw_salt"]), acc["kdf"]), acc["pw_wrap"],
                         self._aad(login, "pw"))
        except WrongSecret:
            self._fail()
            raise
        self._success()
        return dek

    def unlock_any(self, login, secret):
        """Mot de passe OU code de secours (restauration d'une sauvegarde) ; ne modifie pas le trousseau."""
        acc = self._account(login)
        try:
            return unwrap(derive_kek(secret, _unb64(acc["pw_salt"]), acc["kdf"]), acc["pw_wrap"], self._aad(login, "pw"))
        except WrongSecret:
            return unwrap(derive_kek(norm_recovery_code(secret), _unb64(acc["rc_salt"]), acc["kdf"]), acc["rc_wrap"],
                          self._aad(login, "rc"))

    def recover(self, login, code, new_password):
        """Code de secours → nouveau mot de passe et nouveau code. Renvoie (DEK, nouveau code)."""
        check_password_policy(new_password)
        self._check_lock()
        acc = self._account(login)
        try:
            dek = unwrap(derive_kek(norm_recovery_code(code), _unb64(acc["rc_salt"]), acc["kdf"]),
                         acc["rc_wrap"], self._aad(login, "rc"))
        except WrongSecret:
            self._fail()
            raise
        new_code = new_recovery_code()
        self._set_password(acc, new_password, dek)
        self._set_recovery(acc, new_code, dek)
        self.data["lockout"] = {"failures": 0, "until": 0}
        self._save()
        return dek, new_code

    def change_password(self, login, old_password, new_password):
        dek = self.unlock(login, old_password)
        check_password_policy(new_password)
        self._set_password(self._account(login), new_password, dek)
        self._save()
        return dek

    def new_recovery(self, login, password):
        """Nouveau code de secours (l'ancien cesse de fonctionner) ; le mot de passe confirme l'opération."""
        dek = self.unlock(login, password)
        code = new_recovery_code()
        self._set_recovery(self._account(login), code, dek)
        self._save()
        return code


def check_password_policy(pw):
    if not pw or len(pw) < MIN_PASSWORD:
        raise ValueError(f"Le mot de passe doit contenir au moins {MIN_PASSWORD} caractères "
                         "(une phrase de passe est idéale).")
