"""Extrait de NOTES_DE_VERSION.md la section d'une version (publication automatique, D-117).

  python build/ci/notes_version.py 3.10.0 docs/NOTES_DE_VERSION.md
"""
import sys


def section(version, text):
    out, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].split(" ")[0] == version
            continue
        if inside:
            out.append(line)
    if not out:
        raise SystemExit(f"Version {version} absente des notes de version.")
    pied = ("\n\n---\nTéléchargez `ControleDossiers-" + version + ".zip` ci-dessous, décompressez-le et lancez "
            "`ControleDossiers.exe` (aucune installation). Paquet contrôlé sur un vrai Windows avant publication.")
    return "\n".join(out).strip() + pied


if __name__ == "__main__":
    print(section(sys.argv[1], open(sys.argv[2], encoding="utf-8").read()))
