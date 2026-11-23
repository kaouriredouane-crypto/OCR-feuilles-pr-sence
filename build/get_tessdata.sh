#!/usr/bin/env bash
# Récupère les modèles Tesseract utilisés par le moteur (fra/ara = best ; eng/osd = standard).
set -euo pipefail
OUT="${1:-tessdata}"; mkdir -p "$OUT"
for l in fra ara; do curl -sSL -o "$OUT/$l.traineddata" "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/$l.traineddata"; done
for l in eng osd; do curl -sSL -o "$OUT/$l.traineddata" "https://raw.githubusercontent.com/tesseract-ocr/tessdata/main/$l.traineddata"; done
ls -la "$OUT"
