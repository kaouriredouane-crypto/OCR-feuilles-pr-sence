"""État du serveur : trousseau, base déverrouillée, clés dérivées, sessions."""
import logging
import os
import secrets
import threading
import time

from . import crypto, paths
from .db import Database, now_iso

SESSION_IDLE = 30 * 60      # 30 minutes d'inactivité


class AppState:
    def __init__(self):
        self.keystore = crypto.Keystore(paths.sub("keystore.json"))
        self.db: Database | None = None
        self.keys = {}
        self.sessions = {}            # jeton -> {login, csrf, seen}
        self.lock = threading.RLock()
        self.instance_id = secrets.token_hex(8)
        self.port = None
        self.on_unlock = []           # rappels au premier déverrouillage (reprise de la file OCR…)
        self.server = None
        self.ocr = None               # OcrRunner, démarré au premier déverrouillage
        self.backups = None           # BackupRunner (sauvegardes automatiques)
        self.watch = None             # WatchRunner (surveillance du dossier Drive, 3.19)
        self.search = None            # TextIndex (recherche dans le texte des pièces, 3.30)
        self.share = None             # ShareServer (serveur de partage LAN, seulement si « Partage actif »)
        self.last_seen = None         # dernier signe d'un onglet ouvert (3.40.2, D-161 : arrêt quand tout est fermé)

    # ------------------------------------------------------------ déverrouillage
    @property
    def unlocked(self):
        return self.db is not None

    def _open(self, dek):
        with self.lock:
            if self.db is not None:
                return
            self.keys = {k: crypto.subkey(dek, k) for k in ("db", "cache", "pieces", "backup")}
            self.db = Database(paths.sub("data", "app.db"), self.keys["db"])
            if not self.db.one("SELECT id FROM user_account WHERE login='admin'"):
                with self.db.tx() as c:
                    c.execute("INSERT INTO user_account(login, display_name, created_at) VALUES ('admin',"
                              "'Administrateur', ?)", (now_iso(),))
            from .services import referentials  # référentiels modifiés dans Paramètres → moteur
            referentials.apply(self.db)
            from .services import retention  # 3.27 (D-136) : copies de sécurité d'avant effacement > 30 jours
            try:
                retention.purge_safety_copies(self.db)
            except Exception:
                logging.getLogger(__name__).exception("copies de sécurité d'effacement")
            for cb in self.on_unlock:
                cb(self)

    def setup(self, password):
        dek, code = self.keystore.create("admin", password)
        self._open(dek)
        return code

    def login(self, password):
        dek = self.keystore.unlock("admin", password)
        if self.db is None:
            self._open(dek)
        with self.db.tx() as c:
            c.execute("UPDATE user_account SET last_login=? WHERE login='admin'", (now_iso(),))
        return self.new_session("admin")

    def recover(self, code, new_password):
        dek, new_code = self.keystore.recover("admin", code, new_password)
        if self.db is None:
            self._open(dek)
        return self.new_session("admin"), new_code

    # ------------------------------------------------------------ sessions
    def new_session(self, login):
        tok = secrets.token_urlsafe(32)
        self.sessions[tok] = {"login": login, "csrf": secrets.token_urlsafe(24), "seen": time.time()}
        return tok

    def session(self, tok, touch=True):
        s = self.sessions.get(tok or "")
        if not s:
            return None
        if time.time() - s["seen"] > SESSION_IDLE:
            self.sessions.pop(tok, None)
            return None
        if touch:
            s["seen"] = time.time()
        return s

    def logout(self, tok):
        self.sessions.pop(tok or "", None)

    def shutdown(self):
        """« Quitter l'application » : la clé de données est effacée de la mémoire."""
        self.sessions.clear()
        if self.share:
            self.share.stop()
        from .services import textsearch
        textsearch.stop(self)
        self.keys = {}
        if self.db:
            from .services.authorizations import wait_background
            wait_background()
            self.db.close()
            self.db = None


STATE: AppState | None = None


def get_state():
    global STATE
    if STATE is None:
        STATE = AppState()
    return STATE


def reset_state():
    """Pour les tests."""
    global STATE
    from .services import referentials
    referentials.reset_engine()
    if STATE and STATE.share:
        STATE.share.stop()
    if STATE:
        from .services import textsearch
        textsearch.stop(STATE)
    if STATE and STATE.db:
        from .services.authorizations import wait_background
        wait_background()
        STATE.db.close()
    STATE = None


def tmp_dir():
    d = paths.sub("tmp")
    return d


def clean_tmp():
    d = tmp_dir()
    for f in os.listdir(d):
        p = os.path.join(d, f)
        try:
            if os.path.isfile(p):
                os.remove(p)
            else:
                import shutil
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass
