"""Référentiels modifiables dans Paramètres (MASTER_PROMPT § 7.9) : table des grades FR/AR, codes banques, mots-clés
de classement des pièces, indices de nom de fichier, seuil du score de fiabilité.

Principe (D-075) : les **règles** du moteur ne changent pas ; seules leurs **données** (listes) sont remplacées par la
version courante enregistrée ici. Chaque modification crée une nouvelle version (table `referential_version`),
historisée, journalisée et réversible (« Revenir à cette version » crée une version de plus, rien n'est effacé).
Valeurs d'origine = celles livrées avec le moteur (config.py, referentiels/Table_grades_FR_AR.xlsx).
"""
import copy
import os
import re

from .. import paths
from ..db import dumps, loads, now_iso

KINDS = {"grades": "Table des grades FR/AR", "banks": "Codes banques", "keywords": "Mots-clés de classement",
         "filename_hints": "Indices dans le nom des fichiers", "thresholds": "Seuils"}
RULE_LABELS = {
    "PES": "Professeur de l'enseignement supérieur", "AGR": "Professeur agrégé", "PA": "Professeur assistant",
    "HAB": "Professeur habilité", "EC": "Enseignant-chercheur", "CHARGE": "Chargé de cours / d'enseignement",
    "INSP": "Inspecteur", "ETRANGER": "Enseignant étranger", "MSP": "Médecin de santé publique",
    "DENT_SPEC": "Chirurgien-dentiste spécialiste", "DENT": "Chirurgien-dentiste", "DOC_SPEC": "Médecin spécialiste",
    "DOC_MED": "Docteur en médecine", "CADRE_SANTE": "Cadre de santé", "ARCHI_INT": "Architecte d'intérieur",
    "ARCHI": "Architecte", "AVOCAT": "Avocat", "ING": "Ingénieur", "ING_GC": "Ingénieur génie civil",
    "KINE": "Kinésithérapeute", "PSY": "Psychologue", "DESA_LANGUE": "DESA (langues)", "MASTER_LANGUE": "Master (langues)",
    "DOCTORAT": "Doctorat", "MASTER": "Master", "INFIRMIER": "Infirmier", "TECH": "Technicien", "TOURISME": "Tourisme",
}
_ORIGINAL: dict = {}          # valeurs du moteur avant toute surcharge (capturées une fois)


def _engine():
    from ocr_dossiers import config as C
    if not _ORIGINAL:
        _ORIGINAL.update(KEYWORDS=copy.deepcopy(C.KEYWORDS), FILENAME_HINTS=copy.deepcopy(C.FILENAME_HINTS),
                         BANK_CODES=dict(C.BANK_CODES), SCORE_THRESHOLD=C.SCORE_THRESHOLD)
    return C


def _grades_file():
    return os.path.join(paths.referentiels_dir(), "Table_grades_FR_AR.xlsx")


def default(kind):
    """Contenu d'origine (livré avec le moteur)."""
    _engine()
    if kind == "grades":
        from ocr_dossiers import grades
        t = grades.GradeTable.load(_grades_file())
        return [{"fr": r[0], "ar": r[1]} for r in t.rows]
    if kind == "banks":
        return [{"code": c, "name": n} for c, n in sorted(_ORIGINAL["BANK_CODES"].items())]
    if kind == "keywords":
        return {t: [[p, w] for p, w in kws] for t, kws in _ORIGINAL["KEYWORDS"].items()}
    if kind == "filename_hints":
        return {t: list(v) for t, v in _ORIGINAL["FILENAME_HINTS"].items()}
    if kind == "thresholds":
        return {"score_threshold": _ORIGINAL["SCORE_THRESHOLD"], "plafond_heures": 200}
    raise ValueError("Référentiel inconnu.")


def current(db, kind):
    if kind not in KINDS:
        raise ValueError("Référentiel inconnu.")
    r = db.one("SELECT content_json FROM referential_version WHERE kind=? AND is_current=1 ORDER BY id DESC LIMIT 1",
               (kind,))
    return loads(r["content_json"]) if r else default(kind)


def current_version(db, kind):
    r = db.one("SELECT version FROM referential_version WHERE kind=? AND is_current=1 ORDER BY id DESC LIMIT 1", (kind,))
    return r["version"] if r else 0


# ----------------------------------------------------------------------- contrôles de saisie
def _norm_text(s):
    from ocr_dossiers import extract as E
    return re.sub(r"\s+", " ", E.norm(str(s or ""))).strip()


def check(kind, content):
    """Valide et normalise ; ValueError avec un message en français."""
    if kind == "grades":
        rows, seen = [], set()
        for r in content or []:
            fr = re.sub(r"\s+", " ", str(r.get("fr") or "")).strip()
            ar = re.sub(r"\s+", " ", str(r.get("ar") or "")).strip()
            if not fr:
                continue
            if len(fr) > 200 or len(ar) > 200:
                raise ValueError("Libellé de grade trop long (200 caractères au plus).")
            if fr.lower() in seen:
                raise ValueError(f"Grade en double : « {fr} ».")
            seen.add(fr.lower())
            rows.append({"fr": fr, "ar": ar})
        if not rows:
            raise ValueError("La table des grades ne peut pas être vide.")
        return rows
    if kind == "banks":
        rows, seen = [], set()
        for r in content or []:
            code = str(r.get("code") or "").strip()
            name = re.sub(r"\s+", " ", str(r.get("name") or "")).strip()
            if not code and not name:
                continue
            if not re.fullmatch(r"\d{3}", code):
                raise ValueError(f"Code banque invalide « {code} » : 3 chiffres (début du RIB).")
            if not name:
                raise ValueError(f"Nom de banque manquant pour le code {code}.")
            if code in seen:
                raise ValueError(f"Code banque en double : {code}.")
            seen.add(code)
            rows.append({"code": code, "name": name[:120]})
        return sorted(rows, key=lambda x: x["code"])
    if kind == "keywords":
        _engine()
        out = {}
        for typ in _ORIGINAL["KEYWORDS"]:
            kws = []
            for item in (content or {}).get(typ, []):
                pat, w = (item[0], item[1]) if isinstance(item, (list, tuple)) else (item.get("pattern"), item.get("weight"))
                pat = str(pat or "").strip()
                if not pat:
                    continue
                try:
                    w = int(w)
                except (TypeError, ValueError):
                    raise ValueError(f"Poids invalide pour « {pat} ».") from None
                if not 1 <= w <= 10:
                    raise ValueError(f"Poids de « {pat} » : entre 1 et 10.")
                try:
                    re.compile(pat)
                except re.error:
                    raise ValueError(f"Expression invalide : « {pat} ».") from None
                kws.append([pat, w])
            out[typ] = kws
        return out
    if kind == "filename_hints":
        _engine()
        out = {}
        for typ in _ORIGINAL["FILENAME_HINTS"]:
            toks = []
            for t in (content or {}).get(typ, []):
                t = re.sub(r"[^a-z0-9]", "", _norm_text(t))
                if t and t not in toks:
                    toks.append(t)
            out[typ] = toks
        return out
    if kind == "thresholds":
        try:
            s = int((content or {}).get("score_threshold"))
        except (TypeError, ValueError):
            raise ValueError("Seuil invalide.") from None
        if not 1 <= s <= 100:
            raise ValueError("Le seuil du score doit être compris entre 1 et 100 %.")
        try:                                       # 3.24 (D-133) : plafond annuel d'heures d'un vacataire
            v = (content or {}).get("plafond_heures")
            ph = 200 if v in (None, "") else int(v)
        except (TypeError, ValueError):
            raise ValueError("Plafond d'heures invalide.") from None
        if not 1 <= ph <= 2000:
            raise ValueError("Le plafond annuel d'heures doit être compris entre 1 et 2 000 h.")
        return {"score_threshold": s, "plafond_heures": ph}
    raise ValueError("Référentiel inconnu.")


def keyword_pattern(text):
    """Mot ou expression saisi par l'utilisateur → motif du moteur (texte normalisé, caractères spéciaux neutralisés)."""
    t = _norm_text(text)
    if len(t) < 2:
        raise ValueError("Mot-clé trop court.")
    return re.escape(t).replace(r"\ ", " ")


# ----------------------------------------------------------------------- versions
def save(db, kind, content, comment=""):
    content = check(kind, content)
    if dumps(content) == dumps(current(db, kind)):
        raise ValueError("Aucune modification à enregistrer.")
    with db.tx() as c:
        v = (c.execute("SELECT max(version) AS m FROM referential_version WHERE kind=?", (kind,)).fetchone()["m"] or 0) + 1
        c.execute("UPDATE referential_version SET is_current=0 WHERE kind=?", (kind,))
        c.execute("INSERT INTO referential_version(kind, version, content_json, comment, created_at, is_current) "
                  "VALUES (?,?,?,?,?,1)", (kind, v, dumps(content), (comment or "").strip()[:300], now_iso()))
    apply(db)
    return v


def history(db, kind):
    rows = db.q("SELECT id, version, comment, created_at, is_current, content_json FROM referential_version WHERE kind=? "
                "ORDER BY version DESC", (kind,))
    out = [{"id": r["id"], "version": r["version"], "comment": r["comment"], "created_at": r["created_at"],
            "current": bool(r["is_current"]), "size": _size(loads(r["content_json"]))} for r in rows]
    out.append({"id": 0, "version": 0, "comment": "Valeurs d'origine (livrées avec le moteur)", "created_at": None,
                "current": not any(r["current"] for r in out), "size": _size(default(kind))})
    return out


def _size(content):
    if isinstance(content, list):
        return len(content)
    if isinstance(content, dict) and all(isinstance(v, list) for v in content.values()):
        return sum(len(v) for v in content.values())
    return 1


def restore(db, kind, version_id):
    """Revenir à une version (0 = origine) : crée une nouvelle version identique à celle choisie."""
    if version_id == 0:
        content, label = default(kind), "valeurs d'origine"
    else:
        r = db.one("SELECT version, content_json FROM referential_version WHERE id=? AND kind=?", (version_id, kind))
        if not r:
            raise ValueError("Version introuvable.")
        content, label = loads(r["content_json"]), f"version {r['version']}"
    return save(db, kind, content, f"Retour à la {label}")


# ----------------------------------------------------------------------- application au moteur
_GTABLE = {"key": None, "table": None}


def grade_table(db):
    """Table des grades courante (objet du moteur), mise en cache par version."""
    from ocr_dossiers import grades
    key = current_version(db, "grades")
    if _GTABLE["key"] != key or _GTABLE["table"] is None:
        _GTABLE["table"] = grades.GradeTable([(r["fr"], r["ar"]) for r in current(db, "grades")])
        _GTABLE["key"] = key
    return _GTABLE["table"]


def grade_rule(fr):
    from ocr_dossiers import grades
    key, lvl, _p, _s = grades.rule_for_label(fr)
    if not key:
        return None
    base = RULE_LABELS.get(key[0], key[0])
    return base + (f" ({key[1]})" if key[1] else "")


def apply(db):
    """Remplace les données du moteur par les versions courantes (processus principal : classement, banque, seuil)."""
    C = _engine()
    kw = current(db, "keywords")
    C.KEYWORDS.clear()
    C.KEYWORDS.update({t: [(p, int(w)) for p, w in v] for t, v in kw.items()})
    fh = current(db, "filename_hints")
    C.FILENAME_HINTS.clear()
    C.FILENAME_HINTS.update({t: list(v) for t, v in fh.items()})
    C.BANK_CODES.clear()
    C.BANK_CODES.update({b["code"]: b["name"] for b in current(db, "banks")})
    C.SCORE_THRESHOLD = int(current(db, "thresholds")["score_threshold"])
    _GTABLE["key"] = None


def reset_engine():
    """Tests : remet les valeurs d'origine du moteur."""
    if not _ORIGINAL:
        return
    from ocr_dossiers import config as C
    C.KEYWORDS.clear()
    C.KEYWORDS.update(copy.deepcopy(_ORIGINAL["KEYWORDS"]))
    C.FILENAME_HINTS.clear()
    C.FILENAME_HINTS.update(copy.deepcopy(_ORIGINAL["FILENAME_HINTS"]))
    C.BANK_CODES.clear()
    C.BANK_CODES.update(_ORIGINAL["BANK_CODES"])
    C.SCORE_THRESHOLD = _ORIGINAL["SCORE_THRESHOLD"]
    _GTABLE["key"] = None
