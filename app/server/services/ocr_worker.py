"""Lecture d'un fichier dans un processus séparé.

Identique à `engine._read_job` (même lecture, mêmes zones), avec en plus les lignes OCR compactées sous la clé
`hl_lines` (boîte + texte) pour surligner les valeurs dans la visionneuse (D-019). Aucune fonction d'analyse du moteur
ne lit cette clé : les résultats sont identiques (test tests/app/test_visionneuse.py).
"""
import time

from ocr_dossiers import engine


def worker_init(tessdata):
    engine._worker_init(tessdata)


def compact_lines(lines):
    out = []
    for ln in lines or []:
        words = [w.get("t", "") for w in ln.get("words", []) if w.get("t")]
        if words:
            out.append({"b": [int(v) for v in ln["bbox"]], "t": " ".join(words)})
    return out


def read_job(name, data):
    from ocr_dossiers import reader
    pages = reader.read_file(name, data) or []
    out = []
    for p in pages:
        if p.get("method") == "ocr":
            try:
                p["zones"] = reader.extract_zones(p)
            except Exception:
                p["zones"] = {}
            p["hl_lines"] = compact_lines(p.get("lines"))
        out.append({k: v for k, v in p.items() if k not in ("image", "lines")})
    return out


def timed_read(name, data):
    """read_job + durée de la lecture en secondes, attente dans la file non comprise (temps restant, D-156)."""
    t = time.perf_counter()
    pages = read_job(name, data)
    return {"pages": pages, "secs": time.perf_counter() - t}


def selftest():
    """Diagnostic (phase 2, D-113) : initialise Tesseract dans le processus de lecture et lit une courte image
    fabriquée sur place. Prouve que le pool de lecture, les dictionnaires et Tesseract fonctionnent ensemble."""
    import tesserocr
    from ocr_dossiers import reader
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("L", (900, 160), 255)
    try:
        font = ImageFont.load_default(size=72)
    except TypeError:                                    # Pillow ancien : police par défaut sans taille
        font = ImageFont.load_default()
    ImageDraw.Draw(img).text((30, 30), "CONTROLE 2026", fill=0, font=font)
    api = reader._api("fra", tesserocr.PSM.SINGLE_LINE)
    api.SetImage(img)
    return {"text": api.GetUTF8Text().strip(), "version": tesserocr.tesseract_version().split("\n")[0],
            "tessdata": reader.TESSDATA}
