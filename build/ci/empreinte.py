"""Empreinte d'un dossier (chemins + SHA-256) : prouve que le programme n'écrit rien dans son dossier.

  python empreinte.py <dossier> <fichier_sortie>            # enregistre
  python empreinte.py <dossier> <fichier_sortie> --comparer  # compare avec l'empreinte enregistrée
"""
import hashlib
import json
import os
import sys


def empreinte(root):
    out = {}
    for d, _ds, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for bloc in iter(lambda: fh.read(1 << 20), b""):
                    h.update(bloc)
            out[os.path.relpath(p, root).replace(os.sep, "/")] = h.hexdigest()
    return out


if __name__ == "__main__":
    root, fichier = sys.argv[1], sys.argv[2]
    actuel = empreinte(root)
    if "--comparer" not in sys.argv:
        with open(fichier, "w", encoding="utf-8") as fh:
            json.dump(actuel, fh)
        print(f"{len(actuel)} fichiers enregistrés")
        sys.exit(0)
    with open(fichier, encoding="utf-8") as fh:
        avant = json.load(fh)
    ajouts = sorted(set(actuel) - set(avant))
    retraits = sorted(set(avant) - set(actuel))
    modifs = sorted(k for k in set(avant) & set(actuel) if avant[k] != actuel[k])
    for titre, liste in (("ajouté", ajouts), ("supprimé", retraits), ("modifié", modifs)):
        for k in liste[:20]:
            print(f"::error::Dossier du programme {titre} : {k}")
    if ajouts or retraits or modifs:
        sys.exit(1)
    print(f"dossier du programme inchangé ({len(actuel)} fichiers)")
