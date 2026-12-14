#!/usr/bin/env bash
# Récupère les modèles Tesseract utilisés par le moteur (fra/ara = best ; eng/osd = standard).
set -euo pipefail
OUT="${1:-tessdata}"; mkdir -p "$OUT"
for l in fra ara; do curl -fsSL --retry 3 -o "$OUT/$l.traineddata" "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/$l.traineddata"; done
for l in eng osd; do curl -fsSL --retry 3 -o "$OUT/$l.traineddata" "https://raw.githubusercontent.com/tesseract-ocr/tessdata/main/$l.traineddata"; done
ls -la "$OUT"
# un modèle tronqué ou une page d'erreur ferait sauter ou échouer l'OCR : taille minimale vérifiée
for l in fra ara eng osd; do
  [ "$(wc -c < "$OUT/$l.traineddata")" -gt 1000000 ] || { echo "modèle $l.traineddata invalide" >&2; exit 1; }
done
