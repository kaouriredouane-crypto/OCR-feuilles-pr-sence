"""Orchestration : sources -> lecture (parallèle + cache) -> agrégation par enseignant."""
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import re
import zipfile

from . import config as C
from . import extract as E

SURE, LU, DOUTE = E.SURE, E.LU, E.DOUTE
SUPPORTED = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp", ".docx"}


# ======================================================================= sources
class Source:
    """Un dossier ou un ZIP (téléchargement OneDrive). Liste les fichiers et lit leur contenu."""

    def __init__(self, path):
        self.path = path
        self.is_zip = path.lower().endswith(".zip")
        self.files = []        # (chemin relatif affiché, clé interne)
        self.ignored = []
        if self.is_zip:
            self.zf = zipfile.ZipFile(path)
            for info in self.zf.infolist():
                if info.is_dir():
                    continue
                name = info.filename
                if not (info.flag_bits & 0x800):          # nom non UTF-8 : réparer l'encodage
                    try:
                        name = name.encode("cp437").decode("utf-8")
                    except Exception:
                        try:
                            name = name.encode("cp437").decode("cp850")
                        except Exception:
                            pass
                self._add(name, info.filename)
        else:
            for root, _, fs in os.walk(path):
                for f in fs:
                    full = os.path.join(root, f)
                    self._add(os.path.relpath(full, path), full)

    def _add(self, name, key):
        base = os.path.basename(name)
        if base.startswith(("~$", ".")) or "__MACOSX" in name:
            return
        if os.path.splitext(name)[1].lower() in SUPPORTED:
            self.files.append((name.replace("\\", "/"), key))
        else:
            self.ignored.append(name.replace("\\", "/"))

    def read(self, key):
        if self.is_zip:
            return self.zf.read(key)
        with open(key, "rb") as fh:
            return fh.read()


# ======================================================================= noms
def tokens(s):
    return [t for t in E.ascii_tokens(s) if len(t) >= 2]


def _tok_match(a, b):
    if a == b:
        return True
    if len(a) >= 5 and len(b) >= 5:
        from rapidfuzz.fuzz import ratio
        return ratio(a, b) >= 88
    return False


def _distinct(name_toks, ftoks):
    """3.41.1 (D-165, anomalie signalée le 30/12/2026) : chaque mot du nom et du prénom doit retrouver un mot DIFFÉRENT du
    nom de fichier. Un profil « Yassine Yassine » (même mot en nom et en prénom) était rattaché à tous les fichiers qui
    contiennent « Yassine » une seule fois, ceux d'autres enseignants compris."""
    used = set()
    opts = sorted(([i for i, f in enumerate(ftoks) if _tok_match(t, f)] for t in name_toks), key=len)
    for o in opts:
        free = [i for i in o if i not in used]
        if not free:
            return False
        used.add(free[0])
    return True


def match_files(teachers, files):
    """Associe chaque fichier aux enseignants. Renvoie (par_enseignant, possibles, non_attribues)."""
    by_t = {i: [] for i in range(len(teachers))}
    possible = {i: [] for i in range(len(teachers))}
    used = set()
    for name, key in files:
        ftoks = tokens(name)                      # nom du fichier + dossiers parents
        if not ftoks:
            continue
        for i, (nom, prenom) in enumerate(teachers):
            nt, pt = tokens(nom), tokens(prenom)
            if not nt:
                continue
            n_ok = all(any(_tok_match(t, f) for f in ftoks) for t in nt)
            p_ok = all(any(_tok_match(t, f) for f in ftoks) for t in pt) if pt else True
            if n_ok and p_ok and not _distinct(nt + pt, ftoks):
                p_ok = False                      # 3.41.1 (D-165) : « Yassine Yassine » ne prend pas tout « Yassine »
            if n_ok and p_ok:
                by_t[i].append((name, key))
                used.add(key)
            elif n_ok:
                possible[i].append(name)
    unassigned = [n for n, k in files if k not in used]
    return by_t, possible, unassigned


# ======================================================================= lecture
def cache_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache")
    d = os.path.join(base, "ControleDossiers", "cache")
    os.makedirs(d, exist_ok=True)
    return d


def _cache_key(data):
    return hashlib.sha1(data + C.CACHE_VERSION.encode()).hexdigest()


_WORKER_READY = False


def _needs_sig(pages):
    """Fichier lu avec une version précédente et concerné par la détection des signatures ou du RIB :
    on le relit (les autres fichiers restent en cache)."""
    from .reader import CARD_VERSION, CHEQUE_VERSION, SIG_VERSION, RIB_VERSION, _has_sig_hint, card_front_without_number
    from .rib import has_hint, is_cheque
    return any((p.get("sigv") != SIG_VERSION and _has_sig_hint(p.get("text", ""))) or
               (p.get("method") == "ocr" and p.get("ribv") != RIB_VERSION and has_hint(p.get("text", ""))) or
               (p.get("method") == "ocr" and p.get("cardv") != CARD_VERSION       # 3.40.3 (D-162) : n° du recto
                and card_front_without_number(p.get("text", ""))) or
               (p.get("method") == "ocr" and p.get("chequev") != CHEQUE_VERSION and is_cheque(p.get("text", "")))
               for p in pages)


def text_layer_stale(pages, name, data):
    """3.13 (D-121) : pages « texte du PDF » lues avant la règle de la couche invisible. Le PDF est rouvert (sans OCR,
    rapide) : si une de ces pages n'a qu'une couche invisible (lecture d'un copieur), True → le fichier est relu ;
    sinon les pages sont marquées à jour (txtv) et False (l'appelant peut réenregistrer le cache)."""
    from .reader import TEXT_VERSION, invisible_layer
    old = [p for p in pages if isinstance(p, dict) and p.get("method") == "texte" and p.get("txtv") != TEXT_VERSION]
    if not old:
        return False
    if name.lower().endswith(".pdf"):
        try:
            import fitz
            doc = fitz.open(stream=data, filetype="pdf")
            if any(invisible_layer(doc[p["page"] - 1]) for p in old if 0 < p.get("page", 0) <= len(doc)):
                return True
        except Exception:
            return True
    for p in old:
        p["txtv"] = TEXT_VERSION
    return False


def light_stale(pages, name, data):
    """3.36 (D-154) : pages lues par l'OCR avant la correction de l'éclairage. L'image est regardée en petit (sans OCR) :
    True si une page a une ombre → le fichier est relu ; sinon les pages sont marquées à jour (lightv) et False.
    La confiance de l'OCR ne suffit pas : une page à moitié dans l'ombre est lue à moitié, avec 95 % de confiance."""
    from .reader import LIGHT_VERSION, shaded
    old = [p for p in pages if isinstance(p, dict) and p.get("method") == "ocr" and p.get("lightv") != LIGHT_VERSION]
    if not old:
        return False
    try:
        if shaded(name, data, [p.get("page") or 0 for p in old]):
            return True
    except Exception:
        pass                                   # image illisible ici : on garde la lecture existante
    for p in old:
        p["lightv"] = LIGHT_VERSION
    return False


def qual_stale(pages):
    """3.40 (D-158) : pages lues par l'OCR avant la relecture des lectures faibles. Une page de confiance faible
    (reader.weak) → True : le fichier est relu une fois, nettoyé ; sinon les pages sont marquées à jour (qualv) et
    False. Rien à rouvrir : la confiance enregistrée suffit."""
    from .reader import QUAL_VERSION, weak
    old = [p for p in pages if isinstance(p, dict) and p.get("method") == "ocr" and p.get("qualv") != QUAL_VERSION]
    if any(weak(p.get("conf", 0)) for p in old):
        return True
    for p in old:
        p["qualv"] = QUAL_VERSION
    return False


def _worker_init(tessdata):
    from . import reader
    reader.set_tessdata(tessdata)


def _read_job(name, data):
    from . import reader
    pages = reader.read_file(name, data) or []
    out = []
    for p in pages:
        if p.get("method") == "ocr":
            try:
                p["zones"] = reader.extract_zones(p)
            except Exception:
                p["zones"] = {}
        out.append({k: v for k, v in p.items() if k not in ("image", "lines")})
    return out


def read_all(source, keys_names, tessdata, progress=None, workers=None):
    """Lit tous les fichiers demandés (avec cache). Renvoie {clé: pages | {'erreur':...}}."""
    cdir = cache_dir()
    results, todo = {}, []
    for name, key in keys_names:
        try:
            data = source.read(key)
        except Exception as e:
            results[key] = {"erreur": f"lecture impossible ({e})"}
            continue
        ck = _cache_key(data)
        cpath = os.path.join(cdir, ck + ".json")
        if os.path.exists(cpath):
            try:
                with open(cpath, encoding="utf-8") as fh:
                    cached = json.load(fh)
                if not (_needs_sig(cached) or text_layer_stale(cached, name, data) or light_stale(cached, name, data)
                        or qual_stale(cached)):
                    results[key] = cached
                    continue
            except Exception:
                pass
        todo.append((name, key, data, cpath))
    total = len(keys_names)
    done = total - len(todo)
    if progress:
        progress(done, total, f"{done} fichier(s) déjà lus (cache), {len(todo)} à lire…")
    if not todo:
        return results
    workers = workers or max(1, min(4, (os.cpu_count() or 2) - 1))
    with cf.ProcessPoolExecutor(max_workers=workers, initializer=_worker_init,
                                initargs=(tessdata,)) as ex:
        futs = {ex.submit(_read_job, n, d): (n, k, cp) for n, k, d, cp in todo}
        for fut in cf.as_completed(futs):
            n, k, cp = futs[fut]
            try:
                pages = fut.result()
                results[k] = pages
                with open(cp, "w", encoding="utf-8") as fh:
                    json.dump(pages, fh, ensure_ascii=False)
            except Exception as e:
                results[k] = {"erreur": f"fichier illisible ({type(e).__name__})"}
            done += 1
            if progress:
                progress(done, total, f"Lu : {n}")
    return results


# ======================================================================= agrégation
PRIO = {"AUTORISATION": 6, "ATT_TRAVAIL": 5, "ATT_ORDRE": 5, "CIN": 4, "CV": 3, "DIPLOME": 2,
        "ATT_RETRAITE": 1, "ATT_DEMISSION": 1, "AUTRE": 0, "ENGAGEMENT": 1, "CONTRAT": 4, "RIB": 0}


class Cand:
    def __init__(self, value, conf, typ, date, src):
        self.value, self.conf, self.typ, self.date, self.src = value, conf, typ, date, src

    def key(self):
        return (PRIO.get(self.typ, 0), self.date or dt.date(1900, 1, 1), self.conf)


def _base_conf(page):
    if page.get("method") == "texte":
        return SURE
    return LU if page.get("conf", 0) >= 60 else DOUTE


def _same(a, b):
    return E.norm(str(a)).replace(" ", "") == E.norm(str(b)).replace(" ", "")


def choose(cands, label, notes):
    """Meilleur candidat ; confirmé (100 %) si un autre fichier donne la même valeur."""
    cands = [c for c in cands if c.value not in (None, "")]
    if not cands:
        return None, 0.0
    cands.sort(key=lambda c: c.key(), reverse=True)
    best = cands[0]
    conf = best.conf
    others = [c for c in cands[1:] if c.src != best.src]
    if any(_same(c.value, best.value) for c in others):
        conf = SURE
    conflicts = [c for c in others if not _same(c.value, best.value) and PRIO.get(c.typ, 0) >= 2
                 and not (E.norm(str(c.value)) in E.norm(str(best.value)))]
    if conflicts:
        c = conflicts[0]
        notes.append(f"{label} : « {best.value} » ({C.DOC_LABEL[best.typ]}) retenu, "
                     f"« {c.value} » dans {C.DOC_LABEL[c.typ]}")
    return best.value, conf


def page_date(text):
    ds = [d for d in E.find_dates(text) if E.valid_recent(d)]
    return max(ds) if ds else None


LEGAL_KW = [r"\blegalisation\b", r"signature appos", r"en notre presence", r"par delegation",
            r"certifi\w* (conforme|la signature|materiellement)", r"annexe administrative",
            r"conseil (d'arrondissement|communal)", r"bureau (de legalisation|d'etat civil)",
            r"بتفويض", r"مصادق", r"تصحيح الامضاء", r"الملحقه الاداريه", r"مقاطعه", r"المجلس الجماعي"]


def _legal_text(text):
    t = re.sub(r"\s+", " ", E.norm(text))
    return [k for k in LEGAL_KW if E.rx(k).search(t)]


def _file_contract(pages):
    """Évalue un exemplaire de contrat (pages d'un même fichier) : (signature, légalisation, lieu)."""
    vpages = [p for p in pages if any(z["role"] == "vacataire" for z in p.get("sig") or [])]
    if not vpages:
        gen = [z for p in pages for z in p.get("sig") or [] if z["role"] == "generique"]
        if len(gen) >= 2 and all(z["verdict"] == "signe" for z in gen):
            return "signe", "aucun", pages[-1], []
        return None, "aucun", pages[-1] if pages else None, []

    # page du bloc final de signatures : celle avec une ligne de signature / deux colonnes, la plus loin
    def rank(p):
        zs = p.get("sig") or []
        return (any(z.get("ligne") for z in zs if z["role"] == "vacataire"), len(zs) >= 2, p["page"])
    sp = max(vpages, key=rank)
    z = next(z for z in sp["sig"] if z["role"] == "vacataire")
    kws = _legal_text(sp["text"])
    if not kws:                                     # cachet parfois lu sur une autre page du contrat
        for p in pages:
            kws = kws or _legal_text(p["text"])
    stamp = z.get("tampon", "aucun")
    if kws and stamp in ("fort", "faible"):
        legal = "legalise"
    elif kws or stamp == "fort":
        legal = "douteux"
    else:
        legal = "absent"
    return z["verdict"], legal, sp, kws


def contract_status(cpages, nom, notes):
    """Colonne J : le contrat n'est valide que s'il est SIGNÉ par le vacataire ET que la signature est LÉGALISÉE."""
    if not cpages:
        return "Non", None, None
    by_file = {}
    for p in cpages:
        by_file.setdefault(p["file"], []).append(p)
    evals = []
    for f, pgs in by_file.items():
        sig, legal, sp, kws = _file_contract(sorted(pgs, key=lambda p: p["page"]))
        score = {"signe": 3, "douteux": 2, None: 1, "vide": 0}[sig] * 10 + \
            {"legalise": 3, "douteux": 2, "absent": 0}.get(legal, 0)
        evals.append((score, sig, legal, sp, f))
    evals.sort(key=lambda e: -e[0])
    _, sig, legal, sp, f = evals[0]                  # le meilleur exemplaire fait foi
    where = f"{os.path.basename(f)} p.{sp['page']}" if sp else os.path.basename(f)
    # le nom de l'enseignant doit figurer dans le contrat
    ctext = " ".join(tokens(" ".join(p["text"] for p in cpages)))
    if tokens(nom) and not all(any(_tok_match(t, c) for c in ctext.split()) for t in tokens(nom)):
        notes.append("Contrat : nom de l'enseignant non trouvé dans le texte (vérifier que c'est le bon contrat)")
    if sig == "vide":
        notes.insert(0, f"CONTRAT NON SIGNÉ PAR LE VACATAIRE ({where}) : contrat non valide")
        return "Non signé par le vacataire", "KO", sp
    if sig == "signe" and legal == "legalise":
        return "Oui – signé et légalisé", "OK", sp
    if sig == "signe" and legal == "absent":
        notes.insert(0, f"CONTRAT SIGNÉ MAIS SIGNATURE NON LÉGALISÉE ({where}) : contrat non valide")
        return "Signé – NON légalisé", "KO", sp
    if sig == "signe":
        notes.append(f"Contrat : signé ; légalisation à vérifier (cachet ou mention peu lisible, {where})")
        return "Signé – légalisation à vérifier", "AV", sp
    if sig == "douteux":
        lg = {"legalise": "légalisation présente", "douteux": "légalisation à vérifier",
              "absent": "légalisation non trouvée"}[legal]
        notes.append(f"Contrat : signature du vacataire à vérifier, {lg} ({where})")
        return "Signature à vérifier", "AV", sp
    notes.append(f"Contrat : case de signature du vacataire non repérée ; signature et légalisation à vérifier ({where})")
    return "Oui – signature et légalisation à vérifier", "AV", sp


# 3.40.3 (D-162, règles de l'utilisateur du 30/12/2026) : indices du secteur privé lus dans deux pièces.
# - L'attestation de l'Ordre « autorisé(e) à exercer … à titre privé » l'emporte (exercice actuel), même si une autre
#   pièce montre un poste public (ancien poste) ; le statut est alors à vérifier. Le grade n'en dépend pas : un professeur
#   passé du public au privé garde le grade que ses pièces justifient.
# - La déclaration sur l'honneur de non-appartenance à un établissement public suffit à elle seule, quand aucune pièce
#   ne montre un poste public.
DSH_PRIVE = r"non[- ]?appartenance\b.{0,80}?\bpublic|n'appartien[st]? a aucun.{0,80}?\bpublic"
ORDRE_PRIVE = r"a titre prive"


def _prive_indices(by, pub):
    """Renvoie (dsh, ordre) : la déclaration de non-appartenance (seulement sans indice public) et l'attestation de
    l'Ordre « à titre privé »."""
    flat = lambda p: re.sub(r"\s+", " ", E.norm(p["text"]))
    dsh = pub == 0 and any(E.rx(DSH_PRIVE).search(flat(p)) for p in by("ENGAGEMENT"))
    ordre = any(E.rx(ORDRE_PRIVE).search(flat(p)) for p in by("ATT_ORDRE"))
    return dsh, ordre


def analyse_teacher(nom, prenom, files_pages, possible, today, si_grade=None, gtable=None, si_rib=None):
    """files_pages : [(nom_fichier, pages|{'erreur'})]. si_rib : RIB de l'extrait SI (3.28, D-137 : seconde lecture).
    Renvoie (valeurs, confiances, notes, détail)."""
    notes, detail = [], []
    pages = []
    for fname, pg in files_pages:
        if isinstance(pg, dict):
            notes.append(f"fichier non lu : {os.path.basename(fname)} ({pg.get('erreur')})")
            detail.append((fname, "", "Erreur", "", ""))
            continue
        prev = None
        for p in pg:
            p = dict(p, text=E.fix_spaces(p.get("text") or ""))   # 3.40.3 (D-162) : espaces rendues « ( » par le PDF
            typ, _ = E.classify(p["text"], fname)
            # page suivante d'un CV sans titre propre : reste dans le CV
            if typ == "AUTRE" and prev == "CV" and p.get("method") == "texte":
                typ = "CV"
            # page suivante d'un contrat (articles, bloc de signatures) : fait partie du contrat
            if typ == "AUTRE" and prev == "CONTRAT":
                typ = "CONTRAT"
            prev = typ
            p = dict(p, typ=typ, file=fname, date=page_date(p["text"]))
            pages.append(p)
            lab = C.DOC_LABEL[typ]
            detail.append((fname, p.get("page"), lab,
                           "Texte du PDF" if p.get("method") == "texte" else "OCR",
                           round(p.get("conf", 0))))
    types = {p["typ"] for p in pages}
    by = lambda *ts: [p for p in pages if p["typ"] in ts]

    vals, confs = {}, {}

    # ---- CIN
    cin_c, mrz_names = [], []
    mrz_cands, recto = [], []          # 3.11 : n° de la zone MRZ et n° imprimé de la carte, lus séparément
    for p in pages:
        t = p["text"]
        if p["typ"] == "CIN":
            m = E.parse_mrz(t)
            if m:
                if m.get("brut"):
                    mrz_cands.append(m["brut"])
                if m.get("cin"):
                    cin_c.append(Cand(m["cin"], SURE if m.get("ok") else LU, "CIN", None, p["file"] + str(p["page"])))
                if m.get("nom"):
                    mrz_names.append(m["nom"] + " " + m.get("prenom", ""))
                if m.get("expiration") and m.get("exp_ok") and m["expiration"] < today:
                    notes.append(f"CIN expirée le {m['expiration'].strftime('%d/%m/%Y')}")
            f = E.cin_from_front(t)
            if f:
                recto.append(f)
                cin_c.append(Cand(f, _base_conf(p), "CIN", None, p["file"] + str(p["page"])))
        else:
            f = E.cin_labelled(t)
            if f:
                cin_c.append(Cand(f, DOUTE, "AUTRE", None, p["file"] + str(p["page"])))
    # n° certain : chiffres de contrôle ou même n° sur 2 pages ; sinon n° d'une seule lecture de la carte (3.40.3)
    sure = [c for c in cin_c if c.conf == SURE]
    if not sure:
        for c in cin_c:
            if any(o.src != c.src and _same(o.value, c.value) for o in cin_c):
                sure = [c]
                break
    if not sure:
        # 3.11 (avec accord) : chiffre de contrôle illisible, mais le n° de la zone MRZ et le n° imprimé sur la carte
        # (« N° … », recto ou verso) sont lus séparément et identiques, caractère pour caractère, sans conversion
        # lettre ↔ chiffre dans la zone MRZ : n° certain
        both = next((f for f in recto if f in mrz_cands), None)
        if both:
            sure = [Cand(both, SURE, "CIN", None, "")]
    card = [c for c in cin_c if c.typ == "CIN"]
    if sure:
        vals["cin"], confs["cin"] = sure[0].value, SURE
    elif card:
        # 3.40.3 (D-162, règle de l'utilisateur du 30/12/2026, remplace celle de la 3.11) : une seule lecture de la carte
        # suffit (des dossiers n'ont que le recto ou que le verso) ; n° imprimé de préférence à une zone MRZ non vérifiée ;
        # deux lectures différentes : à vérifier
        pick = next((c for c in card if c.value in recto), card[0])
        vals["cin"] = pick.value
        agree = all(_same(c.value, pick.value) for c in card) and (not mrz_cands or pick.value in mrz_cands)
        confs["cin"] = LU if agree else DOUTE
    elif "CIN" in types:
        vals["cin"], confs["cin"] = "Oui", LU
    else:
        vals["cin"], confs["cin"] = "Non", 0.0
    # nom sur la CIN
    if mrz_names:
        tt = tokens(nom) + tokens(prenom)
        mt = tokens(mrz_names[0])
        if tt and not all(any(_tok_match(a, b) for b in mt) for a in tt):
            notes.append(f"nom sur la CIN différent : {mrz_names[0].title()}")
            if confs.get("cin") == SURE:
                confs["cin"] = DOUTE

    # ---- CV
    cv_text = "\n".join(p["text"] for p in sorted(by("CV"), key=lambda p: (p["file"], p["page"])))
    cv_conf = min([_base_conf(p) for p in by("CV")] or [LU])
    cv_pos = E.cv_current_position(cv_text) if cv_text else None

    # ---- grade
    g = []
    for p in by("AUTORISATION", "ATT_TRAVAIL", "ATT_ORDRE", "ATT_RETRAITE", "AUTRE"):
        v = E.grade_in(p["text"])
        if v:
            g.append(Cand(v, _base_conf(p), p["typ"], p["date"], p["file"] + str(p["page"])))
    if cv_pos and cv_pos[0]:
        g.append(Cand(E._pretty(cv_pos[0]), cv_conf, "CV", today, "cv"))
    elif cv_text:
        v = E.grade_in(cv_text)
        if v:
            g.append(Cand(v, cv_conf, "CV", None, "cv"))
    grade_lu, _ = choose(g, "Grade lu", [])
    vals["grade"] = grade_lu                         # information seulement (C n'est jamais modifiée)
    if gtable is not None:
        gc = gtable.check(si_grade, pages)
        vals["grade_check"], vals["_grade_etat"] = gc["verdict"], gc["etat"]
        confs["grade_check"] = {"OK": SURE, "KO": LU, "NJ": 0.0}[gc["etat"]]
        if gc["etat"] == "OK" and gc.get("note"):
            notes.append("Grade : " + gc["note"])
        if gc["etat"] != "OK":
            msg = "GRADE " + ("NON CONFORME" if gc["etat"] == "KO" else "NON JUSTIFIÉ") + " : " + gc["note"]
            notes.insert(0, msg)

    # ---- établissement
    e = []
    for p in by("AUTORISATION", "ATT_TRAVAIL"):
        v = E.etab_in(p["text"])
        if v:
            e.append(Cand(v, _base_conf(p), p["typ"], p["date"],
                          p["file"] + str(p["page"])))
    if cv_pos and cv_pos[2]:
        e.append(Cand(E.etab_expand(cv_pos[2]), cv_conf, "CV", today, "cv"))
    vals["etab"], confs["etab"] = choose(e, "Établissement", notes)
    # formulaire arabe : l'université d'origine vient de l'en-tête imprimé -> à vérifier
    if vals.get("etab") and "Cadi Ayyad" in vals["etab"]:
        confs["etab"] = min(confs["etab"], LU)

    # ---- spécialité
    s = []
    for p in by("AUTORISATION", "ATT_ORDRE", "ATT_TRAVAIL", "DIPLOME"):
        v = E.specialite_in(p["text"])
        if v:
            s.append(Cand(v, _base_conf(p), p["typ"] if p["typ"] != "DIPLOME" else "DIPLOME", p["date"],
                          p["file"] + str(p["page"])))
    if cv_text:
        v = None
        if cv_pos and cv_pos[1]:
            v = E.specialite_in(cv_pos[1]) or None
        v = v or E.specialite_in(cv_text)
        if v:
            s.append(Cand(v, cv_conf, "CV", None, "cv"))
    vals["specialite"], confs["specialite"] = choose(s, "Spécialité", notes)

    # ---- diplômes (texte)
    degs = E.cv_degrees(cv_text) if cv_text else []
    if degs:
        vals["diplomes"] = " ; ".join(f"{y} {l}".strip() for y, l in degs)
        confs["diplomes"] = cv_conf
    else:
        titles = []
        for p in by("DIPLOME"):
            nt = E.norm(p["text"])
            for pat, lab in ((r"doctorat en medecine dentaire", "Doctorat en médecine dentaire"),
                             (r"doctorat en pharmacie", "Doctorat en pharmacie"),
                             (r"doctorat en medecine", "Doctorat en médecine"),
                             (r"diplome (national )?de specialite medicale", "Diplôme de spécialité médicale"),
                             (r"diplome (national )?de specialite", "Diplôme de spécialité"),
                             (r"diplome universitaire", "Diplôme universitaire"),
                             (r"certificat d'etudes superieures", "Certificat d'études supérieures"),
                             (r"\bmaster\b", "Master"), (r"\blicence\b", "Licence")):
                if re.search(pat, nt):
                    m = re.search(r"\b(\d{2,4})\s*/\s*(19[6-9]\d|20[0-4]\d)\b|\b(19[6-9]\d|20[0-4]\d)\s*/\s*\d{2,4}\b", p["text"])
                    yr = (m.group(2) or m.group(3)) if m else ""
                    titles.append(f"{yr} {lab}".strip())
                    break
        if titles:
            vals["diplomes"] = " ; ".join(sorted(set(titles)))
            confs["diplomes"] = DOUTE
        else:
            vals["diplomes"], confs["diplomes"] = None, 0.0

    # ---- pièces (colonnes I, J, K, L, M)
    piece_i = [C.DOC_LABEL[t] for t in ("ENGAGEMENT", "ATT_RETRAITE", "ATT_DEMISSION", "ATT_ORDRE", "AUTORISATION")
               if t in types]
    vals["piece_i"] = " ; ".join(piece_i) if piece_i else "Non"
    vals["contrat"], vals["_contrat_etat"], sigp = contract_status(by("CONTRAT"), nom, notes)
    if sigp is not None:
        vz = [z for z in sigp.get("sig") or [] if z["role"] == "vacataire"]
        info = " – page de signature"
        if vz:
            info += " : signature vacataire " + {"signe": "présente", "vide": "absente",
                                                 "douteux": "à vérifier"}[vz[0]["verdict"]]
            info += " ; cachet de légalisation " + {"fort": "présent", "faible": "peu visible",
                                                    "aucun": "absent"}[vz[0].get("tampon", "aucun")]
        if _legal_text(sigp["text"]):
            info += " ; mention de légalisation lue"
        detail = [(d[0], d[1], d[2] + info) + tuple(d[3:]) if (d[0], d[1]) == (sigp["file"], sigp["page"])
                  else d for d in detail]
    vals["cv"] = "Oui" if "CV" in types else "Non"
    if "DIPLOME" in types:
        vals["diplome_ok"] = "Oui"
    elif degs:
        vals["diplome_ok"] = "À vérifier"
    else:
        vals["diplome_ok"] = "Non"
    att = [C.DOC_LABEL[t] for t in ("ATT_TRAVAIL", "ATT_ORDRE") if t in types]
    vals["attest_m"] = " ; ".join(att) if att else "Non"

    # ---- secteur public / privé
    sec_text = " ".join([vals.get("etab") or ""] + [p["text"] for p in by("AUTORISATION", "ATT_TRAVAIL", "ATT_ORDRE")])
    pub, pri = E.secteur_in(sec_text)
    mil = E.militaire_in(sec_text)
    if any(re.search(r"\bppr\b|رقم التاجير|ر\.ت", E.norm(p["text"])) for p in pages if p["typ"] != "RIB"):
        pub += 2
    if mil and mil >= pri:                  # 3.16 (D-124) : militaire (l'emporte sur public)
        vals["secteur"], confs["secteur"] = "Militaire", (SURE if mil >= 2 and pri == 0 else LU)
    elif pub > pri:
        vals["secteur"], confs["secteur"] = "Public", (SURE if pub >= 2 and pri == 0 else LU)
    elif pri > pub:
        vals["secteur"], confs["secteur"] = "Privé", (SURE if pri >= 2 and pub == 0 else LU)
    else:
        vals["secteur"], confs["secteur"] = None, 0.0
    dsh, ordre = _prive_indices(by, pub + mil)
    if ordre and vals["secteur"] in ("Public", "Militaire"):
        notes.append(f"Secteur : attestation de l'Ordre « à titre privé » retenue, mais une pièce indique "
                     f"{vals['secteur'].lower()} (ancien poste ?)")
        vals["secteur"], confs["secteur"] = "Privé", LU
    elif (dsh or ordre) and vals["secteur"] is None:
        vals["secteur"], confs["secteur"] = "Privé", (SURE if dsh and ordre else LU)

    # ---- autorisation (N–R)
    auto_keys = ["date", "total_h", "h_sem", "semaines", "annee"]
    auts = sorted(by("AUTORISATION"), key=lambda p: p["date"] or dt.date(1900, 1, 1), reverse=True)
    encadrement = False
    if auts:
        res = E.autorisation_fields(auts[0])
        for o in auts[1:]:                     # complète avec les autres pages d'autorisation
            r2 = E.autorisation_fields(o)
            for k in auto_keys:
                if k not in res and k in r2:
                    res[k] = r2[k]
        encadrement = res.get("encadrement")
        for n_ in res.get("notes", []):
            notes.append("Autorisation : " + n_)
        for k in auto_keys:
            if k in res:
                v, c = res[k]
                if auts[0].get("method") == "texte" and c == LU:
                    c = SURE
                vals[k], confs[k] = v, c
            else:
                vals[k], confs[k] = None, 0.0
        if encadrement:
            for k in ("total_h", "h_sem", "semaines"):
                vals[k], confs[k] = "N/A – Encadrement", SURE
        elif not all(vals.get(k) for k in ("total_h", "h_sem", "semaines")):
            notes.append("Autorisation présente – heures à saisir manuellement")
            for k in ("total_h", "h_sem", "semaines"):
                if not vals.get(k):
                    vals[k], confs[k] = None, DOUTE      # case orange
        if not vals.get("date"):
            confs["date"] = DOUTE
    else:
        for k in auto_keys:
            vals[k], confs[k] = None, 0.0

    # ---- RIB (score spécifique)
    from . import rib as RIBM
    vals["rib"], vals["rib_score"], rnotes = RIBM.check(pages, nom, prenom, tokens, _tok_match, si_rib)
    notes.extend(rnotes)
    vals["banque"], vals["_banque_etat"], bnote = RIBM.bank(vals["rib"], vals["rib_score"], pages)
    if bnote:
        notes.append(bnote)

    # ---- pièces manquantes
    missing = []
    if "CIN" not in types:
        missing.append("CIN")
    if "CV" not in types:
        missing.append("CV")
    if "DIPLOME" not in types:
        missing.append("Diplôme")
    if "CONTRAT" not in types:
        missing.append("Contrat")
    elif vals.get("_contrat_etat") == "KO":
        missing.append("Contrat signé et légalisé")
    dispense, motif = E.autorisation_exigee(vals.get("secteur"), types)
    if not auts and dispense == "requise":
        missing.append("Autorisation")
    elif not auts and dispense == "a_confirmer":
        notes.append(f"Autorisation non requise ? ({motif}) – à confirmer")
    if not ({"ATT_TRAVAIL", "ATT_ORDRE"} & types):
        missing.append("Attestation Ordre/travail")
    if vals.get("rib") == "Non":
        missing.append("RIB")
    if not files_pages:
        notes.insert(0, "AUCUN FICHIER TROUVÉ pour cet enseignant")
    elif missing:
        notes.insert(0, "Pièces manquantes : " + ", ".join(missing))
    if possible:
        notes.append("fichier(s) possible(s) à vérifier : " + ", ".join(os.path.basename(x) for x in possible[:5]))

    # ---- score
    keys = ["grade_check", "etab", "diplomes", "specialite", "cin", "secteur"]
    if not auts and dispense == "non_requise":        # autorisation non exigée (D-124) : hors du score
        pass
    elif not encadrement:
        keys += auto_keys
    else:
        keys += ["date", "annee"]
    sc = []
    for k in keys:
        v = vals.get(k)
        if v in (None, "", "Non") or (k == "grade_check" and confs.get(k) == 0.0):
            sc.append(0.0)
        else:
            sc.append(confs.get(k, LU))
    score = round(100 * sum(sc) / len(sc)) if sc else 0
    doubt = [C.LABELS[k] for k in keys if vals.get(k) not in (None, "", "Non") and confs.get(k) == DOUTE]
    if doubt:
        notes.append("À vérifier : " + ", ".join(doubt))
    vals["score"] = score
    doubtful_cells = {k for k in C.OUTPUT_KEYS if confs.get(k) == DOUTE and k != "grade_check"}
    if vals.get("_contrat_etat") == "AV":
        doubtful_cells.add("contrat")
    return vals, doubtful_cells, notes, detail


# ======================================================================= traitement complet
def latest_zip_in_downloads():
    d = os.path.join(os.path.expanduser("~"), "Downloads")
    if not os.path.isdir(d):
        d = os.path.join(os.path.expanduser("~"), "Téléchargements")
    zs = [os.path.join(d, f) for f in os.listdir(d)] if os.path.isdir(d) else []
    zs = [z for z in zs if z.lower().endswith(".zip")]
    return max(zs, key=os.path.getmtime) if zs else None


def run(excel_path, source_path, tessdata, progress=None, today=None, app_dir=None):
    from . import excel_io
    today = today or dt.date.today()
    log = progress or (lambda *a: None)
    teachers = excel_io.read_teachers(excel_path)
    from . import grades
    gtable = grades.table(app_dir)
    if not teachers:
        raise ValueError("Aucun nom trouvé dans les colonnes A et B (à partir de la ligne 3).")
    log(0, 1, f"{len(teachers)} enseignant(s) dans le fichier Excel")
    src = Source(source_path)
    log(0, 1, f"{len(src.files)} fichier(s) lisible(s) dans la source")
    by_t, possible, unassigned = match_files([(n, p) for _, n, p, _g in teachers], src.files)
    needed = {}
    for i, fl in by_t.items():
        for name, key in fl:
            needed[key] = name
    pages = read_all(src, [(n, k) for k, n in needed.items()], tessdata, progress)
    results, details = {}, {}
    for i, (row, nom, pre, si_grade) in enumerate(teachers):
        fp = [(name, pages.get(key, {"erreur": "non lu"})) for name, key in by_t[i]]
        vals, doubtful, notes, det = analyse_teacher(nom, pre, fp, possible[i], today, si_grade, gtable)
        results[row] = {"vals": vals, "doubtful": doubtful, "notes": notes}
        details[(nom, pre)] = det
    log(1, 1, "Écriture du fichier Excel…")
    changed, bpath = excel_io.write_results(excel_path, results, details, unassigned + src.ignored, today)
    scores = [r["vals"]["score"] for r in results.values()]
    etats = [r["vals"].get("_grade_etat") for r in results.values()]
    cet = [r["vals"].get("_contrat_etat") for r in results.values()]
    return {
        "enseignants": len(teachers),
        "sans_fichier": sum(1 for i in by_t if not by_t[i]),
        "fichiers_lus": len(needed),
        "non_attribues": len(unassigned),
        "a_verifier": sum(1 for s_ in scores if s_ < C.SCORE_THRESHOLD),
        "valides_modifies": changed,
        "contrats_ok": cet.count("OK"), "contrats_ko": cet.count("KO"), "contrats_av": cet.count("AV"),
        "contrats_absents": cet.count(None),
        "rib_100": sum(1 for r in results.values() if r["vals"].get("rib_score") == 100),
        "rib_70": sum(1 for r in results.values() if r["vals"].get("rib_score") == 70),
        "rib_0": sum(1 for r in results.values() if not r["vals"].get("rib_score")),
        "grades_ko": etats.count("KO"), "grades_nj": etats.count("NJ"), "grades_ok": etats.count("OK"),
        "sauvegarde": bpath,
    }
