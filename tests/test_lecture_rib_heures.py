"""3.28 (D-137) : fiabilité de lecture du RIB et des heures — accord de l'utilisateur du 21/12/2026. Données FICTIVES.

- RIB du SI identique à la lecture (clé exacte, titulaire retrouvé) = seconde lecture → 100 % ;
- clé fausse : un seul chiffre corrigé, confirmé par une autre lecture fausse différente ou par le RIB du SI → 70 % ;
- troisième lecture ciblée des lignes du RIB (« rib_text ») = lecture indépendante ;
- heures : combinaison cohérente parmi les nombres lus, sinon total = h/sem × semaines, à vérifier.
"""
import pytest
from conftest import page
from ocr_dossiers import extract as E
from ocr_dossiers import rib as R
from test_rib_cin import RIB1, RIB2, _pages, check


def _check(pages, si=None):
    from ocr_dossiers import engine
    return R.check(pages, "FICTIF", "Youssef", engine.tokens, engine._tok_match, si)


def _bad(r, pos, d=None):
    """Même RIB avec le chiffre de la position pos changé (clé alors fausse)."""
    c = d if d is not None else str((int(r[pos]) + 3) % 10)
    out = r[:pos] + c + r[pos + 1:]
    assert not R.rib_valid(out)
    return out


# ------------------------------------------------------------------ RIB du SI = seconde lecture
def test_rib_du_si_identique_vaut_seconde_lecture():
    v, s, n = _check(_pages(f"RIB : {RIB1}"), si=" ".join([RIB1[:3], RIB1[3:6], RIB1[6:22], RIB1[22:]]))
    assert (v, s) == (RIB1, 100)
    assert any("extrait SI" in x for x in n) and not any("une seule fois" in x for x in n)


def test_rib_du_si_different_ne_change_rien():
    v, s, _ = _check(_pages(f"RIB : {RIB1}"), si=RIB2)
    assert (v, s) == (RIB1, 70)


def test_rib_du_si_ne_remplace_pas_le_titulaire():
    v, s, n = _check(_pages(f"RIB : {RIB1}", nom="AUTRE"), si=RIB1)
    assert s == 70 and any("titulaire" in x for x in n)


def test_rib_du_si_illisible_ignore():
    assert _check(_pages(f"RIB : {RIB1}"), si="7,45E+21")[1] == 70
    assert _check(_pages(f"RIB : {RIB1}"), si=_bad(RIB1, 9))[1] == 70     # clé fausse dans le SI : ignoré


def test_sans_si_regle_inchangee():
    assert check(_pages(f"RIB : {RIB1}"))[1] == 70


# ------------------------------------------------------------------ clé fausse : un chiffre corrigé et confirmé
def test_cle_fausse_corrigee_par_le_si_reste_a_verifier():
    v, s, n = _check(_pages(f"RIB : {_bad(RIB1, 10)}"), si=RIB1)
    assert (v, s) == (RIB1, 70)                                    # jamais 100 % par cette voie
    assert any("un seul chiffre corrigé" in x and "extrait SI" in x for x in n)


def test_cle_fausse_corrigee_par_deux_lectures_differentes():
    p = _pages(f"RIB : {_bad(RIB1, 4)}", alt=f"RIB {_bad(RIB1, 15)}")
    v, s, n = _check(p)
    assert (v, s) == (RIB1, 70) and any("autre lecture" in x for x in n)


def test_cle_fausse_meme_erreur_deux_fois_non_corrigee():
    b = _bad(RIB1, 4)
    v, s, _ = _check(_pages(f"RIB : {b}", alt=f"RIB {b}"))     # la même erreur lue deux fois ne confirme rien
    assert s == 0 and "clé invalide" in v


def test_cle_fausse_sans_confirmation_reste_0():
    v, s, _ = _check(_pages(f"RIB : {_bad(RIB1, 10)}"))
    assert s == 0 and "clé invalide" in v


def test_corrections_un_chiffre():
    fx = R.one_digit_fixes(_bad(RIB1, 7))
    assert RIB1 in fx and all(R.rib_valid(x) for x in fx)
    assert R.one_digit_fixes("123") == set()


# ------------------------------------------------------------------ troisième lecture ciblée
def test_troisieme_lecture_compte_comme_independante():
    p = _pages(f"RIB : {RIB1}")
    p[0]["rib_text"] = " ".join([RIB1[:3], RIB1[3:6], RIB1[6:22], RIB1[22:]])
    v, s, _ = _check(p)
    assert (v, s) == (RIB1, 100)


def test_troisieme_lecture_differente_signale_deux_rib():
    p = _pages(f"RIB : {RIB1}")
    p[0]["rib_text"] = RIB2
    v, s, n = _check(p)
    assert s == 70 and any("plusieurs RIB" in x for x in n)


# ------------------------------------------------------------------ heures
def _aut(txt):
    return E.autorisation_fields(page("Autorisation d'enseigner 2026-2027\n" + txt))


def test_heures_coherentes_inchangees():
    r = _aut("Volume horaire : 40 heures\n4 h par semaine\nNombre de semaines : 10")
    assert r["total_h"] == (40, E.SURE) and r["h_sem"] == (4, E.SURE) and r["semaines"] == (10, E.SURE)


def test_heures_autre_combinaison_coherente():
    # le premier nombre de semaines lu (12, mention parasite) ne concorde pas ; « 10 semaines » oui
    r = _aut("Volume horaire : 40 heures\n4 h par semaine\nNombre de semaines : 12\nsoit 10 semaines")
    assert (r["total_h"][0], r["h_sem"][0], r["semaines"][0]) == (40, 4, 10)
    assert r["total_h"][1] == E.LU and any("combinaison cohérente" in x for x in r["notes"])


def test_heures_incoherentes_total_deduit_a_verifier():
    r = _aut("Volume horaire : 45 heures\n4 h par semaine\nNombre de semaines : 10")
    assert r["total_h"] == (40, E.DOUTE) and r["h_sem"] == (4, E.DOUTE) and r["semaines"] == (10, E.DOUTE)
    assert any("incohérentes (45 ≠ 4 × 10)" in x and "à vérifier" in x for x in r["notes"])


def test_total_absent_deduit_a_verifier():
    r = _aut("4 h par semaine\nNombre de semaines : 12")
    assert r["total_h"] == (48, E.DOUTE) and any("non lu" in x for x in r["notes"])
    assert r["h_sem"] == (4, E.LU) and r["semaines"] == (12, E.LU)          # lues : seul le total est calculé


def test_heures_sans_hsem_ni_semaines_rien_de_deduit():
    r = _aut("Volume horaire : 45 heures")
    assert r["total_h"] == (45, E.LU) and "h_sem" not in r and "semaines" not in r


# ------------------------------------------------------------------ lecture réelle (image fictive)
def _font():
    """Police identique sur tous les systèmes (Vera, livrée avec reportlab), sinon une police du système."""
    import glob
    import os
    cands = []
    try:
        import reportlab
        cands.append(os.path.join(os.path.dirname(reportlab.__file__), "fonts", "Vera.ttf"))
    except ImportError:
        pass
    cands += (glob.glob("/usr/share/fonts/**/DejaVuSans.ttf", recursive=True)
              + [os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", "arial.ttf")])
    for f in cands:
        if os.path.isfile(f):
            return f
    return None


def _tessdata_ascii(path):
    """Comme l'application (paths.tessdata_dir, D-107) : sous Windows, Tesseract refuse un chemin avec accents ; on
    prend le nom court du dossier. Le test crée un nouveau moteur (eng, ligne unique) : il lui faut un chemin valide."""
    import sys
    if sys.platform != "win32" or path.isascii():
        return path
    import ctypes
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024)
    return buf.value if n and buf.value.isascii() else path


@pytest.mark.ocr
def test_troisieme_lecture_reelle_ligne_du_rib():
    """Image floue d'un RIB fictif : la relecture ciblée des lignes chiffrées retrouve exactement les 24 chiffres."""
    import io
    import re

    from conftest import TESSDATA
    from ocr_dossiers import reader
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    reader.set_tessdata(_tessdata_ascii(TESSDATA))
    f = _font()
    if not f:
        pytest.skip("aucune police disponible pour dessiner l'image fictive")
    font = ImageFont.truetype(f, 34)
    im = Image.new("RGB", (1700, 1000), "white")
    d = ImageDraw.Draw(im)
    for i, t in enumerate(["BANQUE FICTIVE", "Relevé d'identité bancaire (RIB)", "Titulaire : M. FICTIF Youssef",
                           "RIB : " + " ".join([RIB1[:3], RIB1[3:6], RIB1[6:22], RIB1[22:]]),
                           "Agence : Marrakech (fictive)"]):
        d.text((80, 80 + i * 110), t, fill="black", font=font)
    im = im.filter(ImageFilter.GaussianBlur(1.4)).rotate(0.6, fillcolor="white")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    p = reader.read_img(buf.getvalue())[0]
    assert p["ribv"] == reader.RIB_VERSION
    if RIB1 not in re.sub(r"\D", "", p.get("rib_text") or ""):
        # diagnostic : lignes lues et relecture sans le filet d'exception
        lignes = [[w["t"] for w in ln.get("words", [])] for ln in p.get("lines") or []]
        try:
            brut = repr(reader._rib_lines(p.get("image"), p.get("lines")))
        except Exception as e:
            brut = f"exception {type(e).__name__}: {e}"
        pytest.fail(f"3e lecture : {p.get('rib_text')!r} ; relecture : {brut} ; lignes : {lignes}")
    v, s, _n = _check([dict(p, typ="RIB", file="rib.png")])
    assert v == RIB1 and s == 100
