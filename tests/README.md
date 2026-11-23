# Tests de non-régression des règles métier

```bash
pip install pymupdf==1.26.* tesserocr python-docx openpyxl pillow rapidfuzz pytest reportlab
bash ../build/get_tessdata.sh ../moteur/tessdata        # pour les tests marqués « ocr » (contrats)
python -m pytest -q                                      # 66 tests, ~1 min 30
python fixtures/generer_fixtures.py fixtures/contrats    # régénérer les documents fictifs si besoin
```
Toutes les données sont fictives (noms inventés, RIB/CIN fictifs à clés valides).
