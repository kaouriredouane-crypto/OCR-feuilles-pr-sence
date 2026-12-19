"""MANIFEST.json du paquet (mise à jour en un clic, D-130) : version + empreinte SHA-256 et taille de chaque fichier.

  python manifeste.py <dossier ControleDossiers> <version>     # (ré)écrit MANIFEST.json
  python manifeste.py --version-suivante <ControleDossiers.zip> <version> <sortie.zip> [--casse]
      fabrique, pour les essais, une « version suivante » du paquet (numéro changé ; --casse : programme qui ne démarre
      pas, pour vérifier le retour automatique à l'ancienne version).
"""
import hashlib
import json
import os
import re
import sys
import zipfile


def write(pkg, version):
    files = {}
    for d, _ds, fs in os.walk(pkg):
        for f in fs:
            full = os.path.join(d, f)
            r = os.path.relpath(full, pkg).replace(os.sep, "/")
            if r == "MANIFEST.json":
                continue
            h = hashlib.sha256()
            with open(full, "rb") as fh:
                for bloc in iter(lambda fh=fh: fh.read(1 << 20), b""):
                    h.update(bloc)
            files[r] = [h.hexdigest(), os.path.getsize(full)]
    with open(os.path.join(pkg, "MANIFEST.json"), "w", encoding="utf-8") as fh:
        json.dump({"app": "ControleDossiers", "version": version, "files": files}, fh, sort_keys=True)
    return files


def zip_dir(pkg, out):
    base = os.path.dirname(os.path.abspath(pkg))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for d, _ds, fs in os.walk(pkg):
            for f in fs:
                full = os.path.join(d, f)
                zf.write(full, os.path.relpath(full, base).replace(os.sep, "/"))
    return out


def next_version(src_zip, version, out_zip, broken=False):
    import tempfile
    tmp = tempfile.mkdtemp(prefix="version-suivante-")
    with zipfile.ZipFile(src_zip) as zf:
        zf.extractall(tmp)
    pkg = os.path.join(tmp, "ControleDossiers")
    p = os.path.join(pkg, "app", "server", "paths.py")
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    s = re.sub(r'VERSION = "[^"]+"', f'VERSION = "{version}"', s, count=1)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    for d, _ds, fs in os.walk(pkg):                     # bytecode précompilé de paths.py : périmé, retiré
        for f in fs:
            if f.startswith("paths.") and f.endswith(".pyc"):
                os.remove(os.path.join(d, f))
    if broken:
        with open(os.path.join(pkg, "app", "main.py"), "w", encoding="utf-8") as fh:
            fh.write("raise SystemExit('version d essai qui ne demarre pas')\n")
    write(pkg, version)
    zip_dir(pkg, out_zip)
    return out_zip


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "--version-suivante":
        print(next_version(a[1], a[2], a[3], broken="--casse" in a))
    else:
        print(f"{len(write(a[0], a[1]))} fichiers dans MANIFEST.json")
