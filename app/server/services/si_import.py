"""Import de l'extrait SI : lecture Excel/CSV, détection des champs, écarts entre imports, doublons, annulation.

Règles (MASTER_PROMPT § 7.2 et § 8, décisions D-021, D-022, D-026) :
- toutes les colonnes sont conservées (raw_json), y compris celles qui ne sont pas reconnues ;
- identité : matricule › N CNIE › N passeport › nom + prénom normalisés (première clé disponible des deux côtés) ;
- une CIN différente pour un même nom n'est jamais fusionnée : doublon probable à confirmer ;
- les enseignants absents du nouvel extrait restent actifs : signalés, jamais « sortis » (D-149, règle de l'utilisateur
  du 24/12/2026). « sorti » n'existe plus que pour les imports antérieurs à la 3.34.1.
"""
import csv
import datetime as dt
import hashlib
import io
import re
import unicodedata

from ocr_dossiers import extract as E

from ..db import dumps, loads, now_iso

# (champ, libellé affiché, motif sur le titre normalisé) — l'ordre compte : premier motif gagnant
FIELDS = [
    ("nom_ar", "Nom en arabe", r"^noms? (en )?arabe|^الاسم العائلي"),
    ("prenom_ar", "Prénom en arabe", r"^prenoms? (en )?arabe"),
    ("nom", "Nom", r"^noms?$|^nom de famille$"),
    ("prenom", "Prénom", r"^prenoms?$"),
    ("grade", "Grade", r"^grades?\b"),
    ("origine_public", "Originaire d'un établissement public (O-N)", r"originaire|etablissement public"),
    ("departement", "Département d'attache", r"departement"),
    ("pole", "Pôle", r"^poles?\b"),
    ("matricule", "Matricule", r"matricule|^identifiant\b|^id$"),
    ("cin", "N° CIN / CNIE", r"\bcnie\b|\bcin\b|carte (nationale|d'identite)"),
    ("passeport", "N° passeport", r"passeport"),
    ("rib", "RIB", r"\brib\b|\biban\b"),
    ("banque", "Banque", r"^banques?\b|nom de (la )?banque"),
    ("email", "E-mail", r"mail"),
    ("telephone", "Téléphone", r"\bgsm\b|telephone|^tel\b|portable"),
    ("etab", "Établissement d'origine", r"^etablissement|organisme d.?origine"),
    ("diplomes", "Diplômes", r"^diplomes?\b"),
    ("specialite", "Spécialité", r"^specialites?\b"),
    ("sexe", "Sexe", r"^sexe\b"),
    ("date_naissance", "Date de naissance", r"naissance"),
    ("adresse", "Adresse", r"^adresse"),
    ("n_somme", "N° de Somme", r"\bsomme\b"),
    ("n_cnss", "N° CNSS", r"\bcnss\b"),
    ("statut", "Statut (Vacataire / Permanent)", r"^status?$|^statut$"),
    ("date_recrutement", "Date de recrutement", r"recrutement"),
    ("matieres", "Matières enseignées", r"matiere"),
    ("handicap", "Handicap", r"handicap"),
]
FIELD_LABELS = {f: lab for f, lab, _ in FIELDS}
REQUIRED = ("nom", "prenom")
# données sensibles : masquées par défaut dans la grille, les partages et les exports partagés (D-021)
SENSITIVE = {"cin", "rib", "passeport", "handicap", "date_naissance", "adresse", "telephone", "n_cnss"}


class ImportErrorFR(ValueError):
    pass


# ----------------------------------------------------------------------- normalisation
def norm_header(h):
    t = unicodedata.normalize("NFD", str(h or "")).encode("ascii", "ignore").decode().lower()
    t = t.replace("’", "'")
    return re.sub(r"\s+", " ", t).strip()


def canon(v):
    """Valeur brute → texte stable (sert aux comparaisons entre imports)."""
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.strftime("%d/%m/%Y") if (v.hour, v.minute, v.second) == (0, 0, 0) else v.strftime("%d/%m/%Y %H:%M")
    if isinstance(v, dt.date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return re.sub(r"\s+", " ", str(v)).strip()


def norm_id(v):
    """CIN / passeport / matricule : majuscules, sans espaces ni ponctuation."""
    return re.sub(r"[^A-Z0-9]", "", canon(v).upper())


def name_key(nom, prenom):
    """Nom + prénom normalisés : accents, casse, ordre des mots et séparateurs ignorés."""
    return " ".join(sorted(E.ascii_tokens(f"{nom} {prenom}")))


ID_FIELDS = (("matricule", "matricule"), ("cin", "cin_si"), ("passeport", "passeport"))


def is_filler(v):
    """Valeur de remplissage (« XXXX », « 0000 », « 123456 »…) : ce n'est le numéro de personne (3.34.3, D-151)."""
    digits = re.sub(r"\D", "", v or "")
    return bool(v) and (not digits or set(digits) == {"0"} or v in ("12345", "123456", "1234567", "12345678")
                        or bool(re.fullmatch(r"X*(\d)\1{3,}X*", v)))


def close_names(a, b):
    """Deux clés de nom qui peuvent désigner la même personne : faute de frappe, espaces, nom ou prénom incomplet."""
    if a == b:
        return True
    wa, wb = set((a or "").split()), set((b or "").split())
    if not wa or not wb:
        return False
    from rapidfuzz import fuzz
    return (min(len(wa), len(wb)) >= 2 and (wa <= wb or wb <= wa)) or fuzz.ratio(a, b) >= 85 \
        or fuzz.ratio(a.replace(" ", ""), b.replace(" ", "")) >= 85


def shared_ids(items):
    """Numéros portés, dans le même fichier, par des personnes de noms différents : {(champ, numéro): [lignes]}.
    items : [{row, nom, prenom, ids}]. Un tel numéro n'identifie personne (3.34.3, D-151)."""
    groups = {}
    for x in items:
        for k, _col in ID_FIELDS:
            if x["ids"][k]:
                groups.setdefault((k, x["ids"][k]), []).append(x)
    return {key: g for key, g in groups.items()
            if any(not close_names(g[0]["ids"]["name_key"], x["ids"]["name_key"]) for x in g[1:])}


def is_permanent(statut):
    return "perman" in norm_header(statut)


# ----------------------------------------------------------------------- lecture
def _unique(headers):
    seen, out = {}, []
    for i, h in enumerate(headers):
        h = canon(h) or f"Colonne {i + 1}"
        if h in seen:
            seen[h] += 1
            h = f"{h} ({seen[h]})"
        else:
            seen[h] = 1
        out.append(h)
    return out


def _header_row(rows):
    """Ligne des titres : la première qui contient « nom » et « prénom », sinon la première bien remplie."""
    for i, r in enumerate(rows[:15]):
        hs = [norm_header(c) for c in r]
        if any(re.search(r"^noms?$", h) for h in hs) and any(re.search(r"^prenoms?$", h) for h in hs):
            return i
    for i, r in enumerate(rows[:15]):
        if sum(1 for c in r if canon(c)) >= 3:
            return i
    return 0


def read_table(filename, data: bytes, sheet=None):
    """Renvoie dict(sheet, sheets, headers, rows=[[texte…]], row_numbers)."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in ("xlsx", "xlsm"):
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise ImportErrorFR("Fichier Excel illisible. Enregistrez-le au format .xlsx puis réessayez.") from None
        names = wb.sheetnames
        ws = wb[sheet] if sheet in names else wb.worksheets[0]
        raw = [list(r) for r in ws.iter_rows(values_only=True)]
        sheet_name = ws.title
        wb.close()
    elif ext in ("csv", "txt"):
        names, sheet_name = [], None
        raw = _read_csv(data)
    elif ext == "xls":
        raise ImportErrorFR("Format .xls (ancien Excel) non pris en charge : ouvrez le fichier dans Excel et "
                            "enregistrez-le au format .xlsx (ou .csv).")
    else:
        raise ImportErrorFR("Format non reconnu : choisissez un fichier Excel (.xlsx) ou CSV (.csv).")
    if not raw:
        raise ImportErrorFR("Le fichier est vide.")
    h = _header_row(raw)
    width = max(len(r) for r in raw)
    headers = _unique((raw[h] + [None] * width)[:width])
    rows, numbers = [], []
    for i, r in enumerate(raw[h + 1:], start=h + 2):
        vals = [canon(v) for v in (list(r) + [None] * width)[:width]]
        if any(vals):
            rows.append(vals)
            numbers.append(i)
    return {"sheet": sheet_name, "sheets": names, "headers": headers, "rows": rows, "row_numbers": numbers}


def _decode(data: bytes) -> str:
    """Texte d'un CSV quel que soit l'enregistrement choisi dans Excel : CSV UTF-8, CSV (séparateur point-virgule)
    Windows-1252, Texte Unicode (UTF-16), CSV Macintosh… Ne lève jamais d'erreur de décodage."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", errors="replace")
    head = data[:4000]
    if head and head.count(b"\x00") > len(head) // 4:            # UTF-16 sans marque d'ordre
        return data.decode("utf-16-le" if head[1:2] == b"\x00" else "utf-16-be", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return _decode_mixed(data)


# séquence UTF-8 valide (2 à 4 octets)
_UTF8_SEQ = re.compile(rb"[\xc2-\xdf][\x80-\xbf]|\xe0[\xa0-\xbf][\x80-\xbf]|[\xe1-\xec\xee\xef][\x80-\xbf]{2}|"
                       rb"\xed[\x80-\x9f][\x80-\xbf]|\xf0[\x90-\xbf][\x80-\xbf]{2}|[\xf1-\xf3][\x80-\xbf]{3}|"
                       rb"\xf4[\x80-\x8f][\x80-\xbf]{2}")


def _decode_mixed(data: bytes) -> str:
    """Fichier qui mélange UTF-8 et Windows-1252 (constaté sur un extrait SI réel, 24/11/2026) : chaque séquence
    UTF-8 valide est lue en UTF-8, chaque autre octet en Windows-1252. Lecture fidèle des octets, sans « réparation »."""
    out, pos = [], 0
    for m in _UTF8_SEQ.finditer(data):
        out.append(data[pos:m.start()].decode("cp1252", errors="replace"))
        out.append(m.group().decode("utf-8"))
        pos = m.end()
    out.append(data[pos:].decode("cp1252", errors="replace"))
    return "".join(out)


def _read_csv(data: bytes):
    text = _decode(data).replace("\x00", "").replace("\ufeff", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")       # fins de ligne Windows, Mac, Linux
    first = next((ln for ln in text.split("\n") if ln.strip()), "")
    delim = max([";", ",", "\t", "|"], key=first.count)
    csv.field_size_limit(10_000_000)
    return [r for r in csv.reader(io.StringIO(text), delimiter=delim)]


# accents « abîmés » dans le texte lui-même (UTF-8 relu comme Windows-1252 par un autre logiciel), ex. « PÃ´le »
_MOJIBAKE = re.compile("[\u00c2-\u00f4][\u0080-\u00bf\u2018-\u203a\u20ac\u0152\u0153\u0160\u0161\u0178"
                       "\u017d\u017e\u0192\u02c6\u02dc\u2122]+")


def _cp1252_bytes(t: str) -> bytes:
    """Inverse de la lecture Windows-1252, y compris les 5 octets qu'elle ne définit pas (81, 8D, 8F, 90, 9D)."""
    return b"".join(ch.encode("cp1252") if ord(ch) > 0xFF or not 0x80 <= ord(ch) <= 0x9F else bytes([ord(ch)])
                    for ch in t)


def fix_mojibake(v: str) -> str:
    """Répare les accents, apostrophes, guillemets et l'arabe « abîmés » (UTF-8 relu en Windows-1252), y compris
    abîmés deux fois : « PÃ´le » → « Pôle », « dâ€™ » → « d’ », « ÙƒÙ„ÙŠØ© » → « كلية ».
    Appliquée seulement si l'utilisateur le demande (D-051)."""
    def rep(m):
        try:
            return _cp1252_bytes(m.group()).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return m.group()
    if not v:
        return v
    for _ in range(3):                                  # jusqu'à deux encodages abîmés successifs
        f = _MOJIBAKE.sub(rep, v)
        if f == v:
            break
        v = f
    return v


def encoding_issues(rows, limit=5):
    n, ex = 0, []
    for r in rows:
        for v in r:
            f = fix_mojibake(v)
            if f != v:
                n += 1
                if len(ex) < limit and [v, f] not in ex:
                    ex.append([v, f])
    return {"count": n, "examples": ex}


def _rows(d):
    """Lignes du brouillon, accents réparés si l'utilisateur l'a demandé."""
    if d.get("repair_encoding"):
        return [[fix_mojibake(v) for v in r] for r in d["rows"]]
    return d["rows"]


# ----------------------------------------------------------------------- correspondance
def header_signature(headers):
    return hashlib.sha256("\n".join(sorted(norm_header(h) for h in headers)).encode()).hexdigest()


def detect_mapping(headers, previous=None):
    """{titre: champ}. Reprend d'abord la correspondance mémorisée pour les titres inchangés."""
    mapping, used = {}, set()
    for h, f in (previous or {}).items():
        if h in headers and f and f not in used:
            mapping[h] = f
            used.add(f)
    for field, _lab, pat in FIELDS:
        if field in used:
            continue
        for h in headers:
            if h not in mapping and re.search(pat, norm_header(h)):
                mapping[h] = field
                used.add(field)
                break
    return mapping


def check_mapping(mapping):
    fields = [f for f in mapping.values() if f]
    missing = [FIELD_LABELS[f] for f in REQUIRED if f not in fields]
    if missing:
        raise ImportErrorFR("Colonnes obligatoires non associées : " + ", ".join(missing) + ".")
    dup = {f for f in fields if fields.count(f) > 1}
    if dup:
        raise ImportErrorFR("Un même champ est associé à plusieurs colonnes : " +
                            ", ".join(FIELD_LABELS.get(f, f) for f in dup) + ".")
    unknown = [f for f in fields if f not in FIELD_LABELS]
    if unknown:
        raise ImportErrorFR("Champ inconnu : " + ", ".join(unknown))


# ----------------------------------------------------------------------- brouillon
def create_draft(db, filename, data: bytes, sheet=None):
    try:
        tab = read_table(filename, data, sheet)
    except ImportErrorFR:
        raise
    except Exception as e:
        import logging
        logging.getLogger(__name__).exception("lecture de l'extrait SI")
        raise ImportErrorFR(f"Fichier illisible ({type(e).__name__}). Ouvrez-le dans Excel et enregistrez-le au format "
                            "« Classeur Excel (.xlsx) », puis réessayez.") from None
    cur = db.one("SELECT mapping_json FROM field_mapping WHERE is_current=1 ORDER BY id DESC LIMIT 1")
    mapping = detect_mapping(tab["headers"], loads(cur["mapping_json"]) if cur else None)
    with db.tx() as c:
        c.execute("INSERT INTO si_import(imported_at, filename, sha256, sheet, n_rows, state, headers_json, "
                  "draft_json) VALUES (?,?,?,?,?, 'brouillon', ?, ?)",
                  (now_iso(), filename, hashlib.sha256(data).hexdigest(), tab["sheet"], len(tab["rows"]),
                   dumps(tab["headers"]), dumps({"rows": tab["rows"], "row_numbers": tab["row_numbers"],
                                                 "mapping": mapping, "sheets": tab["sheets"]})))
        iid = c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
    return iid


def _draft(db, iid):
    imp = db.one("SELECT * FROM si_import WHERE id=?", (iid,))
    if not imp:
        raise ImportErrorFR("Import introuvable.")
    if imp["state"] != "brouillon":
        raise ImportErrorFR("Cet import a déjà été validé ou annulé.")
    return imp, loads(imp["headers_json"]), loads(imp["draft_json"])


def set_mapping(db, iid, mapping, repair_encoding=None):
    imp, headers, d = _draft(db, iid)
    mapping = {h: f for h, f in mapping.items() if h in headers and f}
    check_mapping(mapping)
    d["mapping"] = mapping
    if repair_encoding is not None:
        d["repair_encoding"] = bool(repair_encoding)
    with db.tx() as c:
        c.execute("UPDATE si_import SET draft_json=? WHERE id=?", (dumps(d), iid))


def draft_info(db, iid):
    imp = db.one("SELECT * FROM si_import WHERE id=?", (iid,))
    if not imp:
        raise ImportErrorFR("Import introuvable.")
    headers = loads(imp["headers_json"]) or []
    d = loads(imp["draft_json"]) or {}
    sample = [dict(zip(headers, r, strict=False)) for r in d.get("rows", [])[:3]]
    return {"id": iid, "state": imp["state"], "filename": imp["filename"], "sheet": imp["sheet"],
            "sheets": d.get("sheets", []), "n_rows": imp["n_rows"], "headers": headers,
            "mapping": d.get("mapping", {}), "sample": sample,
            "encoding_issues": encoding_issues(d.get("rows", [])), "repair_encoding": bool(d.get("repair_encoding")),
            "fields": [{"field": f, "label": lab} for f, lab, _ in FIELDS], "required": list(REQUIRED)}


# ----------------------------------------------------------------------- résolution (aperçu = validation)
def _compare_items(mapped, raw, mapping):
    """Éléments comparés entre deux imports : champs reconnus par leur champ, autres colonnes par leur titre."""
    out = {}
    for f, v in mapped.items():
        out["f:" + f] = v
    mapped_headers = set(mapping)
    for h, v in raw.items():
        if h not in mapped_headers:
            out["c:" + h] = v
    return out


def _label(key):
    return FIELD_LABELS.get(key[2:], key[2:]) if key.startswith("f:") else key[2:]


def _resolve(db, headers, rows, row_numbers, mapping, decisions=None):
    teachers = db.q("SELECT * FROM teacher WHERE status NOT IN ('fusionné','exclu','supprimé')")
    from .si_quality import load_exclusions, match_exclusion
    excl = load_exclusions(db)
    decisions = decisions or {}                  # 3.34 (D-148) : {ligne: enseignant choisi, ou 0 = autre personne}
    by_id = {t["id"]: t for t in teachers}
    by_value, by_name = {}, {}
    for t in teachers:
        for k, col in ID_FIELDS:
            if t[col] and not is_filler(t[col]):
                by_value.setdefault((k, t[col]), []).append(t)
        by_name.setdefault(t["name_key"], []).append(t)
    prev = db.one("SELECT id FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    prev_rec = {}
    if prev:
        for r in db.q("SELECT teacher_id, raw_json, mapped_json FROM si_record WHERE import_id=?", (prev["id"],)):
            prev_rec[r["teacher_id"]] = (loads(r["raw_json"]), loads(r["mapped_json"]))
    old_rec = {}                 # absent du dernier extrait : comparé à la dernière ligne connue (D-149)
    for r in db.q("SELECT r.teacher_id, r.raw_json, r.mapped_json, m.mapping_json FROM si_record r "
                  "JOIN (SELECT teacher_id, max(import_id) AS i FROM si_record GROUP BY teacher_id) x "
                  "ON x.teacher_id=r.teacher_id AND x.i=r.import_id "
                  "JOIN si_import s ON s.id=r.import_id LEFT JOIN field_mapping m ON m.id=s.mapping_id WHERE r.import_id<>?",
                  (prev["id"] if prev else 0,)):
        old_rec[r["teacher_id"]] = (loads(r["raw_json"]), loads(r["mapped_json"]), loads(r["mapping_json"], {}) or {})
    prev_mapping = {}
    if prev:
        pm = db.one("SELECT m.mapping_json FROM si_import i JOIN field_mapping m ON m.id=i.mapping_id "
                    "WHERE i.id=?", (prev["id"],))
        prev_mapping = loads(pm["mapping_json"]) if pm else {}

    # lecture d'abord de tout le fichier : un numéro porté par plusieurs personnes n'identifie personne (D-151)
    items = []
    for vals, rn in zip(rows, row_numbers, strict=True):
        m = {f: v for h, v in zip(headers, vals, strict=True) if (f := mapping.get(h))}
        nom, prenom = m.get("nom", ""), m.get("prenom", "")
        items.append({"row": rn, "nom": nom, "prenom": prenom, "ids": {
            **{k: norm_id(m.get(k)) for k, _col in ID_FIELDS}, "name_key": name_key(nom, prenom)}})
    shared = shared_ids([x for x in items if x["nom"] or x["prenom"]])
    names_in_file = {x["ids"]["name_key"] for x in items}
    known_ids = {x["row"]: x["ids"] for x in items}

    def reliable(k, v):
        return bool(v) and not is_filler(v) and (k, v) not in shared

    def by_number(ids):
        """Profil désigné par un numéro. Nom tout autre : seulement si l'ancien nom et le nouveau ne sont pas ailleurs."""
        for k, _col in ID_FIELDS:
            cands = by_value.get((k, ids[k]), []) if ids[k] else []
            same = [t for t in cands if close_names(t["name_key"], ids["name_key"])]
            if same:
                return same[0], k
            if len(cands) == 1 and cands[0]["name_key"] not in names_in_file and ids["name_key"] not in by_name:
                return cands[0], k
        return None, None

    plan = {"rows": [], "absent": [], "duplicates": [], "skipped": [], "shared": [
        {"champ": FIELD_LABELS.get(k, k), "valeur": v if is_filler(v) else "•••" + v[-4:], "remplissage": is_filler(v),
         "personnes": [{"row": x["row"], "nom": x["nom"], "prenom": x["prenom"]} for x in g]}
        for (k, v), g in shared.items()], "shared_keys": list(shared)}
    seen_teacher = {}
    new_keys = {}            # identité des nouveaux de ce même fichier
    for vals, rn in zip(rows, row_numbers, strict=True):
        raw = dict(zip(headers, vals, strict=True))
        mapped = {f: raw.get(h, "") for h, f in mapping.items()}
        nom, prenom = mapped.get("nom", ""), mapped.get("prenom", "")
        ex = match_exclusion(excl, mapped, reliable) if excl else None
        if ex:                                   # exclue définitivement par l'utilisateur (D-067)
            d = ex["created_at"]
            plan["skipped"].append({"row": rn, "excluded": True, "reason": f"« {nom} {prenom} » exclue définitivement "
                                    f"le {d[8:10]}/{d[5:7]}/{d[:4]} ({ex['reason']})"})
            continue
        if not (nom or prenom):
            plan["skipped"].append({"row": rn, "reason": "nom et prénom vides"})
            continue
        ids = {k: v if k == "name_key" or reliable(k, v) else "" for k, v in known_ids[rn].items()}
        t, kind = None, None
        choice = decisions.get(str(rn))
        if choice and choice in by_id:
            t, kind = by_id[choice], "choix"
        else:
            t, kind = by_number(ids)
        if t is not None and kind != "choix" and t["id"] in seen_teacher and not close_names(
                seen_teacher[t["id"]][1], ids["name_key"]):
            t, kind = None, None                 # profil déjà pris par une autre personne du fichier
        if t is None:
            for cand in by_name.get(ids["name_key"], []):
                conflict = [k for k, col in (("cin", "cin_si"), ("matricule", "matricule"), ("passeport", "passeport"))
                            if ids[k] and cand[col] and cand[col] != ids[k] and not is_filler(cand[col])]
                if conflict and choice == 0:                  # « deux personnes » : déjà tranché
                    continue
                if conflict:
                    plan["duplicates"].append({"reason": "même nom, CIN différente" if "cin" in conflict
                                               else "même nom, identifiant différent", "row": rn,
                                               "teacher_a": cand["id"], "nom": nom, "prenom": prenom,
                                               "details": {"ancien": cand["cin_si"] or cand["matricule"]
                                                           or cand["passeport"], "nouveau": ids["cin"]
                                                           or ids["matricule"] or ids["passeport"]}})
                    continue
                t, kind = cand, "nom"
                break
        # même identité deux fois dans le fichier
        key = t["id"] if t else next((ids[k] and f"{k}:{ids[k]}" for k in ("matricule", "cin", "passeport")
                                      if ids[k]), None) or f"nom:{ids['name_key']}"
        first = seen_teacher.get(key) if t else new_keys.get(key)
        if first:                                # noms identiques ou très proches : rien à confirmer (D-151)
            plan["skipped"].append({"row": rn, "reason": f"« {nom} {prenom} » : même personne que la ligne {first[0]}"})
            continue
        (seen_teacher if t else new_keys)[key] = (rn, ids["name_key"])
        # après l'examen des lignes en double : une ligne écartée comme « même personne » n'appelle aucune décision (D-153)
        if t is not None and kind in ("cin", "matricule", "passeport") and not close_names(t["name_key"], ids["name_key"]) \
                and not set(ids["name_key"].split()) & set((t["name_key"] or "").split()):
            plan["duplicates"].append({"reason": f"même {'CIN' if kind == 'cin' else kind}, noms différents",
                                       "row": rn, "teacher_a": t["id"], "nom": nom, "prenom": prenom,
                                       "details": {"ancien": f"{t['nom']} {t['prenom']}", "nouveau": f"{nom} {prenom}"}})
        entry = {"row": rn, "raw": raw, "mapped": mapped, "ids": ids, "teacher": t, "match": kind,
                 "nom": nom, "prenom": prenom}
        if t is None:
            entry["kind"] = "nouveau"
        elif t["status"] == "sorti":
            entry["kind"] = "réintégré"
        else:
            old, old_map = prev_rec.get(t["id"]), prev_mapping
            if old is None and t["id"] in old_rec:
                *old, old_map = old_rec[t["id"]]
            if old is None:
                entry["kind"], entry["changes"] = "modifié", []
            else:
                a = _compare_items(old[1], old[0], old_map)
                b = _compare_items(mapped, raw, mapping)
                ch = [(_label(k), a.get(k, ""), b.get(k, "")) for k in sorted(set(a) | set(b))
                      if (a.get(k, "") or "") != (b.get(k, "") or "")]
                entry["kind"], entry["changes"] = ("modifié", ch) if ch else ("inchangé", [])
        plan["rows"].append(entry)
    matched = {e["teacher"]["id"] for e in plan["rows"] if e["teacher"]}
    plan["absent"] = [t for t in teachers if t["status"] == "actif" and t["id"] not in matched
                      and t.get("origin") != "manuel"]       # signalés seulement : aucun profil ne sort (D-149)
    from . import si_extract
    plan["questions"] = si_extract.questions(plan["rows"], teachers, decisions)
    return plan


def preview(db, iid):
    imp, headers, d = _draft(db, iid)
    check_mapping(d["mapping"])
    plan = _resolve(db, headers, _rows(d), d["row_numbers"], d["mapping"], d.get("decisions"))
    from . import si_extract
    n_actifs = db.val("SELECT count(*) FROM teacher WHERE status='actif' AND COALESCE(origin,'')<>'manuel'") or 0
    first = not db.one("SELECT id FROM si_import WHERE state='validé'")

    def brief(e):
        return {"row": e["row"], "nom": e["nom"], "prenom": e["prenom"],
                "departement": e["mapped"].get("departement", ""), "changes": [
                    {"field": f, "old": o, "new": n} for f, o, n in e.get("changes", [])]}
    rows = plan["rows"]
    from .si_quality import STRONG, TESTLIKE, reasons
    suspects = [{"row": e["row"], "nom": e["nom"], "prenom": e["prenom"], "raisons": [t for g, t in reasons(e["mapped"])
                                                                                    if g in (STRONG, TESTLIKE)]}
                for e in rows if e["kind"] in ("nouveau", "réintégré")]
    suspects = [x for x in suspects if x["raisons"]]
    return {
        "first_import": first,
        "questions": si_extract.ask(db, plan["questions"]),
        # extrait incomplet probable (filtre oublié dans le SI) : confirmation demandée
        "alerte_absents": len(plan["absent"]) > max(10, 0.15 * n_actifs), "n_actifs": n_actifs,
        "reliés": [{"nom": e["nom"], "prenom": e["prenom"], "profil": f"{e['teacher']['nom']} {e['teacher']['prenom']}"}
                   for e in rows if e["teacher"] and e["teacher"].get("origin") == "manuel"],
        "suspectes": suspects[:500], "n_exclues": sum(1 for x in plan["skipped"] if x.get("excluded")),
        "counts": {"nouveaux": sum(e["kind"] == "nouveau" for e in rows),
                   "réintégrés": sum(e["kind"] == "réintégré" for e in rows),
                   "modifiés": sum(e["kind"] == "modifié" for e in rows),
                   "inchangés": sum(e["kind"] == "inchangé" for e in rows),
                   "absents": len(plan["absent"]), "doublons": len(plan["duplicates"]),
                   "ignorées": len(plan["skipped"]), "suspectes": len(suspects)},
        "nouveaux": [brief(e) for e in rows if e["kind"] in ("nouveau", "réintégré")][:500],
        "modifiés": [brief(e) for e in rows if e["kind"] == "modifié"][:500],
        "absents": [{"id": t["id"], "nom": t["nom"], "prenom": t["prenom"], "departement": t["departement"]}
                    for t in plan["absent"]][:500],
        "doublons": plan["duplicates"][:500],
        "ignorées": plan["skipped"][:500],
        "partagés": plan["shared"][:200],
    }


def _teacher_fields(e, import_id, pole_map):
    m, ids = e["mapped"], e["ids"]
    dep = m.get("departement", "")
    pole = m.get("pole") or pole_map.get(dep, "")
    kind = next((k for k in ("matricule", "cin", "passeport") if ids[k]), "nom")
    return {"identity_kind": kind, "nom": e["nom"], "prenom": e["prenom"], "name_key": ids["name_key"],
            "departement": dep, "pole": pole, "statut_si": m.get("statut", ""), "grade_si": m.get("grade", ""),
            "status": "actif", "last_seen_import_id": import_id, "exited_import_id": None,
            "cin_si": ids["cin"] or None, "passeport": ids["passeport"] or None,
            "matricule": ids["matricule"] or None}


def commit(db, iid):
    imp, headers, d = _draft(db, iid)
    mapping = d["mapping"]
    check_mapping(mapping)
    plan = _resolve(db, headers, _rows(d), d["row_numbers"], mapping, d.get("decisions"))
    from . import si_extract
    # question restée sans réponse : les deux fiches existent, à confirmer dans « Doublons probables »
    known = {(x["row"], x.get("teacher_a")) for x in plan["duplicates"]}
    cols = dict(ID_FIELDS)
    shared = {(cols[k], v) for k, v in plan["shared_keys"]}
    plan["duplicates"] += [{"reason": "nom très proche", "row": e["row"], "teacher_a": t["id"], "nom": e["nom"],
                            "prenom": e["prenom"], "details": {"ancien": f"{t['nom']} {t['prenom']}",
                                                               "nouveau": f"{e['nom']} {e['prenom']}"}}
                           for e, cands in plan["questions"] for t in cands if (e["row"], t["id"]) not in known]
    twins = si_extract.manual_twins(db, plan["rows"])
    linked = [{"teacher_id": e["teacher"]["id"], "ancien": f"{e['teacher']['nom']} {e['teacher']['prenom']}".strip()}
              for e in plan["rows"] if e["teacher"] and (e["match"] == "choix" or e["teacher"].get("origin") == "manuel")]
    pole_map = db.get_setting("pole_map", {}) or {}
    ts = now_iso()
    undo = {"updated": [], "created": []}
    with db.tx() as c:
        # correspondance versionnée
        cur = c.execute("SELECT id, mapping_json, version FROM field_mapping WHERE is_current=1 "
                        "ORDER BY id DESC LIMIT 1").fetchone()
        if cur and loads(cur["mapping_json"]) == mapping:
            mid = cur["id"]
        else:
            c.execute("UPDATE field_mapping SET is_current=0")
            c.execute("INSERT INTO field_mapping(version, created_at, header_signature, mapping_json, is_current) "
                      "VALUES (?,?,?,?,1)", ((cur["version"] + 1) if cur else 1, ts, header_signature(headers),
                                             dumps(mapping)))
            mid = c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
        counts = {"nouveau": 0, "modifié": 0, "inchangé": 0, "réintégré": 0}
        for e in plan["rows"]:
            f = _teacher_fields(e, iid, pole_map)
            t = e["teacher"]
            if t is None:
                cols = list(f) + ["first_import_id", "created_at", "updated_at"]
                c.execute(f"INSERT INTO teacher({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                          [f[k] for k in f] + [iid, ts, ts])
                tid = c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
                undo["created"].append(tid)
                c.execute("INSERT INTO si_change(import_id, teacher_id, kind) VALUES (?,?, 'nouveau')", (iid, tid))
            else:
                tid = t["id"]
                undo["updated"].append(dict(t))
                for k in ("cin_si", "passeport", "matricule"):       # un identifiant n'est jamais effacé, sauf s'il
                    if f[k] is None and not is_filler(t[k]) and (k, t[k]) not in shared:   # n'est à personne (D-151)
                        f[k] = t[k]
                if t.get("name_manual"):                              # nom / prénom saisis à la main (3.5) : gardés
                    f.pop("nom")
                    f.pop("prenom")
                f["origin"] = None                                    # profil ajouté à la main : devient celui du SI
                c.execute("UPDATE teacher SET " + ", ".join(f"{k}=?" for k in f) + ", updated_at=? WHERE id=?",
                          [f[k] for k in f] + [ts, tid])
                if e["kind"] == "réintégré":
                    c.execute("INSERT INTO si_change(import_id, teacher_id, kind) VALUES (?,?, 'réintégré')",
                              (iid, tid))
                for field, old, new in e.get("changes", []):
                    c.execute("INSERT INTO si_change(import_id, teacher_id, kind, field, old_value, new_value) "
                              "VALUES (?,?, 'modifié', ?,?,?)", (iid, tid, field, old, new))
            counts[e["kind"]] += 1
            c.execute("INSERT INTO si_record(import_id, teacher_id, row_number, raw_json, mapped_json) "
                      "VALUES (?,?,?,?,?)", (iid, tid, e["row"], dumps(e["raw"]), dumps(e["mapped"])))
        for t in plan["absent"]:                 # noté pour le compte rendu ; le profil n'est pas touché (D-149)
            c.execute("INSERT INTO si_change(import_id, teacher_id, kind) VALUES (?,?, 'absent')", (iid, t["id"]))
        created = undo["created"]
        for dup in plan["duplicates"]:
            c.execute("INSERT INTO duplicate_candidate(import_id, teacher_a, reason, details_json) VALUES (?,?,?,?)",
                      (iid, dup.get("teacher_a"), dup["reason"], dumps(dup)))
        for a, b in twins:
            c.execute("INSERT INTO duplicate_candidate(import_id, teacher_a, teacher_b, reason, details_json) "
                      "VALUES (?,?,?,?,?)", (iid, a["id"], b["id"], "profil créé à la main, nom très proche",
                                             dumps({"details": {"à la main": f"{a['nom']} {a['prenom']}",
                                                                "dans le SI": f"{b['nom']} {b['prenom']}"}})))
        c.execute("UPDATE si_import SET state='validé', committed_at=?, mapping_id=?, n_new=?, n_modified=?, "
                  "n_exited=?, n_unchanged=?, undo_json=?, draft_json=NULL WHERE id=?",
                  (ts, mid, counts["nouveau"] + counts["réintégré"], counts["modifié"], len(plan["absent"]),
                   counts["inchangé"], dumps(undo), iid))
    # rattache aux doublons les nouvelles fiches créées (« même nom, CIN différente »)
    if created:
        with db.tx() as c:
            for dup in c.execute("SELECT id, details_json FROM duplicate_candidate WHERE import_id=?", (iid,)).fetchall():
                det = loads(dup["details_json"])
                r = c.execute("SELECT teacher_id FROM si_record WHERE import_id=? AND row_number=?",
                              (iid, det.get("row"))).fetchone()
                if r:
                    c.execute("UPDATE duplicate_candidate SET teacher_b=? WHERE id=?", (r["teacher_id"], dup["id"]))
    from .ocr_queue import _snapshot
    _snapshot(db, "Import SI")
    return dict(db.one("SELECT * FROM si_import WHERE id=?", (iid,)), linked=linked,
                shared=plan["shared"], skipped=[{"row": x["row"], "reason": x["reason"]} for x in plan["skipped"]])


def pending_duplicates(db):
    """Doublons à confirmer, triés par ce qu'il y a à faire (3.34.3, D-151) :
    « fusion » (deux fiches), « renommé » (une fiche passée d'un nom à un tout autre), « écarté » (ligne du dernier import
    non importée alors que la personne n'a aucune fiche). Les autres lignes n'appellent aucune décision."""
    last = db.val("SELECT max(id) FROM si_import WHERE state='validé'")
    keys = {t["name_key"] for t in db.q("SELECT name_key FROM teacher WHERE status<>'fusionné'")}
    out, seen = [], set()
    for r in db.q("SELECT d.*, a.nom AS a_nom, a.prenom AS a_prenom, b.nom AS b_nom, b.prenom AS b_prenom "
                  "FROM duplicate_candidate d LEFT JOIN teacher a ON a.id=d.teacher_a "
                  "LEFT JOIN teacher b ON b.id=d.teacher_b ORDER BY d.state='à confirmer' DESC, d.id DESC"):
        det = loads(r.pop("details_json"), {}) or {}
        r["details"] = det.get("details")
        a, b = r["teacher_a"], r["teacher_b"]
        if r["state"] != "à confirmer" or (a and b and a != b):
            r["todo"] = "fusion"
        elif a and a == b:
            r["todo"] = "renommé"
        else:
            r["nom"], r["prenom"] = det.get("nom", ""), det.get("prenom", "")
            k = name_key(r["nom"], r["prenom"])
            if r["import_id"] != last or not k or k in keys or k in seen \
                    or close_names(k, name_key(r["a_nom"], r["a_prenom"])):
                continue
            seen.add(k)
            r["todo"] = "écarté"
        out.append(r)
    return out


def exited(db):
    """Profils marqués « sortis » par un import antérieur à la 3.34.1."""
    return db.q("SELECT id, nom, prenom, departement FROM teacher WHERE status='sorti' AND merged_into IS NULL "
                "ORDER BY nom, prenom")


def reactivate(db, ids):
    """Remet actifs des profils « sortis » (D-149). Renvoie leur nombre."""
    ok = [t["id"] for t in exited(db) if t["id"] in set(ids)]
    with db.tx() as c:
        for tid in ok:
            c.execute("UPDATE teacher SET status='actif', exited_import_id=NULL, updated_at=? WHERE id=?", (now_iso(), tid))
    return ok


def set_decisions(db, iid, decisions):
    """3.34 : « même personne » (identifiant du profil) ou « deux personnes » (0) pour les lignes au nom proche."""
    _imp, _h, d = _draft(db, iid)
    ids = {t["id"] for t in db.q("SELECT id FROM teacher WHERE status IN ('actif','sorti')")}
    if any(v and v not in ids for v in decisions.values()):
        raise ImportErrorFR("Profil introuvable : rouvrez l'aperçu de l'import.")
    chosen = [v for v in decisions.values() if v]
    if len(chosen) != len(set(chosen)):
        raise ImportErrorFR("Le même profil est choisi pour deux personnes de l'extrait.")
    d["decisions"] = {str(k): v for k, v in decisions.items()}
    with db.tx() as c:
        c.execute("UPDATE si_import SET draft_json=? WHERE id=?", (dumps(d), iid))


def cancel(db, iid):
    """Annule le dernier import validé tant qu'aucun traitement n'a été lancé dessus."""
    imp = db.one("SELECT * FROM si_import WHERE id=?", (iid,))
    if not imp:
        raise ImportErrorFR("Import introuvable.")
    if imp["state"] == "brouillon":
        with db.tx() as c:
            c.execute("UPDATE si_import SET state='annulé', cancelled_at=?, draft_json=NULL WHERE id=?",
                      (now_iso(), iid))
        return
    last = db.one("SELECT id FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    if imp["state"] != "validé" or not last or last["id"] != iid:
        raise ImportErrorFR("Seul le dernier import validé peut être annulé.")
    if imp["processing_started"]:
        raise ImportErrorFR("Un traitement OCR a déjà été lancé après cet import : il ne peut plus être annulé.")
    undo = loads(imp["undo_json"], {})
    created = undo.get("created", [])
    if created:
        q = ",".join("?" * len(created))
        if db.val(f"SELECT count(*) FROM document_link WHERE teacher_id IN ({q})", created):
            raise ImportErrorFR("Des pièces ont déjà été rattachées aux nouveaux enseignants de cet import : "
                                "annulation impossible.")
        if db.val(f"SELECT count(*) FROM relance WHERE teacher_id IN ({q})", created):
            raise ImportErrorFR("Des relances ont déjà été faites aux nouveaux enseignants de cet import : "
                                "annulation impossible.")
    with db.tx() as c:
        for t in undo.get("updated", []):
            cols = [k for k in t if k != "id"]
            c.execute("UPDATE teacher SET " + ", ".join(f"{k}=?" for k in cols) + " WHERE id=?",
                      [t[k] for k in cols] + [t["id"]])
        c.execute("DELETE FROM si_record WHERE import_id=?", (iid,))
        c.execute("DELETE FROM si_change WHERE import_id=?", (iid,))
        c.execute("DELETE FROM duplicate_candidate WHERE import_id=?", (iid,))
        if created:
            q = ",".join("?" * len(created))
            c.execute(f"DELETE FROM teacher WHERE id IN ({q})", created)
        c.execute("UPDATE si_import SET state='annulé', cancelled_at=? WHERE id=?", (now_iso(), iid))


def history(db):
    return db.q("SELECT id, imported_at, committed_at, cancelled_at, filename, n_rows, n_new, n_modified, "
                "n_exited, n_unchanged, state, processing_started FROM si_import "
                "WHERE state != 'brouillon' ORDER BY id DESC")


def decide_duplicate(db, did, state):
    if state not in ("même personne", "personnes différentes", "à confirmer"):
        raise ImportErrorFR("Décision inconnue.")
    with db.tx() as c:
        c.execute("UPDATE duplicate_candidate SET state=?, decided_at=? WHERE id=?", (state, now_iso(), did))
