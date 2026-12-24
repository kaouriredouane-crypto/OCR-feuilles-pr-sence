"""Apprendre des corrections (3.20, D-129) : propositions tirées des corrections de l'utilisateur, jamais appliquées
sans son accord.

Choix de l'utilisateur (19/12/2026) : mots-clés de classement, indices du nom de fichier, codes banques, et liste
d'information des erreurs fréquentes ; seuil = 3 dossiers ; après accord, le recalcul des dossiers déjà lus est
proposé (pas automatique).

Les règles du moteur ne changent pas : une proposition acceptée est une nouvelle version d'un référentiel
(Paramètres › Référentiels, D-075), historisée et annulable depuis le journal des opérations. Avant d'accepter,
l'aperçu montre l'effet sur toutes les pages déjà lues : combien de pages reclassées à la main auraient été bien
classées, combien d'autres pages changeraient de type.
"""
import copy
import re
import threading
from collections import Counter, defaultdict

from ..db import loads, now_iso

MIN_DOSSIERS = 3
MAX_PER_TYPE = 3
KEY = "apprentissage"
STOP = set("le la les de des du et en au aux un une par pour sur dans a l d ou est sont ce ces son sa ses qui que "
           "the of and to in no n° nom prenom date page".split())
_LOCK = threading.Lock()
_CACHE: dict = {"key": None, "data": None}


def _setting(db):
    s = {"dismissed": []}
    s.update(db.get_setting(KEY) or {})
    return s


def dismiss(db, pid):
    s = _setting(db)
    if pid not in s["dismissed"]:
        s["dismissed"] = (s["dismissed"] + [pid])[-500:]
    db.set_setting(KEY, s)
    _CACHE["key"] = None


# ------------------------------------------------------------------ corpus des pages lues
def _owners(db):
    """document → enseignants (rattachements actifs) ; un document sans enseignant compte pour lui-même."""
    out = defaultdict(set)
    for r in db.q("SELECT document_id, teacher_id FROM document_link WHERE active=1 AND kind IN ('auto','manuel')"):
        out[r["document_id"]].add(r["teacher_id"])
    return out


def corpus(state):
    """Pages lues (cache OCR) : [{doc, rel, page, text, forced}] ; forced = type imposé à la main (ou None)."""
    from ocr_dossiers import extract as E

    from .ocr_queue import cache_get
    from .reclass import overrides_for
    db = state.db
    docs = db.q("SELECT id, rel_path, cache_key FROM document WHERE replaced_by IS NULL")
    ov = overrides_for(db, [d["id"] for d in docs])
    from .pages import kept, removed
    gone, out = removed(db), []
    for d in docs:
        pg = kept(cache_get(state, d["cache_key"]), gone.get(d["id"]))
        if not isinstance(pg, list):
            continue
        for p in pg:
            text = p.get("text") or ""
            forced = ov.get((d["id"], p.get("page"))) or ov.get((d["id"], None))
            out.append({"doc": d["id"], "rel": d["rel_path"], "page": p.get("page"), "text": text,
                        "norm": re.sub(r"\s+", " ", E.norm(text)), "forced": forced})
    return out


def _classify(pages, keywords=None, hints=None):
    from ocr_dossiers import extract as E
    return [E.classify(p["text"], p["rel"], keywords, hints)[0] for p in pages]


def _reclassify(pages, base, idx, keywords=None, hints=None):
    """Nouveau classement : seules les pages `idx` (celles que le changement touche) sont recalculées."""
    after = list(base)
    from ocr_dossiers import extract as E
    for i in idx:
        after[i] = E.classify(pages[i]["text"], pages[i]["rel"], keywords, hints)[0]
    return after


def _ngrams(norm_text):
    toks = [t for t in re.split(r"[^\w]+", norm_text) if t]
    out = set()
    for n in (1, 2, 3):
        for i in range(len(toks) - n + 1):
            g = toks[i:i + n]
            if any(t.isdigit() or len(t) < 3 and n == 1 for t in g) or g[0] in STOP or g[-1] in STOP:
                continue
            if n == 1 and len(g[0]) < 5:
                continue
            out.add(" ".join(g))
    return out


def _dossiers(pages, owners):
    s = set()
    for p in pages:
        s |= owners.get(p["doc"]) or {-p["doc"]}
    return len(s)


def _effect(pages, before, after, target):
    """Pages imposées à la main en `target` désormais bien classées ; autres pages dont le type changerait."""
    rows = list(zip(pages, before, after, strict=True))
    fixed = [p for p, b, a in rows if p["forced"] == target and b != target and a == target]
    broken = [p for p, b, a in rows if b != a and not p["forced"]]          # type imposé à la main : inchangé
    return fixed, broken


# ------------------------------------------------------------------ propositions
def keyword_proposals(db, pages, base, owners, labels):
    from ocr_dossiers import config as C
    out = []
    wrong = defaultdict(list)          # type imposé → pages que le moteur classait autrement
    for p, b in zip(pages, base, strict=True):
        if p["forced"] and p["forced"] in C.KEYWORDS and b != p["forced"]:
            wrong[p["forced"]].append(p)
    for typ, ps in wrong.items():
        if _dossiers(ps, owners) < MIN_DOSSIERS:
            continue
        grams = Counter()
        for p in ps:
            grams.update(_ngrams(p["norm"]))
        need = max(MIN_DOSSIERS, int(0.6 * len(ps) + 0.999))
        top = sorted((g for g, n in grams.items() if n >= need), key=lambda g: (-grams[g], -len(g.split()), g))[:40]
        cands = []
        for g in top:
            pat = r"\b" + re.escape(g).replace(r"\ ", " ") + r"\b"
            rx = re.compile(pat)
            hit = [i for i, p in enumerate(pages) if rx.search(p["norm"])]
            fp = sum(1 for i in hit if (pages[i]["forced"] or base[i]) != typ)
            cands.append((grams[g] - 3 * fp, len(g.split()), g, pat, hit))
        cands.sort(key=lambda x: (-x[0], -len(x[2]), x[2]))      # à égalité : l'expression la plus précise
        done = 0
        seen: set = set()
        for _s, _l, g, pat, hit in cands:
            if done >= MAX_PER_TYPE:
                break
            pid = f"kw|{typ}|{pat}"
            if any(pat == k[0] for k in C.KEYWORDS.get(typ, [])):
                continue
            best = None
            for w in (4, 5, 6, 8):
                kw = copy.deepcopy(C.KEYWORDS)
                kw[typ] = list(kw[typ]) + [(pat, w)]
                after = _reclassify(pages, base, hit, keywords=kw)
                fixed, broken = _effect(pages, base, after, typ)
                best = (w, fixed, broken)
                if len(fixed) * 5 >= len(ps) * 4:              # 80 % des pages reclassées corrigées : assez
                    break
            w, fixed, broken = best
            if _dossiers(fixed, owners) < MIN_DOSSIERS or len(broken) * 5 > len(fixed):
                continue
            effect = frozenset(id(p) for p in fixed + broken)
            if effect in seen:                     # même effet qu'une proposition déjà retenue : redondante
                continue
            seen.add(effect)
            done += 1
            out.append({"id": pid, "kind": "keywords", "type": typ, "type_label": labels.get(typ, typ),
                        "text": g, "pattern": pat, "weight": w, "dossiers": _dossiers(ps, owners),
                        "reclassees": len(ps), "fixed": len(fixed), "broken": len(broken),
                        "broken_examples": _examples(broken, labels, base, pages),
                        "title": f"Mot-clé « {g} » pour « {labels.get(typ, typ)} »"})
    return out


def _examples(broken, labels, base, pages):
    idx = {id(p): i for i, p in enumerate(pages)}
    return [{"file": p["rel"], "page": p["page"], "from": labels.get(base[idx[id(p)]], base[idx[id(p)]])}
            for p in broken[:5]]


def _basename_tokens(rel):
    from ocr_dossiers import extract as E
    base = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return set(E.ascii_tokens(base))


def hint_proposals(db, pages, base, owners, labels):
    from ocr_dossiers import config as C
    from ocr_dossiers import extract as E
    names = set()
    for r in db.q("SELECT nom, prenom FROM teacher"):
        names |= set(E.ascii_tokens(f"{r['nom'] or ''} {r['prenom'] or ''}"))
    known = {t for v in C.FILENAME_HINTS.values() for t in v}
    out = []
    wrong = defaultdict(list)
    for p, b in zip(pages, base, strict=True):
        if p["forced"] and p["forced"] in C.FILENAME_HINTS and b != p["forced"]:
            wrong[p["forced"]].append(p)
    for typ, ps in wrong.items():
        docs = {p["doc"]: p for p in ps}
        if _dossiers(ps, owners) < MIN_DOSSIERS:
            continue
        cnt = Counter()
        for p in docs.values():
            cnt.update(t for t in _basename_tokens(p["rel"]) if len(t) >= 3 and t not in names and t not in known
                       and t not in STOP and t not in ("pdf", "jpg", "jpeg", "png", "scan", "img", "doc", "docx"))
        done = 0
        seen: set = set()
        for tok, n in sorted(cnt.items(), key=lambda x: (-x[1], -len(x[0]), x[0])):   # à égalité : le plus précis
            if n < MIN_DOSSIERS or done >= MAX_PER_TYPE:
                break
            hints = copy.deepcopy(C.FILENAME_HINTS)
            hints[typ] = list(hints[typ]) + [tok]
            hit = [i for i, p in enumerate(pages) if tok in E.ascii_tokens(p["rel"])]
            after = _reclassify(pages, base, hit, hints=hints)
            fixed, broken = _effect(pages, base, after, typ)
            if _dossiers(fixed, owners) < MIN_DOSSIERS or len(broken) * 5 > len(fixed):
                continue
            effect = frozenset(id(p) for p in fixed + broken)
            if effect in seen:
                continue
            seen.add(effect)
            done += 1
            out.append({"id": f"fh|{typ}|{tok}", "kind": "filename_hints", "type": typ,
                        "type_label": labels.get(typ, typ), "text": tok, "dossiers": _dossiers(ps, owners),
                        "reclassees": len(ps), "fixed": len(fixed), "broken": len(broken),
                        "broken_examples": _examples(broken, labels, base, pages),
                        "title": f"Indice « {tok} » dans le nom du fichier pour « {labels.get(typ, typ)} »"})
    return out


def bank_proposals(db):
    """Banque corrigée à la main plusieurs fois pour un même code (3 premiers chiffres du RIB affiché)."""
    from ocr_dossiers import config as C

    from .overrides import AUTO
    from .results import displayed
    by_code = defaultdict(Counter)
    for o in db.q("SELECT teacher_id, new_value, comment FROM override WHERE field='banque' AND active=1"):
        if (o["comment"] or "").startswith(AUTO):
            continue
        name = loads(o["new_value"]) if o["new_value"] else None
        if not name:
            continue
        res = db.one("SELECT values_json FROM result WHERE teacher_id=? AND is_current=1", (o["teacher_id"],))
        ovs = db.q("SELECT field, new_value FROM override WHERE teacher_id=? AND active=1 AND field='rib'",
                   (o["teacher_id"],))
        vals, _ = displayed(res, ovs)
        digits = re.sub(r"\D", "", str(vals.get("rib") or ""))
        if len(digits) != 24:
            continue
        by_code[digits[:3]][re.sub(r"\s+", " ", str(name)).strip()] += 1
    out = []
    for code, names in sorted(by_code.items()):
        name, n = names.most_common(1)[0]
        cur = C.BANK_CODES.get(code)
        if n < MIN_DOSSIERS or (cur or "").lower() == name.lower():
            continue
        out.append({"id": f"bk|{code}|{name}", "kind": "banks", "code": code, "name": name, "current": cur,
                    "dossiers": n, "title": (f"Code banque {code} : « {name} »" + (f" au lieu de « {cur} »" if cur
                                                                                      else " (code absent de la table)"))})
    return out


# ------------------------------------------------------------------ erreurs fréquentes (information)
def _subst(a, b):
    """Paires de caractères substitués entre deux valeurs de même longueur (ex. O→0) ; rien d'autre n'est gardé."""
    a, b = re.sub(r"\s", "", a), re.sub(r"\s", "", b)
    if len(a) != len(b):
        return []
    return [f"{x}→{y}" for x, y in zip(a.upper(), b.upper(), strict=True) if x != y]


def frequent_errors(db):
    from .fiabilite import CHAMPS
    from .overrides import AUTO
    from .results import OCR_LABELS
    labels = {**OCR_LABELS, **dict(CHAMPS)}
    labels.update({"grade_check": "Contrôle du grade", "secteur": "Privé / public", "diplome_ok": "Diplôme",
                   "total_h": "Total des heures"})
    per = defaultdict(lambda: {"n": 0, "pairs": Counter(), "subst": Counter()})
    for o in db.q("SELECT field, ocr_value, new_value, comment FROM override WHERE active=1"):
        if (o["comment"] or "").startswith(AUTO):
            continue
        ocr = loads(o["ocr_value"]) if o["ocr_value"] else None
        new = loads(o["new_value"]) if o["new_value"] else None
        if ocr in (None, "") or new in (None, "") or str(ocr) == str(new):
            continue
        f = o["field"]
        per[f]["n"] += 1
        if f in ("cin", "rib"):              # jamais de n° (CIN/RIB) : seulement les caractères confondus
            per[f]["subst"].update(_subst(str(ocr), str(new)))
        else:
            per[f]["pairs"][(str(ocr)[:80], str(new)[:80])] += 1
    out = []
    for f, x in sorted(per.items(), key=lambda kv: -kv[1]["n"]):
        out.append({"field": f, "label": labels.get(f, f), "n": x["n"],
                    "subst": [{"what": k, "n": v} for k, v in x["subst"].most_common(5)],
                    "pairs": [{"read": a, "fixed": b, "n": v} for (a, b), v in x["pairs"].most_common(5) if v >= 2]})
    return out


# ------------------------------------------------------------------ ensemble
def _key(db):
    return (db.val("SELECT count(*) FROM page_type_override WHERE active=1"),
            db.val("SELECT max(id) FROM page_type_override"), db.val("SELECT max(id) FROM override"),
            db.val("SELECT count(*) FROM override WHERE active=1"),
            db.val("SELECT max(id) FROM referential_version"), db.val("SELECT max(id) FROM document"),
            dumps_dismissed(db))


def dumps_dismissed(db):
    return ",".join(_setting(db)["dismissed"])


def analyse(state, force=False):
    from ocr_dossiers import config as C
    db = state.db
    with _LOCK:
        k = _key(db)
        if not force and _CACHE["key"] == k and _CACHE["data"] is not None:
            return _CACHE["data"]
        labels = dict(C.DOC_LABEL)
        pages = corpus(state)
        base = _classify(pages)
        owners = _owners(db)
        dismissed = set(_setting(db)["dismissed"])
        props = (keyword_proposals(db, pages, base, owners, labels) + hint_proposals(db, pages, base, owners, labels)
                 + bank_proposals(db))
        data = {"computed_at": now_iso(), "pages": len(pages),
                "reclassees": sum(1 for p in pages if p["forced"]),
                "proposals": [p for p in props if p["id"] not in dismissed],
                "dismissed": len([p for p in props if p["id"] in dismissed]),
                "errors": frequent_errors(db), "min": MIN_DOSSIERS}
        _CACHE.update(key=k, data=data)
        return data


def accept(state, pid):
    """Applique une proposition encore valable : nouvelle version du référentiel (opération annulable)."""
    from . import operations as OPS
    from . import referentials as RF
    db = state.db
    data = analyse(state, force=True)
    p = next((x for x in data["proposals"] if x["id"] == pid), None)
    if p is None:
        raise ValueError("Cette proposition n'est plus valable (déjà appliquée, écartée, ou vos corrections ont changé).")
    kind = p["kind"]
    content = copy.deepcopy(RF.current(db, kind))
    if kind == "keywords":
        content.setdefault(p["type"], []).append([p["pattern"], p["weight"]])
        comment = f"proposition acceptée : « {p['text']} » → {p['type_label']} (poids {p['weight']})"
    elif kind == "filename_hints":
        content.setdefault(p["type"], []).append(p["text"])
        comment = f"proposition acceptée : indice « {p['text']} » → {p['type_label']}"
    else:
        content = [b for b in content if b["code"] != p["code"]] + [{"code": p["code"], "name": p["name"]}]
        comment = f"proposition acceptée : code {p['code']} = {p['name']}"
    with OPS.operation(db, "referentiel", f"{RF.KINDS[kind]} : {comment}", {"kind": kind, "proposal": pid}):
        v = RF.save(db, kind, content, comment)
    _CACHE["key"] = None
    return {"kind": kind, "version": v, "comment": comment, "proposal": p}
