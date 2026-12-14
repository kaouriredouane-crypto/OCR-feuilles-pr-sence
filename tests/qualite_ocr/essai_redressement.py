"""ESSAI (non appliqué au moteur) : redressement des pages légèrement de travers, pour en mesurer le gain.

Méthode sans numpy (le runtime Windows l'évite) : sur une vignette en niveaux de gris inversée, on fait tourner la
page de −8° à +8° et on garde l'angle qui donne les lignes de texte les plus nettes (variance maximale du profil
horizontal : moyenne de chaque ligne de pixels, calculée par Pillow en réduisant l'image à 1 pixel de large).
Appliqué seulement si l'angle trouvé dépasse 0,8°.

Activé par `mesurer.py --essai-redressement` : remplace `reader._prepare` le temps de la mesure.
"""
from PIL import Image, ImageOps, ImageStat

SEUIL = 0.8


def angle(img):
    g = ImageOps.invert(img.convert("L"))
    g.thumbnail((700, 700))
    g = g.point(lambda p: 255 if p > 90 else 0)

    def nettete(a):
        r = g.rotate(a, resample=Image.BILINEAR, expand=False)
        prof = r.resize((1, r.height), Image.BOX)
        return ImageStat.Stat(prof).var[0]

    best = max((x / 2 for x in range(-16, 17)), key=nettete)              # pas de 0,5°
    fin = max((best + x / 10 for x in range(-4, 5)), key=nettete)          # affiné à 0,1°
    return fin


def redresser(img):
    a = angle(img)
    if abs(a) < SEUIL:
        return img, 0.0
    fond = "white" if img.mode == "RGB" else 255
    return img.rotate(a, resample=Image.BICUBIC, expand=True, fillcolor=fond), a


def activer():
    from ocr_dossiers import reader
    orig = reader._prepare

    def _prepare(img):
        return redresser(orig(img))[0]
    reader._prepare = _prepare
