"""Relevé et contrôle du RIB marocain (24 chiffres) — score spécifique 100 / 70 / 0.

RIB = code banque (3) + code ville (3) + n° de compte (16) + clé (2).
Clé valide  <=>  le nombre de 24 chiffres est divisible par 97.
IBAN marocain = "MA" + 2 chiffres de contrôle + RIB (contrôle ISO 13616 : mod 97 = 1).

100 % : clé exacte ET même RIB lu au moins deux fois de façon indépendante (RIB + IBAN, deux passes OCR,
        deux pièces) ou lu dans un PDF numérique (sans OCR), ET nom du titulaire retrouvé.
 70 % : clé exacte mais une seule lecture, un chiffre illisible complété grâce à la clé, deux RIB
        différents, ou nom du titulaire non retrouvé -> à vérifier.
  0 % : aucun RIB valide (illisible, clé fausse) ou pièce absente.
"""
import re

from . import extract as E

RIB_HINT = r"\brib\b|\biban\b|identite bancaire|code banque|code ville|cle rib|\bswift\b|n° ?de compte|numero de compte"
_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "|": "1", "!": "1",
                            "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2", "G": "6"})


def rib_valid(r):
    return len(r) == 24 and r.isdigit() and int(r) % 97 == 0


def iban_valid(ib):
    ib = ib.replace(" ", "").upper()
    if not re.fullmatch(r"MA\d{26}", ib):
        return False
    s = ib[4:] + ib[:4]
    return int("".join(str(int(c, 36)) for c in s)) % 97 == 1


def fmt(r):
    """Affichage lisible : 3 3 16 2."""
    return f"{r[:3]} {r[3:6]} {r[6:22]} {r[22:]}"


def _fill_wildcards(seq):
    """Complète au plus 2 caractères illisibles ('?') grâce à la clé ; renvoie la solution unique ou None."""
    pos = [i for i, c in enumerate(seq) if c == "?"]
    if not pos or len(pos) > 2 or len(seq) != 24:
        return None
    sols = []
    for combo in range(10 ** len(pos)):
        digs = str(combo).zfill(len(pos))
        cand = list(seq)
        for p, d in zip(pos, digs):
            cand[p] = d
        cand = "".join(cand)
        if rib_valid(cand):
            sols.append(cand)
            if len(sols) > 1:
                return None
    return sols[0] if sols else None


def _digitize(token):
    """Chiffres d'un groupe OCR : corrige O/I/S/B... seulement dans un groupe surtout numérique ;
    un caractère resté illisible devient '?'."""
    t = token.translate(_DIGIT_FIX)
    out = []
    for c in t:
        if c.isdigit():
            out.append(c)
        elif c.isspace() or c in ".-_":
            continue
        else:
            out.append("?")
    return "".join(out)


def candidates(text):
    """Lectures de RIB dans un texte : liste de dict(rib, kind, corrige)."""
    out = []
    if not text:
        return out
    t = text.replace("‎", " ").replace("‏", " ")
    # 1) IBAN : MA + 26 chiffres
    for m in re.finditer(r"M\s?A\s?((?:[0-9OIlSBo|]\s?){26})", t):
        d = _digitize(m.group(1))
        if len(d) == 26 and d.isdigit():
            ib = "MA" + d
            r = d[2:]
            if iban_valid(ib) and rib_valid(r):
                out.append({"rib": r, "kind": "iban", "corrige": False})
            else:
                out.append({"rib": r, "kind": "iban", "corrige": None})     # lu mais invalide
    # l'IBAN contient le RIB : on le retire du texte pour ne pas compter deux fois la même chaîne imprimée
    t = re.sub(r"M\s?A\s?((?:[0-9OIlSBo|]\s?){26})", " ", t)
    # 2) RIB d'un seul tenant (avec espaces / points / tirets / caractères douteux)
    for m in re.finditer(r"(?<![0-9A-Za-z])((?:[0-9OIlSBo|/?][ .\-]?){23,26}[0-9])(?![0-9])", t):
        raw = m.group(1)
        if sum(ch.isdigit() for ch in raw) < 20:
            continue
        d = _digitize(raw.replace("/", "?"))
        if len(d) == 26 and d.startswith("??"):
            d = d[2:]
        if len(d) != 24:
            continue
        if d.isdigit():
            out.append({"rib": d, "kind": "rib", "corrige": False if rib_valid(d) else None})
        else:
            f = _fill_wildcards(d)
            if f:
                out.append({"rib": f, "kind": "rib", "corrige": True})
    # 3) Champs séparés : code banque / code ville / n° compte / clé
    n = E.norm(t)
    b = re.search(r"code banque\D{0,12}(\d{3})", n)
    v = re.search(r"code (ville|localite|guichet|agence)\D{0,12}(\d{3})", n)
    c = re.search(r"(?:n°|numero|no)\s*(?:de )?compte\s*:?\s*([0-9oilsb|/?.\- ]{14,26})", n)
    k = re.search(r"cle(?: rib)?\D{0,8}(\d{2})\b", n)
    if b and v and c and k:
        acc = _digitize(c.group(1).replace("/", "?").strip())
        if len(acc) == 16:
            seq = b.group(1) + v.group(2) + acc + k.group(1)
            if seq.isdigit():
                out.append({"rib": seq, "kind": "champs", "corrige": False if rib_valid(seq) else None})
            else:
                f = _fill_wildcards(seq)
                if f:
                    out.append({"rib": f, "kind": "champs", "corrige": True})
    return out


def has_hint(text):
    return bool(E.rx(RIB_HINT).search(re.sub(r"\s+", " ", E.norm(text or ""))))


def check(pages, nom, prenom, tokens, tok_match):
    """Décide le RIB d'un enseignant. pages : pages classées (typ, text, alt_text, method, file, page).
    Renvoie (valeur, score, notes)."""
    notes = []
    readings = []                                     # (rib, corrige, id_lecture, page)
    rib_doc = any(p["typ"] == "RIB" for p in pages)
    for p in pages:
        if p["typ"] != "RIB" and not has_hint(p["text"]):
            continue
        for pas, txt in (("ocr1", p.get("text")), ("ocr2", p.get("alt_text"))):
            for c in candidates(txt):
                rid = (p["file"], p["page"], pas if p.get("method") == "ocr" else "texte", c["kind"])
                readings.append((c["rib"], c["corrige"], rid, p))
    valid = [r for r in readings if r[1] is not None]           # clé exacte (directe ou complétée)
    direct = [r for r in valid if r[1] is False]
    if not valid:
        bad = [r for r in readings if r[1] is None]
        if bad:
            notes.insert(0, f"RIB : clé RIB fausse sur la lecture « {fmt(bad[0][0])} » ({bad[0][3]['file'].split('/')[-1]}"
                            f" p.{bad[0][3]['page']}) : à saisir à la main")
            return f"{bad[0][0]} (clé invalide)", 0, notes
        if rib_doc:
            notes.insert(0, "RIB : pièce présente mais numéro illisible : à saisir à la main")
            return "RIB illisible", 0, notes
        return "Non", 0, notes
    # valeur la mieux attestée
    support = {}
    for r in valid:
        support.setdefault(r[0], {"ids": set(), "direct": set(), "pages": [], "texte": False})
        s = support[r[0]]
        s["ids"].add(r[2])
        if r[1] is False:
            s["direct"].add(r[2])
        s["pages"].append(r[3])
        if r[2][2] == "texte":
            s["texte"] = True
    best = max(support, key=lambda k: (len(support[k]["direct"]), len(support[k]["ids"])))
    s = support[best]
    # lectures indépendantes : passes OCR différentes, RIB/IBAN/champs, pages ou fichiers différents
    independent = len({(i[0], i[1], i[2], i[3]) for i in s["direct"]})
    score = 100 if (s["texte"] and s["direct"]) or independent >= 2 else 70
    if not s["direct"]:
        score = 70
        notes.append("RIB : un chiffre illisible a été complété grâce à la clé RIB : à vérifier sur la pièce")
    elif score == 70:
        notes.append("RIB : clé exacte mais lu une seule fois : à vérifier sur la pièce")
    others = [k for k in support if k != best and support[k]["direct"]]
    if others:
        score = min(score, 70)
        notes.insert(0, "RIB : plusieurs RIB différents trouvés : " + ", ".join(fmt(o) for o in [best] + others)
                     + " : vérifier le compte à retenir")
    # le titulaire doit être l'enseignant
    holder_ok = False
    from rapidfuzz.fuzz import ratio
    nt, prt = tokens(nom), tokens(prenom)

    def near(a, pt, lo):
        # mot identique/proche, ou collé à un mot voisin par l'OCR (« FICTIFdétient »)
        return any(tok_match(a, b) or (len(a) >= 4 and a in b) or ratio(a, b) >= lo for b in pt)
    for p in s["pages"]:
        pt = tokens(p["text"] + " " + (p.get("alt_text") or ""))
        if nt and all(near(a, pt, 101) for a in nt):
            holder_ok = True
        elif nt and prt and all(near(a, pt, 101) for a in prt) and all(near(a, pt, 75) for a in nt):
            holder_ok = True                   # prénom exact + nom légèrement mal lu
        if holder_ok:
            break
    if not holder_ok:
        score = min(score, 70)
        notes.append("RIB : nom de l'enseignant non retrouvé sur la pièce bancaire : vérifier le titulaire")
    return best, score, notes


def bank(rib_value, rib_score, pages):
    """Banque du RIB : d'après le code banque (3 premiers chiffres), recoupée avec le nom écrit sur la pièce.
    Renvoie (nom, etat, note) ; etat = OK (code + texte concordants ou code sur RIB certain) / AV (à vérifier)."""
    from . import config as C
    txt = " ".join(re.sub(r"\s+", " ", E.norm((p.get("text") or "") + " " + (p.get("alt_text") or "")))
                   for p in pages if p["typ"] == "RIB" or has_hint(p.get("text")))
    groups = []
    for pat, g in C.BANK_TEXT:
        if re.search(pat, txt) and g not in groups:
            groups.append(g)
    code = rib_value[:3] if rib_value and re.fullmatch(r"\d{24}", rib_value) else None
    if code:
        name = C.BANK_CODES.get(code)
        grp = C.BANK_GROUP.get(code)
        if not name:
            if groups:
                return C.GROUP_NAME[groups[0]], "AV", f"Banque : code banque {code} inconnu ; nom lu sur la pièce"
            return f"Code banque {code} inconnu", "AV", f"Banque : code banque {code} absent de la liste Bank Al-Maghrib"
        if groups and grp not in groups:
            return name, "AV", (f"Banque : le code banque {code} indique « {name} » mais la pièce mentionne "
                                f"« {C.GROUP_NAME[groups[0]]} » : à vérifier")
        return name, ("OK" if rib_score >= 100 or (groups and grp in groups) else "AV"), ""
    if groups:                                        # RIB illisible : banque lue sur la pièce seulement
        return C.GROUP_NAME[groups[0]], "AV", ""
    return None, None, ""
