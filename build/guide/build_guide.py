"""Fabrique Guide_utilisation.pdf (MASTER_PROMPT § 14) à partir de guide.html et des captures FICTIVES du parcours.

  python build/guide/build_guide.py <dossier_captures> <sortie.pdf>
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "app"))

CSS = """
body { font-family: sans-serif; font-size: 10.5pt; color: #1d2733; line-height: 1.35; }
h1.cover { font-size: 26pt; color: #1f4e79; text-align: center; margin-top: 150pt; }
p.subtitle { font-size: 15pt; text-align: center; color: #1f4e79; margin-bottom: 20pt; }
h2 { font-size: 15pt; color: #1f4e79; border-bottom: 1px solid #b9c2cd; padding-bottom: 3pt; margin: 6pt 0 8pt 0; }
p { margin: 3pt 0 6pt 0; } li { margin-bottom: 3pt; }
img { width: 100%; margin: 4pt 0 8pt 0; border: 0.5pt solid #b9c2cd; }
.center { text-align: center; } .muted { color: #5b6878; }
.box { background-color: #e8f0f8; padding: 8pt; margin-top: 40pt; } .warn { background-color: #fff4dc; padding: 6pt; }
.ok { background-color: #C6EFCE; } .av { background-color: #FFC000; } .ko { background-color: #FFC7CE; }
.jaune { background-color: #FFF2CC; } .bleu { background-color: #DDEBF7; }
table.faq { border-collapse: collapse; width: 100%; font-size: 9.5pt; }
table.faq th, table.faq td { border: 0.5pt solid #b9c2cd; padding: 3pt 4pt; vertical-align: top; }
table.faq th { background-color: #e8f0f8; }
"""


def build(captures, out, version):
    import fitz
    with open(os.path.join(HERE, "guide.html"), encoding="utf-8") as fh:
        src = fh.read().replace("__VERSION__", version)
    arch = fitz.Archive()
    missing = []

    def img(m):
        name = m.group(1)
        p = os.path.join(captures, name + ".png")
        if not os.path.exists(p):
            missing.append(name)
            return ""
        pix = fitz.Pixmap(p)
        if pix.alpha:
            pix = fitz.Pixmap(pix, 0)
        w = 1400
        if pix.width > w:
            pix = fitz.Pixmap(pix, w, int(pix.height * w / pix.width), None)
        arch.add(pix.tobytes("jpg", jpg_quality=82), name + ".jpg")
        return f'src="{name}.jpg"'
    src = re.sub(r'src="CAPTURE:([\w-]+)"', img, src)
    if missing:
        raise SystemExit("captures manquantes : " + ", ".join(missing))
    # une section par page : chaque <h2 class="newpage"> commence une nouvelle page
    chunks = re.split(r'(?=<h2 class="newpage">)', src)
    w = fitz.DocumentWriter(out)
    mb = fitz.paper_rect("a4")
    where = mb + (48, 50, -48, -50)
    page_no = 0
    for chunk in chunks:
        story = fitz.Story(html=f"<html><body>{chunk}</body></html>", archive=arch, user_css=CSS)
        more = 1
        while more:
            dev = w.begin_page(mb)
            more, _ = story.place(where)
            story.draw(dev)
            w.end_page()
            page_no += 1
    w.close()
    # numéros de page et pied de page
    doc = fitz.open(out)
    for i, page in enumerate(doc):
        if i:
            page.insert_text((48, mb.height - 25), "Contrôle des dossiers vacataires — guide d'utilisation", fontsize=8,
                             color=(0.36, 0.41, 0.47))
            page.insert_text((mb.width - 70, mb.height - 25), f"{i + 1} / {len(doc)}", fontsize=8, color=(0.36, 0.41, 0.47))
    doc.set_metadata({"title": "Contrôle des dossiers vacataires — Guide d'utilisation", "author": "", "subject": version})
    doc.save(out + ".tmp", garbage=3, deflate=True)
    doc.close()
    os.replace(out + ".tmp", out)
    return page_no


if __name__ == "__main__":
    from server.paths import VERSION
    n = build(sys.argv[1], sys.argv[2], VERSION)
    print(f"{sys.argv[2]} : {n} pages, {os.path.getsize(sys.argv[2]) // 1024} Ko")
