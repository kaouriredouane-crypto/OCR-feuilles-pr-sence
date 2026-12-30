"""Lecture des fichiers : texte natif (PDF/DOCX) ou OCR Tesseract (scans, images).

Tout fonctionne hors ligne. Chaque page produit un dict :
  {"text", "method" ("texte"|"ocr"), "conf" (0-100), "page", "rot", "skew", "script", "lines", "zones"}
"skew" = inclinaison corrigée avant lecture, en degrés (3.9, D-115) : la page lue = _rotate(_straighten(_prepare(image),
skew), rot) ; la visionneuse refait le même calcul pour que les zones surlignées tombent au bon endroit.
"light" = éclairage inégal corrigé avant lecture (3.36, D-154) ; l'image gardée ("image") reste l'originale, en couleur.
"lines" = liste de lignes OCR avec boîtes de mots (pour lire les zones manuscrites).
"""
import io
import os
import re
import statistics

from PIL import Image, ImageDraw, ImageFilter, ImageMath, ImageOps, ImageStat

DPI = 300
MIN_TEXT_CHARS = 40          # en dessous : la page PDF est considérée comme scannée
TEXT_VERSION = 2             # 2 (3.13, D-121) : couche texte invisible (OCR d'un copieur) ignorée → page lue par l'OCR

_APIS = {}
TESSDATA = None


def set_tessdata(path):
    global TESSDATA
    TESSDATA = path


def _api(lang, psm):
    import tesserocr
    key = (lang, psm)
    if key not in _APIS:
        _APIS[key] = tesserocr.PyTessBaseAPI(path=TESSDATA, lang=lang, psm=psm)
    return _APIS[key]


# ---------------------------------------------------------------- images ---
def _prepare(img):
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("L", "RGB"):
        img = img.convert("RGB")
    # limite la taille (photos de téléphone très grandes)
    w, h = img.size
    m = max(w, h)
    if m > 4200:
        r = 4200 / m
        img = img.resize((int(w * r), int(h * r)), Image.LANCZOS)
    elif m < 1600:
        r = 2200 / m
        img = img.resize((int(w * r), int(h * r)), Image.LANCZOS)
    return img


# Redressement des pages légèrement de travers (3.9, D-115 ; accord de l'utilisateur du 14/12/2026).
# Mesuré sur le corpus fictif (tests/qualite_ocr) : pages inclinées de 4,5° lues justes à 82 % → 99 %, aucun effet
# ailleurs. Sans numpy (le runtime Windows l'évite) : on fait tourner une vignette de −8° à +8° et on garde l'angle
# où les lignes de texte sont les plus nettes (variance maximale du profil horizontal, calculé par Pillow en réduisant
# l'image à 1 pixel de large). Les quarts de tour restent l'affaire de l'OSD (_osd / _rotate).
SKEW_MIN = 0.8               # en dessous : page laissée telle quelle (pas de rééchantillonnage inutile)
SKEW_MAX = 8.0


def skew_angle(img):
    """Angle (degrés, sens de Image.rotate) qui remet les lignes de texte à l'horizontale ; 0.0 si rien de net."""
    g = ImageOps.invert(img.convert("L"))
    g.thumbnail((700, 700))
    g = g.point(lambda p: 255 if p > 90 else 0)
    if not g.getbbox():
        return 0.0

    def sharpness(a):
        r = g.rotate(a, resample=Image.BILINEAR, expand=False)
        return ImageStat.Stat(r.resize((1, r.height), Image.BOX)).var[0]

    steps = int(SKEW_MAX * 2)
    best = max((x / 2 for x in range(-steps, steps + 1)), key=sharpness)          # pas de 0,5°
    best = max((best + x / 10 for x in range(-4, 5)), key=sharpness)              # affiné à 0,1°
    return round(best, 1) if abs(best) >= SKEW_MIN else 0.0


def _straighten(img, skew):
    if not skew:
        return img
    return img.rotate(skew, resample=Image.BICUBIC, expand=True, fillcolor="white" if img.mode == "RGB" else 255)


# Éclairage inégal (3.36, D-154 ; accord de l'utilisateur du 26/12/2026) : photo de téléphone avec une ombre. Tesseract
# sépare l'encre du papier avec un seuil unique pour toute la page : côté sombre, tout devient noir. On estime le papier
# (le plus clair autour de chaque point, lissé) et on divise la page par ce fond. Sans numpy. Une page éclairée
# normalement n'est pas touchée : sa lecture reste identique.
LIGHT_VERSION = 1
LIGHT_RATIO = 0.75           # papier sombre / papier clair (10 % et 90 % de la page) : au-dessus, rien à corriger


def even_light(img):
    """Page en gris à l'éclairage uniforme, même taille ; None si l'éclairage est déjà régulier."""
    g = img.convert("L")
    k = max(g.size) / 220                      # même calcul quelle que soit la résolution (contrôle rapide : shaded)
    small = g.resize((max(1, round(g.width / k)), max(1, round(g.height / k))), Image.BOX)
    paper = small.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(6))
    hist, n = paper.histogram(), paper.width * paper.height
    dark = light = None
    seen = 0
    for level, count in enumerate(hist):
        seen += count
        if dark is None and seen >= n * 0.1:
            dark = level
        if seen >= n * 0.9:
            light = level
            break
    if not light or dark / light >= LIGHT_RATIO:
        return None
    flat = ImageMath.lambda_eval(lambda a: a["convert"](a["min"](a["g"] * 255 / a["max"](a["p"], 1), 255), "L"),
                                 g=g, p=paper.resize(g.size, Image.BILINEAR))
    return _erase_table(flat, small.size)


def _erase_table(flat, size):
    """Blanchit ce qui entoure la feuille (table, sol) : les zones sombres qui touchent le bord de la photo. Sinon ce
    cadre fait prendre toute la page pour une illustration, et rien n'est lu."""
    m = flat.resize(size, Image.BOX).filter(ImageFilter.MaxFilter(5))        # les lignes de texte disparaissent, pas la table
    m = m.point(lambda p: 0 if p < 225 else 255).filter(ImageFilter.MinFilter(7))
    w, h = m.size
    px = m.load()
    for x, y in [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]:
        if px[x, y] == 0:
            ImageDraw.floodfill(m, (x, y), 128)
    table = m.point(lambda p: 255 if p == 128 else 0).resize(flat.size, Image.NEAREST)
    flat.paste(255, (0, 0), table)
    return flat


def shaded(name, data, pages):
    """Vrai si une des pages (lues par l'OCR avant la 3.36) a un éclairage inégal : regardée en petit, sans OCR."""
    ext = os.path.splitext(name)[1].lower()
    if ext == ".pdf":
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        for n in pages:
            if 0 < n <= len(doc):
                pix = doc[n - 1].get_pixmap(dpi=40, colorspace=fitz.csGRAY)
                if even_light(Image.frombytes("L", (pix.width, pix.height), pix.samples, "raw", "L", pix.stride)):
                    return True
        return False
    if ext == ".docx":
        import docx
        blobs = [rel.target_part.blob for rel in docx.Document(io.BytesIO(data)).part.rels.values() if "image" in rel.reltype]
    else:
        blobs = [data]
    for blob in blobs:
        img = Image.open(io.BytesIO(blob))
        img.draft("L", (440, 440))             # JPEG : décodage réduit, bien plus rapide
        if even_light(img):
            return True
    return False


def _osd(img):
    """Orientation + écriture (Latin/Arabic). Renvoie (rotation_a_appliquer, script, conf)."""
    import tesserocr
    try:
        api = _api("osd", tesserocr.PSM.OSD_ONLY)
        g = img.convert("L")
        g.thumbnail((2000, 2000))
        api.SetImage(g)
        r = api.DetectOrientationScript()
        if not r:
            return 0, "", 0.0
        return int(r.get("orient_deg", 0)), r.get("script_name", ""), float(r.get("orient_conf", 0))
    except Exception:
        return 0, "", 0.0


def _rotate(img, deg):
    # orient_deg = angle dont la page est tournée (sens antihoraire) : on corrige
    if deg in (90, 180, 270):
        return img.rotate(deg, expand=True, fillcolor="white" if img.mode == "RGB" else 255)
    return img


def _ocr_full(img, lang):
    import tesserocr
    api = _api(lang, tesserocr.PSM.AUTO)
    api.SetImage(img)
    text = api.GetUTF8Text() or ""
    confs = [c for c in api.AllWordConfidences() if c >= 0]
    conf = statistics.mean(confs) if confs else 0.0
    lines = []
    try:
        ri = api.GetIterator()
        level_line = tesserocr.RIL.TEXTLINE
        level_word = tesserocr.RIL.WORD
        cur = None
        if ri is not None:
            while True:
                if ri.IsAtBeginningOf(level_line):
                    if cur:
                        lines.append(cur)
                    bb = ri.BoundingBox(level_line)
                    cur = {"bbox": bb, "words": []}
                w = ri.GetUTF8Text(level_word)
                wb = ri.BoundingBox(level_word)
                if w and wb and cur is not None:
                    cur["words"].append({"t": w, "b": wb, "c": ri.Confidence(level_word)})
                if not ri.Next(level_word):
                    break
            if cur:
                lines.append(cur)
    except Exception:
        pass
    return text, conf, lines


def _pen_mask(img):
    """Isole l'encre de couleur (stylo bleu) : le texte imprimé noir et les pointillés disparaissent.
    3.40 (D-158) : renommée ; elle portait le même nom que _ink_mask (signatures, plus bas dans ce fichier), qui la
    remplaçait : ocr_digits échouait alors sur toute image en couleur et les zones manuscrites n'étaient pas lues."""
    if img.mode != "RGB":
        return None
    r, g, b = img.split()
    from PIL import ImageChops
    diff = ImageChops.subtract(b, r)                 # bleu nettement > rouge
    mask = diff.point(lambda p: 0 if p > 35 else 255)
    if sum(1 for p in mask.getdata() if p == 0) < 40:  # pas d'encre colorée
        return None
    mask = mask.filter(ImageFilter.MinFilter(3))      # épaissit le trait
    return mask


def ocr_digits(img):
    """OCR d'une petite zone : chiffres, / et - seulement. Renvoie une liste de candidats."""
    import tesserocr
    out = []
    w, h = img.size
    if w < 20 or h < 10:
        return out
    variants = []
    ink = _pen_mask(img)
    if ink is not None:
        variants.append(ink.resize((w * 2, h * 2), Image.LANCZOS))
    g = img.convert("L").resize((w * 2, h * 2), Image.LANCZOS)
    variants += [g, g.point(lambda p: 255 if p > 150 else 0)]
    for psm in (tesserocr.PSM.SINGLE_LINE, tesserocr.PSM.SPARSE_TEXT, tesserocr.PSM.SINGLE_WORD):
        api = _api("eng", psm)
        api.SetVariable("tessedit_char_whitelist", "0123456789/-")
        for v in variants:
            api.SetImage(v)
            t = (api.GetUTF8Text() or "").strip()
            t = re.sub(r"\s+", " ", t)
            if t:
                out.append(t)
        api.SetVariable("tessedit_char_whitelist", "")
    return out


def _read_best(img):
    """Redresse puis lit une image : essaie la page telle quelle, puis la rotation proposée par l'OSD, puis (si la
    lecture reste mauvaise) les autres rotations ; garde la meilleure."""
    skew = skew_angle(img)
    img = _straighten(img, skew)
    osd_rot, script, osd_conf = _osd(img)
    lang = "ara+fra" if script == "Arabic" else "fra+ara"
    tried = {}

    def attempt(rot):
        if rot in tried:
            return tried[rot]
        im = _rotate(img, rot)
        t, c, l = _ocr_full(im, lang)
        tried[rot] = (c, t, l, im)
        return tried[rot]

    first = osd_rot if (osd_rot and osd_conf >= 3.0) else 0
    best_rot = first
    best = attempt(first)
    if best[0] < 75:
        for r in ([0, osd_rot] if first != 0 or osd_rot else []) + ([90, 270, 180] if best[0] < 60 else []):
            res = attempt(r)
            if res[0] > best[0] + 3:
                best, best_rot = res, r
            if best[0] >= 80:
                break
    conf, text, lines, im = best
    return {"text": text, "conf": round(conf, 1), "rot": best_rot, "skew": skew, "script": script, "lines": lines, "image": im}


def _sure_text(r):
    """Quantité de texte lu avec assurance (caractères des mots d'au moins 2 lettres, confiance ≥ 60)."""
    return sum(len(w["t"]) for ln in r["lines"] for w in ln["words"] if w["c"] >= 60 and len(w["t"]) >= 2)


# Scans de mauvaise qualité (3.40, D-158 ; demande de l'utilisateur du 28/12/2026) : une page lue avec une confiance
# faible est relue après nettoyage de l'image (débruitage, netteté), et la lecture qui donne nettement plus de texte
# sûr est gardée ; ses nombres que rien ne confirme deviennent « ? » (_confirm_numbers). Mesuré sur le corpus fictif
# (tests/qualite_ocr, --difficiles, sur Windows) : valeurs fausses 13 → 5, valeurs justes 86,7 → 88,6 %. Une page bien lue
# n'est pas touchée (même lecture qu'avant). Sans numpy.
QUAL_VERSION = 1
QUAL_CONF = 80               # confiance en dessous de laquelle la page est relue nettoyée
QUAL_GAIN = 1.05             # le nettoyage n'est gardé que s'il apporte nettement plus de texte sûr


def _net(g):
    """Contraste étiré (1 % des points ignorés aux deux bouts) puis contours renforcés : flou, encre pâle."""
    return ImageOps.autocontrast(g, cutoff=1).filter(ImageFilter.UnsharpMask(2, 160, 2))


def _debruite(g):
    """Filtre médian 3 × 3 (points isolés, grain de fax, poussière) puis comme _net."""
    return _net(g.filter(ImageFilter.MedianFilter(3)))


CLEANINGS = (("debruite", _debruite), ("net", _net))


def weak(conf):
    """Vrai si une page lue par l'OCR avec cette confiance doit être relue nettoyée."""
    return conf < QUAL_CONF


NUM_RE = re.compile(r"\d(?:[\d/.\-]*\d)?")
NUM_CHECKED = 10             # nombres d'au moins 10 chiffres (RIB) : déjà protégés par leur clé (modulo 97)


def _numbers(text):
    """Nombres de la page (dates comprises, séparateurs gardés) : les valeurs qu'une erreur de lecture fausserait."""
    return NUM_RE.findall(text or "")


def _mask(text, keep):
    """Remplace par « ? » les chiffres des nombres absents de keep, sauf les nombres longs (clé RIB)."""
    return NUM_RE.sub(lambda m: m.group(0) if m.group(0) in keep or sum(ch.isdigit() for ch in m.group(0)) >=
                      NUM_CHECKED else re.sub(r"\d", "?", m.group(0)), text or "")


NUM_REREAD = 12             # mots chiffrés relus un par un au plus, par page


def _short_numbers(text):
    return [x for x in _numbers(text) if sum(ch.isdigit() for ch in x) < NUM_CHECKED]


def _overlap(a, b):
    """Vrai si les deux boîtes se recouvrent sur au moins la moitié de la plus petite (même mot, même endroit)."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return False
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h * 2 >= small


def _digits_agree(x, img, box):
    """Relecture du seul mot sur l'image NON nettoyée (chiffres seulement, modèle anglais : ocr_digits) : vrai si au
    moins deux de ses lectures donnent exactement la même suite de chiffres que x."""
    W, H = img.size
    x0, y0, x1, y1 = box
    p = max(4, (y1 - y0) // 3)
    try:
        cands = ocr_digits(img.crop((max(0, x0 - p), max(0, y0 - p), min(W, x1 + p), min(H, y1 + p))))
    except Exception:
        return False
    want = re.sub(r"\D", "", x)
    return sum(1 for c in cands if want in {re.sub(r"\D", "", t) for t in NUM_RE.findall(c)}) >= 2


def _confirm_numbers(best, base):
    """Garde-fou de la relecture : sur une image très abîmée, un nettoyage peut faire lire un 6 pour un 8 avec assurance,
    et les deux nettoyages se trompent alors ensemble. Chaque nombre de moins de 10 chiffres de la lecture nettoyée doit
    être lu de même au même endroit dans la lecture de l'image non nettoyée, ou par deux relectures de son seul mot
    (_digits_agree) ; sinon ses chiffres deviennent « ? » : la valeur manque et l'utilisateur est averti (à vérifier),
    au lieu d'une valeur fausse présentée comme sûre."""
    raw = [w for ln in base.get("lines", []) for w in ln["words"] if w.get("b")]
    img = base.get("image")
    bad, seen, n = set(), set(), 0
    for ln in best["lines"]:
        for w in ln["words"]:
            for x in _short_numbers(w["t"]):
                seen.add(x)
                if w.get("b") and any(x in _numbers(o["t"]) for o in raw if _overlap(o["b"], w["b"])):
                    continue
                if w.get("b") and img is not None and n < NUM_REREAD:
                    n += 1
                    if _digits_agree(x, img, w["b"]):
                        continue
                bad.add(x)
    raw_text = set(_numbers(base["text"]))
    bad |= {x for x in _short_numbers(best["text"]) if x not in seen and x not in raw_text}
    if not bad:
        return best
    keep = set(_numbers(best["text"])) - bad
    lines = []
    for ln in best["lines"]:
        words = []
        for w in ln["words"]:
            t = _mask(w["t"], keep)
            words.append(w if t == w["t"] else {**w, "t": t, "c": 0})
        lines.append({**ln, "words": words})
    return {**best, "text": _mask(best["text"], keep), "lines": lines, "doubt": "chiffres"}


def _clean_read(r):
    """Relit la page déjà redressée et tournée (r["flat"] si l'éclairage a été corrigé, sinon r["image"]) avec chaque
    nettoyage ; garde la lecture qui apporte nettement plus de texte sûr, ses nombres vérifiés (_confirm_numbers)."""
    lang = "ara+fra" if r.get("script") == "Arabic" else "fra+ara"
    g = (r.get("flat") or r["image"]).convert("L")
    best, best_sure = r, _sure_text(r)
    for name, fn in CLEANINGS:
        try:
            im = fn(g)
            t, c, lines = _ocr_full(im, lang)
        except Exception:
            continue
        cand = {**r, "text": t, "conf": round(c, 1), "lines": lines, "clean": name, "flat": im}
        if _sure_text(cand) > best_sure * QUAL_GAIN:
            best, best_sure = cand, _sure_text(cand)
    return best if best is r else _confirm_numbers(best, r)


def ocr_image(img):
    """OCR complet d'une image. Page à l'éclairage inégal (3.36) : lue telle quelle ET corrigée ; la lecture corrigée
    n'est gardée que si elle donne plus de texte sûr (un en-tête blanc sur bandeau foncé, lui, se lit sans correction).
    Lecture faible (3.40) : relue après nettoyage, gardée seulement si elle donne nettement plus de texte sûr."""
    img = _prepare(img)
    r = _read_best(img)
    flat = even_light(img)
    if flat:
        c = _read_best(flat)
        if _sure_text(c) > _sure_text(r):
            # "image" : l'originale en couleur (encre, signatures) ; "flat" : l'image lue, pour la contre-lecture du RIB
            r = {**c, "light": True, "flat": c["image"], "image": _rotate(_straighten(img, c["skew"]), c["rot"])}
    if weak(r["conf"]):
        r = _clean_read(r)
    return {**r, "method": "ocr", "img_size": list(r["image"].size), "lightv": LIGHT_VERSION, "qualv": QUAL_VERSION}


# ---------------------------------------------------------------- fichiers ---
def invisible_layer(page):
    """Vrai si le texte de la page est surtout INVISIBLE (mode de rendu 3) : c'est la lecture faite par un copieur ou
    un logiciel de numérisation, posée sous l'image scannée. Elle n'est pas fiable (CIN, RIB…) : la page est alors lue
    par l'OCR comme une page scannée (3.13, D-121). Le vrai texte d'un PDF numérique (Word, attestation) est visible."""
    try:
        vis = inv = 0
        for s in page.get_texttrace():
            n = len(s.get("chars") or ())
            if s.get("type") == 3:
                inv += n
            else:
                vis += n
        return inv > 0 and inv >= vis
    except Exception:
        return False


def _page_image(page, dpi):
    """Page PDF en image. Les points passent directement de MuPDF à Pillow (3.38, D-156) : même image, au point près, que
    par l'ancien détour (fichier PNG écrit puis relu), environ 0,2 s de moins par page."""
    pix = page.get_pixmap(dpi=dpi)
    if pix.n != 3 or pix.alpha:                          # cas imprévu : ancien chemin
        return Image.open(io.BytesIO(pix.tobytes("png")))
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples, "raw", "RGB", pix.stride)


def read_pdf(data):
    import fitz
    pages = []
    doc = fitz.open(stream=data, filetype="pdf")
    for i, page in enumerate(doc):
        txt = page.get_text("text") or ""
        if len(re.sub(r"\s", "", txt)) >= MIN_TEXT_CHARS and not invisible_layer(page):
            pg = {"text": txt, "conf": 100.0, "method": "texte", "page": i + 1, "txtv": TEXT_VERSION,
                  "rot": 0, "script": "", "lines": [], "sigv": SIG_VERSION, "ribv": RIB_VERSION}
            if _has_sig_hint(txt):
                try:
                    img = _page_image(page, 150)
                    pg["sig"] = signature_zones(img, _fitz_lines(page, 150 / 72))
                    pg["img_size"] = list(img.size)          # repère des coordonnées (rendu 150 dpi), D-019
                except Exception:
                    pg["sig"] = []
            pages.append(pg)
            continue
        img = _page_image(page, DPI)
        r = ocr_image(img)
        r["page"] = i + 1
        _add_sig(r)
        pages.append(r)
    return pages


RIB_VERSION = 2            # 3.28 (D-137) : relecture ciblée des lignes du RIB (rib_text)


def _rib_lines(img, lines):
    """3.28 (D-137) : troisième lecture, indépendante, des seules lignes qui portent beaucoup de chiffres (le RIB) :
    zone agrandie, chiffres seulement, une ligne à la fois. Renvoie le texte (une ligne par zone relue)."""
    import tesserocr
    out = []
    if img is None or not lines:
        return ""
    W, H = img.size
    zones = []
    for ln in lines:
        t = "".join(w["t"] for w in ln.get("words", []))
        digw = [w["b"] for w in ln.get("words", []) if w.get("b") and sum(ch.isdigit() for ch in w["t"]) >= 2]
        if sum(ch.isdigit() for ch in t) >= 10 and digw:
            # seulement les mots chiffrés : « RIB : » lu en chiffres ajouterait des chiffres parasites
            x0, y0 = min(b[0] for b in digw), min(b[1] for b in digw)
            x1, y1 = max(b[2] for b in digw), max(b[3] for b in digw)
            ph = max(6, (y1 - y0) // 3)
            zones.append((max(0, x0 - 12), max(0, y0 - ph), min(W, x1 + 12), min(H, y1 + ph)))
    api = _api("eng", tesserocr.PSM.SINGLE_LINE)
    api.SetVariable("tessedit_char_whitelist", "0123456789 ")
    try:
        for z in zones[:6]:
            g = img.crop(z).convert("L")
            f = max(1.0, min(3.0, 64 / max(1, z[3] - z[1])))
            g = g.resize((int(g.size[0] * f), int(g.size[1] * f)), Image.LANCZOS)
            hist = g.histogram()
            mean = sum(i * n for i, n in enumerate(hist)) / max(1, sum(hist))
            g = g.point(lambda p, m=mean: 255 if p > m * 0.85 else 0)
            api.SetImage(g)
            t = re.sub(r"\s+", " ", (api.GetUTF8Text() or "").strip())
            if t:
                out.append(t)
    finally:
        api.SetVariable("tessedit_char_whitelist", "")
    return "\n".join(out)


def _add_rib(r):
    """Page bancaire : seconde lecture OCR indépendante (image binarisée, modèle anglais, découpage en bloc)
    qui sert de contre-lecture pour le RIB ; troisième lecture ciblée des lignes du RIB (3.28)."""
    import tesserocr
    from .rib import has_hint
    r["ribv"] = RIB_VERSION
    flat = r.pop("flat", None)                           # page à l'ombre : la contre-lecture aussi sur l'image corrigée
    img = flat or r.get("image")
    ink = 210 if flat else 165                         # encre plus pâle sur une photo ; papier déjà blanchi
    if img is None or not has_hint(r.get("text", "")):
        return
    try:
        g = img.convert("L")
        if max(g.size) < 3000:
            g = g.resize((g.size[0] * 3 // 2, g.size[1] * 3 // 2), Image.LANCZOS)
        g = g.point(lambda p: 255 if p > ink else 0)
        api = _api("eng", tesserocr.PSM.SINGLE_BLOCK)
        api.SetImage(g)
        r["alt_text"] = api.GetUTF8Text() or ""
    except Exception:
        r["alt_text"] = ""
    try:
        r["rib_text"] = _rib_lines(img, r.get("lines"))
    except Exception:
        r["rib_text"] = ""


# Recto de la carte d'identité (3.40.3, D-162 ; anomalie signalée le 30/12/2026) : sur la carte récente, le n° est
# imprimé en bas à droite, sans « N° », à côté de la photo (au verso : en haut à gauche, avant « Valable jusqu'au »). La lecture de la page entière découpe la carte en blocs et
# laisse parfois ce coin de côté (le n° et les dates manquaient, carte pourtant nette). Une lecture « texte épars »
# (mots isolés, PSM 11) de la même image retrouve le n° : il est ajouté au texte de la page.
CARD_VERSION = 1
_CARD = re.compile(r"carte nationale|البطاقة الوطنية|البطاقه الوطنيه|valable jusqu|etat civil", re.I)   # recto, verso


def card_front_without_number(text):
    """Vrai si la page lue ressemble au recto d'une carte d'identité dont le n° n'a pas été lu."""
    from .extract import cin_from_front, strip_accents
    t = strip_accents(text or "")
    return bool(_CARD.search(t)) and cin_from_front(t) is None


def _add_card(r):
    r["cardv"] = CARD_VERSION
    img = r.get("image")
    if img is None or not card_front_without_number(r.get("text", "")):
        return
    import tesserocr
    from .extract import cin_from_front
    try:
        g = img.convert("L")
        num = None
        for lang in ("fra", "eng"):                       # le modèle anglais lit mieux une suite lettres + chiffres
            api = _api(lang, tesserocr.PSM.SPARSE_TEXT)
            api.SetImage(g)
            num = cin_from_front(api.GetUTF8Text() or "")
            if num:
                break
    except Exception:
        return
    if num:
        r["text"] = r.get("text", "").rstrip("\n") + "\n" + num + "\n"
        r["card_no"] = num


# Chèque fourni à la place du RIB (3.41, D-164 ; demande de l'utilisateur du 30/12/2026) : le RIB est dans la ligne codée
# du bas (police CMC-7, faite de barres), que la lecture de la page ne rend pas. La bande située sous « Chèque série » /
# « La signature ne doit pas… » est relue en chiffres seulement, en plusieurs passes (agrandie, adoucie, seuillée) ; les
# chiffres lus servent à rib.cheque_candidates, qui ne garde qu'un RIB à clé exacte et de la banque écrite sur le chèque.
CHEQUE_VERSION = 1
_CHEQUE_ANCHOR = re.compile(r"ch[eè]que\s+s[eé]rie|signature ne doit|payable\s+[aà]|num[eé]ro de compte", re.I)


def _cheque_band(img, lines):
    W, H = img.size
    anchors = [ln["bbox"] for ln in lines or []
               if _CHEQUE_ANCHOR.search(" ".join(w["t"] for w in ln.get("words", [])))]
    if not anchors:
        return img.crop((0, int(H * 0.55), W, H))
    x0, y0, x1, y1 = max(anchors, key=lambda b: b[3])
    h = max(12, y1 - y0)
    return img.crop((0, y1, W, min(H, y1 + 5 * h)))


def _add_cheque(r):
    r["chequev"] = CHEQUE_VERSION
    img = r.get("image")
    from .rib import is_cheque
    if img is None or not is_cheque(r.get("text", "")):
        return
    import tesserocr
    try:
        band = _cheque_band(img.convert("L"), r.get("lines"))
        out = []
        for psm in (tesserocr.PSM.SINGLE_LINE, tesserocr.PSM.SINGLE_BLOCK):
            api = _api("eng", psm)
            api.SetVariable("tessedit_char_whitelist", "0123456789")
            try:
                for k in (2, 3):
                    g = band.resize((band.width * k, band.height * k), Image.LANCZOS)
                    for blur in (0, 1):
                        im = g.filter(ImageFilter.GaussianBlur(blur)) if blur else g
                        for ink in (150, None):
                            im2 = im.point(lambda p, ink=ink: 255 if p > ink else 0) if ink else im
                            api.SetImage(im2)
                            out.append(api.GetUTF8Text() or "")
            finally:
                api.SetVariable("tessedit_char_whitelist", "")
        r["cmc7"] = [t.strip() for t in out if t.strip()]
    except Exception:
        r["cmc7"] = []


def _add_sig(r):
    _add_rib(r)
    _add_card(r)
    _add_cheque(r)
    r["sigv"] = SIG_VERSION
    if _has_sig_hint(r.get("text", "")):
        try:
            r["sig"] = signature_zones(r.get("image"), r.get("lines"))
        except Exception:
            r["sig"] = []


def read_img(data):
    img = Image.open(io.BytesIO(data))
    r = ocr_image(img)
    r["page"] = 1
    _add_sig(r)
    return [r]


def read_docx(data):
    import docx
    d = docx.Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text for c in row.cells))
    pages = [{"text": "\n".join(parts), "conf": 100.0, "method": "texte", "page": 1, "txtv": TEXT_VERSION,
              "rot": 0, "script": "", "lines": [], "sigv": SIG_VERSION, "ribv": RIB_VERSION}]
    # images collées dans le Word (scans de CIN, diplômes...)
    for rel in d.part.rels.values():
        if "image" in rel.reltype:
            try:
                img = Image.open(io.BytesIO(rel.target_part.blob))
                if min(img.size) > 300:
                    r = ocr_image(img)
                    r["page"] = len(pages) + 1
                    _add_sig(r)
                    pages.append(r)
            except Exception:
                pass
    return pages


EXTS = {".pdf": read_pdf, ".jpg": read_img, ".jpeg": read_img, ".png": read_img,
        ".tif": read_img, ".tiff": read_img, ".bmp": read_img, ".webp": read_img,
        ".docx": read_docx}


def read_file(name, data):
    ext = os.path.splitext(name)[1].lower()
    fn = EXTS.get(ext)
    if fn is None:
        return None
    return fn(data)


# ------------------------------------------ zones manuscrites (formulaire arabe) ---
# ancre = mot imprimé situé juste à droite de la valeur manuscrite (écriture RTL)
ZONE_ANCHORS = {
    "total": ["للساعات"],
    "hpw": ["بالأسبوع", "بالاسبوع"],
    "weeks": ["الأسابيع", "الاسابيع"],
    "year": ["سنة", "عن"],
    "date": ["يوم"],
}
LABEL_WORDS = {"العدد", "الإجمالي", "الاجمالي", "للساعات", "عدد", "الساعات", "بالأسبوع",
               "بالاسبوع", "الأسابيع", "الاسابيع", "عن", "سنة", "حرر", "ب", "يوم", ":"}


def _clean(w):
    return re.sub(r"[^؀-ۿ]", "", w)


def _forms(w):
    c = _clean(w)
    return {c, c[::-1]} if c else set()


def _is_label(w):
    return any(c == l or (len(l) > 3 and l in c) for c in _forms(w) for l in LABEL_WORDS)


def extract_zones(page):
    """Pour les formulaires arabes à remplir à la main : lit les chiffres à gauche des libellés."""
    img = page.get("image")
    lines = page.get("lines") or []
    if img is None or not lines:
        return {}
    W, H = img.size
    zones = {}
    for key, anchors in ZONE_ANCHORS.items():
        for ln in lines:
            words = ln["words"]
            hit = None
            for w in words:
                if any(a in c for c in _forms(w["t"]) for a in anchors):
                    hit = w
                    break
            if not hit:
                continue
            # le libellé "عن سنة" doit être sur la même ligne que "الأسابيع" ; "يوم" sur la ligne "حرر"
            x1, y1, x2, y2 = hit["b"]
            right = x1
            left_lim = max(0, right - int(0.42 * W))
            for w in words:
                bx1, by1, bx2, by2 = w["b"]
                if bx2 <= right - 5 and _is_label(w["t"]) and w is not hit:
                    left_lim = max(left_lim, bx2)
            lh = max(y2 - y1, 30)
            top = max(0, y1 - int(0.9 * lh))
            bot = min(H, y2 + int(0.5 * lh))
            if right - left_lim < 30:
                continue
            crop = img.crop((left_lim, top, right, bot))
            cands = ocr_digits(crop)
            if cands:
                zones.setdefault(key, []).extend(cands)
            break
    return zones


# ------------------------------------------------------------- signatures (contrats) ---
SIG_VERSION = 3
SIG_HINT = (r"vacataire|intervenant|prestataire|lu et approuve|signature|contractant|le medecin|legalis|"
            r"paraphees|المتعاقد|توقيع|الاستاذ|مصادق|الامضاء")
# mots-clés situant la case de signature de chaque partie (texte normalisé, arabe uniformisé)
ROLE_KEYS = {
    "vacataire": ["vacataire", "intervenant", "intervenante", "prestataire", "contractant", "cocontractant",
                  "approuve", "enseignant", "enseignante", "professeur", "medecin", "encadrant", "docteur",
                  "المتعاقد", "المتعاقده", "الاستاذ", "الاستاذه", "المعني", "المتدخل", "الطبيب"],
    "etablissement": ["president", "presidente", "directeur", "directrice", "doyen", "recteur", "universite",
                      "employeur", "etablissement", "upm", "pedagogique",
                      "الرييس", "رييس", "المدير", "مدير", "العميد", "الجامعه"],
    "generique": ["signature", "signatures", "توقيع"],
}


def _fold_word(w):
    from . import extract as E
    t = E.norm(w).strip(" .,:;()«»\"'-/")
    if re.search(r"[؀-ۿ]", t) and not re.search(r"[a-z]", t):
        return {t, t[::-1]}                           # l'OCR peut rendre l'arabe à l'envers
    return {t}


def _red_mask(img_rgb):
    """Encre rouge / rose des cachets (UPM, autorités de légalisation)."""
    from PIL import ImageChops
    r, g, b = img_rgb.split()
    rb = ImageChops.subtract(r, b).point(lambda p: 255 if p > 45 else 0)
    rg = ImageChops.subtract(r, g).point(lambda p: 255 if p > 40 else 0)
    return ImageChops.darker(rb, rg)


def _ink_mask(img_rgb):
    from PIL import ImageChops
    g = img_rgb.convert("L")
    dark = g.point(lambda p: 255 if p < 150 else 0)
    r, gg, b = img_rgb.split()
    blue = ImageChops.subtract(b, r).point(lambda p: 255 if p > 35 else 0)
    ink = ImageChops.lighter(dark, blue)
    ink = ImageChops.subtract(ink, _red_mask(img_rgb))   # un cachet rouge n'est pas une signature
    return ink, blue


def signature_zones(img, lines):
    from PIL import ImageChops
    """Repère les cases de signature et mesure l'encre manuscrite dans chacune.
    Renvoie une liste de dict(role, encre, couleur, h, w, verdict)."""
    from PIL import ImageDraw
    if img is None or not lines:
        return []
    img = img.convert("RGB")
    W, H = img.size
    _, blue_all = _ink_mask(img)

    red_mask_all = _red_mask(img)

    def _colored(b):
        """Mot en encre bleue ou rouge (écriture manuscrite ou texte de cachet) : jamais un libellé imprimé."""
        x0, y0, x1, y1 = b
        area = max(1, (x1 - x0) * (y1 - y0))
        box = (x0, y0, max(x0 + 1, x1), max(y0 + 1, y1))
        return (sum(blue_all.crop(box).histogram()[128:]) > 0.03 * area or
                sum(red_mask_all.crop(box).histogram()[128:]) > 0.03 * area)
    anchors = []
    for ln in lines:
        words = ln["words"]
        if not words or len(words) > 8:               # une mention de signature est courte
            continue
        lt = " ".join(w["t"] for w in words).lower()
        if re.search(r"article|obligation|engage|\bdu vacataire\b|ci-?apr|d'une part|d'autre part|المادة|الفصل", lt):
            continue
        # texte d'un cachet de légalisation (« Pour le Président et par délégation »…) : pas un libellé de signature
        if re.search(r"d[ée]l[ée]gation|l[ée]galisation|en notre pr[ée]sence|annexe administrative|arrondissement|"
                     r"conseil communal|بتفويض|مصادق", lt):
            continue
        for w in words:
            if _colored(w["b"]):
                continue                              # écrit à la main : pas un libellé imprimé
            forms = _fold_word(w["t"])
            for role, keys in ROLE_KEYS.items():
                if any(f == k or (len(k) > 5 and k in f) for f in forms for k in keys):
                    weak = any("approuve" in f for f in forms)
                    anchors.append({"role": role, "b": w["b"], "line": ln["bbox"], "weak": weak})
                    break
    if not anchors:
        return []
    # une seule ancre par rôle et par colonne : on garde la plus basse (bloc de signature final)
    best = {}
    for a in anchors:
        col = 0 if (a["b"][0] + a["b"][2]) / 2 < W / 2 else 1
        k = (a["role"], col)
        # le libellé principal (« Le Vacataire ») prime sur « Lu et approuvé » ; sinon le plus bas
        if k not in best or (best[k]["weak"] and not a["weak"]) or \
                (best[k]["weak"] == a["weak"] and a["b"][1] > best[k]["b"][1]):
            best[k] = a
    anchors = list(best.values())
    # le rôle "établissement" n'est retenu que dans la moitié basse de la page (pas l'en-tête)
    anchors = [a for a in anchors if a["role"] != "etablissement" or a["b"][1] > 0.35 * H]
    # dans chaque colonne : le libellé le plus bas (le bloc de signature est en bas de page)
    cols = {}
    for a in anchors:
        col = 0 if (a["b"][0] + a["b"][2]) / 2 < W / 2 else 1
        cols.setdefault(col, []).append(a)
    chosen = []
    for col, lst in cols.items():
        lst.sort(key=lambda a: (-a["b"][1], {"vacataire": 0, "etablissement": 1, "generique": 2}[a["role"]]))
        chosen.append((col, lst[0]))
    ink_all, _ = _ink_mask(img)
    # efface le texte imprimé lu avec confiance (on garde les "mots" illisibles : souvent l'écriture manuscrite)
    clean = ink_all.copy()
    dr = ImageDraw.Draw(clean)
    hs = sorted(w["b"][3] - w["b"][1] for ln in lines for w in ln["words"] if w.get("c", 0) >= 70)
    med_h = hs[len(hs) // 2] if hs else 40
    for ln in lines:
        for w in ln["words"]:
            txt = re.sub(r"[^\w؀-ۿ]", "", w["t"])
            x0, y0, x1, y1 = w["b"]
            if w.get("c", 0) < 70 or len(txt) < 2 or (y1 - y0) > 1.8 * med_h:
                continue                              # pas un mot imprimé sûr : peut-être une signature
            box = blue_all.crop((x0, y0, max(x0 + 1, x1), max(y0 + 1, y1)))
            if sum(box.histogram()[128:]) > 0.03 * max(1, (x1 - x0) * (y1 - y0)):
                continue                              # mot en couleur = écrit à la main
            dr.rectangle((x0 - 2, y0 - 2, x1 + 2, y1 + 2), fill=0)
    red_all = _red_mask(img)

    def measure(box):
        """Encre manuscrite dans une zone (texte imprimé, traits et cachets rouges retirés)."""
        bx0, by0, bx1, by1 = [int(v) for v in box]
        zone = clean.crop((bx0, by0, bx1, by1))
        zw, zh = zone.size
        if zw < 30 or zh < 30:
            return None
        rows = zone.resize((1, zh), Image.BOX)
        drz = ImageDraw.Draw(zone)
        for yy, v in enumerate(rows.getdata()):
            if v > 0.30 * 255:                       # lignes pointillées / soulignements imprimés
                drz.line((0, yy, zw, yy), fill=0)
        zone = zone.filter(ImageFilter.MedianFilter(3))
        n = sum(zone.histogram()[128:])
        bb = zone.point(lambda p: 255 if p > 128 else 0).getbbox()
        bh = (bb[3] - bb[1]) / H if bb else 0.0
        bw = (bb[2] - bb[0]) / W if bb else 0.0
        blue = blue_all.crop((bx0, by0, bx1, by1)).filter(ImageFilter.MedianFilter(3))
        colored = sum(blue.histogram()[128:]) / max(1, zw * zh)
        cbb = blue.point(lambda p: 255 if p > 128 else 0).getbbox()
        ch = (cbb[3] - cbb[1]) / H if cbb else 0.0
        cw = (cbb[2] - cbb[0]) / W if cbb else 0.0
        ratio = n / max(1, zw * zh)
        if colored >= 0.0015 and ch >= 0.015 and cw >= 0.04:
            verdict = "signe"                             # encre bleue/violette : jamais du texte imprimé
            bh, bw = max(bh, ch), max(bw, cw)
        elif ratio >= 0.004 and bh >= 0.018 and bw >= 0.05:
            verdict = "signe"
        elif ratio < 0.0012 or bh < 0.008:
            verdict = "vide"
        else:
            verdict = "douteux"
        return {"encre": round(ratio, 5), "couleur": round(colored, 5), "h": round(bh, 4), "w": round(bw, 4),
                "verdict": verdict}

    def stamp_level(box):
        """Cachets (encre bleue ou rouge, y compris leur texte imprimé) : indice de légalisation."""
        bx0, by0, bx1, by1 = [int(v) for v in box]
        if bx1 - bx0 < 30 or by1 - by0 < 30:
            return "aucun", 0.0
        m = ImageChops.lighter(blue_all.crop((bx0, by0, bx1, by1)), red_all.crop((bx0, by0, bx1, by1)))
        m = m.filter(ImageFilter.MedianFilter(3))
        r = sum(m.histogram()[128:]) / max(1, (bx1 - bx0) * (by1 - by0))
        bb = m.point(lambda p: 255 if p > 128 else 0).getbbox()
        h = (bb[3] - bb[1]) / H if bb else 0.0
        if r >= 0.01 and h >= 0.04:
            return "fort", round(r, 4)
        if r >= 0.002 and h >= 0.015:
            return "faible", round(r, 4)
        return "aucun", round(r, 4)

    def find_rule(x0_, x1_, ytop, ybot):
        """Ligne de signature imprimée sous le libellé (premier trait horizontal)."""
        if ybot - ytop < 10:
            return None
        strip = clean.crop((int(x0_), int(ytop), int(x1_), int(ybot)))
        rows = strip.resize((1, strip.size[1]), Image.BOX).getdata()
        for yy, v in enumerate(rows):
            if v > 0.30 * 255:
                return int(ytop) + yy
        return None

    out = []
    two_cols = len(chosen) >= 2
    for col, a in chosen:
        x0, y0, x1, y1 = a["b"]
        lx0, ly0, lx1, ly1 = a["line"]
        lh = max(ly1 - ly0, y1 - y0, 20)
        if two_cols:
            zx0, zx1 = (0, W // 2) if col == 0 else (W // 2, W)
        else:
            zx0, zx1 = max(0, x0 - int(0.15 * W)), min(W, x0 + int(0.40 * W))
        zy0 = max(0, y0 - int(0.3 * lh))
        rule = find_rule(zx0, zx1, y1 + int(0.3 * lh), min(H, y1 + int(0.16 * H)))
        if rule is not None:
            # signature au-dessus de la ligne (et un peu en dessous), légalisation en dessous
            sig_box = (zx0, zy0, zx1, min(H, rule + int(0.006 * H)))       # le cachet commence juste sous la ligne
            sig = measure(sig_box)
            legal_box = (max(0, zx0 - int(0.05 * W)), rule + int(0.004 * H),
                         min(W, zx1 + int(0.05 * W)), min(H, rule + int(0.25 * H)))
        else:
            sig_box = (zx0, zy0, zx1, min(H, y1 + int(0.17 * H)))
            sig = measure(sig_box)
            legal_box = (zx0, min(H, y1 + int(0.06 * H)), zx1, min(H, y1 + int(0.30 * H)))
        if sig is None:
            continue
        lvl, lratio = stamp_level(legal_box)
        red = red_all.crop((zx0, zy0, zx1, min(H, y1 + int(0.22 * H)))).filter(ImageFilter.MedianFilter(3))
        rouge = sum(red.histogram()[128:]) / max(1, red.size[0] * red.size[1])
        sig.update({"role": a["role"], "col": col, "rouge": round(rouge, 5), "ligne": rule is not None,
                    "tampon": lvl, "tampon_ratio": lratio})
        # v2 (D-019, accord du 23/11/2026) : coordonnées conservées pour la visionneuse — aucun effet sur les verdicts
        sig.update({"box": [int(v) for v in sig_box], "legal_box": [int(v) for v in legal_box],
                    "label_box": [int(v) for v in a["b"]]})
        out.append(sig)
    return out


def _has_sig_hint(text):
    from . import extract as E
    return bool(E.rx(SIG_HINT).search(re.sub(r"\s+", " ", E.norm(text))))


def _fitz_lines(page, scale):
    """Lignes/mots d'une page PDF texte au format OCR (coordonnées en pixels du rendu)."""
    lines = {}
    for x0, y0, x1, y1, w, b, l, _n in page.get_text("words"):
        k = (b, l)
        box = (int(x0 * scale), int(y0 * scale), int(x1 * scale), int(y1 * scale))
        if k not in lines:
            lines[k] = {"bbox": list(box), "words": []}
        L = lines[k]
        L["bbox"] = [min(L["bbox"][0], box[0]), min(L["bbox"][1], box[1]),
                     max(L["bbox"][2], box[2]), max(L["bbox"][3], box[3])]
        L["words"].append({"t": w, "b": box, "c": 99})
    return list(lines.values())
