# Sécurité et confidentialité — état à la version 3.10.0

Synthèse des mesures (MASTER_PROMPT § 9) et de la façon dont chacune est vérifiée.

| Domaine | Mesure | Vérification |
|---|---|---|
| Réseau | Application sur **127.0.0.1** uniquement ; contrôle de l'en-tête Host et de l'origine (anti « DNS rebinding » / requêtes d'autres sites) | `test_securite.py`, `test_api.py` |
| Réseau | **Aucun appel sortant** : pas de CDN, de police distante, d'API, de télémétrie (OpenTelemetry de FastAPI désactivé) | test « parcours API sans aucun appel réseau » (connexions et DNS interdits) ; parcours complet sous Wine lancé dans un **espace réseau vide** (`unshare -n`, boucle locale seule) ; recherche d'URL externes dans l'interface |
| Partage | Serveur de partage séparé, lecture seule, **démarré seulement si « Partage actif »** ; jeton 256 bits haché ; expiration ; révocation immédiate ; journal des consultations ; CIN/RIB masqués par défaut ; noms de fichiers d'autres dossiers retirés des observations | `test_shares.py` |
| Connexion | Argon2id ; verrouillage temporaire après 5 échecs ; session 30 min ; cookie `HttpOnly`, `SameSite=Strict` ; jeton CSRF sur toute écriture | `test_crypto.py`, `test_securite.py` |
| Chiffrement | Base SQLCipher, cache OCR, pièces et sauvegardes en AES-256-GCM ; clé de données enveloppée par le mot de passe et par le code de secours ; nouveau code de secours possible (Paramètres) | `test_crypto.py`, `test_sauvegardes.py`, `test_referentials.py` |
| Fichiers reçus | Extrait SI / listes / Excel v1.8 : 60 Mo au plus, contenu décompressé borné ; ZIP des pièces : pièce de 500 Mo au plus, archives anormalement compressées refusées ; noms de fichiers jamais utilisés comme chemins sur le disque (pièces rangées par empreinte) ; corps de requête 64 Mo au plus (hors envoi des pièces et restauration, écrits sur disque au fil de l'eau) | `test_securite.py`, `test_bundles_ocr_export.py` |
| Interface | CSP stricte (`script-src 'self'`), `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, réponses d'API `no-store` ; aucune construction de HTML à partir de données (création d'éléments DOM) | `test_securite.py` |
| Journaux | CIN, RIB et IBAN masqués (4 derniers caractères) dans le journal technique et le journal d'audit ; aucune donnée personnelle dans les messages d'erreur (référence technique seulement) | `test_securite.py` |
| Logo (Apparence) | PNG/JPEG seulement, 300 Ko et 2000 × 2000 px au plus, décodé avant d'être accepté (pas de SVG) | `test_referentials.py` |
| Rapport d'incident (3.8) | ZIP sans pièce, sans base, sans mot de passe ni clé ; noms, noms de fichiers, CIN et RIB masqués ; préparé sur demande seulement, jamais envoyé par l'application | `test_diagnostic.py` ; parcours complet (recherche des noms et CIN fictifs dans le ZIP) |
| Dépendances | 30 bibliothèques du runtime Windows (`build/ci/requirements-runtime.txt`, versions figées) auditées (`pip-audit`, base de vulnérabilités de PyPI) : **aucune vulnérabilité connue** au 14/12/2026 | audit avant chaque version majeure |
| Chaque modification | Contrôle Windows (GitHub Actions, D-112) : analyse statique (ruff, mypy, eslint), 291 tests dans un dossier à accents, mesure de la qualité de lecture (0 valeur fausse présentée comme sûre, D-115), parcours complet avec le vrai `ControleDossiers.exe` dont l'accessibilité de 13 écrans × 6 thèmes (D-116), dossier du programme inchangé | `.github/workflows/controle-windows.yml` ; pas de livraison sans contrôle vert |
| Outils de test | axe-core, corpus de qualité, polices DejaVu : dans `tests/` seulement, jamais dans le paquet livré | `build/build_portable.py` (liste des fichiers copiés) |

## Limites assumées
- Pas de HTTPS sur 127.0.0.1 (inutile : le trafic ne sort pas du PC) ni sur le partage réseau local (un certificat
  auto-signé provoquerait des alertes incompréhensibles) : le partage est à réserver au réseau de l'établissement.
- Le programme n'est pas signé numériquement : Windows SmartScreen affiche un avertissement au premier lancement.
- Un instantané protégé déjà envoyé ne peut pas être révoqué (voir D-074).
