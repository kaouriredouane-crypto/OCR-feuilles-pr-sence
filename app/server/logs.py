"""Journal technique (CIN et RIB masqués) et journal d'audit."""
import logging
import logging.handlers
import re

from . import paths

_RIB = re.compile(r"(?<!\d)(?:\d[ .-]?){20}(\d{4})(?!\d)")              # 24 chiffres (espaces tolérés)
_IBAN = re.compile(r"\bMA\d{2}(?:[ ]?\d){20}(\d{4})\b", re.I)
_CIN = re.compile(r"\b[A-Z]{1,2}\d{2,3}(\d{4})\b")


def mask_value(v, keep=4):
    s = str(v or "")
    if len(s) <= keep:
        return s
    return "•" * (len(s) - keep) + s[-keep:]


def mask_text(s):
    s = _IBAN.sub(lambda m: "MA••••" + m.group(1), str(s))
    s = _RIB.sub(lambda m: "••••" + m.group(1), s)
    return _CIN.sub(lambda m: "••" + m.group(1), s)


class MaskFilter(logging.Filter):
    def filter(self, record):
        try:
            record.msg = mask_text(record.getMessage())
            record.args = ()
        except Exception:
            pass
        return True


class MaskFormatter(logging.Formatter):
    """Masque CIN et RIB dans tout le texte écrit, y compris les traces d'erreur."""

    def format(self, record):
        return mask_text(super().format(record))


def setup_logging(level=logging.INFO):
    root = logging.getLogger()
    if any(getattr(h, "_cd", False) for h in root.handlers):
        return
    h = logging.handlers.RotatingFileHandler(paths.sub("journaux", "app.log"), maxBytes=2_000_000,
                                             backupCount=5, encoding="utf-8")
    h._cd = True
    h.setFormatter(MaskFormatter("%(asctime)s %(levelname)s %(name)s : %(message)s"))
    h.addFilter(MaskFilter())
    root.addHandler(h)
    root.setLevel(level)


def audit(db, action, object_type=None, object_id=None, details=None, user_id=1, ip=None):
    from .db import dumps, now_iso
    det = {k: (mask_text(v) if isinstance(v, str) else v) for k, v in (details or {}).items()}
    with db.tx() as c:
        c.execute("INSERT INTO audit_log(at,user_id,action,object_type,object_id,details_json,ip) "
                  "VALUES (?,?,?,?,?,?,?)",
                  (now_iso(), user_id, action, object_type, None if object_id is None else str(object_id),
                   dumps(det), ip))
