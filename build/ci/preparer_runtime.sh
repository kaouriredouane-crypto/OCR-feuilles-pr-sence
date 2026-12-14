#!/usr/bin/env bash
# Prépare build/winpy (Annexe B2) : Python 3.12 win-64 (conda-forge, via py-rattler) + roues Windows figées.
# Fonctionne depuis Linux. Usage : bash build/ci/preparer_runtime.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
python -m pip install -q "py-rattler==0.29.0"
python "$ROOT/build/mkenv.py" > /dev/null
python -m pip install -q --no-compile --only-binary=:all: --platform win_amd64 --python-version 3.12 \
  --implementation cp --upgrade --target "$ROOT/build/winpy/Lib/site-packages" -r "$ROOT/build/ci/requirements-runtime.txt"
if [ -d "$ROOT/build/winpy/Lib/site-packages/numpy" ]; then echo "numpy présent dans le runtime : interdit" >&2; exit 1; fi
echo "runtime prêt : $ROOT/build/winpy"
