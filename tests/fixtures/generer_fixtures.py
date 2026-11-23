"""Génère les documents FICTIFS de test (aucune donnée réelle).

  python generer_fixtures.py <dossier_sortie>

Produit :
  - 5 contrats génériques scannés (signé par les deux, université seule, non signé, vacataire encre noire, bilingue)
  - leurs variantes gris / noir et blanc, et 2 contrats numériques (vide / e-signature)
  - 4 variantes du modèle réel UPM « Convention d'encadrement » (complet, sans signature,
    sans légalisation, ni l'un ni l'autre) reproduisant la mise en page : bloc « LE MEDECIN » à gauche,
    ligne de signature, cadre bleu de légalisation, cachet rouge daté, cachet rond bleu, mention arabe rouge.
"""
import io, math, os, random, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import fitz

random.seed(7)
W, H = 1654, 2339          # A4 à 200 dpi
F = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
f, fb, ft, fs = (ImageFont.truetype(F, 26), ImageFont.truetype(FB, 28), ImageFont.truetype(FB, 36),
                 ImageFont.truetype(F, 20))
BLUE, PURPLE, RED, BLACK = (25, 45, 160), (110, 40, 150), (200, 30, 45), (20, 20, 20)


def scribble(d, x, y, w, h, color, width=4):
    n = random.randint(3, 5)
    pts = [(x + t * w + 12 * math.sin(t * n * 2 * math.pi * 1.7),
            y + h / 2 + h / 2 * math.sin(t * n * 2 * math.pi) * math.cos(t * 3))
           for t in [i / 159 for i in range(160)]]
    d.line(pts, fill=color, width=width, joint="curve")
    d.line([(x + w * 0.1, y + h * 0.9), (x + w * 0.95, y + h * 0.75)], fill=color, width=width)


def scanify(im):
    im = im.rotate(random.uniform(-0.7, 0.7), fillcolor="white", resample=Image.BICUBIC)
    im = im.filter(ImageFilter.GaussianBlur(0.6))
    px = im.load()
    for _ in range(3000):
        px[random.randrange(W), random.randrange(H)] = (180, 180, 180)
    return im


def save_pdf(images, path, mode="RGB"):
    doc = fitz.open()
    for im in images:
        im = scanify(im)
        if mode != "RGB":
            im = im.convert(mode).convert("RGB")
        b = io.BytesIO()
        im.save(b, "JPEG", quality=82)
        pg = doc.new_page(width=595, height=842)
        pg.insert_image(pg.rect, stream=b.getvalue())
    doc.save(path)
    print(path)


# ---------------------------------------------------------------- modèle réel UPM (fictif)
FOOT = "Toutes les parties de la convention doivent être paraphées par les deux parties"


def conv_page(lines, footer=True):
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    y = 170
    for l in lines:
        font = fb if l.isupper() or l.startswith("Article") else f
        d.text((150, y), l, font=font, fill="black")
        y += 50
    if footer:
        d.text((300, H - 140), FOOT, font=fs, fill="black")
    return im


def convention(variant, name="Dr. FICTIF Nadia"):
    p1 = conv_page(["", "", "CONVENTION D'ENCADREMENT", "A DUREE DETERMINEE", "", "Entre", "",
                    "UPM PEDAGOGIQUE SA", "L'UNIVERSITE PRIVEE DE MARRAKECH", "", "ET", "", name], footer=False)
    p2 = conv_page(["ENTRE-LES SOUSSIGNES :", "", "UPM PEDAGOGIQUE SA, société anonyme, représentée par son",
                    "Président, ci-après « UPM », D'UNE PART,", "", "ET", "",
                    f"{name}, Médecin Généraliste, titulaire de la CIN N° ZZ999999,",
                    "Ci-après « Le Médecin », D'AUTRE PART,", "", "Article 1 : Objet de la convention",
                    "La présente convention a pour objet l'encadrement des étudiants en stage.",
                    "Article 2 : Durée", "La présente convention est conclue à durée déterminée."])
    p3 = conv_page(["Article 3 : Missions et attributions", "Le Médecin encadrant assure l'encadrement clinique.",
                    "Article 4 : Rémunération", "Les honoraires sont versés après service fait.",
                    "Article 5 : Rupture du contrat", "Chaque partie peut mettre fin à la convention avec préavis.",
                    "Article 6 : Election de domicile", "Les parties élisent domicile à leurs adresses respectives."])
    im = conv_page(["Article 7 : Litiges", "Tout litige relève des tribunaux de Marrakech.", "",
                    "Fait à Marrakech en deux (2) exemplaires légalisés, dont un remis au médecin."])
    d = ImageDraw.Draw(im)
    y0 = 1100
    d.text((170, y0), "LE MEDECIN", font=fb, fill="black")
    d.text((1000, y0), "UPM PEDAGOGIQUE SA", font=fb, fill="black")
    d.text((170, y0 + 60), name + ".", font=f, fill="black")
    line_y = y0 + 230
    d.line([(160, line_y), (640, line_y)], fill=(60, 60, 60), width=3)
    d.line([(1000, line_y), (1480, line_y)], fill=(60, 60, 60), width=3)
    if variant in ("complet", "sans_legalisation"):
        scribble(d, 200, y0 + 95, 330, 120, BLUE)
    if variant in ("complet", "sans_signature"):
        bx0, by0 = 150, line_y + 30
        d.rectangle((bx0, by0, bx0 + 640, by0 + 360), outline=BLUE, width=4)
        stamp_f = ImageFont.truetype(FB, 22)
        d.text((bx0 + 20, by0 + 15), "ROYAUME DU MAROC - CONSEIL D'ARRONDISSEMENT", font=stamp_f, fill=BLUE)
        d.text((bx0 + 20, by0 + 50), "Légalisation de la signature apposée en notre présence par :", font=stamp_f, fill=BLUE)
        d.text((bx0 + 20, by0 + 95), "Nom : NADIA FICTIF      N° CIN : ZZ999999", font=stamp_f, fill=BLUE)
        d.text((bx0 + 20, by0 + 140), "Annexe administrative - Bureau de légalisation", font=stamp_f, fill=BLUE)
        d.text((bx0 + 330, by0 + 200), "20 Avril 2026", font=ImageFont.truetype(FB, 30), fill=RED)
        d.ellipse((bx0 + 40, by0 + 190, bx0 + 260, by0 + 350), outline=BLUE, width=5)
        d.text((bx0 + 70, by0 + 255), "CONSEIL COMMUNAL", font=ImageFont.truetype(FB, 18), fill=BLUE)
        d.text((bx0 + 320, by0 + 260), "Pour le Président et par délégation", font=stamp_f, fill=RED)
    return [p1, p2, p3, im]


def main(out):
    os.makedirs(out, exist_ok=True)
    for v in ("complet", "sans_signature", "sans_legalisation", "aucun"):
        save_pdf(convention(v), os.path.join(out, f"Convention_UPM_FICTIF_Nadia_{v}.pdf"))
    # contrats génériques (script historique)
    here = os.path.dirname(os.path.abspath(__file__))
    import runpy
    sys.argv = ["mk", out]
    runpy.run_path(os.path.join(here, "_contrats_generiques.py"), run_name="__main__")
    # variantes gris / noir et blanc + numériques
    for src, mode, tag in [("Contrat_FICTIF_Youssef_both.pdf", "L", "gris"), ("Contrat_EXEMPLE_Salma_inst.pdf", "L", "gris"),
                           ("Contrat_FICTIF_Youssef_both.pdf", "1", "NB"), ("Contrat_EXEMPLE_Salma_inst.pdf", "1", "NB"),
                           ("Contrat_TESTEUR_Karim_none.pdf", "1", "NB")]:
        d = fitz.open(os.path.join(out, src))
        ims = [Image.open(io.BytesIO(p.get_pixmap(dpi=200).tobytes("png"))).convert("RGB") for p in d]
        doc = fitz.open()
        for im in ims:
            b = io.BytesIO()
            if mode == "1":
                im.convert("1").save(b, "PNG", optimize=True)              # noir et blanc 1 bit (léger)
            else:
                im.convert("L").save(b, "JPEG", quality=85)                 # niveaux de gris
            pg = doc.new_page(width=595, height=842); pg.insert_image(pg.rect, stream=b.getvalue())
        p = os.path.join(out, src[:-4] + f"_{tag}.pdf"); doc.save(p); print(p)
    from reportlab.pdfgen import canvas
    for v in ("vide", "esign"):
        p = os.path.join(out, f"Contrat_numerique_{v}.pdf")
        c = canvas.Canvas(p)
        c.setFont("Helvetica-Bold", 16); c.drawString(180, 780, "CONTRAT DE VACATION")
        c.setFont("Helvetica", 11); y = 740
        for l in ["Entre les soussignes : l'Universite Privee de Marrakech et M. TEST Ali,",
                  "ci-apres denomme le Vacataire.", "Article 1 : Objet - enseignements cliniques.",
                  "Article 2 : Volume horaire de 30 heures.", "Fait a Marrakech, le 10/10/2025."]:
            c.drawString(70, y, l); y -= 22
        c.setFont("Helvetica-Bold", 12); c.drawString(90, 520, "Pour l'Universite"); c.drawString(380, 520, "Le Vacataire")
        if v == "esign":
            im = Image.new("RGB", (400, 150), "white"); dd = ImageDraw.Draw(im)
            dd.line([(20 + i * 3, 75 + 50 * math.sin(i / 9)) for i in range(120)], fill=BLUE, width=5)
            tmp = os.path.join(out, "_esign.png"); im.save(tmp); c.drawImage(tmp, 370, 420, width=160, height=60)
        c.save(); print(p)
    t = os.path.join(out, "_esign.png")
    if os.path.exists(t):
        os.remove(t)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "contrats"))
