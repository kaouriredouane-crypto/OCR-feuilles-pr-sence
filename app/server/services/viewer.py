"""Visionneuse des pièces : image de la page telle que le moteur l'a analysée + zones surlignées (D-019, phase 2).

Repère des coordonnées = image analysée par le moteur :
  PDF texte : rendu 150 dpi (repère de la détection des signatures) ; PDF scanné : rendu 300 dpi puis même préparation
  et même rotation que l'OCR ; image : même préparation et rotation ; DOCX : images collées dans le même ordre.
Les pages lues avant la v2.2 n'ont pas les boîtes de lignes : elles sont calculées à la demande pour la seule page
ouverte (même image, même langue), puis enregistrées dans le cache chiffré.
"""
import io
import logging
import os
import re
import threading
from collections import OrderedDict

from ocr_dossiers import extract as E
from PIL import Image

from .. import paths
from . import bundles
from .ocr_queue import cache_get, cache_put
from .ocr_worker import compact_lines

log = logging.getLogger(__name__)
_LRU: OrderedDict = OrderedDict()
_LRU_LOCK = threading.Lock()
_OCR_LOCK = threading.Lock()          # l'API Tesseract n'est pas utilisable par deux fils à la fois

# pièces où chercher la source d'un champ (codes de type de page du moteur)
FIELD_SOURCES = {
    "contrat": ["CONTRAT"], "cin": ["CIN"], "rib": ["RIB"], "rib_score": ["RIB"], "banque": ["RIB"],
    "date": ["AUTORISATION"], "total_h": ["AUTORISATION"], "h_sem": ["AUTORISATION"], "semaines": ["AUTORISATION"],
    "annee": ["AUTORISATION"], "aut_verdict": ["AUTORISATION"],
    "grade_check": ["AUTORISATION", "ATT_TRAVAIL", "ATT_ORDRE", "CV", "DIPLOME"],
    "etab": ["AUTORISATION", "ATT_TRAVAIL", "CV"], "specialite": ["ATT_ORDRE", "AUTORISATION", "DIPLOME", "CV"],
    "diplomes": ["DIPLOME", "CV"], "diplome_ok": ["DIPLOME"], "cv": ["CV"], "attest_m": ["ATT_TRAVAIL", "ATT_ORDRE"],
    "piece_i": ["ENGAGEMENT", "ATT_RETRAITE", "ATT_ORDRE", "AUTORISATION"], "secteur": ["AUTORISATION", "ATT_TRAVAIL"],
}


def _cached_page(state, doc, page_no):
    pages = cache_get(state, doc["cache_key"]) or []
    return next((p for p in pages if p.get("page") == page_no), None), pages


def _render(state, doc, page_no, pinfo):
    """Image dans le repère du moteur (voir en-tête)."""
    from ocr_dossiers import reader
    data = bundles.read_piece(state, doc)
    ext = (doc["ext"] or os.path.splitext(doc["rel_path"])[1]).lower()
    rot = (pinfo or {}).get("rot") or 0
    skew = (pinfo or {}).get("skew") or 0           # 3.9 : page redressée avant lecture (absent = lue avant : 0)
    if ext == ".pdf":
        import fitz
        pdf = fitz.open(stream=data, filetype="pdf")
        if not 1 <= page_no <= len(pdf):
            raise ValueError("Page introuvable.")
        page = pdf[page_no - 1]
        if (pinfo or {}).get("method") == "texte":
            return Image.open(io.BytesIO(page.get_pixmap(dpi=150).tobytes("png"))).convert("RGB"), page
        img = Image.open(io.BytesIO(page.get_pixmap(dpi=reader.DPI).tobytes("png")))
        return reader._rotate(reader._straighten(reader._prepare(img), skew), rot).convert("RGB"), None
    if ext == ".docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        imgs = []
        for rel in d.part.rels.values():
            if "image" in rel.reltype:
                try:
                    im = Image.open(io.BytesIO(rel.target_part.blob))
                    if min(im.size) > 300:
                        imgs.append(im)
                except Exception:
                    pass
        if page_no == 1 or page_no - 2 >= len(imgs):
            return None, None                      # page de texte du document Word : pas d'image
        return reader._rotate(reader._straighten(reader._prepare(imgs[page_no - 2]), skew), rot).convert("RGB"), None
    img = Image.open(io.BytesIO(data))
    return reader._rotate(reader._straighten(reader._prepare(img), skew), rot).convert("RGB"), None


def page_count(state, doc):
    """Nombre de pages d'une pièce pas encore lue par l'OCR (aperçu des fichiers non attribués, 3.4)."""
    data = bundles.read_piece(state, doc)
    ext = (doc["ext"] or os.path.splitext(doc["rel_path"])[1]).lower()
    if ext == ".pdf":
        import fitz
        return len(fitz.open(stream=data, filetype="pdf"))
    if ext == ".docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        n = 0
        for rel in d.part.rels.values():
            if "image" in rel.reltype:
                try:
                    if min(Image.open(io.BytesIO(rel.target_part.blob)).size) > 300:
                        n += 1
                except Exception:
                    pass
        return 1 + n
    return 1


def coord_image(state, doc, page_no):
    key = (doc["id"], page_no)
    with _LRU_LOCK:
        if key in _LRU:
            _LRU.move_to_end(key)
            return _LRU[key]
    from ocr_dossiers import reader
    pinfo, _ = _cached_page(state, doc, page_no)
    img, fitz_page = _render(state, doc, page_no, pinfo)
    entry = {"img": img, "pinfo": pinfo,
             "fitz_lines": compact_lines(reader._fitz_lines(fitz_page, 150 / 72)) if fitz_page is not None else None}
    with _LRU_LOCK:
        _LRU[key] = entry
        while len(_LRU) > 6:
            _LRU.popitem(last=False)
    return entry


def page_png(state, doc, page_no, width=1400):
    e = coord_image(state, doc, page_no)
    img = e["img"]
    if img is None:
        return None
    if img.width > width:
        img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ----------------------------------------------------------------------- zones surlignées
def _ensure_lines(state, doc, page_no, entry):
    """Lignes OCR de la page (calculées à la demande si la page a été lue avant la v2.2)."""
    p = entry["pinfo"] or {}
    if entry["fitz_lines"] is not None:
        return entry["fitz_lines"]
    if p.get("hl_lines") is not None or p.get("method") != "ocr" or entry["img"] is None:
        return p.get("hl_lines") or []
    from ocr_dossiers import reader
    with _OCR_LOCK:
        if reader.TESSDATA is None:
            reader.set_tessdata(paths.tessdata_dir())
        lang = "ara+fra" if p.get("script") == "Arabic" else "fra+ara"
        _t, _c, lines = reader._ocr_full(entry["img"], lang)
        hl = compact_lines(lines)
        sig = None
        if p.get("sig") and not any("box" in z for z in p["sig"]):
            try:
                sig = reader.signature_zones(entry["img"], lines)
            except Exception as e:                # zones de signature facultatives : la page s'affiche quand même
                log.warning("zones de signature non calculées (%s)", type(e).__name__)
                sig = None
    pinfo, pages = _cached_page(state, doc, page_no)
    if pinfo is not None:                         # enregistré : la prochaine ouverture est immédiate
        pinfo["hl_lines"] = hl
        if sig:
            # coordonnées seulement : les verdicts enregistrés ne changent pas
            for old, new in zip(pinfo.get("sig") or [], sig, strict=False):
                if old.get("role") == new.get("role"):
                    for k in ("box", "legal_box", "label_box"):
                        if k in new:
                            old[k] = new[k]
        cache_put(state, doc["cache_key"], pages)
        entry["pinfo"] = pinfo
    return hl


def _digits(s):
    return re.sub(r"\D", "", s or "")


def _match_lines(lines, field, value):
    v = str(value or "")
    if field == "recherche":                     # 3.30 : mots cherchés dans le texte des pièces
        from .textsearch import match_lines
        return match_lines(lines, v)
    out = []
    if field in ("rib", "rib_score", "banque"):
        rib = _digits(v) if field == "rib" else ""
        for ln in lines:
            d = _digits(ln["t"])
            if (rib and len(rib) >= 20 and (rib[:12] in d or rib[-12:] in d)) or \
                    (not rib and re.search(r"\b(rib|iban|code banque)\b", E.norm(ln["t"]))):
                out.append(ln)
    elif field == "cin":
        for ln in lines:
            t = ln["t"].replace(" ", "")
            if t.count("<") >= 3 or (v and len(v) >= 5 and v.upper() in t.upper()):
                out.append(ln)
    elif field in ("annee", "date", "total_h", "h_sem", "semaines", "aut_verdict"):
        pat = {"annee": r"20\d\d\s*[-/]\s*20\d\d", "aut_verdict": r"20\d\d\s*[-/]\s*20\d\d",
               "date": r"\d{1,2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{4}", "total_h": r"heure|ساع",
               "h_sem": r"semaine|اسبوع", "semaines": r"semaine|اسابيع"}[field]
        for ln in lines:
            if re.search(pat, E.norm(ln["t"])):
                out.append(ln)
    else:
        toks = [t for t in E.ascii_tokens(v) if len(t) >= 4][:6]
        if toks:
            for ln in lines:
                lt = E.ascii_tokens(ln["t"])
                hit = sum(1 for t in toks if any(t == x or (len(t) > 5 and t in x) for x in lt))
                if hit >= max(1, (len(toks) + 1) // 2):
                    out.append(ln)
    return out[:8]


def highlights(state, doc, page_no, field, value, width=1400):
    e = coord_image(state, doc, page_no)
    img = e["img"]
    if img is None:
        return {"boxes": [], "width": 0, "height": 0}
    f = min(1.0, width / img.width)
    boxes = []

    def add(b, label, kind):
        boxes.append({"x": round(b[0] * f), "y": round(b[1] * f), "w": round((b[2] - b[0]) * f),
                      "h": round((b[3] - b[1]) * f), "label": label, "kind": kind})
    p = e["pinfo"] or {}
    if field == "contrat" and p.get("sig") and not any("box" in z for z in p["sig"]):
        _ensure_lines(state, doc, page_no, e)
        p = e["pinfo"] or {}
    if field == "contrat":
        for z in p.get("sig") or []:
            if z.get("role") == "vacataire" and z.get("box"):
                sig_txt = {"signe": "présente", "vide": "absente", "douteux": "à vérifier"}.get(z.get("verdict"), "?")
                stamp = {"fort": "présent", "faible": "peu visible", "aucun": "absent"}.get(z.get("tampon"), "?")
                add(z["box"], "Signature du vacataire : " + sig_txt, "sig")
                add(z["legal_box"], "Zone de légalisation : cachet " + stamp, "legal")
    else:
        for ln in _match_lines(_ensure_lines(state, doc, page_no, e), field, value):
            add(ln["b"], ln["t"][:80], "texte")
    return {"boxes": boxes, "width": round(img.width * f), "height": round(img.height * f)}


def sources(db, teacher_id, field):
    """Pages où chercher la source d'un champ, dans l'ordre (types de pièce attendus)."""
    want = FIELD_SOURCES.get(field, [])
    docs = bundles.teacher_documents(db, teacher_id)
    ids = [d["id"] for d in docs]
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    pages = db.q(f"SELECT p.document_id, p.page_no, p.typ, p.sig_json FROM page p WHERE p.document_id IN ({q}) "
                 "ORDER BY p.document_id, p.page_no", ids)
    rank = {t: i for i, t in enumerate(want)}
    cand = [p for p in pages if p["typ"] in rank]
    if field == "contrat":                       # la page du bloc de signatures du vacataire d'abord
        cand.sort(key=lambda p: (0 if p["sig_json"] and "vacataire" in p["sig_json"] else 1, rank[p["typ"]], -p["page_no"]))
    else:
        cand.sort(key=lambda p: (rank[p["typ"]], p["document_id"], p["page_no"]))
    return [{"document_id": p["document_id"], "page": p["page_no"], "typ": p["typ"]} for p in cand]


def zone_png(state, doc, page_no, field, value, width=1100, pad=60, max_h=520):
    """Bande de la page autour de la zone lue (revue rapide, 3.17) : toute la largeur, hauteur limitée.
    Zone non repérée : la page entière réduite. Renvoie (png, trouvée) ; (None, False) pour un document Word."""
    e = coord_image(state, doc, page_no)
    img = e["img"]
    if img is None:
        return None, False
    hl = highlights(state, doc, page_no, field, value, width=img.width)
    boxes = hl["boxes"]
    found = bool(boxes)
    if found:
        top = max(0, min(b["y"] for b in boxes) - pad)
        bottom = min(img.height, max(b["y"] + b["h"] for b in boxes) + pad)
        if bottom - top > max_h * img.width / width:     # zones éloignées : on garde le haut de la première
            bottom = min(img.height, top + round(max_h * img.width / width))
        img = img.crop((0, top, img.width, bottom))
    if img.width > width:
        img = img.resize((width, max(1, round(img.height * width / img.width))), Image.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue(), found
