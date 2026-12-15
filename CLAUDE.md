# CLAUDE.md — règles permanentes du projet « Contrôle des dossiers vacataires »

Relis ce fichier au début de chaque session. Le cahier des charges complet est `MASTER_PROMPT.md`.

## Ce qu'est le projet
Application web **locale** (FastAPI + HTML/JS sans build) qui pilote un moteur OCR **hors ligne** existant
(`moteur/ocr_dossiers`, Tesseract) de contrôle des dossiers de professeurs vacataires d'une université marocaine.
Livrée comme **dossier portable Windows** + `ControleDossiers.exe`. Utilisateur unique, non développeur, francophone.

## Règles absolues
1. **Ne jamais modifier une règle métier du moteur sans accord explicite de l'utilisateur.**
   Règles décrites dans `docs/ANNEXE_A_REGLES_METIER.md`, verrouillées par `tests/`.
2. **Les tests doivent rester verts** : `cd tests && TESSDATA_DIR=<chemin> python -m pytest -q`.
   Ne jamais supprimer ni affaiblir un test sans accord écrit ; en ajouter est encouragé.
3. **Aucune donnée réelle** (noms, CIN, RIB, pièces) dans le dépôt, les tests, les captures, les logs.
   Données fictives uniquement (`tests/fixtures/generer_fixtures.py`).
4. **Aucun appel réseau à l'exécution** : pas de CDN, pas d'API (payante ou non), pas de télémétrie.
   Les bibliothèques JS sont copiées dans `web/vendor/` avec leur licence.
5. **Le serveur écoute 127.0.0.1** ; seul le serveur de partage (lecture seule) peut écouter le LAN, et seulement
   quand l'utilisateur active « Partage actif ».
6. **Travail par phases** (MASTER_PROMPT § 12) : à la fin de chaque phase, s'arrêter et attendre la validation.
7. **Décisions structurantes ou irréversibles** (schéma, chiffrement, format de sauvegarde, suppression) :
   demander d'abord. Autres décisions : les noter dans `docs/DECISIONS.md`.
8. **Tester sous Wine avant toute livraison** (l'utilisateur n'a ni terminal ni Claude Desktop) : voir
   `docs/ANNEXE_B_BUILD_WINDOWS.md`. Ne jamais déclarer « fait » sans preuve (tests, captures, sorties).
   **Et pas de livraison sans contrôle « Contrôle Windows » vert** (GitHub Actions, vrai Windows, dossier à accents :
   D-112) sur le commit livré.

## Méthode de travail (phase 6, D-117)
- **Une seule branche de travail à la fois** ; fusion dans la branche principale par « Rebase and merge »
  (jamais un commit de fusion à l'adresse personnelle de l'utilisateur).
- **Chaque livraison** : `VERSION` augmentée (`app/server/paths.py`), section ajoutée en tête de
  `docs/NOTES_DE_VERSION.md` (ce qui change pour l'utilisateur), décision dans `docs/DECISIONS.md` (choix et preuves),
  guide PDF régénéré si l'interface change (`build/guide/build_guide.py` sur les captures du parcours sous Wine).
- **Publication automatique** : après fusion et contrôle Windows vert, la version `v<VERSION>` et son ZIP sont publiés
  sur GitHub (job « Publication de la version ») ; plus de comptes rendus `LIVRAISON_*.md` (historique regroupé dans
  `docs/LIVRAISONS.md`).

## Conventions
- Interface, messages, guide, commentaires des règles métier : **français**. Code, noms de fichiers, API : anglais.
- Dates jj/mm/aaaa ; pourcentages « 70 % » ; palette des statuts identique à l'Excel dans les exports ; à l'écran,
  pastilles de statut (D-120, MASTER_PROMPT § 11).
- Valeur affichée = correction manuelle si elle existe, sinon valeur OCR ; une relance ne l'écrase jamais.
- Grades : toujours au **libellé exact** de `referentiels/Table_grades_FR_AR.xlsx` ; la colonne grade du SI n'est
  jamais modifiée. « Département d'attache » : donnée SI, jamais modifiée.
- CIN et RIB masqués (4 derniers caractères) dans les partages et dans les journaux.
- Python 3.12. Éviter `numpy` dans le runtime Windows (plante sous Wine) et `shutil.copy2/copyfile`
  (CopyFile2 non implémenté sous Wine : utiliser `shutil.copyfileobj`). PyMuPDF épinglé `==1.26.*`.

## Repères dans le code du moteur
- `reader.py` : lecture PDF/images/DOCX, OCR (rotation auto), zones manuscrites, signatures, 2ᵉ lecture RIB.
- `extract.py` : normalisation FR/AR, classement des pages, dates, MRZ/CIN, grade, spécialité, établissement, autorisation.
- `grades.py` : contrôle du grade (faits, priorités, établissement émetteur, table FR/AR).
- `rib.py` : RIB (clé mod 97, IBAN, double lecture, titulaire), banque (codes Bank Al-Maghrib).
- `engine.py` : sources (ZIP/dossier), rattachement des fichiers, lecture parallèle + cache, agrégation par enseignant, contrat.
- `excel_io.py` : export au format du modèle Excel (colonnes par titre, couleurs, légende, sauvegardes).
- `config.py` : référentiels (mots-clés, spécialités, codes banques, titres de colonnes, seuils).
