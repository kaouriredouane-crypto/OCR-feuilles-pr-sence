"""Fabrique le dossier portable Windows ControleDossiers/ et ControleDossiers.zip (Annexe B).

Prérequis : build/winpy (python build/mkenv.py + roues Windows, Annexe B2), moteur/tessdata (get_tessdata.sh), Go.
Usage : python build/build_portable.py [dossier_de_sortie]   (défaut : dist/)
"""
import fnmatch
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINPY = os.path.join(ROOT, "build", "winpy")
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "dist"))
PKG = os.path.join(OUT, "ControleDossiers")

# allègement du runtime (Annexe B2.3) + Tk (plus d'interface Tkinter)
DROP_DIRS = {"Lib/test", "Lib/idlelib", "Lib/ensurepip", "Lib/lib2to3", "Lib/turtledemo", "Lib/tkinter", "Tools",
             "include", "Scripts", "conda-meta", "Lib/site-packages/pip", "Lib/site-packages/setuptools",
             "Lib/site-packages/_distutils_hack", "Library/lib/tcl8.6", "Library/lib/tk8.6", "Library/include",
             "etc", "share", "Library/share", "Library/lib/cmake", "Library/lib/pkgconfig"}
DROP_FILES = ["*.lib", "*.a", "*.pyc", "*.pdb", "_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "distutils-precedence.pth"]
PIP_TARGET = ["sqlcipher3-wheels==0.5.7"]                       # ajoutées au runtime si absentes


def rel(p, base):
    return os.path.relpath(p, base).replace(os.sep, "/")


def copy_runtime():
    dst = os.path.join(PKG, "runtime")

    def ignore(d, names):
        out = set()
        for n in names:
            r = rel(os.path.join(d, n), WINPY)
            if r in DROP_DIRS or n == "__pycache__" or any(fnmatch.fnmatch(n, pat) for pat in DROP_FILES):
                out.add(n)
            if fnmatch.fnmatch(n, "pip-*.dist-info") or fnmatch.fnmatch(n, "setuptools-*"):
                out.add(n)
        return out
    shutil.copytree(WINPY, dst, ignore=ignore)
    sp = os.path.join(dst, "Lib", "site-packages")
    if not os.path.isdir(os.path.join(sp, "sqlcipher3")):
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "--no-compile", "--only-binary=:all:",
                               "--platform", "win_amd64", "--python-version", "3.12", "--implementation", "cp",
                               "--no-deps", "--target", sp, *PIP_TARGET])
    if os.path.isdir(os.path.join(sp, "numpy")):
        raise SystemExit("numpy présent dans le runtime : interdit (plante sous Wine, Annexe B).")


def copy_app():
    ign = shutil.ignore_patterns("__pycache__", "*.pyc")
    app = os.path.join(PKG, "app")
    os.makedirs(app)
    shutil.copy(os.path.join(ROOT, "app", "main.py"), app)
    shutil.copytree(os.path.join(ROOT, "app", "server"), os.path.join(app, "server"), ignore=ign)
    shutil.copytree(os.path.join(ROOT, "app", "web"), os.path.join(app, "web"), ignore=ign)
    # moteur copié tel quel (CLAUDE.md : modifié seulement avec accord)
    shutil.copytree(os.path.join(ROOT, "moteur", "ocr_dossiers"), os.path.join(app, "ocr_dossiers"), ignore=ign)
    td = os.path.join(PKG, "tessdata")
    os.makedirs(td)
    for lang in ("fra", "ara", "eng", "osd"):
        shutil.copy(os.path.join(ROOT, "moteur", "tessdata", f"{lang}.traineddata"), td)
    ref = os.path.join(PKG, "referentiels")
    os.makedirs(ref)
    for f in ("Table_grades_FR_AR.xlsx", "Template_OCR.xlsx"):
        shutil.copy(os.path.join(ROOT, "referentiels", f), ref)
    shutil.copy(os.path.join(ROOT, "build", "LISEZ-MOI.txt"), PKG)
    for doc in ("Guide_utilisation.pdf", "NOTES_DE_VERSION.md"):              # livrables (MASTER_PROMPT § 14)
        src = os.path.join(ROOT, "docs", doc)
        if not os.path.exists(src):
            raise SystemExit(f"{doc} manquant : fabriquez-le avant le paquet (docs/).")
        shutil.copy(src, PKG)


def make_examples():
    """Exemples fictifs assortis (extrait SI + ZIP de pièces) pour s'entraîner : aucune donnée réelle."""
    ex = os.path.join(PKG, "exemples")
    os.makedirs(ex)
    code = (f"import sys; sys.path.insert(0, {os.path.join(ROOT, 'tests')!r}); "
            f"from e2e.parcours import fixtures; fixtures({ex!r})")
    subprocess.check_call([sys.executable, "-c", code])
    os.replace(os.path.join(ex, "extrait_SI_fictif.xlsx"), os.path.join(ex, "Exemple - extrait SI fictif.xlsx"))
    os.replace(os.path.join(ex, "pieces_fictives.zip"), os.path.join(ex, "Exemple - pieces fictives.zip"))
    os.replace(os.path.join(ex, "liste_activite_fictive.xlsx"), os.path.join(ex, "Exemple - liste d'activite fictive.xlsx"))


def precompile():
    """Code précompilé (.pyc « unchecked-hash » : jamais revalidé, donc jamais réécrit) avec un Python 3.12 :
    le programme n'écrit rien dans son dossier et démarre plus vite."""
    py = shutil.which("python3.12") or sys.executable
    for d in (os.path.join(PKG, "runtime", "Lib"), os.path.join(PKG, "app")):
        subprocess.call([py, "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", d])


def build_launcher():
    env = dict(os.environ, GOOS="windows", GOARCH="amd64", CGO_ENABLED="0")
    subprocess.check_call(["go", "build", "-ldflags", "-H=windowsgui -s -w", "-o",
                           os.path.join(PKG, "ControleDossiers.exe"), "."], cwd=os.path.join(ROOT, "build", "launcher"),
                          env=env)


def write_manifest():
    """MANIFEST.json : version + empreinte de chaque fichier (mise à jour en un clic, D-130)."""
    import re
    sys.path.insert(0, os.path.join(ROOT, "build", "ci"))
    import manifeste
    with open(os.path.join(ROOT, "app", "server", "paths.py"), encoding="utf-8") as fh:
        version = re.search(r'VERSION = "([^"]+)"', fh.read())[1]
    manifeste.write(PKG, version)
    return version


def make_zip():
    z = os.path.join(OUT, "ControleDossiers.zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for d, _ds, fs in os.walk(PKG):
            for f in fs:
                full = os.path.join(d, f)
                zf.write(full, rel(full, OUT))
    with zipfile.ZipFile(z) as zf:
        bad = zf.testzip()
        if bad:
            raise SystemExit(f"ZIP corrompu : {bad}")
    return z


def size(p):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _ds, fs in os.walk(p) for f in fs)


if __name__ == "__main__":
    if not os.path.isdir(WINPY):
        raise SystemExit("build/winpy absent : voir Annexe B2 (python build/mkenv.py + roues Windows).")
    shutil.rmtree(PKG, ignore_errors=True)
    os.makedirs(PKG)
    copy_runtime()
    copy_app()
    make_examples()
    precompile()
    build_launcher()
    write_manifest()
    z = make_zip()
    print(f"dossier : {PKG} ({size(PKG) / 1e6:.0f} Mo)")
    print(f"ZIP     : {z} ({os.path.getsize(z) / 1e6:.0f} Mo)")
