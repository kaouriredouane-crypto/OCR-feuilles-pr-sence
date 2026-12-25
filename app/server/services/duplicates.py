"""Fiches en double : recherche permanente parmi toutes les fiches (3.35, D-153).

Avant, un doublon n'était cherché qu'au moment d'un import, pour les seules personnes « nouvelles » de cet extrait. Ici,
l'état des fiches fait foi, quelle que soit leur origine :
- même nom et prénom (ordre, accents, espaces et tirets ignorés) ;
- nom très proche, quand l'une des deux manque dans le dernier extrait ou a été créée à la main ;
- même numéro (CIN, matricule, passeport) et noms proches ;
- paires signalées par un import et pas encore tranchées.
Rien n'est réuni d'office. Une paire déclarée « personnes différentes » n'est plus proposée (mais reste consultable).
"""
from itertools import combinations

from ..db import now_iso
from . import si_extract as X
from . import si_import as S

BADGE = "Doublon probable"
MAX_NEAR = 600             # au-delà (extrait très incomplet), la recherche des noms proches se limite aux profils manuels


def _teachers(db):
    return db.q("SELECT id, nom, prenom, departement, name_key, cin_si, matricule, passeport, origin, status, "
                "last_seen_import_id FROM teacher WHERE status IN ('actif','sorti') AND COALESCE(name_key,'')<>''")


def _last(db):
    return db.val("SELECT max(id) FROM si_import WHERE state='validé'") or 0


def _decided(db):
    return {frozenset((r["teacher_a"], r["teacher_b"])): r["id"] for r in db.q(
        "SELECT id, teacher_a, teacher_b FROM duplicate_candidate WHERE state='personnes différentes' "
        "AND teacher_a IS NOT NULL AND teacher_b IS NOT NULL AND teacher_a<>teacher_b ORDER BY id")}


def _same_name(teachers):
    groups = {}
    for t in teachers:
        groups.setdefault(t["name_key"], {})[t["id"]] = t
        groups.setdefault("=" + X._joined(t["nom"], t["prenom"]), {})[t["id"]] = t      # « BEN ALI » et « BENALI »
    return {frozenset(p) for g in groups.values() if len(g) > 1 for p in combinations(g, 2)}


def same_name_ids(db):
    """Fiches qui portent le même nom qu'une autre, paires tranchées exclues (badge de la grille, Accueil)."""
    return {i for p in _same_name(_teachers(db)) - set(_decided(db)) for i in p}


def pairs(db, only=None):
    """[{a, b, reason, probable, differs}] : b est la fiche qui serait gardée. only : une seule fiche concernée."""
    ts = {t["id"]: t for t in _teachers(db)}
    last, decided = _last(db), _decided(db)
    found = dict.fromkeys(_same_name(ts.values()), "même nom")
    by_num = {}
    for t in ts.values():
        for k, col, lab in X.ID_COLS:
            if t[col] and not S.is_filler(t[col]):
                by_num.setdefault((k, lab, t[col]), []).append(t)
    for (_k, lab, _v), g in by_num.items():
        for a, b in combinations(g, 2) if len(g) < 20 else ():
            if S.close_names(a["name_key"], b["name_key"]):
                found.setdefault(frozenset((a["id"], b["id"])), f"même {lab}, noms proches")

    def away(t):
        return t["origin"] == "manuel" or t["last_seen_import_id"] != last
    left = [t for t in ts.values() if away(t)]
    if only is not None:
        left = [ts[only]] if only in ts else []
    elif len(left) > MAX_NEAR:
        left = [t for t in left if t["origin"] == "manuel"][:MAX_NEAR]
    near = X.Near(ts.values()) if left else None
    for t in left:
        ids = {"matricule": t["matricule"], "cin": t["cin_si"], "passeport": t["passeport"]}
        for o in near.of(t["nom"], t["prenom"], limit=4):
            if o["id"] != t["id"] and (away(t) or away(o)) and not _far_apart(ids, o):
                found.setdefault(frozenset((t["id"], o["id"])), "noms très proches")
    for r in db.q("SELECT teacher_a, teacher_b, reason FROM duplicate_candidate WHERE state='à confirmer' AND "
                  "teacher_a IS NOT NULL AND teacher_b IS NOT NULL AND teacher_a<>teacher_b"):
        if r["teacher_a"] in ts and r["teacher_b"] in ts:
            found.setdefault(frozenset((r["teacher_a"], r["teacher_b"])), r["reason"])
    from .merge import rank
    out = []
    for p, reason in found.items():
        if p in decided or (only is not None and only not in p):
            continue
        b, a = sorted((ts[i] for i in p), key=lambda t: rank(t, last))
        diff = X.differs({"matricule": b["matricule"], "cin": b["cin_si"], "passeport": b["passeport"]}, a)
        clash = any("près" not in d for d in diff)
        # deux personnes présentes dans le dernier extrait avec des numéros sans rapport : sans doute des homonymes
        out.append({"a": a, "b": b, "reason": reason, "differs": diff,
                    "probable": reason != "noms très proches" and not (clash and not away(a) and not away(b))})
    out.sort(key=lambda x: (not x["probable"], x["b"]["nom"] or "", x["b"]["prenom"] or ""))
    return out


def _far_apart(ids, t):
    """Numéros renseignés des deux côtés et sans rapport (plus de 2 caractères d'écart)."""
    return any("près" not in d for d in X.differs({k: "" if S.is_filler(v) else v for k, v in ids.items()}, t))


def _pieces(db):
    from .bundles import EFFECTIVE_LINKS
    return {r["teacher_id"]: r["n"] for r in db.q(
        f"SELECT teacher_id, count(DISTINCT document_id) AS n FROM ({EFFECTIVE_LINKS}) GROUP BY teacher_id")}


def listing(db, only=None):
    """Paires à confirmer et paires déclarées différentes, prêtes à afficher (numéros masqués)."""
    last, n = _last(db), _pieces(db)
    fixed = {r["teacher_id"] for r in db.q("SELECT DISTINCT teacher_id FROM override WHERE active=1")}
    valid = {r["teacher_id"] for r in db.q("SELECT teacher_id FROM validation WHERE active=1")}

    def person(t):
        marks = ["créée à la main" if t["origin"] == "manuel" else "sortie du SI" if t["status"] == "sorti" else
                 "dans le dernier extrait" if t["last_seen_import_id"] == last else "absente du dernier extrait"]
        marks += ["corrigée"] * (t["id"] in fixed) + ["validée"] * (t["id"] in valid)
        return {"id": t["id"], "nom": t["nom"] or "", "prenom": t["prenom"] or "", "departement": t["departement"] or "",
                "cin": X.tail(t["cin_si"]), "pieces": n.get(t["id"], 0), "marks": marks}
    todo = [{**p, "a": person(p["a"]), "b": person(p["b"])} for p in pairs(db, only)]
    if only is not None:
        return {"pairs": todo, "different": []}
    ts = {t["id"]: t for t in _teachers(db)}
    diff = [{"a": person(ts[min(p)]), "b": person(ts[max(p)])} for p in _decided(db) if min(p) in ts and max(p) in ts]
    return {"pairs": todo, "different": diff}


def _root(db, tid):
    """Fiche actuelle d'une personne déjà réunie."""
    for _ in range(20):
        t = db.one("SELECT merged_into FROM teacher WHERE id=?", (tid,))
        if not t or not t["merged_into"]:
            break
        tid = t["merged_into"]
    return tid


def decide(db, couples, state):
    """Applique la même réponse à des paires de fiches. Renvoie (fiches gardées, paires traitées, fusions)."""
    if state not in ("même personne", "personnes différentes", "à confirmer"):
        raise ValueError("Décision inconnue.")
    from . import merge
    kept, n = [], 0
    for a, b in couples:
        x, y = _root(db, a), _root(db, b)
        st = {t["id"]: t["status"] for t in db.q("SELECT id, status FROM teacher WHERE id IN (?,?)", (x, y))}
        if state == "même personne" and x != y:
            if len(st) != 2 or set(st.values()) - {"actif", "sorti"}:
                continue                                  # supprimée ou exclue entre-temps
            kept.append(merge.merge(db, x, y)[0])
        with db.tx() as c:
            cur = c.execute("UPDATE duplicate_candidate SET state=?, decided_at=? WHERE (teacher_a=? AND teacher_b=?) "
                            "OR (teacher_a=? AND teacher_b=?)", (state, now_iso(), a, b, b, a))
            if not cur.rowcount and state != "à confirmer":
                c.execute("INSERT INTO duplicate_candidate(teacher_a, teacher_b, reason, details_json, state, decided_at) "
                          "VALUES (?,?,'comparaison des fiches','{}',?,?)", (a, b, state, now_iso()))
        n += 1
    return sorted({_root(db, k) for k in kept}), n, len(kept)
