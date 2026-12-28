"""Corpus FICTIF pour mesurer la qualité de la lecture (phase 4, D-115). Aucune donnée réelle.

Chaque dossier existe en deux versions :
  - « texte » : les pages déjà lues (texte exact) → ce que le moteur conclut quand la lecture est parfaite ;
  - « images » : les mêmes pièces rendues en images puis abîmées selon un niveau de dégradation → lues par Tesseract.
Tout écart entre les deux résultats vient donc de la lecture seule, sans annotation à la main.

Rendu déterministe (graine fixe, polices DejaVu fournies dans polices/) : même corpus sous Linux et Windows.
"""
import io
import os
import random

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
POL = os.path.join(HERE, "polices")
W, H = 1654, 2339                      # A4 à 200 dpi

# ------------------------------------------------------------------ identités fictives
IDENTITES = [
    # nom, prénom, sexe, CIN, code banque (3) + suite (19) du RIB, rang, spécialité, h/sem, semaines, année, date
    ("FICTIF", "Youssef", "M", "ZZ100001", "007", "4500000123456789012", "Professeur de l'Enseignement Supérieur",
     "Cardiologie", 4, 12, "2025-2026", "01/10/2025"),
    ("EXEMPLE", "Salma", "F", "ZZ100002", "145", "7800000987654321098", "Professeur Agrégé",
     "Pédiatrie", 6, 10, "2025-2026", "15/09/2025"),
    ("MODELE", "Hind", "F", "ZZ100003", "230", "8100000555666777888", "Professeur Assistant",
     "Gynécologie-Obstétrique", 3, 14, "2025-2026", "22/10/2025"),
    ("TESTEUR", "Karim", "M", "ZZ100004", "011", "7800000111222333444", "Professeur de l'Enseignement Supérieur",
     "Chirurgie générale", 5, 8, "2024-2025", "03/02/2025"),
    ("ESSAI", "Omar", "M", "ZZ100005", "225", "4500000999888777666", "Professeur Agrégé",
     "Cardiologie", 2, 16, "2025-2026", "08/11/2025"),
    ("DEMO", "Nadia", "F", "ZZ100006", "007", "8100000246813579135", "Professeur Assistant",
     "Pédiatrie", 4, 9, "2025-2026", "29/09/2025"),
]

GRADE_SI = {"Professeur de l'Enseignement Supérieur": "Professeur de l'enseignement supérieur - médecin",
            "Professeur Agrégé": "Professeur agrégé - médecin",
            "Professeur Assistant": "Professeur assistant - médecin"}


def rib(code, suite):
    """RIB fictif de 24 chiffres à clé exacte (modulo 97)."""
    p = f"{code}{suite}"
    return p + f"{97 - (int(p) * 100 % 97):02d}"


def _mrz_check(s):
    w, t = (7, 3, 1), 0
    for i, ch in enumerate(s):
        v = int(ch) if ch.isdigit() else (ord(ch) - 55 if ch.isalpha() else 0)
        t += v * w[i % 3]
    return t % 10


def mrz(cin, nom, prenom, sexe, dob="800312", exp="300101", doc="ZZ1234567"):
    c = _mrz_check
    l1 = f"IDMAR{doc}{c(doc)}{cin}".ljust(30, "<")
    l2 = f"{dob}{c(dob)}{sexe}{exp}{c(exp)}MAR".ljust(29, "<")
    comp = l1[5:30] + l2[0:7] + l2[8:15] + l2[18:29]
    l2 = l2 + str(c(comp))
    l3 = f"{nom}<<{prenom.upper()}".ljust(30, "<")
    return [l1, l2, l3]


def pieces(ident):
    """Pièces d'un dossier : {nom de fichier: (lignes de texte, lignes MRZ)}."""
    nom, prenom, sexe, cin, code, suite, rang, spec, hs, sem, annee, date = ident
    r = rib(code, suite)
    civ = "M." if sexe == "M" else "Mme"
    return {
        "CIN.jpg": (["ROYAUME DU MAROC", "CARTE NATIONALE D'IDENTITE", f"{nom} {prenom}",
                     "Né(e) le 12.03.1980 à Marrakech", "Valable jusqu'au 01.01.2030", f"N° {cin}"],
                    mrz(cin, nom, prenom, sexe)),
        "RIB.jpg": (["Relevé d'identité bancaire", f"Titulaire : {civ} {nom} {prenom}",
                     f"RIB : {r[:3]} {r[3:6]} {r[6:22]} {r[22:]}", f"IBAN : MA{98 - int(r + '221000') % 97:02d} "
                     + " ".join(r[i:i + 4] for i in range(0, 24, 4))], []),
        "Attestation_travail.jpg": (["Université Cadi Ayyad", "Faculté de Médecine et de Pharmacie", "Marrakech",
                                     "ATTESTATION DE TRAVAIL",
                                     "Le Doyen de la Faculté de Médecine et de Pharmacie atteste que",
                                     f"{civ} {nom} {prenom}", rang, f"Spécialité : {spec}",
                                     "exerce ses fonctions à ce jour.", "Fait à Marrakech le 10/09/2025"], []),
        "Autorisation.jpg": (["Royaume du Maroc", "Ministère de la Santé", "AUTORISATION",
                              f"{civ} {nom} {prenom}, {rang}, est autorisé(e) à assurer des heures d'enseignement",
                              f"au titre de l'année universitaire {annee}",
                              f"à raison de {hs} heures par semaine pendant {sem} semaines",
                              f"Fait à Marrakech le {date}"], []),
    }


def texte_de(lignes, mrz_l):
    return "\n".join(lignes + mrz_l)


# ------------------------------------------------------------------ rendu image
def _font(name, size):
    return ImageFont.truetype(os.path.join(POL, name), size)


def _wrap(d, text, font, width):
    words, out, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) > width and cur:
            out.append(cur)
            cur = w
        else:
            cur = t
    return out + ([cur] if cur else [])


def rendre(lignes, mrz_l):
    """Page A4 blanche, texte noir ; zone MRZ en chasse fixe sous le texte (comme au verso d'une CIN)."""
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    f, fb, fm = _font("DejaVuSans.ttf", 34), _font("DejaVuSans-Bold.ttf", 40), _font("DejaVuSansMono.ttf", 40)
    y = 200
    for i, line in enumerate(lignes):
        font = fb if i < 2 or line.isupper() else f
        for part in _wrap(d, line, font, W - 300):
            d.text((150, y), part, fill=(15, 15, 15), font=font)
            y += 62
        y += 14
    y += 80
    for line in mrz_l:
        d.text((150, y), line, fill=(15, 15, 15), font=fm)
        y += 58
    return im


def _jpeg(im, q):
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q)
    return b.getvalue()


def _speckles(im, rnd, n):
    px = im.load()
    for _ in range(n):
        px[rnd.randrange(im.width), rnd.randrange(im.height)] = (170, 170, 170)


def _scan(im, rnd):
    im = im.rotate(rnd.uniform(-0.7, 0.7), fillcolor="white", resample=Image.BICUBIC)
    im = im.filter(ImageFilter.GaussianBlur(0.6))
    _speckles(im, rnd, 3000)
    return im


def _photo(im, rnd):
    im = ImageEnhance.Contrast(im).enhance(0.55)
    fond = Image.new("RGB", im.size, (205, 196, 170))
    im = Image.blend(im, fond, 0.35)
    im = im.rotate(rnd.uniform(-2, 2), fillcolor=(120, 115, 100), resample=Image.BICUBIC)
    im = im.filter(ImageFilter.GaussianBlur(1.0))
    _speckles(im, rnd, 12000)
    return im


def _photo_ombre(im, rnd):
    """Photo de téléphone (3.36, D-154) : feuille vue un peu de biais sur une table, ombre qui s'épaissit vers la droite."""
    im = _photo(im, rnd)

    def j(k):
        return rnd.uniform(0, k)
    # coins de la SOURCE vus aux quatre coins de la photo : au-delà de la feuille, la table (gris foncé)
    quad = (-j(120), -j(120), -j(60), H + j(60), W + j(60), H + j(60), W + j(120), -j(120))
    im = im.transform(im.size, Image.QUAD, quad, resample=Image.BICUBIC, fillcolor=(110, 105, 95))
    ombre = Image.linear_gradient("L").rotate(-90).point(lambda p: 255 - p * 140 // 255).resize(im.size, Image.BILINEAR)
    im = ImageChops.multiply(im, Image.merge("RGB", (ombre,) * 3))
    return im.filter(ImageFilter.GaussianBlur(1.2))


# niveau → (transformation, qualité JPEG). L'ordre va du plus facile au plus difficile.
NIVEAUX = {
    "propre": (lambda im, r: im, 92),
    "scan": (_scan, 82),
    "de_travers": (lambda im, r: _scan(im, r).rotate(4.5, fillcolor="white", resample=Image.BICUBIC), 82),
    "tourne_90": (lambda im, r: _scan(im, r).rotate(90, expand=True), 82),
    "tourne_180": (lambda im, r: _scan(im, r).rotate(180), 82),
    "basse_resolution": (lambda im, r: _scan(im, r).resize((W * 9 // 20, H * 9 // 20), Image.LANCZOS), 75),
    "flou": (lambda im, r: im.filter(ImageFilter.GaussianBlur(2.2)), 80),
    "photo_sombre": (_photo, 55),
    "photo_ombre": (_photo_ombre, 55),
}


# ------------------------------------------------------------------ niveaux difficiles (3.40, D-158)
# Scans vraiment mauvais, comme ceux qui restaient illisibles : flou fort, très basse définition, encre pâle, bruit,
# fax, photocopie de photocopie, photo envoyée par messagerie. Mesurés à part (--difficiles) : le banc standard garde
# ses seuils (95 % juste, 0 faux) et ces niveaux ont les leurs.
def _gris(im, rnd, n, couleur):
    px = im.load()
    for _ in range(n):
        px[rnd.randrange(im.width), rnd.randrange(im.height)] = couleur


def _tres_flou(im, rnd):
    return _scan(im, rnd).filter(ImageFilter.GaussianBlur(4.0))


def _tres_basse_resolution(im, rnd):
    return _scan(im, rnd).resize((W // 4, H // 4), Image.BOX)


def _pale(im, rnd):
    """Toner presque vide : encre gris clair, papier légèrement grisé."""
    im = Image.blend(im, Image.new("RGB", im.size, (236, 236, 232)), 0.87)
    im = _scan(im, rnd)
    return im.filter(ImageFilter.GaussianBlur(0.8))


def _bruite(im, rnd):
    """Copie sale : taches noires, trous blancs dans les lettres, grain."""
    im = _scan(im, rnd)
    _gris(im, rnd, 160000, (40, 40, 40))
    _gris(im, rnd, 160000, (255, 255, 255))
    return im.filter(ImageFilter.GaussianBlur(0.9))


def _fax(im, rnd):
    """Fax : demi-définition verticale, noir et blanc sans gris, points parasites, puis agrandi tel quel."""
    im = _scan(im, rnd).convert("L")
    im = im.resize((W * 2 // 3, H // 3), Image.BOX).point(lambda p: 0 if p < 140 else 255)
    im = im.resize((W, H), Image.NEAREST).convert("RGB")
    _gris(im, rnd, 90000, (0, 0, 0))
    return im


def _photocopie(im, rnd):
    """Photocopie de photocopie : traits amincis et coupés, fond gris tacheté, traînées verticales."""
    im = im.filter(ImageFilter.GaussianBlur(1.3)).convert("L").point(lambda p: 0 if p < 105 else 255).convert("RGB")
    im = Image.blend(im, Image.new("RGB", im.size, (150, 150, 150)), 0.30)
    _gris(im, rnd, 40000, (90, 90, 90))
    d = ImageDraw.Draw(im)
    for _ in range(4):
        x = rnd.randrange(im.width)
        d.line((x, 0, x + rnd.randrange(-30, 30), im.height), fill=(70, 70, 70), width=rnd.randrange(2, 6))
    return _scan(im, rnd)


def _messagerie(im, rnd):
    """Photo de la feuille envoyée par messagerie : sombre, floue, réduite à 1000 pixels, très compressée."""
    im = _photo(im, rnd)
    im.thumbnail((820, 820), Image.BOX)
    return im


NIVEAUX_DIFFICILES = {
    "tres_flou": (_tres_flou, 70),
    "tres_basse_resolution": (_tres_basse_resolution, 60),
    "pale": (_pale, 70),
    "bruite": (_bruite, 60),
    "fax": (_fax, 85),
    "photocopie": (_photocopie, 70),
    "messagerie": (_messagerie, 30),
}


def image(lignes, mrz_l, niveau, graine):
    tr, q = {**NIVEAUX, **NIVEAUX_DIFFICILES}[niveau]
    return _jpeg(tr(rendre(lignes, mrz_l), random.Random(graine)), q)
