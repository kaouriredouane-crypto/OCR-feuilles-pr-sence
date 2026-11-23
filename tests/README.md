# Tests

```bash
pip install pymupdf==1.26.* tesserocr python-docx openpyxl pillow rapidfuzz pytest reportlab \
            fastapi uvicorn python-multipart argon2-cffi cryptography sqlcipher3-wheels httpx playwright
bash ../build/get_tessdata.sh ../moteur/tessdata        # pour les tests marqués « ocr »
python -m pytest -q                                      # tout : règles métier (66) + application
python -m pytest -q test_*.py                            # règles métier seules (66 tests, ~1 min 30)
python -m pytest -q app                                  # application (serveur)
python fixtures/generer_fixtures.py fixtures/contrats    # régénérer les documents fictifs si besoin
```

Parcours de bout en bout (navigateur headless) contre un serveur lancé :
```bash
python e2e/parcours.py http://127.0.0.1:8741 /tmp/travail [--chemin-zip-vu-par-le-serveur 'Z:\tmp\travail\pieces_fictives.zip']
```
Toutes les données sont fictives (noms inventés, RIB/CIN fictifs à clés valides).
