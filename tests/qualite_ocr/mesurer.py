"""Banc de mesure de la qualité de la lecture (phase 4, D-115) — données FICTIVES uniquement.

    TESSDATA_DIR=... python tests/qualite_ocr/mesurer.py [rapport.json] [--niveaux propre,scan] [--processus N]
        [--sans-redressement] [--sans-eclairage] [--sans-relecture] [--difficiles] [--exiger-juste 95] [--exiger-faux 0]
        [--github]

--difficiles : niveaux des scans vraiment mauvais (corpus.NIVEAUX_DIFFICILES, 3.40, D-158) au lieu des niveaux courants.

--exiger-* : code de sortie 1 si le taux global « juste » est inférieur ou si les erreurs silencieuses dépassent.
--github   : résumé en annotations GitHub Actions (::notice:: / ::error::).

Pour chaque dossier fictif et chaque niveau de dégradation, compare champ par champ le résultat du moteur sur les
IMAGES (lecture Tesseract) au résultat sur le TEXTE exact. Trois issues par champ :
  - juste    : même valeur que la lecture parfaite ;
  - prudent  : valeur absente, « à vérifier » ou signalée douteuse → l'utilisateur est averti ;
  - faux     : valeur différente présentée comme sûre → erreur silencieuse (la seule vraiment grave).
"""
import datetime as dt
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "moteur"))
sys.path.insert(0, HERE)

import corpus  # noqa: E402

TODAY = dt.date(2026, 11, 23)
CHAMPS = {"cin": "N° CIN", "rib": "RIB", "banque": "Banque", "grade_check": "Contrôle du grade",
          "specialite": "Spécialité", "etab": "Établissement", "piece_i": "Autorisation", "date": "Date autorisation",
          "h_sem": "Heures/semaine", "semaines": "Semaines", "annee": "Année"}
TYPES_ATTENDUS = {"CIN.jpg": "Carte d'identité", "RIB.jpg": "RIB", "Attestation_travail.jpg": "Attestation de travail",
                  "Autorisation.jpg": "Autorisation"}
PRUDENCE = ("invalide", "vérifier", "non vérifi", "illisible")   # valeurs qui avertissent l'utilisateur
VIDE = (None, "", "Non", "Oui")          # « Oui » pour la CIN : pièce présente mais n° non écrit (prudence)


def _tessdata_ascii(src):
    """Tesseract (Windows) refuse un chemin de dictionnaires avec accents (même cas que l'application, D-107) :
    nom court Windows, sinon copie dans le dossier temporaire (chemin sans accent)."""
    if src.isascii():
        return src
    if sys.platform == "win32":
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(src, buf, 1024) and buf.value.isascii():
            return buf.value
    import shutil
    import tempfile
    dst = os.path.join(tempfile.gettempdir(), "cd_qualite_tessdata")
    if not dst.isascii():
        return src
    os.makedirs(dst, exist_ok=True)
    for nom in os.listdir(src):
        if nom.endswith(".traineddata") and not os.path.isfile(os.path.join(dst, nom)):
            with open(os.path.join(src, nom), "rb") as a, open(os.path.join(dst, nom), "wb") as b:
                shutil.copyfileobj(a, b)
    return dst


def _init(tessdata, sans_redressement=False, sans_eclairage=False, sans_relecture=False):
    from ocr_dossiers import reader
    reader.set_tessdata(tessdata)
    if sans_relecture:                   # comparaison avec le moteur d'avant la 3.40 (lectures faibles non relues)
        reader.weak = lambda conf: False
    if sans_redressement:                # comparaison avec le moteur d'avant la 3.9 (pages de travers non redressées)
        reader.skew_angle = lambda img: 0.0
    if sans_eclairage:                   # comparaison avec le moteur d'avant la 3.36 (ombres non corrigées)
        reader.even_light = lambda img: None


def _lire(args):
    """Lit une image (processus séparé) ; renvoie les pages sans les images."""
    nom_fichier, data = args
    from ocr_dossiers import reader
    t = time.perf_counter()
    pages = [{k: v for k, v in p.items() if k not in ("image", "lines")} for p in reader.read_file(nom_fichier, data)]
    return pages, time.perf_counter() - t


def mots_lus(verite, lu):
    """Part des mots de la pièce (2 caractères ou plus) retrouvés tels quels dans la lecture : mesure plus fine que les
    valeurs du dossier, que la redondance des pièces protège (3.40, D-158)."""
    from collections import Counter
    v = Counter(re.findall(r"\w{2,}", verite))
    trouve = Counter(re.findall(r"\w{2,}", lu))
    return sum((v & trouve).values()), sum(v.values())


def _analyse(ident, files, table):
    from ocr_dossiers import engine
    v, douteux, notes, det = engine.analyse_teacher(ident[0], ident[1], files, [], TODAY, corpus.GRADE_SI[ident[6]], table)
    v = {k: (x.isoformat() if isinstance(x, dt.date) else x) for k, x in v.items()}
    return v, set(douteux), det


def _issue(champ, ref, val, douteux):
    if val == ref:
        return "juste"
    if val in VIDE or champ in douteux or any(m in str(val).lower() for m in PRUDENCE):
        return "prudent"
    return "faux"


def main(argv):
    from ocr_dossiers import grades
    tessdata = _tessdata_ascii(os.environ.get("TESSDATA_DIR", os.path.join(ROOT, "moteur", "tessdata")))
    out = next((a for a in argv if a.endswith(".json")), None)
    niveaux = list(corpus.NIVEAUX_DIFFICILES if "--difficiles" in argv else corpus.NIVEAUX)
    if "--niveaux" in argv:
        niveaux = argv[argv.index("--niveaux") + 1].split(",")
    nproc = int(argv[argv.index("--processus") + 1]) if "--processus" in argv else max(1, (os.cpu_count() or 2) - 1)
    table = grades.GradeTable.load(os.path.join(ROOT, "referentiels", "Table_grades_FR_AR.xlsx"))

    # 1. référence : lecture parfaite (texte exact)
    refs = {}
    for ident in corpus.IDENTITES:
        files = [(f, [{"text": corpus.texte_de(lg, m), "method": "ocr", "conf": 90, "page": 1, "zones": {}}])
                 for f, (lg, m) in corpus.pieces(ident).items()]
        v, _, det = _analyse(ident, files, table)
        refs[ident[0]] = ({c: v.get(c) for c in CHAMPS}, {d[0]: d[2] for d in det})

    # 2. images abîmées, lues en parallèle
    taches = []
    for i, ident in enumerate(corpus.IDENTITES):
        for n in niveaux:
            for j, (f, (lg, m)) in enumerate(corpus.pieces(ident).items()):
                taches.append((ident, n, f, corpus.image(lg, m, n, graine=1000 * i + 10 * j + niveaux.index(n))))
    t0 = time.perf_counter()
    sans = "--sans-redressement" in argv
    with ProcessPoolExecutor(nproc, initializer=_init, initargs=(tessdata, sans, "--sans-eclairage" in argv,
                                                                  "--sans-relecture" in argv)) as ex:
        lus = list(ex.map(_lire, [(f, data) for _, _, f, data in taches]))
    duree = time.perf_counter() - t0

    # 3. comparaison
    lignes = []
    par_dossier = {}
    for (ident, n, f, _), (pages, sec) in zip(taches, lus, strict=True):
        par_dossier.setdefault((ident, n), []).append((f, pages, sec))
    for (ident, n), files in par_dossier.items():
        ref, ref_types = refs[ident[0]]
        v, douteux, det = _analyse(ident, [(f, p) for f, p, _ in files], table)
        types = {d[0]: d[2] for d in det}
        for c in CHAMPS:
            lignes.append({"dossier": ident[0], "niveau": n, "champ": c, "attendu": ref[c], "obtenu": v.get(c),
                           "issue": _issue(c, ref[c], v.get(c), douteux)})
        for f, pages, sec in files:
            lus, total = mots_lus(corpus.texte_de(*corpus.pieces(ident)[f]), "\n".join(p.get("text", "") for p in pages))
            lignes.append({"dossier": ident[0], "niveau": n, "champ": "classement", "fichier": f,
                           "attendu": ref_types.get(f), "obtenu": types.get(f), "secondes": round(sec, 1),
                           "mots": [lus, total],
                           "issue": "juste" if types.get(f) == ref_types.get(f) else "prudent"})

    rapport = {"genere_le": dt.datetime.now().isoformat(timespec="seconds"), "plateforme": sys.platform,
               "sans_redressement": sans, "sans_eclairage": "--sans-eclairage" in argv,
               "sans_relecture": "--sans-relecture" in argv,
               "niveaux": niveaux, "dossiers": len(corpus.IDENTITES), "pieces_lues": len(taches),
               "duree_lecture_s": round(duree, 1), "processus": nproc, "lignes": lignes,
               "references": {k: r[0] for k, r in refs.items()}}
    rapport["synthese"] = synthese(lignes, niveaux)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(rapport, fh, ensure_ascii=False, indent=1, default=str)
    print(texte(rapport))
    return rapport


def _taux(ls):
    n = len(ls)
    c = {k: sum(1 for x in ls if x["issue"] == k) for k in ("juste", "prudent", "faux")}
    return {"n": n, **c, "juste_pct": round(100 * c["juste"] / n, 1) if n else None,
            "faux_pct": round(100 * c["faux"] / n, 1) if n else None}


def _mots(ls):
    m = [x["mots"] for x in ls if x.get("mots")]
    return round(100 * sum(a for a, _ in m) / max(1, sum(b for _, b in m)), 1)


def _secondes(ls):
    s = [x["secondes"] for x in ls if "secondes" in x]
    return round(sum(s) / max(1, len(s)), 2)


def synthese(lignes, niveaux):
    champs = list(CHAMPS) + ["classement"]
    return {"mots_par_niveau": {n: _mots([x for x in lignes if x["niveau"] == n]) for n in niveaux},
            "secondes_par_niveau": {n: _secondes([x for x in lignes if x["niveau"] == n]) for n in niveaux},
            "mots": _mots(lignes), "secondes": _secondes(lignes),
            "par_champ": {c: _taux([x for x in lignes if x["champ"] == c]) for c in champs},
            "par_niveau": {n: _taux([x for x in lignes if x["niveau"] == n]) for n in niveaux},
            "croise": {c: {n: _taux([x for x in lignes if x["champ"] == c and x["niveau"] == n]) for n in niveaux}
                       for c in champs},
            "global": _taux(lignes)}


def texte(r):
    s = r["synthese"]
    lab = {**CHAMPS, "classement": "Type de pièce reconnu"}
    out = [f"Qualité de la lecture — {r['dossiers']} dossiers fictifs × {len(r['niveaux'])} niveaux, "
           f"{r['pieces_lues']} pièces lues en {r['duree_lecture_s']} s ({r['plateforme']})", "",
           f"{'Champ':<24}{'juste':>8}{'prudent':>9}{'faux':>7}"]
    for c, t in s["par_champ"].items():
        out.append(f"{lab[c]:<24}{t['juste_pct']:>7} %{t['prudent']:>9}{t['faux']:>7}")
    out += ["", f"{'Niveau':<24}{'juste':>8}{'prudent':>9}{'faux':>7}{'mots lus':>11}{'s/pièce':>9}"]
    for n, t in s["par_niveau"].items():
        out.append(f"{n:<24}{t['juste_pct']:>7} %{t['prudent']:>9}{t['faux']:>7}{s['mots_par_niveau'][n]:>9} %"
                   f"{s['secondes_par_niveau'][n]:>9}")
    g = s["global"]
    out += ["", f"GLOBAL : {g['juste_pct']} % juste, {g['prudent']} prudent(s), {g['faux']} faux silencieux sur {g['n']}"
            f" ; {s['mots']} % des mots lus, {s['secondes']} s par pièce"]
    faux = [x for x in r["lignes"] if x["issue"] == "faux"]
    if faux:
        out += ["", "Erreurs silencieuses :"]
        out += [f"  {x['dossier']} / {x['niveau']} / {lab[x['champ']]} : attendu {x['attendu']!r}, obtenu {x['obtenu']!r}"
                for x in faux]
    return "\n".join(out)


def verdict(r, argv):
    """Contrôle des seuils demandés ; renvoie la liste des manquements."""
    g, ko = r["synthese"]["global"], []
    if "--exiger-juste" in argv and g["juste_pct"] < float(argv[argv.index("--exiger-juste") + 1]):
        ko.append(f"taux global juste {g['juste_pct']} % < {argv[argv.index('--exiger-juste') + 1]} %")
    if "--exiger-faux" in argv and g["faux"] > int(argv[argv.index("--exiger-faux") + 1]):
        ko.append(f"{g['faux']} erreur(s) silencieuse(s) > {argv[argv.index('--exiger-faux') + 1]}")
    return ko


if __name__ == "__main__":
    args = sys.argv[1:]
    rap = main(args)
    manques = verdict(rap, args)
    if "--github" in args:
        g = rap["synthese"]["global"]
        champs = ", ".join(f"{CHAMPS.get(c, 'type de pièce')} {t['juste_pct']} %"
                           for c, t in rap["synthese"]["par_champ"].items())
        print(f"::notice title=Qualité de la lecture::{g['juste_pct']} % juste, {g['prudent']} prudent(s), "
              f"{g['faux']} erreur(s) silencieuse(s) sur {g['n']} — {champs}")
        for m in manques:
            print(f"::error title=Qualité de la lecture::{m}")
    sys.exit(1 if manques else 0)
