"""PDF à partir de HTML simple (PyMuPDF `fitz.Story`, déjà embarqué : aucune dépendance de plus, D-008)."""
import html as H
import io

CSS = """
body { font-family: sans-serif; font-size: 9pt; color: #1d2733; }
h1 { font-size: 16pt; color: #1f4e79; margin: 0 0 4pt 0; } h2 { font-size: 12pt; color: #1f4e79; margin: 10pt 0 4pt 0; }
p { margin: 2pt 0; } .muted { color: #5b6878; }
table { border-collapse: collapse; width: 100%; } th, td { border: 0.5pt solid #b9c2cd; padding: 2pt 3pt; text-align: left; }
th { background-color: #e8f0f8; } .ok { background-color: #C6EFCE; } .ko { background-color: #FFC7CE; }
.av { background-color: #FFC000; } .jaune { background-color: #FFF2CC; } .bleu { background-color: #DDEBF7; }
"""


def esc(v):
    return H.escape("" if v is None else str(v))


# saut de page explicite : chaque partie est mise en page par sa propre « Story ». Avec une seule Story, MuPDF 1.26
# redessine sur les pages suivantes les fonds de tableau (entêtes) déjà posés après un saut de page (traits fantômes).
PAGE_BREAK = "<!--saut-de-page-->"


def place_page(story, where):
    """Pose une page de la « Story ». MuPDF 1.26 se trompe parfois quand une ligne de tableau tombe pile en bas : il pose
    deux pages de contenu l'une sous l'autre, et la seconde sort de la feuille, perdue sans erreur (3.37, D-155). Le
    débordement se voit à la hauteur occupée : la page est alors reposée un peu moins haute."""
    import fitz
    box = fitz.Rect(where)
    for _ in range(60):
        more, filled = story.place(box)
        if filled[3] <= where.y1 + 1:
            return more
        box.y1 -= 5
    raise ValueError("Mise en page du PDF impossible : utilisez l'export Excel.")


def html_to_pdf(body_html, images=None, landscape=True):
    import fitz
    arch = fitz.Archive()
    for name, data in (images or {}).items():
        arch.add(data, name)
    out = io.BytesIO()
    w = fitz.DocumentWriter(out)
    mb = fitz.paper_rect("a4-l" if landscape else "a4")
    where = mb + (30, 30, -30, -30)
    for part in body_html.split(PAGE_BREAK):
        if not part.strip():
            continue
        story = fitz.Story(html=f"<html><body>{part}</body></html>", archive=arch, user_css=CSS)
        more = 1
        while more:
            dev = w.begin_page(mb)
            more = place_page(story, where)
            story.draw(dev)
            w.end_page()
    w.close()
    return out.getvalue()
