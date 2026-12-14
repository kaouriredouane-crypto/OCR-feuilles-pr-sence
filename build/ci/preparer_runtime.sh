#!/usr/bin/env bash
# Prépare build/winpy (Annexe B2) : Python 3.12 win-64 (conda-forge, via py-rattler) + roues Windows figées.
# Fonctionne depuis Linux. Usage : bash build/ci/preparer_runtime.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
python -m pip install -q "py-rattler==0.29.0"
python "$ROOT/build/mkenv.py" > /dev/null
python -m pip install -q --no-compile --only-binary=:all: --platform win_amd64 --python-version 3.12 \
  --implementation cp --upgrade --target "$ROOT/build/winpy/Lib/site-packages" -r "$ROOT/build/ci/requirements-runtime.txt"
# conda-forge a pu poser une autre version d'un paquet figé (ex. packaging) : ne garder que la fiche de la version figée
python - "$ROOT" <<'PY'
import glob, os, re, shutil, sys
root = sys.argv[1]
sp = os.path.join(root, "build", "winpy", "Lib", "site-packages")
for ligne in open(os.path.join(root, "build", "ci", "requirements-runtime.txt"), encoding="utf-8"):
    m = re.match(r"\s*([A-Za-z0-9_.-]+)==([^\s#]+)", ligne)
    if not m:
        continue
    nom = re.sub(r"[-.]+", "_", m.group(1)).lower()
    for d in glob.glob(os.path.join(sp, "*.dist-info")):
        n, _, v = os.path.basename(d)[:-10].rpartition("-")
        if re.sub(r"[-.]+", "_", n).lower() == nom and v != m.group(2):
            shutil.rmtree(d)
            print("fiche obsolète retirée :", os.path.basename(d))
PY
if [ -d "$ROOT/build/winpy/Lib/site-packages/numpy" ]; then echo "numpy présent dans le runtime : interdit" >&2; exit 1; fi
echo "runtime prêt : $ROOT/build/winpy"
