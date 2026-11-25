"""Périodes : année universitaire et semestres (D-055).

- Année universitaire « AAAA-AAAA » ; l'année en cours est un paramètre (par défaut : septembre → août).
- Semestres par défaut : S1 du 01/09 au 31/01, S2 du 01/02 au 31/07 ; bornes modifiables par département.
- Une période = (année, semestre) ; semestre vide = toute l'année universitaire.
"""
import datetime as dt
import re

from ..db import now_iso

DEFAULT_BOUNDS = {"S1": ["09-01", "01-31"], "S2": ["02-01", "07-31"]}


def year_of(d: dt.date) -> str:
    """Année universitaire d'une date (septembre → août)."""
    y = d.year if d.month >= 9 else d.year - 1
    return f"{y}-{y + 1}"


def current_year(db, today=None):
    return db.get_setting("annee_courante") or year_of(today or dt.date.today())


def norm_year(v) -> str | None:
    """« 2026-2027 », « 2026/2027 », « 26-27 », « 2026 » (année de début) → « 2026-2027 »."""
    s = str(v or "").strip()
    m = re.search(r"(20\d\d|\d\d)\s*[-/–_ ]\s*(20\d\d|\d\d)", s)
    if m:
        a, b = (int(x) if len(x) == 4 else 2000 + int(x) for x in m.groups())
        if b == a + 1:
            return f"{a}-{b}"
        return None
    m = re.fullmatch(r"(20\d\d)", s)
    if m:
        a = int(m.group(1))
        return f"{a}-{a + 1}"
    return None


def norm_semester(v) -> str | None:
    """« S1 », « 1 », « Semestre 1 », « premier » → « S1 » ; « annuel », « année », vide → « » ; sinon None."""
    import unicodedata
    s = unicodedata.normalize("NFD", str(v or "")).encode("ascii", "ignore").decode().lower().strip()
    if s in ("", "annuel", "annuelle", "annee", "a", "an", "toute l'annee", "s1+s2", "s1 et s2", "s1/s2"):
        return ""
    if re.search(r"(^|\D)1(\D|$)|premier|1er", s):
        return "S1"
    if re.search(r"(^|\D)2(\D|$)|second|deuxieme|2e|2eme", s):
        return "S2"
    return None


def period_label(annee, semestre):
    return f"{annee} {semestre}" if semestre else f"{annee} (année)"


def get_or_create(db, annee, semestre=""):
    r = db.one("SELECT id FROM period WHERE annee=? AND semestre=?", (annee, semestre or ""))
    if r:
        return r["id"]
    with db.tx() as c:
        c.execute("INSERT INTO period(annee, semestre, created_at) VALUES (?,?,?)", (annee, semestre or "", now_iso()))
        return c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]


def bounds(db):
    """{"defaut": {...}, "departements": {dep: {...}}}"""
    b = db.get_setting("semestres") or {}
    return {"defaut": b.get("defaut") or DEFAULT_BOUNDS, "departements": b.get("departements") or {}}


def _in(md, start, end):
    """md = « MM-JJ » ; intervalle qui peut chevaucher le 1er janvier (S1 : 09-01 → 01-31)."""
    return start <= md <= end if start <= end else (md >= start or md <= end)


def current_semester(db, departement=None, today=None, _bounds=None):
    """Semestre en cours pour un département (bornes propres au département si définies), ou « » hors semestre."""
    today = today or dt.date.today()
    b = _bounds or bounds(db)
    bd = b["departements"].get(departement or "") or b["defaut"]
    md = today.strftime("%m-%d")
    for sem in ("S1", "S2"):
        if sem in bd and _in(md, *bd[sem]):
            return sem
    return ""


def check_bounds(bd):
    for sem in ("S1", "S2"):
        if sem not in bd:
            raise ValueError(f"Bornes du {sem} manquantes.")
        for v in bd[sem]:
            if not re.fullmatch(r"(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", v):
                raise ValueError(f"Date « {v} » invalide : utilisez le format MM-JJ (ex. 09-01).")
