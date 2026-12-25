"""Qualité de l'extrait SI : lignes suspectes (identité vide, lignes de test, fiches quasi vides) et exclusions
définitives mémorisées pour tous les imports suivants (demande du 26/11/2026, décision D-067).

« Exclure définitivement » archive la fiche (statut « exclu » : elle disparaît de la grille, du traitement OCR, des
anomalies et des exports) et mémorise ses identifiants : les lignes correspondantes des prochains extraits SI sont
ignorées et signalées dans le récapitulatif. Réversible depuis la liste des exclusions.
« C'est un vrai vacataire » : le cas n'est plus jamais proposé.
"""
import re
import unicodedata

from ..db import loads, now_iso
from .results import LATEST_RECORDS
from .si_import import norm_id

# mots qui, seuls dans un nom ou un prénom, désignent une ligne de test ou un remplissage
TEST_WORDS = {"test", "tests", "teste", "essai", "essais", "demo", "démo", "exemple", "example", "sample", "xxx", "xx",
              "x", "aaa", "zzz", "toto", "titi", "tata", "abc", "nom", "prenom", "prénom", "inconnu", "inconnue",
              "anonyme", "na", "nc", "nd", "null", "none", "vide", "a renseigner", "à renseigner", "dummy", "fake"}
UNAMBIGUOUS = {"xxx", "xx", "zzz", "aaa", "null", "none", "dummy", "fake", "toto", "titi"}
STRONG = "identité invalide"
TESTLIKE = "ligne de test probable"
WEAK = "fiche incomplète"


def _letters(s):
    return "".join(ch for ch in str(s or "") if ch.isalpha())


def _norm(s):
    t = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", t).strip()


def raw_name_key(nom, prenom):
    """Clé « nom brut » pour les identités sans lettres (« . . ») : nom et prénom tels qu'écrits, normalisés."""
    return f"{_norm(nom)}|{_norm(prenom)}"


def reasons(m):
    """Raisons pour lesquelles une ligne SI (champs reconnus) est suspecte : [(gravité, texte)]."""
    nom, pre = str(m.get("nom") or "").strip(), str(m.get("prenom") or "").strip()
    ln, lp = _letters(nom), _letters(pre)
    out = []
    if not ln and not lp:
        out.append((STRONG, f"nom et prénom sans aucune lettre (« {nom} » « {pre} »)"))
    elif not ln or not lp:
        out.append((STRONG, "nom ou prénom manquant ou sans lettre"))
    else:
        if len(ln) < 2 or len(lp) < 2:
            out.append((TESTLIKE, "nom ou prénom d'une seule lettre"))
        words = {w for w in re.split(r"[\s\-_'.]+", _norm(f"{nom} {pre}")) if w}
        full = {_norm(nom), _norm(pre)}
        # mot de test : seulement s'il forme à lui seul le nom ou le prénom (« Ben Exemple » n'est pas suspect) ;
        # remplissages sans ambiguïté repérés partout
        hits = sorted((full & TEST_WORDS) | (words & UNAMBIGUOUS))
        if hits:
            out.append((TESTLIKE, "mot de remplissage ou de test : " + ", ".join(hits)))
        if any(re.fullmatch(r"(.)\1{2,}", w) for w in words):
            out.append((TESTLIKE, "lettres répétées"))
    if not any(str(m.get(k) or "").strip() for k in ("cin", "passeport", "matricule", "grade", "departement", "email",
                                                       "telephone")):
        out.append((WEAK, "ni CIN, ni grade, ni département, ni contact"))
    return out


def exclusion_keys(m):
    """Identifiants mémorisés pour reconnaître la même ligne dans les prochains extraits."""
    keys = []
    for kind in ("cin", "matricule", "passeport"):
        v = norm_id(m.get(kind))
        if v:
            keys.append((kind, v))
    keys.append(("nom_brut", raw_name_key(m.get("nom"), m.get("prenom"))))
    return keys


def load_exclusions(db):
    """{(type, valeur): exclusion} — utilisé par l'import SI pour ignorer les lignes exclues."""
    return {(e["kind"], e["value"]): e for e in db.q("SELECT * FROM si_exclusion WHERE active=1")}


def match_exclusion(excl, m, reliable=lambda kind, value: True):
    """reliable(type, valeur) : faux pour un numéro de remplissage ou porté par plusieurs personnes (D-151)."""
    for k in exclusion_keys(m):
        if k in excl and (k[0] == "nom_brut" or reliable(*k)):
            return excl[k]
    return None


def suspects(db):
    rows = []
    for r in db.q("SELECT r.teacher_id, r.mapped_json, t.nom, t.prenom, t.departement, t.status, t.quality_ok "
                  "FROM (" + LATEST_RECORDS + ") r JOIN teacher t ON t.id=r.teacher_id "
                  "WHERE t.status IN ('actif','sorti') AND t.quality_ok=0"):
        rs = reasons(loads(r["mapped_json"], {}))
        if rs:
            level = STRONG if any(g == STRONG for g, _ in rs) else TESTLIKE if any(g == TESTLIKE for g, _ in rs) else WEAK
            rows.append({"id": r["teacher_id"], "nom": r["nom"], "prenom": r["prenom"], "departement": r["departement"],
                         "status": r["status"], "niveau": level, "raisons": [t for _g, t in rs]})
    order = {STRONG: 0, TESTLIKE: 1, WEAK: 2}
    return sorted(rows, key=lambda x: (order[x["niveau"]], x["nom"] or ""))


def exclude(db, tid, reason):
    if not (reason or "").strip():
        raise ValueError("Indiquez le motif de l'exclusion (ex. « ligne vide du SI »).")
    rec = db.one("SELECT mapped_json FROM si_record WHERE teacher_id=? ORDER BY import_id DESC LIMIT 1", (tid,))
    t = db.one("SELECT nom, prenom, status FROM teacher WHERE id=?", (tid,))
    if not t:
        raise ValueError("Fiche introuvable.")
    m = loads(rec["mapped_json"], {}) if rec else {"nom": t["nom"], "prenom": t["prenom"]}
    ts = now_iso()
    with db.tx() as c:
        for kind, value in exclusion_keys(m):
            c.execute("INSERT INTO si_exclusion(teacher_id, kind, value, label, reason, created_at) VALUES (?,?,?,?,?,?)",
                      (tid, kind, value, f"{t['nom'] or ''} {t['prenom'] or ''}".strip(), reason.strip(), ts))
        c.execute("UPDATE teacher SET status='exclu', updated_at=? WHERE id=?", (ts, tid))
        c.execute("DELETE FROM anomaly WHERE teacher_id=?", (tid,))


def keep(db, tid):
    with db.tx() as c:
        c.execute("UPDATE teacher SET quality_ok=1 WHERE id=?", (tid,))


def exclusions(db):
    rows = db.q("SELECT teacher_id, label, reason, created_at, group_concat(kind || ' : ' || value, ' · ') AS cles "
                "FROM si_exclusion WHERE active=1 GROUP BY teacher_id, created_at ORDER BY created_at DESC")
    return rows


def reintegrate(db, tid):
    with db.tx() as c:
        c.execute("UPDATE si_exclusion SET active=0 WHERE teacher_id=? AND active=1", (tid,))
        c.execute("UPDATE teacher SET status='actif', quality_ok=1, updated_at=? WHERE id=? AND status='exclu'",
                  (now_iso(), tid))                 # présent ou non dans le dernier extrait (D-149)
