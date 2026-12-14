"""Base SQLCipher (AES-256) en mode WAL : connexions par fil, écritures sérialisées, migrations numérotées."""
import datetime as dt
import json
import threading
from contextlib import contextmanager

from sqlcipher3 import dbapi2 as sqlcipher

from .schema import MIGRATIONS


def now_iso():
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def _json_default(o):
    if isinstance(o, dt.datetime):
        return {"$dt": o.isoformat()}
    if isinstance(o, dt.date):
        return {"$date": o.isoformat()}
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(type(o).__name__)


def _json_hook(d):
    if len(d) == 1:
        if "$date" in d:
            return dt.date.fromisoformat(d["$date"])
        if "$dt" in d:
            return dt.datetime.fromisoformat(d["$dt"])
    return d


def dumps(o):
    return json.dumps(o, ensure_ascii=False, default=_json_default)


def loads(s, default=None):
    if s in (None, ""):
        return default
    return json.loads(s, object_hook=_json_hook)


def _dict_factory(cur, row):
    return {d[0]: row[i] for i, d in enumerate(cur.description)}


class Database:
    def __init__(self, path, key: bytes):
        self.path = path
        self._key = key
        self._local = threading.local()
        self._wlock = threading.RLock()
        self._all: list = []
        self.changes = 0
        with self.tx() as c:
            c.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        self.migrate()
        from .services.operations import install_triggers
        install_triggers(self)
        self.changes = 0

    def _connect(self):
        c = sqlcipher.connect(self.path, check_same_thread=False, isolation_level=None, timeout=30)
        c.execute(f"PRAGMA key = \"x'{self._key.hex()}'\"")
        c.execute("PRAGMA journal_mode = WAL")
        c.execute("PRAGMA foreign_keys = ON")
        c.execute("PRAGMA busy_timeout = 30000")
        c.execute("PRAGMA synchronous = NORMAL")
        c.row_factory = _dict_factory
        c.execute("SELECT count(*) FROM sqlite_master").fetchone()     # échoue si la clé est fausse
        from .opctx import current  # opération en cours dans ce fil (journal des opérations)
        c.create_function("cd_op", 0, current)
        return c

    @property
    def conn(self):
        c = getattr(self._local, "conn", None)
        if c is None:
            c = self._connect()
            self._local.conn = c
            self._all.append(c)
        return c

    def q(self, sql, params=()):
        return self.conn.execute(sql, params).fetchall()

    def one(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()

    def val(self, sql, params=()):
        r = self.conn.execute(sql, params).fetchone()
        return next(iter(r.values())) if r else None

    @contextmanager
    def tx(self):
        """Transaction d'écriture (une seule à la fois)."""
        with self._wlock:
            c = self.conn
            if c.in_transaction:            # transaction imbriquée : on rejoint la transaction en cours
                yield c
                return
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
                c.execute("COMMIT")
                self.changes += 1          # compteur de modifications (sauvegarde automatique si > 0 depuis la dernière)
            except BaseException:
                c.execute("ROLLBACK")
                raise

    def migrate(self):
        cur = self.val("SELECT max(version) FROM schema_version") or 0
        for v, sql in MIGRATIONS:
            if v > cur:
                with self.tx() as c:
                    for stmt in [s.strip() for s in sql.split(";\n") if s.strip()]:
                        c.execute(stmt)
                    c.execute("INSERT INTO schema_version(version) VALUES (?)", (v,))

    # ---- paramètres
    def get_setting(self, key, default=None):
        r = self.one("SELECT value_json FROM settings WHERE key=?", (key,))
        return loads(r["value_json"]) if r else default

    def set_setting(self, key, value):
        with self.tx() as c:
            c.execute("INSERT INTO settings(key, value_json, updated_at) VALUES (?,?,?) "
                      "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
                      (key, dumps(value), now_iso()))

    def close(self):
        for c in self._all:
            try:
                c.close()
            except Exception:
                pass
        self._all = []
        self._local = threading.local()
