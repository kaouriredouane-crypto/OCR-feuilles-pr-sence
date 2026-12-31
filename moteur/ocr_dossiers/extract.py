"""Classement des pages et extraction des champs, par règles fixes (aucune IA)."""
import datetime as dt
import itertools
import re
import unicodedata

from . import config as C

SURE, LU, DOUTE = 1.0, 0.7, 0.3


# ------------------------------------------------------------------ utilitaires texte
def strip_accents(s):
    return "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn"
                   or "؀" <= ch <= "ۿ")


_AR_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ئ": "ي", "ى": "ي", "ؤ": "و",
                         "ة": "ه", "\u0654": None, "\u0655": None, "\u0640": None})


def ar_fold(s):
    """Uniformise l'arabe : formes de alif/hamza, ta marbuta, voyelles courtes."""
    s = s.translate(_AR_MAP)
    return re.sub(r"[\u064B-\u0652\u0670]", "", s)


_RX = {}


def rx(p):
    if p not in _RX:
        _RX[p] = re.compile(ar_fold(p))
    return _RX[p]


def norm(s):
    s = s.replace("’", "'").replace("‘", "'").replace("`", "'")
    s = strip_accents(s).lower()
    s = s.replace("‏", " ").replace("‎", " ")
    s = ar_fold(s)
    return re.sub(r"[ \t]+", " ", s)


_GLUE = "()[]{}|_~^"


def fix_spaces(text):
    """3.40.3 (D-162) : certains PDF (police mal décrite) rendent chaque espace par un même signe, souvent « ( » :
    « Doctorat(en(Médecine(Dentaire ». Ce signe colle alors les mots partout, presque jamais refermé et bien plus
    souvent que les vraies espaces : il redevient une espace. Un texte normal n'est jamais touché."""
    if not text:
        return text
    spaces = text.count(" ")
    for g in _GLUE:
        n = text.count(g)
        if n < 8:
            continue
        glued = len(re.findall(r"[^\W\d_]" + re.escape(g) + r"[^\W_]", text))
        pair = {"(": ")", "[": "]", "{": "}"}.get(g)
        if glued >= 6 and glued > 2 * spaces and (not pair or text.count(pair) * 4 <= n):
            return text.replace(g, " ")
    return text


def ascii_tokens(s):
    s = strip_accents(s).lower()
    return [t for t in re.split(r"[^a-z]+", s) if len(t) >= 2]


# ------------------------------------------------------------------ dates
MOIS = {"jan": 1, "fev": 2, "feb": 2, "mar": 3, "avr": 4, "apr": 4, "mai": 5, "may": 5, "juin": 6,
        "jun": 6, "juil": 7, "jul": 7, "aou": 8, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
MOIS_AR = {"يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "ماي": 5, "يونيو": 6,
           "يوليوز": 7, "يوليو": 7, "غشت": 8, "شتنبر": 9, "أكتوبر": 10, "اكتوبر": 10, "نونبر": 11, "دجنبر": 12}


def find_dates(text):
    """Toutes les dates (jj/mm/aaaa, jj.mm.aaaa, '17 nov. 2025', '17 novembre 2025', arabe)."""
    out = []
    t = norm(text)
    for m in re.finditer(r"\b(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{4})\b", t):
        out.append((int(m.group(3)), int(m.group(2)), int(m.group(1))))
    for m in re.finditer(r"\b(\d{1,2})(?:er)?\s+([a-z]{3,9})\.?\s+(\d{4})\b", t):
        mo = MOIS.get(m.group(2)[:4]) or MOIS.get(m.group(2)[:3])
        if mo:
            out.append((int(m.group(3)), mo, int(m.group(1))))
    for m in re.finditer(r"(\d{1,2})\s+(\S+)\s+(\d{4})", text):
        mo = MOIS_AR.get(m.group(2))
        if mo:
            out.append((int(m.group(3)), mo, int(m.group(1))))
    res = []
    for y, mo, d in out:
        try:
            res.append(dt.date(y, mo, d))
        except ValueError:
            pass
    return res


def valid_recent(d, today=None):
    today = today or dt.date.today()
    return dt.date(2000, 1, 1) <= d <= today


# ------------------------------------------------------------------ classement
_DSH = re.compile(r"declaration (?:sur|de) l ?'? ?honneur|تصريح بالشرف|اقرار بالشرف")
_AUTRE_TITRE = re.compile(r"\bautorisation\b|\battestation\b|\bcontrat\b|\bconvention\b|ترخيص|رخصه")


def declaration_honneur(text, filename=""):
    """Déclaration sur l'honneur (DSH) : « titre » si la page est titrée ainsi (en tête, avant tout autre titre de
    pièce), « nom » si le fichier lui-même s'appelle « … DSH » (les dossiers parents ne comptent pas), sinon None."""
    t = re.sub(r"\s+", " ", norm(text or ""))[:400]
    m = _DSH.search(t)
    if m and not _AUTRE_TITRE.search(t[:m.start()]):
        return "titre"
    base = set(ascii_tokens(re.split(r"[/\\]", filename or "")[-1]))
    return "nom" if "dsh" in base and not base & {"autorisation", "autorisations"} else None


CHEQUE = r"payez contre ce cheque|cheque serie|ادفعوا مقابل هذا الشيك"


def classify(text, filename="", keywords=None, hints=None):
    """keywords / hints : listes à essayer à la place de celles du référentiel (aperçu d'une proposition, 3.20) ;
    la règle de classement est la même."""
    keywords = C.KEYWORDS if keywords is None else keywords
    hints = C.FILENAME_HINTS if hints is None else hints
    t = re.sub(r"\s+", " ", norm(text))
    scores = {}
    for typ, kws in keywords.items():
        s = 0
        for pat, w in kws:
            if rx(pat).search(t):
                s += w
        scores[typ] = s
    fn_tokens = set(ascii_tokens(filename))
    for typ, hs in hints.items():
        if fn_tokens & set(hs):
            scores[typ] = scores.get(typ, 0) + 4
    # un CV liste beaucoup d'années en début de ligne
    year_lines = len(re.findall(r"(?m)^\W*(depuis\s+)?(19|20)\d\d\b", norm(text)))
    official = re.search(r"vu le dahir|le doyen|بمقتضى الظهير|est delivre", t)
    if year_lines >= 4 and not official:
        scores["CV"] += 8
    best = max(scores, key=scores.get)
    # déclaration sur l'honneur : jamais une autorisation, même rangée dans « Autorisations et DSH » (A3, D-143)
    dsh = declaration_honneur(text, filename)
    if dsh == "titre" or (dsh == "nom" and (best == "AUTORISATION" or scores[best] < 4)):
        return "ENGAGEMENT", scores
    # 3.41 (D-164, demande de l'utilisateur du 30/12/2026) : chèque barré ou annulé fourni à la place du RIB : pièce RIB
    if re.search(CHEQUE, t):
        return "RIB", scores
    if scores[best] < 4:
        return "AUTRE", scores
    # une décision de l'Ordre cite souvent un diplôme : l'Ordre l'emporte
    if best == "DIPLOME" and scores.get("ATT_ORDRE", 0) >= 6:
        best = "ATT_ORDRE"
    return best, scores


# ------------------------------------------------------------------ CIN (zone MRZ)
_MRZ_W = [7, 3, 1]


def _mrz_val(c):
    if c.isdigit():
        return int(c)
    if c == "<":
        return 0
    return ord(c) - 55


def mrz_check(s):
    return sum(_mrz_val(c) * _MRZ_W[i % 3] for i, c in enumerate(s)) % 10


TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8",
            "G": "6", "T": "7", "(": "1", "[": "1", "{": "1"}


def _digits(s):
    return "".join(TO_DIGIT.get(c, c) for c in s)


def _fix_with_check(field, check):
    """Corrige un champ numérique grâce au chiffre de contrôle, en ne touchant QUE les caractères illisibles
    (non numériques à la lecture). La correction n'est retenue que si elle est unique."""
    f = _digits(field)
    ck = _digits(check)
    if f.isdigit() and ck.isdigit() and mrz_check(f) == int(ck) and field.isdigit():
        return f, True
    if not ck.isdigit():
        return f, False
    suspects = [i for i, c in enumerate(field) if not c.isdigit()]
    if not suspects or len(suspects) > 2:
        return f, (f.isdigit() and mrz_check(f) == int(ck))
    sols = set()
    import itertools as _it
    for digs in _it.product("0123456789", repeat=len(suspects)):
        g = list(f)
        for i, d in zip(suspects, digs):
            g[i] = d
        g = "".join(g)
        if g.isdigit() and mrz_check(g) == int(ck):
            sols.add(g)
    if len(sols) == 1:
        return sols.pop(), True
    # plusieurs solutions possibles : on garde la lecture « O->0, (->1 » seulement si elle est cohérente
    return f, (f.isdigit() and mrz_check(f) == int(ck))


def _mrz_lines(text):
    cands = []
    for raw in text.splitlines():
        l = raw.strip().upper().replace(" ", "").replace("«", "<").replace("‹", "<")
        if l.count("<") >= 3 or l.startswith("IDMAR"):
            l = re.sub(r"(?<=<)[KC](?=<)", "<", l)
            l = re.sub(r"[^A-Z0-9<(\[{]", "", l)
            cands.append(l)
    return cands


def parse_mrz(text):
    """Renvoie dict(cin, naissance, expiration, nom, prenom, ok) ou None."""
    lines = _mrz_lines(text)
    l1 = next((l for l in lines if re.match(r"^I[D<]MAR", l)), None)
    l2 = next((l for l in lines if l is not l1 and
               (re.search(r"\d{7}[MF<]\d{7}", _digits(l[:15])) or "MAR<" in l[14:20])), None)
    l3 = next((l for l in lines if re.match(r"^[A-Z]+<<[A-Z]", l)), None)
    res = {"ok": False}
    if l3:
        parts = l3.split("<<", 1)
        res["nom"] = parts[0].replace("<", " ").strip()
        res["prenom"] = parts[1].split("<<")[0].replace("<", " ").strip() if len(parts) > 1 else ""
    if l2:
        l2 = l2.ljust(30, "<")[:30]
        # 3.11 : zone de remplissage (positions 19 à 29) faite de « < » : un « < » lu C, E, K ou A y redevient « < »
        if l2[18:29].count("<") >= 5:
            l2 = l2[:18] + re.sub(r"[CEKA]", "<", l2[18:29]) + l2[29:]
        dob, ok1 = _fix_with_check(l2[0:6], l2[6])
        exp, ok2 = _fix_with_check(l2[8:14], l2[14])
        res["dob_ok"], res["exp_ok"] = ok1, ok2
        for k, v, ok in (("naissance", dob, ok1), ("expiration", exp, ok2)):
            if v.isdigit():
                yy, mm, dd = int(v[:2]), int(v[2:4]), int(v[4:6])
                yy += 2000 if (k == "expiration" or yy < 30) else 1900
                try:
                    res[k] = dt.date(yy, mm, dd)
                except ValueError:
                    pass
    if l1:
        l1 = l1.ljust(30, "<")[:30]
        # 3.14 : position 15 = chiffre de contrôle du n° de document, toujours un chiffre : une lettre lue à la place
        # (8 lu B, 0 lu O…) y redevient chiffre ; le chiffre de contrôle global reste seul juge de la lecture
        if not l1[14].isdigit() and l1[14] != "<":
            l1 = l1[:14] + _digits(l1[14]) + l1[15:]
        opt = l1[15:30].strip("<")
        opt = opt.split("<")[0]
        cin_cands = []
        if opt:
            # le n° CIN commence par 1 ou 2 lettres : la lecture OCR confond I/1, O/0, B/8...
            raw = opt
            lead_opts = []
            for n in (1, 2):
                head, tail = raw[:n], _digits(raw[n:])
                if not tail.isdigit() or not (3 <= len(tail) <= 7):
                    continue
                to_l = {"1": "I", "0": "O", "8": "B", "5": "S", "2": "Z", "6": "G"}
                head_l = "".join(to_l.get(c, c) for c in head)
                if head_l.isalpha():
                    lead_opts.append(head_l + tail)
            cin_cands = lead_opts
            # 3.11 : n° tel que lu, sans aucune conversion lettre ↔ chiffre (sert seulement à la comparaison stricte
            # avec le n° imprimé sur la carte)
            if re.fullmatch(r"[A-Z]{1,2}\d{4,7}", raw):
                res["brut"] = raw
        # chiffre de contrôle global (ligne 2, position 30) : départage les candidats
        if l2 and cin_cands:
            l2f = l2.ljust(30, "<")[:30]
            comp = _digits(l2f[29])
            good = []
            for cand in cin_cands:
                l1c = (l1[:15] + cand).ljust(30, "<")[:30]
                for dob in {_fix_with_check(l2f[0:6], l2f[6])[0]}:
                    s = l1c[5:30] + dob + _digits(l2f[6]) + _digits(l2f[8:15]) + l2f[18:29]
                    if comp.isdigit() and mrz_check(s) == int(comp):
                        good.append(cand)
            if good:
                res["cin"], res["ok"] = good[0], True
            elif cin_cands:
                res["cin"] = cin_cands[0]
        elif cin_cands:
            res["cin"] = cin_cands[0]
    return res if len(res) > 1 else None


CIN_RE = re.compile(r"\b([A-Z]{1,2})\s?(\d{4,7})\b")


def cin_from_front(text):
    """N° CIN au recto/verso : 'N° ZZ999999' (jamais le 'CAN 000000')."""
    # 3.14 : les lignes de la zone MRZ (pleines de « < ») ne sont pas le n° imprimé : un chiffre de contrôle collé au
    # n° (« <8E…< » lu « BE… ») y passait pour le n° de la carte
    t = "\n".join(l for l in text.upper().splitlines() if l.count("<") < 3)
    t = re.sub(r"CAN\s*[:.]?\s*\d{6}", " ", t)
    pats = [r"(?<![A-Z])N\s*[°ºO]?\s*[:.]?\s*([A-Z0-9]{1,2}\s?\d{4,7})\b",
            r"\b([A-Z]{1,2}\d{5,6})\b",
            # 3.40.3 (D-162) : un chiffre du n° lu comme une lettre voisine (« ZZS23456 » pour « ZZ523456 ») ; le n° ainsi
            # corrigé n'est certain que confirmé (même n° lu sur une autre page, ou zone MRZ)
            r"(?<![A-Z0-9])([A-Z]{2}[0-9OSBIZ]{6})(?![A-Z0-9])"]
    to_l = {"1": "I", "0": "O", "8": "B", "5": "S"}
    to_d = {"O": "0", "S": "5", "B": "8", "I": "1", "Z": "2"}
    for k, pat in enumerate(pats):
        for m in re.finditer(pat, t):
            tok = m.group(1).replace(" ", "")
            if k == 2:
                if sum(c.isdigit() for c in tok[2:]) < 4:
                    continue
                tok = tok[:2] + "".join(to_d.get(c, c) for c in tok[2:])
            for n in (2, 1):
                head, tail = tok[:n], tok[n:]
                head = "".join(to_l.get(c, c) for c in head)
                if head.isalpha() and tail.isdigit() and 6 <= len(tok) <= 9 \
                        and head not in ("ID", "N", "NO") and len(tail) >= 4:
                    return head + tail
    return None


def cin_labelled(text):
    """'CIN : AB123456' ou 'ب.و.ت : AB123456' dans un autre document."""
    t = text.upper()
    m = re.search(r"(?:C\.?I\.?N\.?E?|ب\.?و\.?ت|البطاقة الوطنية)[^A-Z0-9]{0,15}(?:N\s*[°ºO]\s*)?([A-Z]{1,2}\s?\d{4,7})", t)
    if m:
        return m.group(1).replace(" ", "")
    return None


# ------------------------------------------------------------------ CV
DEGREE_KW = r"(doctorat|diplome|certificat d'etudes superieures|\bc\.?e\.?s\.?\b|\bmaster\b|\blicence\b|" \
            r"agregation|habilitation universitaire)"


def cv_degrees(text):
    """Liste (année, libellé) des diplômes universitaires cités dans un CV."""
    lines = [l.strip() for l in text.splitlines()]
    out = []
    seen = set()
    for i, l in enumerate(lines):
        nl = norm(l)
        if not re.search(DEGREE_KW, nl) or re.search(r"baccalaur|\bbac\b|projet de fin|en cours|\bthese\b|"
                                                       r"obtention|preparation|participation|encadrement", nl):
            continue
        if re.search(r"^(\W*)(publications?|communications?|encadrement)", nl):
            continue
        year = None
        m = re.findall(r"\b(19[6-9]\d|20[0-4]\d)\b", l)
        if m:
            year = m[-1]
        else:
            for j in (i - 1, i - 2):
                if j >= 0:
                    m = re.findall(r"\b(19[6-9]\d|20[0-4]\d)\b", lines[j])
                    if m and len(lines[j]) < 25:
                        year = m[-1]
                        break
        label = l
        # suite du libellé sur la ligne suivante (CV en colonnes)
        nxt = next((x for x in lines[i + 1:i + 4] if x.strip(" \u200e\u200f")), "")
        nn = norm(nxt).strip(" \u200e\u200f")
        is_heading = bool(re.match(r"^\W*[\w' ]{2,30}\s*:", nn)) or bool(re.match(
            r"^\W*(langues?|competences|experiences?|formations?|publications?|stages?|activites|"
            r"projets?|centres? d'interet|loisirs|references|parcours|informatique)\b", nn)) or nxt.isupper()
        if nxt and not is_heading and not re.search(r"\b(19|20)\d\d\b", nxt) and not re.search(DEGREE_KW, nn) \
                and (len(label) < 90 or re.match(r"\W*(qualification|option|specialite)", norm(nxt))):
            label = label + " – " + nxt if re.match(r"\W*(qualification|option)", norm(nxt)) else label + " " + nxt
        label = label.replace("\u200e", "").replace("\u200f", "").replace("١١", "II")
        label = re.sub(r"^\W*(\d{4}\s*[/\-–]\s*)?\d{4}\s*:?\s*", "", label)
        label = re.sub(r"\s*[•·]\s*", " – ", label).strip(" –:,.")
        label = re.sub(r"\s+", " ", label)
        if len(label) < 6:
            continue
        key = (year, norm(label)[:40])
        if key in seen:
            continue
        seen.add(key)
        out.append((year or "", label[:160]))
    out.sort(key=lambda x: x[0] or "0")
    return out


def cv_current_position(text):
    """Dernière fonction du CV : renvoie (grade, spécialité, établissement) en texte brut."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    best = None
    best_key = -1
    for i, l in enumerate(lines):
        nl = norm(l)
        nl = re.sub(r"^\W+", "", nl)
        mois = r"(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)?\s*"
        m = re.match(r"^(depuis\s+)?" + mois + r"(\d{4})(\s*[-–/]\s*" + mois +
                     r"(\d{4}|actuellement|aujourd'hui|present|a ce jour))?\s*:?\s*(.*)$", nl)
        if not m:
            continue
        start = int(m.group(2))
        end = m.group(4)
        current = bool(m.group(1)) or (end and not end.isdigit())
        rest = m.group(5) or ""
        if rest:
            rest = l[len(l) - len(rest):] if len(l) >= len(rest) else rest
        if not rest and i + 1 < len(lines):
            rest = lines[i + 1]
            if i + 2 < len(lines) and not re.match(r"^(depuis\s+)?\d{4}", norm(lines[i + 2])) \
                    and len(lines[i + 1]) > 40:
                rest += " " + lines[i + 2]
        nr = norm(rest)
        if not re.search(r"\b(professeur|medecin|pharmacien|chirurgien|dentiste|specialiste|chef|maitre|"
                         r"assistant|praticien|resident|biologiste|enseignant|infirmier|technicien)\b", nr) \
                or re.search(DEGREE_KW, nr):
            continue
        if re.search(r"vacataire", nr):
            continue
        key = (2 if current else 1) * 10000 + start
        if key > best_key:
            best_key, best = key, rest
    if not best:
        return None
    best = best.replace("\u200e", "").replace("\u200f", "").replace("’", "'")
    parts = [p.strip(" .,:") for p in re.split(r"[•·|]", best) if p.strip(" .,:")]
    if len(parts) == 1:              # "Médecin gynécologue à l'Hôpital de proximité M'hamid"
        mm = re.search(r"^(.*?)\s+(?:a l'|au |a la |à l'|à la |aux )(.*)$", parts[0], flags=re.I)
        if mm:
            return mm.group(1).strip(), "", _etab_pretty(mm.group(2))
    grade = parts[0] if parts else best
    spec = parts[1] if len(parts) > 2 else ""
    etab = parts[-1] if len(parts) > 1 else ""
    return re.sub(r"\s+", " ", grade), re.sub(r"\s+", " ", spec), re.sub(r"\s+", " ", etab)


# ------------------------------------------------------------------ grade
GRADE_PATTERNS = [
    r"grade\s*:?\s*((?:medecin|pharmacien|chirurgien[- ]dentiste|dentiste|infirmier|professeur)[^\n,;()]{0,40})",
    r"((?:medecin|pharmacien|chirurgien[- ]dentiste|infirmier)\s+(?:de\s+)?grade\s+(?:principal|exceptionnel|hors grade|[a-d]\b|[0-9]))",
    r"(professeur\s+(?:de\s+l'|d')?enseignement\s+superieur(?:\s+(?:assistant|habilite))?(?:\s*,?\s*grade\s+[a-d])?)",
    r"(professeur\s+(?:agrege|assistant|habilite)(?:\s*,?\s*grade\s+[a-d])?)",
    r"(maitre\s+de\s+conferences(?:\s+agrege)?)",
    r"((?:dentiste|medecin|pharmacien)\s+(?:colonel(?:-major)?|commandant|lieutenant-colonel|capitaine))",
    r"(medecin\s+(?:specialiste|generaliste|resident|interne|chef)[^\n,;]{0,30})",
]
AR_GRADES = {"أستاذ التعليم العالي": "Professeur de l'enseignement supérieur",
             "أستاذ مؤهل": "Professeur habilité", "أستاذ مساعد": "Professeur assistant",
             "أستاذ محاضر": "Professeur assistant",
             "أستاذ مبرز": "Professeur agrégé", "طبيب رئيس": "Médecin principal",
             "طبيب ممتاز": "Médecin grade exceptionnel"}


def _pretty(s):
    s = s.strip(" .,:;-")
    s = re.sub(r"\s+", " ", s)
    s = s.replace("exceptionnl", "exceptionnel")
    return s[:1].upper() + s[1:]


ACCENTS = {"medecin": "médecin", "pediatr": "pédiatr", "enseignement superieur": "enseignement supérieur",
           "agrege": "agrégé", "habilite": "habilité", "specialiste": "spécialiste",
           "generaliste": "généraliste", "resident": "résident", "chirurgien dentiste": "chirurgien-dentiste"}


def _reaccent(s):
    out = s
    for a, b in ACCENTS.items():
        out = re.sub(a, b, out, flags=re.I)
    return out


def grade_in(text):
    t = re.sub(r"\s+", " ", norm(text))
    t = t.replace("exceptionnl", "exceptionnel")
    # "Médecin Grade" ... "Principal" séparés par la mise en page
    if re.search(r"(medecin|pharmacien|chirurgien[- ]dentiste)\s+grade\b(?!\s+(principal|exceptionnel|hors))", t):
        mm = re.search(r"\b(principal|exceptionnel|hors grade)\b", t)
        prof = re.search(r"(medecin|pharmacien|chirurgien[- ]dentiste)\s+grade", t).group(1)
        if mm:
            return _pretty(_reaccent(f"{prof} grade {mm.group(1)}"))
    for pat in GRADE_PATTERNS:
        m = re.search(pat, t)
        if m:
            g = m.group(1)
            g = re.sub(r"\s*\(.*$", "", g)
            g = re.sub(r"\s+(le|du|au|a|en|de la|depuis|ppr|est)\b.*$", "", g)
            return _pretty(_reaccent(g))
    # arabe : le qualificatif final l'emporte (« أستاذ التعليم العالي المبرز » = agrégé)
    for pat, fr in ((r"استاذ(\s+\S+){0,3}\s+(ال)?مبرز", "Professeur agrégé"),
                    (r"استاذ(\s+\S+){0,3}\s+(ال)?مؤهل", "Professeur habilité"),
                    (r"استاذ(\s+\S+){0,3}\s+(ال)?مساعد", "Professeur assistant"),
                    (r"استاذ(\s+\S+){0,2}\s+(ال)?محاضر", "Professeur assistant")):
        if rx(pat).search(t):
            return fr
    for ar, fr in AR_GRADES.items():
        if ar_fold(ar) in t:
            return fr
    return None


# ------------------------------------------------------------------ spécialité
def specialite_in(text):
    t = norm(text)
    m = re.search(r"specialite\s*:?\s*([a-z' \-]{4,40})", t)
    cands = []
    for label, pats in C.SPECIALITES.items():
        for p in pats:
            mm = rx(p).search(t)
            if mm:
                cands.append((mm.start(), label))
                break
    if m:
        seg = m.group(1)
        for label, pats in C.SPECIALITES.items():
            if label != "Chirurgie (autre)" and any(rx(p).search(seg) for p in pats):
                return label
    if cands:
        # la catégorie générique « Chirurgie (autre) » ne sert que s'il n'y a rien de plus précis
        cands.sort(key=lambda c: (c[1] == "Chirurgie (autre)", c[0]))
        return cands[0][1]
    return None


# ------------------------------------------------------------------ établissement
ETAB_PATTERNS = [
    r"(?:formation|affectation|etablissement)\s*:\s*([^\n]{3,60})",
    r"directeur (?:de l'|du |de la )((?:hopital|centre hospitalier|chu|chr|chp|faculte|ecole|institut)[^\n,]{2,50})",
    r"au sein (?:de l'|du |de la )((?:hopital|centre hospitalier|chu|chr|chp|faculte|clinique)[^\n,(]{2,50})",
    r"(?:a l'|au |a la )((?:hopital|centre hospitalier|chu|chr|chp|clinique|faculte)[^\n,(]{2,60})",
]


def _etab_pretty(s):
    s = re.sub(r"\s+", " ", s).strip(" .,:;")
    s = re.sub(r"\b(est|en|pour|depuis|le|la)\s*$", "", s).strip()
    words = []
    for w in s.split(" "):
        up = re.sub(r"[^A-Za-z]", "", w).upper()
        if up in C.ACRONYMES or len(up) <= 3 and up.isalpha() and w.isupper():
            words.append(w.upper())
        else:
            words.append(w.capitalize() if w.islower() or w.isupper() else w)
    s = " ".join(words)
    for k in ("De", "Du", "Des", "La", "Le", "Et", "D'", "L'"):
        s = re.sub(rf"(?<=\s){k}(?=\s)", k.lower(), s)
    s = s.replace("Hopital", "Hôpital").replace("Faculte", "Faculté").replace("Medecine", "Médecine")
    return s


def etab_expand(s):
    up = s.strip().upper()
    return C.ACRONYMES.get(up, s.strip())


def etab_in(text):
    t = norm(text)
    for pat in ETAB_PATTERNS:
        m = re.search(pat, t)
        if m:
            v = m.group(1)
            v = re.split(r"\s+(est|en fonction|depuis|pour|le \d)", v)[0]
            # retrouve la casse d'origine
            return _etab_pretty(v)
    if re.search(ar_fold(r"(القاضي|القاصي|الجاضي|لاس القاضي)\s*عياض|cadi ayyad"), t):
        return "Université Cadi Ayyad (Marrakech)"
    return None


def secteur_in(text):
    t = norm(text)
    t = re.sub(r"\s+", " ", t)
    pub = sum(1 for p in C.PUBLIC_KW if rx(p).search(t))
    pri = sum(1 for p in C.PRIVE_KW if rx(p).search(t))
    return pub, pri


def militaire_in(text):
    t = re.sub(r"\s+", " ", norm(text))
    return sum(1 for p in C.MILITAIRE_KW if rx(p).search(t))


# ------------------------------------------------------------------ dispense d'autorisation (A7 bis, D-124)
DISPENSE_SURE = ("ATT_RETRAITE", "ATT_DEMISSION")      # retraite, démission acceptée : dispense certaine
DISPENSE_A_CONFIRMER = ("ENGAGEMENT", "ATT_ORDRE")     # engagement sur l'honneur, attestation de l'Ordre


def autorisation_exigee(secteur, pieces):
    """Règle validée le 18/12/2026 : l'autorisation n'est pas exigée pour le secteur privé, ni pour un profil public ou
    militaire qui a quitté sa fonction (attestation de retraite, démission acceptée). Un engagement sur l'honneur ou une
    attestation de l'Ordre seuls : dispense à confirmer à la main. Secteur inconnu : autorisation exigée.
    secteur : « Privé » / « Public » / « Militaire » / None ; pieces : types (ATT_RETRAITE…) ou libellés de la
    colonne « Engagement/Ordre/Autorisation ». Renvoie (code, motif) : code « requise », « non_requise » ou
    « a_confirmer »."""
    have = set()
    for p in pieces or []:
        p = str(p).strip()
        have.add(p)
        for typ, lab in C.DOC_LABEL.items():
            if p == lab:
                have.add(typ)
    sec = (secteur or "").strip()
    if sec == "Privé":
        return "non_requise", "secteur privé"
    if sec not in ("Public", "Militaire"):
        return "requise", ""
    for typ in DISPENSE_SURE:
        if typ in have:
            return "non_requise", {"ATT_RETRAITE": "retraité", "ATT_DEMISSION": "démission acceptée"}[typ]
    for typ in DISPENSE_A_CONFIRMER:
        if typ in have:
            return "a_confirmer", C.DOC_LABEL[typ].lower()
    return "requise", ""


# ------------------------------------------------------------------ autorisation
def autorisation_fields(page):
    """Champs N–R d'une page d'autorisation. Renvoie dict valeur/confiance + notes."""
    text = page["text"]
    t = norm(text)
    res = {"notes": []}
    res["encadrement"] = bool(re.search(r"encadrement|stagiaires|stage", t)) and not re.search(
        r"\d+\s*h(eures)?\b", t)
    # année universitaire
    m = re.search(r"(20\d\d)\s*[-/]\s*(20\d\d)", t)
    if m and int(m.group(2)) - int(m.group(1)) == 1:
        res["annee"] = (f"{m.group(1)}-{m.group(2)}", LU)
    # heures (texte dactylographié)
    pats = {
        "total_h": [r"(?:volume horaire|total(?: des)? heures|nombre total d'heures)\D{0,15}(\d{1,3})",
                    r"العدد الإجمالي للساعات\D{0,10}(\d{1,3})"],
        "h_sem": [r"(\d{1,2})\s*h(?:eures)?\s*(?:par|/)\s*semaine", r"heures? par semaine\D{0,10}(\d{1,2})",
                  r"عدد الساعات بالأسبوع\D{0,10}(\d{1,2})"],
        "semaines": [r"(?:nombre de semaines|nb semaines)\D{0,10}(\d{1,2})", r"(\d{1,2})\s*semaines",
                     r"عدد الأسابيع\D{0,10}(\d{1,2})"],
    }
    cands = {}                      # 3.28 (D-137) : tous les nombres lus pour chaque champ, dans l'ordre
    for k, ps in pats.items():
        for p in ps:
            for mm in rx(p).finditer(t):
                v = int(mm.group(1))
                if v not in cands.setdefault(k, []):
                    cands[k].append(v)
        if cands.get(k):
            res[k] = (cands[k][0], LU)
    # zones manuscrites (formulaire arabe) — n'utilise que des valeurs plausibles
    z = page.get("zones") or {}

    def num(cands, lo, hi):
        for c in cands:
            for tok in re.findall(r"\d{1,3}", c):
                v = int(tok)
                if lo <= v <= hi:
                    return v
        return None
    if z and "total_h" not in res:
        tot, hs, sem = num(z.get("total", []), 1, 600), num(z.get("hpw", []), 1, 40), num(z.get("weeks", []), 1, 52)
        if tot and hs and sem:
            res["total_h"], res["h_sem"], res["semaines"] = (tot, DOUTE), (hs, DOUTE), (sem, DOUTE)
        if "annee" not in res:
            for c in z.get("year", []):
                mm = re.search(r"(20\d\d)\s*-\s*(20\d\d)", c)
                if mm and int(mm.group(2)) - int(mm.group(1)) == 1:
                    res["annee"] = (f"{mm.group(1)}-{mm.group(2)}", DOUTE)
        if "date" not in res:
            for c in z.get("date", []):
                ds = [d for d in find_dates(c) if valid_recent(d)]
                if ds:
                    res["date"] = (max(ds), DOUTE)
    # cohérence : total = heures/semaine × semaines
    hk = ("total_h", "h_sem", "semaines")
    if all(k in res for k in hk) and res["total_h"][0] == res["h_sem"][0] * res["semaines"][0]:
        for k in hk:
            res[k] = (res[k][0], SURE)
    elif "h_sem" in res and "semaines" in res:
        # 3.28 (D-137, accord du 21/12/2026) : d'abord une autre combinaison cohérente parmi les nombres lus, puis, à
        # défaut, le total calculé (h/sem × semaines), à vérifier (orange)
        combos = [(tt, h, w) for tt in cands.get("total_h", []) for h in cands["h_sem"] for w in cands["semaines"]
                  if 1 <= h <= 40 and 1 <= w <= 52 and tt == h * w]
        lu = res["total_h"][0] if "total_h" in res else None
        if combos:                  # les valeurs lues en premier ne concordaient pas : une autre combinaison concorde
            c = DOUTE if len(set(combos)) > 1 else LU
            res["total_h"], res["h_sem"], res["semaines"] = ((combos[0][0], c), (combos[0][1], c), (combos[0][2], c))
            res["notes"].append(f"heures : combinaison cohérente retenue parmi les nombres lus "
                                f"({combos[0][0]} = {combos[0][1]} × {combos[0][2]})")
        else:
            h, w = res["h_sem"][0], res["semaines"][0]
            if lu is not None:
                res["notes"].append(f"heures incohérentes ({lu} ≠ {h} × {w}) : total retenu = {h} × {w} = {h * w}, "
                                    "à vérifier")
                res["h_sem"], res["semaines"] = (h, DOUTE), (w, DOUTE)    # on ne sait pas lequel est faux
            else:
                res["notes"].append(f"total des heures non lu : calculé {h} × {w} = {h * w}, à vérifier")
            res["total_h"] = (h * w, DOUTE)
    elif all(k in res for k in hk):
        res["notes"].append(f"heures incohérentes ({res['total_h'][0]} ≠ {res['h_sem'][0]} × "
                            f"{res['semaines'][0]})")
        for k in hk:
            res.pop(k)
    # date
    if "date" not in res:
        all_d = find_dates(text)
        ok = [d for d in all_d if valid_recent(d)]
        bad = [d for d in all_d if not valid_recent(d)]
        if ok:
            res["date"] = (max(ok), LU)
        if bad:
            res["notes"].append("date illisible ou impossible rejetée (" +
                                ", ".join(d.strftime("%d/%m/%Y") for d in bad) + ")")
    # année déduite de la date si absente
    if "annee" not in res and "date" in res:
        d = res["date"][0]
        y = d.year if d.month >= 7 else d.year - 1
        res["annee"] = (f"{y}-{y + 1}", DOUTE)
    return res
