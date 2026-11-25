"""Lecture d'un fichier dans un processus séparé.

Identique à `engine._read_job` (même lecture, mêmes zones), avec en plus les lignes OCR compactées sous la clé
`hl_lines` (boîte + texte) pour surligner les valeurs dans la visionneuse (D-019). Aucune fonction d'analyse du moteur
ne lit cette clé : les résultats sont identiques (test tests/app/test_visionneuse.py).
"""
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
