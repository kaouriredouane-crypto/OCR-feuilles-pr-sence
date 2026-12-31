# Journal des décisions

Format : date — décision — raison — alternatives écartées. Les décisions structurantes (schéma, chiffrement, format
de sauvegarde, suppression) sont **proposées** ici et dans `QUESTIONS_OUVERTES.md` : elles ne sont appliquées
qu'après validation de l'utilisateur.

---

## Phase 0 — 23/11/2026

### D-001 — Contournement Wine : lancer Wine sans la variable `TMPDIR`
- **Constat** : dans l'environnement de développement, toute commande `wine` plantait (`free(): invalid pointer`,
  le piège « environnement » de l'Annexe B). Analyse (gdb + désassemblage de `ntdll.so`) : le paquet Wine
  d'Ubuntu (9.0 et 10.0 testés) appelle `free()` sur la valeur renvoyée par `getenv("TMPDIR")` quand cette
  variable est définie — ce qui est le cas ici (`TMPDIR=/tmp`).
- **Décision** : lancer Wine avec `env -u TMPDIR wine …`. Wine, le runtime et les 66 tests fonctionnent.
  Annexe B mise à jour (tableau des pièges). Sans effet sur le produit livré (concerne seulement l'environnement de test).
- **Écarté** : changer d'environnement ; tester seulement sous Linux.

### D-002 — Le serveur reproduit la boucle de `engine.read_all` au lieu de l'appeler
- **Raison** : `read_all` écrit le cache **en clair** (exigence : cache chiffré) et ne permet ni pause, ni reprise,
  ni progression par enseignant. On réutilise `engine._cache_key`, `_needs_sig`, `_worker_init`, `_read_job`
  à l'identique (aucune modification du moteur) ; un test garantit l'équivalence des résultats.
- **Écarté** : modifier `read_all` pour accepter un « cache » chiffré (modification du moteur, à éviter sans besoin) ;
  appeler `read_all` puis chiffrer après coup (le clair touche le disque).

### D-003 — Pas d'ORM, SQL explicite + migrations numérotées
- **Raison** : moins de dépendances dans le runtime Windows, requêtes lisibles et indexées, compatible SQLCipher.
- **Écarté** : SQLAlchemy (lourd, couche d'abstraction inutile pour une base locale), Peewee.

### D-004 — Interface : Alpine.js (version CSP) + API JSON
- **Raison** : sans compilation, léger ; la version CSP évite `unsafe-eval` et permet une politique CSP stricte.
  L'API JSON sert aussi au serveur de partage et aux tests.
- **Écarté** : HTMX (gabarits côté serveur en plus), Vue/React (inadaptés sans outil de compilation).

### D-005 — Grille : Tabulator 6
- **Raison** : défilement virtuel (4 000 lignes), tri, filtres, choix/ordre des colonnes, sélection multiple, MIT,
  aucune dépendance. Chargement de la liste filtrée côté navigateur (≈ 2–3 Mo JSON pour 4 000 lignes) : tri et
  filtres instantanés ; bascule vers une pagination serveur si le test de charge le demande.
- **Écarté** : AG Grid Community (> 1 Mo), Grid.js (pas de défilement virtuel), grille maison.

### D-006 — Graphiques : Chart.js 4
- **Raison** : couvre tous les graphiques demandés, ≈ 200 Ko, export PNG (PDF du tableau de bord).
- **Écarté** : ECharts (≈ 1 Mo).

### D-007 — Visionneuse : pages rendues en PNG par le serveur (PyMuPDF), pas de PDF.js
- **Raison** : PyMuPDF est déjà dans le runtime ; mêmes coordonnées que le moteur ; même traitement pour PDF,
  images et DOCX ; zones surlignées en SVG par-dessus l'image.
- **Écarté** : PDF.js (≈ 3 Mo, *worker* JS, coordonnées à convertir).

### D-008 — Export PDF avec PyMuPDF (`fitz.Story`)
- **Raison** : aucune nouvelle dépendance Python.
- **Écarté** : ReportLab (dépendance de plus), impression navigateur seule (rendu moins maîtrisé).

### D-009 — Pillow épinglé `<14`
- **Raison** : le moteur utilise `Image.getdata()`, annoncé supprimé dans Pillow 14 (avertissements dans les tests).
  Pillow 13.0.0 dans le runtime. (Remplacer l'appel serait une modification du moteur : à proposer plus tard.)

### D-010 — Télémétrie : `opentelemetry-api` (dépendance obligatoire de FastAPI 0.165) neutralisé
- **Raison** : la bibliothèque API seule n'envoie rien sans SDK/exportateur (aucun installé). On fixe
  `OTEL_SDK_DISABLED=true` et un test bloque tout socket sortant pendant les tests d'API.
- **Écarté** : épingler une vieille version de FastAPI sans cette dépendance (failles corrigées perdues).

### D-011 — Données utilisateur dans `%LOCALAPPDATA%\ControleDossiers\`, calculé par le serveur
- **Constat** : sous Wine, la variable `LOCALAPPDATA` passée en ligne de commande est remplacée par celle de Wine.
  Le serveur déterminera le dossier via l'API Windows (`SHGetKnownFolderPath`), avec repli sur la variable.
- Le nouveau cache est dans `cache-v2\` (chiffré) : l'ancien `cache\` en clair de la v1.x n'est jamais réutilisé tel quel (voir Q5).

### D-012 — Messages de progression en direct par SSE (Server-Sent Events)
- **Raison** : natif dans le navigateur (`EventSource`) et dans Starlette, sans bibliothèque ; plus simple que
  WebSocket pour un flux serveur → navigateur.

### D-013 — Port local
- Port par défaut 8741 (paramétrable) ; s'il est occupé par un autre programme, le serveur prend le suivant libre et
  l'écrit dans `server.json`, que le lanceur lit (instance unique : `/api/health` renvoie un identifiant d'instance).

### D-014 — Chiffrement au repos : SQLCipher + AES-256-GCM (validé par l'utilisateur le 23/11/2026, Q1 option A)
- Base : SQLCipher 4 (`sqlcipher3-wheels` 0.5.7, figée dans le paquet). Cache OCR, pièces, sauvegardes : AES-256-GCM
  (`cryptography`). Clé de données aléatoire enveloppée par Argon2id(mot de passe) ET Argon2id(code de secours),
  sous-clés dérivées par HKDF (détail : ARCHITECTURE § 4.1).
- Plan B si la roue SQLCipher devenait inutilisable : base SQLite en mémoire enregistrée chiffrée (option C).

### D-015 — Clé de données gardée en mémoire après expiration de session (validé par l'utilisateur le 23/11/2026, Q2)
- Après 30 min d'inactivité, l'interface se verrouille (connexion demandée) mais la clé de données reste en mémoire
  du serveur : l'OCR, les sauvegardes et le partage LAN continuent. Elle n'est jamais écrite sur disque ;
  « Quitter l'application » l'efface. Au démarrage, la reprise des traitements attend la première connexion.

### D-016 — Copie chiffrée des pièces rattachées (validé le 23/11/2026, Q3 option A)
- Fichiers rattachés copiés chiffrés (AES-256-GCM) dans `pieces\`, dédupliqués par empreinte SHA-256.
  Volume constaté : ZIP actuel ≈ 1,2 Go → ≈ 2,5 à 3 Go au volume doublé.

### D-017 — Format des sauvegardes (validé le 23/11/2026, Q4)
- Automatiques (30 min si changement, rétention 48 + 1/jour 30 j + 1/semaine 6 mois) : base seule, copie SQLCipher
  chiffrée via l'API de sauvegarde.
- « Sauvegarde complète » : fichier `.cdsave` (ZIP) = `manifest.json` + base chiffrée + trousseau (clés enveloppées)
  + pièces chiffrées (case à cocher). Restaurable avec le mot de passe ou le code de secours valables à la date de
  la sauvegarde, y compris sur un autre PC. Cache OCR exclu (reconstructible).

### D-018 — Reprise de l'ancien cache v1.x (validé le 23/11/2026, Q5)
- Au premier lancement : proposition de reprendre les lectures de `%LOCALAPPDATA%\ControleDossiers\cache`
  (chiffrées dans `cache-v2`), puis proposition de supprimer l'ancien dossier en clair, **avec confirmation**.

### D-019 — Coordonnées des zones conservées par le moteur (autorisé le 23/11/2026, Q6, phase 2)
- Modification du moteur limitée à la conservation des coordonnées (cases de signature, zone de légalisation,
  boîtes de mots) : aucune règle ni verdict changé ; les 66 tests restent inchangés et verts ; tests ajoutés.
  Annexe A non concernée (aucune règle métier modifiée) ; la modification sera décrite dans les notes de version.

### D-020 — Pôle (validé le 23/11/2026, Q7)
- Colonne de l'extrait SI si elle existe (champ métier « pôle » de la correspondance) ; sinon table
  « Département d'attache → Pôle » dans Paramètres. Dans les deux cas, donnée jamais utilisée dans les contrôles.

### D-021 — Correspondance par défaut de l'extrait SI actuel (23/11/2026)
- 24 colonnes reçues (Q8) ; correspondance par défaut décrite dans ARCHITECTURE § 3.2. Toutes les colonnes sont
  conservées (`raw_json`). « Handicapé » traitée comme donnée de santé : masquée par défaut dans la grille,
  exclue des partages et exports partagés sauf case explicite ; idem par défaut pour date de naissance, adresse,
  GSM, N CNSS, N passeport (en plus de CIN et RIB masqués).
- Règles de détection SI distinctes de `config.HEADER_RULES` (le titre « …établissement public… (O-N) » serait
  sinon pris pour « Privé/public »). Le moteur n'est pas modifié.

### D-022 — Import SI : Excel (.xlsx) et CSV, une feuille (validé le 23/11/2026, Q8)
- Excel : première feuille (choix proposé si le fichier en contient plusieurs), ligne des titres détectée.
  CSV : séparateur `;`, `,` ou tabulation détecté, encodage UTF-8 (avec ou sans BOM) ou Windows-1252 détecté.

### D-023 — Export « Format modèle OCR » (validé le 23/11/2026, Q9)
- Valeurs affichées (corrections incluses), colonne « Département d'attache » après « Grade », NOTE / VALIDATION
  = « Validé le jj/mm/aaaa – commentaire ». Écrit par `excel_io.write_results` sur une copie du modèle.

### D-024 — Contrôle croisé date de naissance et sexe SI ↔ MRZ de la CIN (validé le 23/11/2026, Q13)
- Nouveau contrôle côté serveur (lecture par `extract.parse_mrz` sur les pages CIN, seulement si le chiffre de
  contrôle est valide) ; écart = anomalie « à vérifier ». Aucune règle existante ni le moteur modifiés.
  À documenter dans l'Annexe A comme nouvelle règle, avec ses tests, lors de son implémentation (phase 2).

### D-025 — « Status » SI = Vacataire / Permanent (23/11/2026, Q14)
- Champ métier `statut_si`, filtre et colonne disponibles. Le statut « Sorti » vient uniquement de l'absence dans
  l'extrait SI (jamais de cette colonne).

### D-026 — Identité : N CNIE › N passeport › nom + prénom normalisés, matricule ajouté s'il apparaît (validé le 23/11/2026, Q15)
- Rapprochement par la première clé disponible des deux côtés ; aucune fusion automatique d'une CIN qui change :
  proposée comme doublon probable à confirmer.

### D-027 — Mot de passe : 12 caractères minimum (recommandation Q12 appliquée par défaut, modifiable sur demande)

### D-028 — Migration de l'Excel v1.x en phase 2 (validé le 23/11/2026, Q10)

### D-029 — Enseignants « Permanent » : conservés et filtrables seulement (validé le 23/11/2026, Q16)
- Ils sont importés, historisés et filtrables, mais **ne sont pas proposés au traitement OCR**, n'entrent pas dans
  les KPI de contrôle ni dans « À traiter » (filtre par défaut « Vacataires » ; « Tous » disponible).
  Un enseignant qui passe de Vacataire à Permanent est signalé comme « Modifié SI ».
  Aucune règle de pièces attendues n'est modifiée.

### D-030 — Compatibilité : plusieurs versions de Windows et plusieurs navigateurs (23/11/2026, Q11)
- **Windows** : Windows 10 et 11, 64 bits (Python 3.12 exige Windows 8.1 ou plus récent ; Windows 7/8 et 32 bits
  non pris en charge). Windows 11 sur processeur ARM : fonctionne par l'émulation x64 intégrée (non testé).
  Aucune installation ni droit administrateur ; aucune dépendance au registre.
- **Navigateurs** : Chrome, Edge et Firefox récents (versions des 2 dernières années). Internet Explorer exclu.
  Le lanceur ouvre le **navigateur par défaut**, quel qu'il soit.
- **Comment** : JavaScript standard (ES2020, modules natifs), aucune API propre à un navigateur, CSS standard,
  polices système avec repli (Segoe UI, puis police sans empattement du système).
- **Tests** : bout en bout sur Chromium (moteur de Chrome et Edge) à chaque livraison ; Firefox testé si un
  binaire hors ligne peut être obtenu dans l'environnement de développement, sinon liste de vérification manuelle
  fournie. Point à vérifier en phase 3 : déchiffrement de l'instantané protégé ouvert en `file://` sous Firefox.

### D-031 — Disposition réelle du fichier de travail v1.8 et export « Format modèle OCR » (23/11/2026)
- Constaté sur la structure du fichier de travail de l'utilisateur (aucune donnée reprise) : 26 colonnes, ordre
  Nom, Prenom, **Departement d'attache (C)**, Grade (D), … OBSERVATIONS, Score, NOTE / VALIDATION,
  CONTRÔLE GRADE (C), RIB, SCORE RIB, BANQUE ; ≈ 1 200 enseignants, ≈ 8 200 fichiers par traitement ;
  NOTE / VALIDATION vide à ce jour.
- **Correction de D-023** : la colonne « Département d'attache » est placée **avant** « Grade » (disposition réelle),
  et non après.
- **Colonnes SI supplémentaires à volonté** (demande de l'utilisateur) : l'écran d'export « Format modèle OCR »
  propose de cocher n'importe quelle autre colonne importée du SI ; elles sont ajoutées **à droite** des colonnes
  du modèle, titrées « SI – <titre d'origine> ». Le préfixe évite qu'`excel_io.resolve_columns` (colonnes
  retrouvées par titre) ne confonde par exemple « RIB » du SI avec la colonne RIB contrôlée. Choix mémorisé.
  Test dédié en phase 1 (toutes les colonnes SI cochées → colonnes du modèle inchangées).

### D-032 — Migration v1.x (phase 2) adaptée au fichier réel
- NOTE / VALIDATION étant vide, la migration reprend surtout les **valeurs** : pour chaque enseignant, les cellules
  qui diffèrent du résultat OCR recalculé (reprise du cache, Q5) sont proposées comme **corrections manuelles à
  confirmer** (jamais appliquées sans validation), et les éventuelles notes deviennent des validations.

---

## Phase 1 — 23/11/2026

### D-033 — Copie chiffrée de TOUS les fichiers du ZIP (pas seulement des fichiers rattachés)
- **Raison** : un fichier non attribué doit pouvoir être rattaché à la main plus tard, même si le ZIP a été déplacé.
  Volume quasi identique (presque tous les fichiers sont rattachés). Déduplication par empreinte SHA-256.
  Complète D-016.

### D-034 — Interface en JavaScript standard (modules natifs), sans Alpine.js (remplace D-004)
- **Raison** : la version « CSP » d'Alpine limite fortement les expressions ; un petit utilitaire maison (`h()`,
  ≈ 150 lignes dans `web/js/core.js`) suffit, sans dépendance ni `unsafe-eval`, et marche dans tous les navigateurs.
- **Écarté** : Alpine standard (exige `unsafe-eval`), HTMX.

### D-035 — Icônes de statut en caractères Unicode (✓ ⚠ ✗ ✎) plutôt que Lucide
- **Raison** : aucune dépendance, rendu identique partout ; l'information n'est jamais portée par la couleur seule.

### D-036 — Tabulator 6.7.1 (MIT) copié dans `web/vendor/tabulator/` avec sa licence (applique D-005)

### D-037 — Le programme n'écrit rien dans son dossier : code Python précompilé
- Constaté sous Wine : Python écrivait des `__pycache__` dans le dossier de l'application. Le paquet contient
  désormais le code précompilé (`.pyc` en mode « unchecked-hash », jamais revalidé) et le programme interdit toute
  écriture de bytecode (`sys.dont_write_bytecode`, `PYTHONDONTWRITEBYTECODE=1`). Effet secondaire : démarrage
  22 s → 5 s sous Wine. Vérifié : aucun fichier modifié dans le dossier après un parcours complet.

### D-038 — Modèle de l'export construit par programme, référentiel inchangé
- La disposition réelle (Département d'attache en C, avant Grade, D-031) est obtenue en insérant la colonne dans
  une copie de `referentiels/Template_OCR.xlsx` au moment de l'export. Le référentiel n'a pas été remplacé (pas
  d'accord explicite reçu) ; NOTE / VALIDATION, CONTRÔLE GRADE, RIB, SCORE RIB, BANQUE sont ajoutées par `excel_io`
  exactement comme en v1.8. Test : les 26 titres sont identiques à ceux du fichier de travail réel.

### D-039 — Télémétrie FastAPI désactivée explicitement (complète D-010)
- FastAPI 0.165 contient un module de télémétrie OpenTelemetry (inactif sans SDK). Il est en plus désactivé
  (`telemetry={tracing, metrics, logs: False}`) ; test « aucun appel réseau sortant ».

### D-040 — Pas d'icône dans la zone de notification ; bouton « Quitter l'application »
- Une icône de zone de notification exige une bibliothèque Go avec cgo ou des appels Win32 complexes. Le bouton
  « Quitter l'application » (en haut à droite) arrête proprement le serveur ; un nouveau double-clic relance.

### D-041 — Doublons probables : décision enregistrée, fusion des fiches en phase 2
- « Même personne » / « Personnes différentes » est enregistré et historisé ; la fusion effective (reprise des pièces,
  résultats, corrections) sera faite en phase 2 avec la fiche enseignant.

### D-042 — Grille calculée à la demande (pas encore de table matérialisée `teacher_grid`)
- Suffisant pour le volume actuel ; la table matérialisée prévue (ARCHITECTURE § 3.6) sera ajoutée si le test de
  charge 4 000 enseignants (phase 4) dépasse 2 s.

### D-043 — Rattachement : présélection indexée + décision par `engine.match_files`
- Pour 8 000 fichiers × 4 000 enseignants, appeler `match_files` sur tout serait trop lent. Un index des mots des
  noms de fichiers présélectionne les candidats avec exactement le même critère que le moteur (mot identique ou
  similarité ≥ 88 % pour 5 lettres et plus), puis `match_files` décide. Test : résultats identiques au moteur.

### D-044 — Processus de lecture en mode « spawn » partout
- Même comportement sous Linux (tests) que sous Windows ; évite les blocages de `fork` avec des fils actifs.

## Correctif 2.0.1 — 24/11/2026 (retours du premier test sur le PC de l'utilisateur)

### D-045 — Import des pièces : boutons « Choisir un fichier ZIP… » et « Choisir un dossier… »
- Demande de l'utilisateur. Le fichier (ou chaque fichier du dossier) est envoyé en flux direct au serveur local
  (`PUT`, corps brut, 4 envois en parallèle pour un dossier) dans `%LOCALAPPDATA%\ControleDossiers\tmp`, importé
  (copie chiffrée) puis supprimé. Pas de fichier temporaire système (l'envoi « multipart » écrivait dans %TEMP%).
  Chemins reçus nettoyés (aucun fichier ne peut sortir du dossier temporaire). Le chemin saisi reste possible.
- Avertissement tant qu'aucun extrait SI n'est validé : les pièces importées avant sont rattachées automatiquement
  à la validation de l'extrait.

### D-046 — Lecture CSV robuste à tous les enregistrements d'Excel
- Constaté : un CSV réel provoquait une « Erreur inattendue ». Reproduit sur 3 variantes : Texte Unicode (UTF-16),
  Windows-1252 avec octet non défini, fins de ligne Macintosh. Désormais : détection UTF-8 (avec/sans BOM),
  UTF-16 (avec/sans BOM), Windows-1252 sans échec, fins de ligne CR/LF/CRLF, caractères nuls retirés, séparateur
  `;` `,` tabulation `|`. 9 variantes testées. Toute autre erreur de lecture donne un message clair.

### D-047 — Référence d'erreur sans donnée personnelle
- Une erreur imprévue affiche « Erreur inattendue (référence : TypeErreur fichier.py:ligne) » : l'utilisateur peut la
  transmettre sans rien révéler. Le journal technique masque CIN et RIB aussi dans les traces d'erreur.

### D-048 — Dossier `exemples` dans le paquet
- Extrait SI fictif + ZIP de pièces fictives assortis, générés à la fabrication, pour s'entraîner sans risque.

## Correctif 2.0.2 — 24/11/2026

### D-049 — Mise à jour : une nouvelle copie remplace l'instance encore ouverte
- Constaté : après avoir extrait la 2.0.1, l'utilisateur voyait toujours la 2.0.0, car l'ancien serveur tournait
  encore et l'instance unique rouvrait simplement le navigateur dessus.
- Désormais `/api/health` donne le dossier de l'instance. Si `ControleDossiers.exe` est lancé depuis un autre
  dossier, le lanceur demande l'arrêt de l'instance ouverte (`/api/system/stop`, protégé par l'identifiant
  d'instance lu dans `server.json`, accessible seulement à l'utilisateur), attend son arrêt puis démarre la sienne.
  Une version antérieure à 2.0.2, qui ne sait pas s'arrêter ainsi, déclenche un message expliquant de cliquer sur
  « Quitter l'application ». Les fichiers de l'interface sont toujours revalidés par le navigateur
  (`Cache-Control: no-cache`). Scénarios testés sous Wine : 2.0.1 → 2.0.2 (message puis relance), 2.0.2 → autre
  copie 2.0.2 (remplacement automatique, données conservées), même copie (navigateur rouvert).

## Correctif 2.0.3 — 24/11/2026

### D-050 — Écrans servis sous `/v/<version>/`
- Constaté : après mise à jour, Chrome réutilisait des écrans de l'ancienne version gardés en mémoire (envoi du ZIP
  refusé : « Method Not Allowed »). Les fichiers de l'interface sont désormais servis sous une adresse qui contient
  le numéro de version : un ancien écran ne peut plus jamais être réutilisé.

### D-051 — Encodage de l'extrait SI : lecture fidèle des fichiers mixtes + correction des accents sur demande
- Constaté sur l'extrait réel : lignes UTF-8 et Windows-1252 mêlées, et textes déjà abîmés dans le SI
  (« PÃ´le », « dâ€™ », arabe « Ø…Ù… »). 1) Les fichiers mixtes sont lus octet par octet (séquence UTF-8 valide →
  UTF-8, sinon Windows-1252) : lecture fidèle, sans modification. 2) Les textes abîmés dans le fichier lui-même
  (accents, apostrophes, guillemets, arabe, y compris abîmés deux fois) sont signalés à l'écran de correspondance
  avec des exemples ; la correction n'est appliquée que si l'utilisateur coche « Corriger ces accents à l'import »
  (le Département d'attache est une donnée SI que le programme ne modifie jamais de lui-même), et le choix est
  noté dans le journal d'audit. Un texte correct n'est jamais modifié (testé).

## Correctif 2.0.4 — 24/11/2026

### D-052 — Temps restant calculé sur le débit réel
- Constaté : « environ 35 h 43 » affiché ; la durée mesurée incluait l'attente des fichiers dans la file (×2 environ).
  Désormais : fichiers restants ÷ fichiers réellement terminés par seconde (40 dernières lectures).

### D-053 — Reprise des lectures v1.8 pendant un traitement + rappel au lancement
- Constaté : traitement lancé sans avoir repris les 1 423 lectures de la v1.8. La reprise est possible à tout moment
  (même pendant un traitement) et recalcule les fichiers restant à lire ; au lancement d'un traitement, une fenêtre
  propose « Reprendre puis traiter » tant que des lectures v1.8 ne sont pas reprises.

### Essai de coupure (24/11/2026, sous Wine, pièces scannées fictives)
- Traitement lancé, tous les processus tués brutalement (kill -9) après 3 fichiers lus sur 12 ; relance par
  double-clic, connexion : reprise automatique, 7/7 dossiers, 12/12 fichiers, 0 erreur, les 3 fichiers déjà lus
  non relus, résultats corrects (contrat « Oui – signé et légalisé » attendu retrouvé).

## Correctif 2.0.5 — 24/11/2026

### D-054 — Tesseract limité à un fil par processus de lecture (OMP_THREAD_LIMIT=1)
- Constaté : traitement réel très long. Tesseract (compilé avec OpenMP) lançait plusieurs fils dans chacun des
  3 processus de lecture, qui se disputaient les cœurs. Mesuré sur 6 contrats scannés fictifs, 3 lectures en
  parallèle : Linux 15,7 s → 10,4 s ; Windows (Wine) 21,5 s → 15,1 s, soit ≈ 30 % plus rapide. **Résultats
  identiques à l'octet près** (même empreinte des pages lues) : aucune règle ni lecture n'est modifiée ; le moteur
  n'est pas touché (variable d'environnement transmise aux processus). 4 processus au lieu de 3 : pas de gain mesuré.
- Au démarrage de la file, les fichiers restant à lire sont recalculés (lectures v1.8 reprises entre-temps).
- Essai de coupure brutale refait sur la 2.0.5 : reprise automatique, 7/7 dossiers, 12/12 fichiers, 0 erreur.

## Version 2.1.0 — 25/11/2026 (demandes de l'utilisateur du 25/11/2026)

### D-055 — Périodes : année universitaire en cours et semestres
- Paramètre « Année universitaire en cours » (par défaut septembre → août). Semestres par défaut S1 01/09 → 31/01,
  S2 01/02 → 31/07, bornes modifiables par département (onglet « Périodes et autorisations »). Une période =
  année + semestre (vide = toute l'année ; une ligne « toute l'année » rend actif sur les deux semestres).

### D-056 — Listes des vacataires actifs par période (facultatives)
- Import Excel/CSV aux colonnes libres ; seule l'identification est requise (CIN, matricule, passeport ou nom +
  prénom) ; année/semestre lus dans le fichier s'ils existent, sinon choisis à l'import ; pôle, département,
  matières, heures conservés s'ils existent. Modes « compléter » (ajoute) et « remplacer » (liste exhaustive qui
  remplace l'ancienne) ; rien n'est supprimé (lignes retirées gardées en historique) ; annulation de la dernière
  liste ; personnes absentes du SI conservées puis rattachées automatiquement au prochain import SI ou à la main.
- Deux notions (accord Q1) : « présent dans le SI » et « actif sur la période ». Filtre global « Période » ; si une
  liste existe pour l'année en cours, le filtre par défaut affiche les actifs de la période en cours (semestre
  calculé avec les bornes du département de chacun). Indicateurs par période : actifs, par pôle, nouveaux /
  n'intervenant plus (vs période précédente), avec / sans autorisation de l'année, non reconnus. Traitement OCR :
  bouton « actifs de la période en cours ». Badge « Actif période en cours ».

### D-057 — Contrôle des autorisations par année universitaire (règle A13, Annexe A)
- Historique de toutes les autorisations lues (année, date, heures, pièce), par enseignant et par année ; verdict par
  rapport à l'année en cours, à titre d'information (accord Q5 : sans effet sur les pièces manquantes ni le score).
  Encadrants : même contrôle, volume horaire non exigé (accord Q4). Année absente : déduite de la date avec la règle
  du moteur (bascule en juillet, A7), pour rester cohérent avec la colonne ANNEE ; marquée « à vérifier ».
- Dossiers traités avant la v2.1 : historique reconstitué depuis le cache au démarrage (aucune relecture OCR).
  Vérifié sous Wine : mise à jour 2.0.5 → 2.1.0 avec données, 7/7 dossiers conservés, verdicts calculés.
- Le moteur n'est pas modifié : l'application réutilise `extract.autorisation_fields` et le classement des pages.

### D-058 — Téléphones au format +212 et RIB en notation scientifique
- Affichage et exports : « +212 6 63 04 95 96 » (0 initial, 00212, 212, numéro de 9 chiffres dont le 0 a été perdu
  par Excel) ; numéros étrangers laissés tels quels. La valeur brute du SI reste enregistrée (historique, écarts).
- RIB du SI au format scientifique (« 1,45E+23 ») : chiffres perdus dans le fichier → signalé « illisible » avec la
  consigne d'exporter l'extrait en .xlsx.

### Export personnalisable : maintenu en phase 3 (décision de l'utilisateur du 25/11/2026).


## Phase 2 — version 2.2.0 (26/11/2026)

### D-059 — Coordonnées pour la visionneuse (application de D-019)
- `reader.signature_zones` ajoute `box` / `legal_box` / `label_box` ; `img_size` (repère de l'image analysée) par page.
  Lignes OCR compactées gardées sous `hl_lines` par la fonction de lecture de l'application (`services/ocr_worker.py`,
  identique à `engine._read_job` sinon) : aucune fonction d'analyse du moteur ne lit cette clé. Vérifié : 66 tests
  métier verts, résultats identiques au moteur (test d'équivalence).
- Pages lues avant la v2.2 : boîtes calculées à la demande pour la seule page ouverte (même image, même langue),
  enregistrées dans le cache ; les verdicts enregistrés ne sont jamais modifiés (test).

### D-060 — Visionneuse : image rendue par le serveur dans le repère du moteur
- PDF texte 150 dpi ; PDF scanné 300 dpi + même préparation et rotation que l'OCR ; images idem ; DOCX : texte affiché.
  Zoom et rotation côté navigateur ; zones en surimpression (signature orange, légalisation bleue, texte vert).
  Clic 🔍 sur une valeur → pièces du type attendu, la plus probable d'abord, « source suivante » pour les autres.

### D-061 — Corrections : contrôles et corrections déduites
- Un RIB saisi entraîne la banque (code banque) et le score 100 % (corrections « auto », annulées avec le RIB). Score de
  fiabilité et observations ne se corrigent pas à la main. Grade : « Conforme (contrôle manuel) », « Non justifié
  (contrôle manuel) » ou « Non conforme → proposé : <libellé exact> ».

### D-062 — Anomalies recalculées par empreinte
- Après chaque analyse, import SI, correction, validation, changement d'année ; au démarrage pour tous les dossiers.
  Le filtre global (département, pôle, période) s'applique aux compteurs et à la liste.

### D-063 — Sauvegardes (application de D-017)
- Compteur de modifications de la base ; copie SQLCipher par l'API de sauvegarde, même clé ; fichiers `.cdb` datés ;
  rétention testée sur 200 jours simulés. Restauration : sauvegarde « avant-restauration » puis remplacement atomique,
  reconnexion demandée. `.cdsave` : ZIP non compressé (contenu déjà chiffré). Dossier des sauvegardes réglable.

### D-064 — Reprise du fichier v1.8 et fusion des doublons (applications de D-032 et D-041)
- Reprise : rapprochement par CIN puis nom + prénom ; propositions cochables ; mêmes contrôles qu'une saisie (les valeurs
  refusées sont listées) ; « Conforme » de la v1.8 → « Conforme (contrôle manuel) ».
- Fusion : la fiche présente dans le SI est conservée ; l'autre passe « fusionnée » (jamais supprimée, jamais réintégrée
  par un import SI ni une liste).

### D-065 — Fiche : raccourcis J / K (suivant / précédent dans l'ordre de la grille ou de « À traiter ») et
  Ctrl + Entrée (valider) ; le panneau de détail de la phase 1 est remplacé par la fiche.

### D-066 — Connexion : bouton « œil » et avertissement Verr. Maj (proposé le 24/11/2026).

## Version 2.2.1 — 26/11/2026

### D-067 — Qualité de l'extrait SI et exclusions définitives (demande de l'utilisateur, règle A16)
- Détection des lignes suspectes (identité sans lettres, lignes de test, fiches quasi vides). Décision par cas ou par
  lot : « Exclure définitivement » ou « C'est un vrai vacataire ».
- **Exclure = archiver, pas effacer** (CLAUDE.md règle 7 : une suppression de données demande un accord explicite) :
  statut « exclu », absente de la grille, de l'OCR, des anomalies, des exports, des listes d'activité et de la reprise
  v1.8 ; identifiants mémorisés (table `si_exclusion`) ; ligne ignorée à chaque import SI suivant ; réintégration
  possible. Un effacement physique pourra être ajouté si l'utilisateur le demande explicitement.
- Mots de test : uniquement s'ils forment à eux seuls le nom ou le prénom (« Ben Exemple » n'est pas suspect).

### Correctif de la 2.2.0
- La carte « Reprise de votre fichier de l'ancienne version (v1.8) » n'était pas affichée (modification non appliquée à
  l'écran, alors que le serveur et les tests étaient prêts). Corrigé ; le parcours de bout en bout vérifie désormais
  toutes les cartes de l'onglet Imports et fait une reprise v1.8 dans l'interface. Visionneuse : plus d'image cassée
  quand un dossier n'a aucune pièce.

## Version 2.3.0 — phase 3 (pilotage et diffusion)

### D-068 — Tableau de bord : une seule définition par indicateur (règle A17)
- Chaque indicateur est un prédicat sur les lignes de la grille (valeurs affichées) ; la grille accepte le paramètre
  `kpi` : cliquer un indicateur ouvre exactement les enseignants comptés, avec un bandeau « Retirer ce filtre ».
- Le tableau de bord devient l'écran d'accueil (message d'aide tant que rien n'est importé).
- Critères de priorité paramétrables (réglage `priority_criteria`), 50 dossiers affichés au plus.

### D-069 — Table `dashboard_snapshot` (migration M5, purement additive)
- Nécessaire à la courbe « évolution import après import » validée au cahier des charges ; aucune table existante
  n'est modifiée. Point enregistré après chaque import SI validé et chaque fin de lecture OCR (une erreur n'interrompt
  jamais l'import ou la lecture).

### D-070 — Graphiques : Chart.js 4.6.1 copié dans `web/vendor/chartjs/` (licence MIT jointe)
- Version stable la plus récente datant de plus de deux semaines ; aucune ressource externe ; animations désactivées.

### D-071 — PDF (tableau de bord, listes) avec PyMuPDF (`fitz.Story`), déjà embarqué
- Aucune dépendance supplémentaire. Les graphiques sont envoyés par le navigateur sous forme d'images PNG (taille
  et type contrôlés côté serveur).

### D-072 — Exports personnalisables
- Champs = colonnes de la grille (identité, contrôle des pièces, verdicts, scores, badges, périodes, autorisations)
  + toutes les colonnes de l'extrait SI ; ordre libre ; filtre global + indicateur facultatif ; Excel (palette de
  l'Excel, légende, filtres automatiques, volet figé), CSV (UTF-8 avec BOM, « ; » : ouverture directe dans Excel),
  PDF (liste A4 paysage).
- **Masquage CIN / RIB coché par défaut** (et toute colonne SI sensible) ; décocher est un choix explicite, journalisé.
- Modèles enregistrés ; une colonne SI reconnue est mémorisée par son champ (`sif:rib`…) : le modèle reste valable si
  le nouveau SI renomme ses colonnes. Modèles fournis : « Paie » (non masqué, Excel), « COMEX » (PDF), « Dossiers
  incomplets » (Excel) — modifiables, supprimables, non recréés après suppression.
- L'export « Format modèle OCR » est inchangé.

### D-073 — Partage A : lien réseau local en lecture seule
- 2ᵉ serveur Uvicorn dans un fil séparé, `0.0.0.0:8742` (port modifiable), **démarré uniquement quand « Partage actif »
  est activé**, arrêté à la désactivation, à la fermeture et à « Quitter » ; relancé automatiquement à la connexion
  suivante si l'utilisateur l'avait laissé actif. Il n'expose que `/s/<jeton>/…` et des fichiers statiques nommés :
  l'application elle-même reste sur 127.0.0.1.
- Jeton de 256 bits remis **une seule fois**, stocké haché (SHA-256), vérifié à chaque requête (révocation et
  expiration immédiates : lendemain de la date d'expiration). Aucun cookie, méthodes GET/HEAD seulement, CSP stricte.
- Rubriques : tableau de bord, liste, fiches (les fiches impliquent la liste). Périmètre = filtre global au moment de
  la création (+ indicateur facultatif), figé dans le lien et appliqué côté serveur. CIN/RIB masqués sauf cases
  explicites ; données SI brutes et handicap jamais partagés ; pièces visibles seulement sur option, sous forme
  d'images des pages (pas de fichier d'origine).
- Journal des consultations : date, adresse IP, rubrique (le jeton est retiré du chemin enregistré).
- Les liens ne fonctionnent que si l'application est ouverte et déverrouillée sur le PC.

### D-074 — Partage B : instantané protégé
- Fichier HTML unique et autonome (aucune ressource externe, CSP dans la page), contenu chiffré AES-256-GCM, clé
  PBKDF2-SHA256 600 000 itérations (recommandation OWASP), déchiffrement WebCrypto dans le navigateur (fonctionne en
  `file://`, Chrome / Edge / Firefox).
- Titre et date d'expiration en clair, **liés au contenu chiffré** (donnée associée) : modifier la date rend le fichier
  illisible. Expiration obligatoire ; mot de passe de 10 caractères au moins ; graphiques en barres HTML (fichier léger).
- L'interface et la page expliquent honnêtement : un fichier copié ne peut pas être révoqué, la date limite dépend de
  l'horloge de l'ordinateur qui l'ouvre.

## Version 3.0.0 — phase 4 (paramètres et finitions)

### D-075 — Référentiels modifiables sans toucher aux règles du moteur (CLAUDE.md règle 1)
- Table des grades, codes banques, mots-clés, indices de nom de fichier, seuil du score : la version courante enregistrée
  (table `referential_version`, déjà prévue au schéma) **remplace les listes** du moteur dans le processus principal
  (`config.KEYWORDS`, `FILENAME_HINTS`, `BANK_CODES`, `SCORE_THRESHOLD`, table des grades passée à `analyse_teacher`).
  Le code des règles est inchangé ; les 66 tests métier tournent sur les valeurs d'origine (remises entre les tests).
- Chaque enregistrement = nouvelle version (commentaire, date, journal d'audit) ; « revenir » crée une version de plus
  (rien n'est effacé). Valeurs d'origine = fichiers livrés (config.py, Table_grades_FR_AR.xlsx), jamais modifiés.
- Les verdicts déjà calculés ne changent pas d'eux-mêmes : bouton « Recalculer les dossiers déjà traités » (nouvelle
  portée de traitement `recalcul`, lectures en cache : rapide).
- Mot-clé saisi en clair → motif normalisé (sans accents, minuscules, caractères spéciaux neutralisés) ; les motifs
  existants restent visibles et modifiables (poids) ou supprimables.

### D-076 — Paramètres en quatre rubriques : Général, Référentiels, Apparence, Sauvegardes
- Port local enregistré dans `preferences.json` (non chiffré, sans donnée personnelle) car il est lu **avant** la
  connexion ; pris au lancement suivant. Nouveau code de secours sur confirmation du mot de passe.

### D-077 — Thème sombre facultatif (suite de l'analyse du 25/11/2026)
- Thème clair par défaut (cahier des charges § 11) ; thème sombre en option : presque-noir chaud et crème ; les cellules
  de statut gardent **exactement** les couleurs de l'Excel, avec un texte foncé (contraste AA). Couleur principale
  refusée si le contraste du texte blanc est inférieur à 4,5:1. Logo PNG/JPEG uniquement (pas de SVG).

### D-078 — Test de charge
- Générateur fictif `tests/load/` : 4 000 enseignants, 60 000 pages, résultats, corrections, validations.
  Mesures (Linux) : import SI 4 000 lignes 1 s, grille 0,2 s, tableau de bord 0,2 s, exports Excel 3 s / PDF 2 s,
  « Format modèle OCR » 8 s, instantané 0,6 s ; navigateur : grille de 4 000 lignes affichée en 1,5 s. Aucune
  optimisation n'a été nécessaire. Test permanent `test_charge.py` (seuils : tableau de bord et grille < 2 s).
  Non mesuré : la durée de l'OCR de 60 000 pages réelles (dépend du PC ; voir l'estimation affichée pendant le traitement).

### D-079 — Durcissement
- Fichiers tableaux ≤ 60 Mo et ≤ 600 Mo décompressés ; pièce d'un ZIP ≤ 500 Mo ; compression > 200:1 refusée ; corps de
  requête ≤ 64 Mo (hors envoi des pièces et restauration). Audit des 30 dépendances du runtime : aucune vulnérabilité
  connue. Détails : `docs/SECURITE.md`.
- Preuve d'absence d'appel réseau : test « parcours API » avec connexions et DNS interdits, et parcours complet sous Wine
  dans un espace réseau vide (`unshare -n`).

### D-080 — Guide d'utilisation
- Rédigé en HTML (`build/guide/guide.html`), illustré des captures fictives du parcours de bout en bout et mis en page en
  PDF avec PyMuPDF (`build/guide/build_guide.py`) : il se régénère à chaque version. Livré à côté de
  ControleDossiers.exe et ouvrable depuis l'application (lien en bas de l'écran, route `/guide`).

## Version 3.1.0 — journal des opérations (demande du 26/11/2026)

### D-081 — Journal des opérations : enregistrement automatique avant / après
- Choix validé par l'utilisateur : nouvel onglet + historique sur la fiche ; dépendances montrées et annulées ensemble
  après confirmation ; aucune limite de durée.
- Chaque action de l'utilisateur est une **opération** (table `operation`, migration M6, purement additive). Des
  déclencheurs SQL enregistrent l'état avant / après de chaque ligne modifiée (`op_change`) dans 22 tables métier ;
  ils ne s'activent que pendant une opération **du fil appelant** (fonction SQL `cd_op()` liée au fil) : les écritures
  du traitement en arrière-plan d'un autre fil ne sont jamais mélangées à une action de l'utilisateur.
- Un traitement OCR (y compris « recalcul ») est une opération : l'annuler rend les résultats précédents.

### D-082 — Annuler, rétablir, dépendances
- Annuler = remettre l'état « avant » des lignes, dans une nouvelle opération « annulation » ; annuler une annulation
  = « Rétablir ». Rien n'est effacé du journal ; le journal d'audit reste un registre non modifiable.
- Dépendance : mêmes lignes modifiées plus tard ; enseignant (ou pièce, import, période) créé par l'opération ;
  validation postérieure à une correction ou à un traitement du même dossier. Calcul transitif ; liste montrée et
  confirmée (si le journal a changé entre-temps, la confirmation est refusée) ; exécution **tout ou rien** (une seule
  transaction). Une donnée dépendante créée avant la 3.1 (hors journal) bloque l'annulation avec un message clair.
- Effets de bord après une annulation : référentiels réappliqués au moteur, serveur de partage remis en accord avec
  « Partage actif », import de pièces annulé marqué « annulé ».

### D-083 — Modifier
- Proposé pour : correction (valeur, commentaire), validation (commentaire), anomalie (motif), exclusion SI (motif),
  rattachement d'un fichier (autre enseignant) ; seulement si l'opération est toujours en vigueur (aucune opération plus
  récente sur les mêmes lignes). La modification est une nouvelle opération annulable. Pour les autres opérations :
  bouton « Ouvrir » vers l'écran concerné.

### D-084 — Actions sans retour possible
- Affichées dans le journal avec leur raison, sans bouton : exports (le fichier a quitté l'application), instantané
  envoyé, sauvegardes, mot de passe et code de secours, port local (préférence hors base).

### D-085 — Visionneuse « plan technique » (maquette validée le 26/11/2026)
- Fond quadrillé clair, cadre cyan foncé `#0b8fa3` (le cyan de la référence, `#1ad1e6`, trop pâle sur blanc), repères
  ronds aux coins des zones, étiquettes à plat (texte foncé sur blanc), remplissage des zones légèrement renforcé par
  rapport à la maquette. Couleurs des zones et des statuts inchangées ; le reste de l'interface garde ses ombres légères.

## Version 3.2.0 — refonte visuelle (demande du 26/11/2026 : « améliorer l'interface », sans direction imposée)

### D-086 — Choix de conception (pris en autonomie, à la demande de l'utilisateur)
- Aucun outil externe (consigne de l'utilisateur ; la recherche Firecrawl, facultative, n'a pas été utilisée) ; aucun
  paquet ajouté ; mêmes fichiers, mêmes identifiants (les tests de bout en bout passent sans modification de sélecteur).
- **Page d'accueil (connexion, premier lancement, mot de passe oublié)** : présentation de l'application à gauche
  (couleur principale, quadrillage discret rappelant la visionneuse « plan technique », 3 promesses : lecture
  automatique, données locales chiffrées, actions réversibles), formulaire à droite ; empilée sur mobile.
- **Navigation** regroupée par étape du travail (Pilotage, Préparer, Contrôler, Diffuser, Administrer). Bandeau du haut
  blanc avec un liseré de la couleur principale (au lieu d'un aplat bleu : moins fatigant pour un usage prolongé).
- **Jetons de style** : gris neutres, une seule couleur d'accent (paramétrable), coins 8 à 14 px, contrôles de 36 px,
  ombres très légères, chiffres tabulaires dans les tableaux et indicateurs, focus visible (anneau de couleur). Palette
  des statuts **inchangée** (Excel). Police système conservée (cahier des charges § 11).
- **Indicateurs** : cartes de largeur égale, chiffre plus grand, flèche au survol (fin des contours bleus partout).
- **Mobile (≤ 900 px)** : menu escamotable (☰), filtre global replié derrière un bouton, une colonne, journal des
  opérations en cartes, tableaux de valeurs sans débordement ; vérifié à 390 px (aucun défilement horizontal).
- Animations courtes (≤ 0,16 s) désactivées si Windows demande de réduire les animations.


## Version 3.3.0 — reclassement des pièces, ajout manuel, tableau de bord « cabinet » (demande du 26/11/2026)

### D-087 — Rattachement manuel, reclassement d'une page, ajout d'une pièce sur un champ
- **Rattachement des fichiers non rattachés (anomalie signalée)** : la liste de suggestions était partagée entre toutes
  les lignes et se vidait quand le choix d'une suggestion relançait la recherche avec le libellé complet (« NOM Prénom –
  Département ») ; le bouton « Rattacher » ne retrouvait alors plus l'enseignant (« Choisissez un enseignant dans la
  liste proposée »). Correction : une liste propre à chaque ligne (`teacherPicker`), libellés choisis mémorisés, recherche
  serveur sur la partie avant « – ». Même composant dans Périodes et autorisations (noms non reconnus).
- **Reclasser une page** (cas : un CV classé « diplôme » par l'OCR, champ CV à « Non ») : dans la visionneuse de la
  fiche, sous la page, « Type de cette page » (ou « toute la pièce ») → CV, Diplôme, CIN, RIB, Contrat, attestations,
  autorisation… ou « Classement automatique ». Le choix est enregistré (table `page_type_override`, migration 7), le
  dossier est **recalculé immédiatement à partir des lectures déjà faites** (pas de nouvelle lecture OCR). Les règles du
  moteur ne changent pas : seul le type de la page est imposé ; les pages suivantes sans titre suivent toujours la
  règle de continuité (A3) ; une page imposée est marquée ✎ dans la liste des pages.
- **Ajouter une pièce sur un champ** : bouton 📎 à côté des champs liés à une pièce (CV, Diplôme, CIN, RIB, Contrat,
  Attestation, Pièce justificative, Autorisation) → choix du fichier (PDF, image, Word), type proposé selon le champ ;
  la pièce est chiffrée, rattachée à l'enseignant, son type est imposé, puis elle est lue par l'OCR (file d'attente).
- Les deux actions sont des opérations du journal (« Reclassement de pièce », « Pièce ajoutée à la main ») : annuler
  rend le classement automatique (ou retire la pièce) et recalcule le dossier dans la même opération (tout ou rien).
- La correction manuelle d'un champ reste possible et reste prioritaire sur la valeur recalculée.

### D-088 — Tableau de bord niveau « cabinet » (IBCS / ISO 24896)
- Recherche Firecrawl (requête générique sur les standards de reporting des cabinets, aucune donnée du projet) :
  principes IBCS « SUCCESS » retenus — **message d'abord** (titre de la note = constat principal, « Messages clés »),
  titres qui disent la mesure, l'unité et le périmètre, **étiquettes de valeur sur les barres** plutôt qu'axes et
  quadrillages, échelles cohérentes, une couleur d'accent (couleur principale) + couleurs sémantiques (vert / orange /
  rouge réservées aux seuils), aucun effet 3D ni camembert.
- **Indicateurs phares** (5 cartes) : Prêts pour paiement, Dossiers complets, Dossiers validés, Couverture OCR,
  Anomalies bloquantes ; chacune avec numérateur / dénominateur, barre de progression, écart avec le calcul précédent
  (▲ / ▼ / = stable, vert si l'évolution va dans le bon sens) et courbe de tendance (historique des instantanés,
  colonne `kpis_json`, migration 7). Un clic ouvre la liste exacte des enseignants comptés.
- **Nouvel indicateur « Prêt pour paiement »** (définition proposée, à valider par l'utilisateur) : contrat signé et
  légalisé (ou corrigé « Oui – signé et légalisé ») **et** RIB certain (100 %) **et** autorisation de l'année présente.
  Autres ajouts : « Corrigés à la main », « Score de fiabilité sous le seuil », « Sans aucune pièce ».
- **Analyses** : entonnoir de traitement (SI → au moins une pièce → lu → complet → prêt → validé), conformité par
  domaine (barres sur fond 100 %, seuils 80 % / 50 %), pièces manquantes en **Pareto** (barres + part cumulée),
  fiabilité de la lecture, évolution import après import (prêts, complets, validés), avancement de la validation,
  secteur d'origine, **matrice des départements** (carte de chaleur ; un clic filtre le tableau de bord).
- **Note PDF** : page 1 = titre-constat, messages clés, indicateurs phares, conformité ; page 2-3 = graphiques (rangés
  par hauteur) ; dernière page = matrice des départements, priorités, définitions.
- Tout reste local : Chart.js déjà embarqué, courbes de tendance en SVG généré sur place.

### D-089 — PDF : un rendu par page explicite
- Avec une seule mise en page (« Story ») MuPDF 1.26 redessinait, sur les pages suivant un saut de page, les fonds
  d'entête de tableau déjà posés (traits bleus fantômes). `html_to_pdf` met désormais en page chaque partie séparée par
  `<!--saut-de-page-->` indépendamment (test `test_pdf_saut_de_page_sans_fonds_fantomes`).

## Version 3.4.0 — aperçu et réserve des fichiers non attribués (demande du 27/11/2026)

### D-090 — Réserve des fichiers non attribués (choix validé : « nom du fichier + contenu lu »)
- **Mettre en réserve** un fichier dont l'enseignant n'existe pas dans l'extrait SI (bouton « Réserve » de la ligne, de
  l'aperçu, ou sélection cochée avec un motif facultatif). Il quitte « Fichiers non attribués » (visible comme traité) et
  apparaît dans la carte **Réserve** ; « Remettre à traiter » l'y renvoie. Tables `document_reserve`, `reserve_match`,
  `reserve_read_error` (migration 8, ajouts seulement) ; actions dans le journal des opérations (annulables).
- **Lecture du contenu** : chaque fichier en réserve est lu une fois par l'OCR, en arrière-plan, uniquement quand aucun
  traitement n'est en cours (même cache chiffré que les traitements ; reprise après arrêt ; un fichier illisible est
  signalé et n'est pas relu en boucle).
- **Rapprochement** après chaque import SI validé (dans la même opération que l'import), après chaque lecture de fond,
  et sur demande (« Rechercher les correspondances maintenant ») :
  * **certain → rattaché directement** : nom ET prénom dans le nom du fichier (règle du rattachement automatique,
    inchangée) ; ou **un seul** n° de CIN de l'extrait SI trouvé dans le contenu lu (lien « contenu », traité comme un
    lien automatique : « retirer » sur la fiche l'annule durablement) ;
  * **probable → proposé** (« Confirmer » / « Rejeter ») : nom proche dans le nom du fichier (nom sans le prénom, règle
    « possible » existante), nom et prénom trouvés dans le contenu lu, plusieurs CIN de l'extrait dans le même fichier.
  * Une proposition rejetée n'est jamais reproposée ; confirmer rend les autres propositions du fichier sans objet.
  * Les rattachements faits depuis la réserve sont listés (« Rattachés depuis la réserve ») avec leur raison, et
    signalés par un message après l'import SI.
- Règles du moteur inchangées (aucun changement de classement ni de verdict).

### D-091 — Aperçu pour trancher, liste qui ne bouge plus
- **Aperçu** : panneau latéral (plein écran sur téléphone) avec les pages du fichier, zoom, rotation, et les actions
  (rattacher à un enseignant, mettre en réserve / remettre à traiter, confirmer une proposition), puis fichier précédent /
  suivant (flèches du clavier, Échap pour fermer). Un fichier pas encore lu est affiché directement depuis la pièce
  chiffrée (pages comptées dans le fichier).
- **Position conservée** : après « Rattacher » ou « Réserve », seule la ligne traitée disparaît (le compteur se met à
  jour) ; la liste n'est plus rechargée, elle ne remonte plus en haut. Dans l'aperçu, le fichier suivant s'affiche.
- Les suggestions « nom proche » déjà calculées par le rattachement automatique s'affichent sous le nom du fichier
  (clic = enseignant choisi).

## Version 3.4.1 — sauvegardes automatiques toutes les 3 minutes (demande du 27/11/2026)

### D-092 — Intervalle de 3 minutes, palier horaire dans la rétention
- Les sauvegardes automatiques ont lieu toutes les **3 minutes** (au lieu de 30), toujours **seulement si des données
  ont changé** ; même copie chiffrée cohérente (API de sauvegarde SQLCipher), en arrière-plan. Mesure : base fictive de
  4 000 enseignants (15,6 Mo) copiée en 0,24 s (test `test_sauvegarde_automatique_rapide`).
- Rétention : « les 48 dernières » ne couvrent plus que 2 h 24 à ce rythme ; pour garder une journée entière de points
  de retour (comme avant), ajout d'**une sauvegarde par heure sur 24 heures**. Paliers jour (30 j) et semaine (6 mois)
  inchangés. Le palier ajouté ne fait que **garder plus** de fichiers (environ 128 au plus au lieu de 104) ; il ne
  supprime rien de plus qu'avant.

## Version 3.5.0 — anomalies de la fiche, extraction, profils et statuts manuels, Accueil, finition premium (02/12/2026)

### D-093 — Pièce rattachée mais jamais lue (anomalies signalées)
- Cause commune des deux anomalies : un fichier rattaché à la main n'avait jamais été lu par l'OCR. Il n'avait pas de
  pages (ni boutons de page, ni « Type de cette page »), et tout reclassement dans ce dossier ne pouvait pas être
  recalculé (une pièce non lue) : rien ne changeait à l'écran.
- Correction : pages comptées dans le fichier (pièce affichée telle quelle, marquée « non lue ») ; le type peut être
  imposé ; si le dossier contient une pièce non lue, le reclassement lance aussitôt la lecture de ce dossier et le
  recalcule à la fin. Bandeau « N pièce(s) pas encore lue(s) » et bouton « Lire maintenant » sur la fiche.

### D-094 — Visionneuse : rotation centrée et zoom ergonomique
- Composant commun (fiche et aperçu) : la page tourne autour de son centre et reste entière à l'écran (boîte de la
  page tournée recalculée) ; « Largeur » / « Page » ; zoom par boutons, Ctrl + molette ou pincement ancré sous le
  curseur, double-clic, pourcentage affiché (clic = revenir à l'ajustement) ; glisser pour se déplacer ; raccourcis
  + − 0 R. Les zones surlignées tournent et zooment avec la page.

### D-095 — Profil ajouté à la main (choix validé : « garder, puis fusionner »)
- « + Ajouter un enseignant » (onglet Enseignants) : nom, prénom, au moins un identifiant (CIN ou matricule),
  département, pôle, grade (libellé exact de la table), statut. Colonne `teacher.origin='manuel'` (migration 9).
- Jamais marqué « sorti » par un import SI qui l'ignore ; dès qu'un extrait contient la même personne (identifiant ou
  nom), il devient le profil du SI (pièces, corrections, validations conservées). Badge « Ajouté à la main ».

### D-096 — Nom / prénom modifiables ; pièce changée d'enseignant
- ✎ à côté du nom sur la fiche : nom et prénom saisis à la main (`teacher.name_manual`), gardés par les imports SI
  suivants (les autres données SI restent à jour ; l'identité de rapprochement avec le SI ne change pas). Les fichiers
  sont de nouveau rapprochés avec ce nom.
- « Changer d'enseignant… » sur la pièce affichée (cas signalé : AMINE Mohamed a reçu les fichiers de personnes dont
  le prénom composé est « Mohamed Amine ») : la pièce est retirée (lien « retiré » : le rattachement automatique ne la
  remet plus) et rattachée à l'autre enseignant, ou remise dans « Fichiers non attribués ». Règle A1 inchangée.

### D-097 — Statut actif / inactif imposé par période (choix : « me le signaler pour statuer »)
- Fiche › « Statut actif / inactif par période… » : pour chaque année connue (et l'année précédente) × année / S1 / S2,
  « Actif », « Inactif » ou « Listes » (revenir aux listes d'activité). Table `activity_override` (migration 9).
- Le statut imposé l'emporte sur les listes pour sa période. Si une liste importée ensuite pour la même période dit
  l'inverse, le conflit est signalé (message après l'import, carte « Statuts à trancher » dans Périodes et
  autorisations) : « Garder mon choix » ou « Appliquer la liste ». Tant que vous n'avez pas tranché, votre choix reste
  appliqué.

### D-098 — Rubrique « Accueil » (choix : une rubrique de l'application, la connexion restant sur sa page)
- Premier écran après connexion : message principal (part des dossiers prêts pour paiement), anneaux de progression
  animés (couverture OCR, complets, validés, prêts pour paiement → liste exacte au clic), « À faire maintenant »
  (fichiers non attribués, réserve, anomalies bloquantes, dossiers à valider, statuts à trancher, dossiers non lus),
  traitement OCR en direct, messages clés, activité récente, raccourcis.

### D-099 — Finition premium de l'interface
- Entrées de vue en fondu montant et cascade, silhouette de chargement, barre du haut en verre dépoli, retours
  tactiles des boutons, fenêtres / notifications / panneaux à apparition élastique, survols en relief, compteurs
  animés. Courbes douces, 0,2 à 0,5 s ; tout est coupé quand Windows demande de réduire les animations. Aucune
  bibliothèque ajoutée.

### D-100 — Extraction des pièces
- Fiche › « ⤓ Extraire les pièces… » (cases à cocher, toutes par défaut) et ⤓ sur la pièce affichée : fichiers
  d'origine déchiffrés ; une pièce → le fichier, plusieurs → ZIP « Pieces - NOM Prénom.zip ». Inscrit au journal d'audit
  et au journal des opérations (action sans retour possible).

## Version 3.5.1 — rattachements automatiques douteux signalés (demande du 02/12/2026)

### D-101 — Règle de rattachement inchangée, cas douteux signalés pour décision
- Choix de l'utilisateur : la règle A1 (nom ET prénom présents dans le chemin du fichier, dans n'importe quel ordre)
  reste telle quelle ; les cas comme « LAKMICHI Mohamed Amine » rattaché à AMINE Mohamed doivent lui être signalés.
- Un lien **seulement automatique** (ni confirmé, ni retiré) est signalé quand : le prénom précède le nom dans le chemin
  du fichier (aucune occurrence du nom suivie du prénom), ou le même fichier est rattaché automatiquement à plusieurs
  enseignants.
- Signalement : anomalie « Rattachement automatique à vérifier » (À traiter, gravité « à vérifier »), bandeau sur la
  fiche avec « C'est bien lui » (le lien devient un rattachement confirmé, plus jamais signalé) ou « Changer
  d'enseignant… », compteur dans « À faire maintenant » de l'Accueil. Calculé après chaque import de pièces, import SI,
  traitement et action sur la pièce. Annulable depuis le journal des opérations.

## Version 3.5.2 — sauvegarde complète qui ne s'exécutait pas (signalé le 04/12/2026)

### D-102 — Export de la sauvegarde complète en arrière-plan
- Cause : avec les pièces réelles (plusieurs Go), le fichier était fabriqué en un seul bloc pendant la requête, puis
  le navigateur devait le garder entièrement en mémoire avant de l'enregistrer : échec silencieux ; et le fichier
  occupait deux fois l'espace disque (copie temporaire + téléchargement).
- Désormais : préparation en arrière-plan avec barre de progression, écriture directe dans le dossier des sauvegardes
  (emplacement affiché, à copier sur une clé USB ou un disque externe), téléchargement en flux par le navigateur (lien
  direct, sans passage en mémoire), espace disque vérifié avant de commencer (message clair sinon). Format .cdsave
  inchangé. Mesure : 1,2 Go prêt en 3 s, téléchargé en 9 s.

### D-103 — Fermeture de la base sans lecture concurrente
- Constat en testant la 3.5.2 : le rattrapage lancé au démarrage (historique des autorisations, recalcul des
  anomalies) pouvait encore lire la base au moment où elle était fermée (déconnexion, « Quitter », restauration) :
  arrêt brutal possible. La fermeture attend désormais la fin de ce rattrapage (60 s au plus).

## Version 3.5.3 — lecture bloquée, suppression, fonds d'écran (05/12/2026)

### D-104 — Processus de lecture arrêté : réserve reconstruite, fichier relu, raison affichée
- Constat (« Lire maintenant » tourne sans effet) : si un processus de lecture s'arrête brutalement sur un fichier
  difficile, toute la réserve de processus devient inutilisable ; ensuite chaque lecture échouait en silence jusqu'au
  redémarrage (la lecture de fond de la réserve, plusieurs centaines de scans, rend ce cas plus probable).
- Correction : réserve reconstruite automatiquement, fichier relu une fois ; au second échec il est marqué illisible
  et la raison est affichée sur la fiche (bandeau « pas encore lue(s) ») ; après « Lire maintenant », un message dit
  si des pièces n'ont pas pu être lues au lieu d'annoncer « Pièces lues ».

### D-105 — Supprimer une pièce ou un profil (réversible)
- Pièce : « Supprimer » au-dessus de la pièce affichée ; retirée de tous les dossiers et listes (le fichier chiffré reste
  sur le disque pour pouvoir annuler). Profil : « Supprimer le profil… » sur la fiche, ses pièces remises dans « Fichiers
  non attribués » ou supprimées aussi ; s'il figure dans l'extrait SI, il est aussi écarté des imports suivants
  (exclusion définitive, réintégrable). Tout s'annule depuis le Journal des opérations.

### D-106 — Fonds d'écran choisis par l'utilisateur
- Photo « feuilles de papier » en clair, « lignes et cadre » en sombre, voilées (62 % / 52 %) pour garder les
  contrastes ; cartes opaques (données et pièces lisibles comme avant) ; menu et filtres en verre dépoli. Choix
  « Image » / « Uni » dans Paramètres › Apparence. Images copiées dans l'application (aucun appel réseau).

## Version 3.5.4 — lecture impossible quand l'application est dans un dossier au nom accentué (05/12/2026)

### D-107 — Chemin des dictionnaires Tesseract sans accent
- Message reçu : « RuntimeError: Failed to init API, possibly an invalid tessdata path » ; le dossier de l'application est
  dans un OneDrive dont le nom contient des accents. Sous Windows, Tesseract n'accepte pas ce chemin : toutes les
  lectures échouaient (Wine n'a pas cette limite, d'où un défaut invisible en test).
- Correction : si le chemin contient des accents, nom court Windows du dossier, sinon copie des dictionnaires (≈ 50 Mo,
  une fois) dans le dossier des données locales (%LOCALAPPDATA%\ControleDossiers\tessdata), sinon dossier public.
  Le dossier de l'application n'est toujours pas modifié. Au démarrage, les fichiers marqués illisibles pour cette
  raison sont remis en lecture.

### D-108 — Audit visuel : lisibilité du thème sombre et finitions de l'Accueil
- Audit de l'interface 3.5.4 (ordinateur 1440 px et téléphone 390 px, thèmes clair et sombre, 15 écrans, mesure
  automatique du contraste de chaque texte visible). Le thème clair est conforme AA ; 7 éléments du thème sombre
  étaient sous le seuil (1,7 à 2,7:1) et le focus clavier sombre était à environ 2:1.
- Corrections CSS uniquement (bloc final de `app.css`) : couleurs claires pour « Bloquant » / « À vérifier », le bouton
  actif de la visionneuse, le sous-onglet actif, les icônes des tuiles et les chiffres rouges de la matrice ; contour de
  focus bleu clair ; chiffre clé de l'Accueil sans l'ombre qui délavait le dégradé ; piste des anneaux visible à 0 % ;
  tuiles « Aller à » alignées en haut. Palette des statuts Excel, comportement et logique inchangés.
- Captures avant/après : `docs/captures/audit_d108/`.

## Version 3.6.0 — trois thèmes au choix (demande du 06/12/2026)

### D-109 — Thèmes Majorelle, Merzouga et Tadelakt (choix de l'utilisateur sur maquettes)
- Choix validé par l'utilisateur sur la page de comparaison des directions visuelles : Majorelle (direction C), puis
  Merzouga et Tadelakt parmi quatre candidats. Chaque thème existe en clair et en sombre (Paramètres › Apparence).
- **Une structure commune** pour que changer de thème ne demande rien de réapprendre : rail d'icônes à gauche (libellés
  courts sous l'icône, libellé complet au survol ; menu escamotable à libellés complets sous 900 px), panneaux arrondis
  sans contour, boutons en pastille, bandeau de l'Accueil en aplat avec le motif du thème en filigrane (fichiers SVG
  locaux `img/motif-*.svg`), indicateurs de l'Accueil en chiffres et barres segmentées (un segment par dossier jusqu'à
  12 ; les anneaux vides à 0 % ne disaient rien). Les thèmes ne changent que des jetons (`css/themes.css`).
- **Icônes** : un jeu SVG unique embarqué dans `index.html` (`icon()` dans `core.js`) remplace les caractères Unicode
  (⌂ ▦ ⚙ ☰ 🗎 …) dont la taille et la graisse variaient selon la police Windows.
- **Palette des statuts Excel inchangée** dans les six variantes ; aucun accent ne ressemble à un statut (bleu
  Majorelle profond, prune, brun espresso). Contrastes AA mesurés pour chaque variante (texte, texte secondaire, liens,
  texte blanc des boutons et du bandeau, repères graphiques à 3:1).
- **Couleur principale** (cahier des charges § 11) : par défaut celle du thème ; « Choisir ma propre couleur » la
  remplace (accent et bandeau). Reprise des réglages existants : l'ancienne couleur d'origine `#1f4e79` est traitée comme
  « couleur du thème », toute autre couleur enregistrée reste un choix de l'utilisateur. Réglage `appearance` : ajout
  des clés `skin` et `primary_custom` (aucune migration de base).
- Police système conservée (Segoe UI Variable sous Windows 11, Segoe UI sinon) : aucun fichier ajouté. Le fond
  photographique (3.5.3) reste proposé, voilé par le fond du thème. Avant connexion, la page d'accueil reprend le dernier
  thème vu sur ce PC (stockage local du navigateur : nom du thème et mode seulement).
- Parcours de bout en bout : un clic au centre d'une ligne de la grille pouvait tomber sur la poignée de
  redimensionnement d'une colonne (géométrie modifiée par le rail) ; le parcours clique désormais sur la cellule du nom.
  Ajouts : choix de Merzouga puis Tadelakt dans le parcours, deux tests de l'API (`test_themes_*`).

## Version 3.7.0 — animations et touches signature (demande du 06/12/2026)

### D-110 — Trois animations et six touches signature (validées par l'utilisateur sur démonstration)
- **Aucune bibliothèque ajoutée** : la maquette utilisait Motion ; l'application utilise directement les API du
  navigateur (Web Animations, View Transitions de Edge/Chrome), suffisantes ici. Rien à copier dans `web/vendor/`, aucun
  appel réseau. Code dans `js/motion.js` et `css/motion.css`. Tout est coupé quand Windows demande de réduire les
  animations : l'état final s'affiche directement. Aucune règle métier touchée ; palette des statuts Excel inchangée.
- **A1 · Liste → fiche** : le nom cliqué (Enseignants, À traiter, priorités du tableau de bord) glisse jusqu'au titre de
  la fiche ; J / K et « dossier suivant » font glisser la fiche latéralement. Navigateur sans View Transitions : affichage
  direct, comme avant.
- **A2 · Lecture en direct** (Traitement OCR et « Lire maintenant » de la fiche) : page balayée et fil des événements
  réellement envoyés par la file (dossier en cours, fichier lu, dossier analysé, pause). Le moteur ne publie pas la
  position des zones page par page : les cadres qui s'allument marquent un fichier lu, sans prétendre montrer sa position
  (le publier demanderait de modifier le moteur, hors de cette demande).
- **A3 · Valider** : un tampon « Validé » se pose sur la fiche, puis **le dossier suivant de la liste s'ouvre** (première
  validation seulement, s'il existe un suivant ; la fenêtre de validation l'annonce). La validation elle-même ne change pas.
- **S1 · Compteurs à ressort** (Accueil, Tableau de bord) : le chiffre monte avec un léger dépassement, puis l'écart avec
  le calcul précédent apparaît (donnée déjà calculée par le serveur, avec sa date en infobulle).
- **S2 · Zone source** : au clic sur 🔍, le cadre de la zone se trace puis son étiquette apparaît (au premier affichage
  seulement, pas à chaque zoom).
- **S3 · États vides illustrés** : À traiter, Fichiers non attribués, Partages, File d'attente OCR et Accueil « Tout est
  à jour » (dessins SVG au trait aux couleurs du thème, phrase qui dit quoi faire ensuite).
- **S4 · Liseré actif** : un trait lumineux fait le tour de la carte du traitement (Accueil, Traitement OCR) tant que
  l'OCR travaille ; il s'arrête en pause et à la fin.
- **S5 · Recherche rapide Ctrl K** (et bouton « Rechercher » en haut) : fiches par nom, prénom, CIN ou matricule (CIN et
  matricule à partir de 4 caractères) et écrans. `/api/teachers/lookup` cherche aussi dans le CIN et le matricule et
  renvoie seulement les 4 derniers caractères du CIN (`cin_tail`), jamais le CIN complet. Test : `test_recherche_rapide_*`.
- **S6 · RIB vérifié en tapant** (correction manuelle du RIB) : chiffres rangés par blocs banque / ville / compte / clé,
  clé modulo 97 confirmée d'une coche dès le 24ᵉ chiffre. Affichage seulement : le serveur refait le même contrôle à
  l'enregistrement, comme avant.
- Parcours de bout en bout adapté à A3 (tampon, ouverture du dossier suivant, retour avec K, validation vérifiée).

## Version 3.7.1 — import de pièces en vrac sur un profil (07/12/2026)

### D-111 — « Importer des pièces… » sur la fiche
- Un ou plusieurs fichiers (PDF, images, Word) ou un ZIP qui les contient, rattachés d'un coup au dossier (500 Mo au
  plus par envoi, 60 Mo par fichier ; formats non pris en charge ignorés et listés). Type reconnu à la lecture (aucun
  type imposé). À la fin de l'envoi, l'application demande « Lancer la lecture OCR ? » ; « Lire maintenant » lit les
  pièces non lues et recalcule le dossier. Opération annulable du journal.

## Qualité — contrôle automatique sur un vrai Windows (feuille de route, phase 1, 14/12/2026)

### D-112 — Contrôle Windows à chaque modification (GitHub Actions)
- Constat : trois pannes réelles (pool de lecture cassé, chemin tessdata avec accents, export de sauvegarde) ont
  échappé aux tests Linux et Wine. Wine ne reproduit pas fidèlement Windows (pages de code, chemins courts 8.3).
- `.github/workflows/controle-windows.yml`, à chaque envoi touchant le code, les tests ou la fabrication :
  1. **paquet** (Linux) : fabrique le dossier portable exactement comme une livraison (`build/ci/preparer_runtime.sh`
     puis `build/build_portable.py`) ;
  2. **tests** (Windows Server 2025) : toute la suite pytest, lancée depuis
     `C:\CI\OneDrive - Université Exemple\Contrôle des dossiers` (nom à accents, comme le dossier OneDrive réel) ;
  3. **parcours** (Windows) : décompresse le paquet dans ce même dossier, lance le vrai `ControleDossiers.exe`
     (premier démarrage), déroule `tests/e2e/parcours.py`, puis vérifie par empreinte SHA-256 que le dossier du
     programme n'a pas été modifié. Captures (fictives) conservées 7 jours.
- Versions des dépendances figées dans `build/ci/requirements-runtime.txt` (celles du paquet 3.7.1) et
  `build/ci/requirements-tests.txt` : le runtime livré et les tests utilisent les mêmes versions.
- Les échecs sont résumés en annotations (`build/ci/resume_tests.py`) lisibles sans ouvrir les journaux.
- Réseau : utilisé seulement pour fabriquer et tester sur les machines de GitHub ; l'application livrée n'en fait
  toujours aucun usage (règle 4 inchangée). Données fictives uniquement.
- Coût : le dépôt est public depuis le 14/12/2026 (choix de l'utilisateur) ⇒ minutes GitHub Actions gratuites. S'il
  redevenait privé, un passage complet coûterait ≈ 1 h de quota (Windows compte double) ; les envois qui ne touchent que la documentation ne déclenchent rien, et un envoi plus récent annule le
  passage en cours sur la même branche.
- Règle 8 de `CLAUDE.md` complétée : pas de livraison sans contrôle Windows vert.

## Version 3.8.0 — fiabilité sur le terrain (feuille de route, phase 2, 14/12/2026)

### D-113 — Diagnostic, rapport d'incident anonymisé, erreurs de l'écran, délais
- **Diagnostic** (`services/diagnostic.py`, Paramètres › Diagnostic, `GET /api/diagnostic`) : programme, dictionnaires
  Tesseract (présence, taille, chemin sans accent effectif), **test de lecture réel dans le pool de lecture**
  (`ocr_worker.selftest` : image fabriquée sur place ; pool cassé → reconstruit une fois ; délai 90 s), écriture et
  place disque (données, sauvegardes), intégrité de la base (`PRAGMA quick_check`), sauvegardes, pièces non lues et
  erreurs de lecture, erreurs des dernières 24 h, système. Fait en arrière-plan 20 s après le déverrouillage ; un point
  « À vérifier » ou « Erreur » apparaît dans « À faire » de l'Accueil (lien vers l'onglet).
- **Rapport d'incident** (`POST /api/diagnostic/report`) : ZIP de 5 fichiers texte (LISEZ-MOI, diagnostic, journal
  récent, erreurs de l'écran, compteurs). Anonymisation : noms et prénoms de **tous** les enseignants de la base (formes
  exactes et sans accents, toute casse) → [nom], noms de fichiers → [fichier].ext, e-mails, chemins personnels
  (C:\Users\…, /home/…), CIN / RIB (4 derniers caractères) et suites de 10 chiffres ou plus. Jamais de pièce, de base
  ni de secret. Remplace l'envoi de captures d'écran contenant des données réelles.
- **Erreurs de l'écran** : `window.onerror` et promesses non gérées → `POST /api/client-error` (public, en-tête
  `X-Requested-With` exigé ; 20 par minute au plus ; champs tronqués et masqués) → journal technique, et un message à
  l'utilisateur au plus toutes les 10 s.
- **Délais** : `api()` abandonne après 5 min (configurable par appel ; aucun délai pour les envois de fichiers) avec un
  message qui dit quoi faire ; l'attente de lecture de la fiche signale « continue en arrière-plan » au lieu d'annoncer
  à tort « dossier recalculé » ; le suivi de la sauvegarde complète signale une absence de progression de 10 min.
- **Erreurs tracées** : cache OCR illisible, pièce introuvable, zones de signature, nombre de pages inconnu étaient
  ignorés sans trace ; ils sont maintenant journalisés (type d'erreur seulement, jamais de nom). Un ZIP refusé
  (endommagé) n'est plus journalisé comme une erreur du programme.
- Tests : `tests/app/test_diagnostic.py` (16, dont lecture réelle avec Tesseract, pool cassé, Tesseract qui refuse le
  chemin, disque plein, rapport sans aucune donnée personnelle, ZIP endommagé, sauvegarde tronquée, cache abîmé) ;
  parcours complet : diagnostic sans erreur avec vrai Tesseract et rapport vérifié sans nom ni CIN fictifs.

### D-114 — Phase 3 : code assaini sans changement visible (3.8.1)
- **Référence du moteur** (`tests/test_reference_moteur.py`, `tests/fixtures/reference_moteur.json`) : la sortie
  complète d'`analyse_teacher` (valeurs, cellules douteuses, notes, détail par page) sur les 16 contrats fictifs et un
  dossier complet fictif en texte est figée. L'**analyse** doit être identique sur Linux et Windows ; le **texte brut**
  lu par Tesseract et la confiance par page ne sont comparés que sur la plateforme où la référence a été enregistrée (sur un scan bruité, Windows lit
  quelques caractères différemment et la confiance d'une page varie d'un point ; verdicts et valeurs identiques). Régénération (`CD_REGENERER_REFERENCE=1`) uniquement après une
  évolution de règle métier validée par l'utilisateur. Le moteur lui-même n'est pas modifié (`analyse_teacher` reste en
  l'état sans accord explicite).
- **Analyse statique, zéro alerte exigée en CI** (job « Qualité du code ») : ruff (57 alertes corrigées : lignes
  longues, imports, variables inutilisées, liaison explicite des variables de boucle dans `reserve.py`) ; mypy en mode
  tolérant (`mypy.ini` : fonctions annotées seulement — prochaine étape `check_untyped_defs`, 81 points à reprendre,
  aucun bug réel relevé) ; eslint sur l'interface (`eslint.config.mjs` : noms non définis, variables inutilisées, clés
  en double). Outils de développement uniquement : rien n'est livré.
- **Interface découpée** : `fiche.js` (615 lignes) → `fiche.js` + `fiche_viewer.js` (visionneuse, actions du dossier
  injectées) + `fiche_jobs.js` (attente de lecture) ; `imports.js` (568) → `imports.js` + `imports_files.js` (fichiers
  non attribués et réserve). CSS : règles de 7 classes jamais utilisées supprimées (ancien tiroir, anciennes zones de
  défilement, nuancier, carte « tout est fait » de l'Accueil).
- **Preuve « rien de visible ne change »** : parcours complet avant / après, 51 captures comparées pixel à pixel ; les
  seuls écarts sont les codes de secours aléatoires, les heures affichées et des images prises au milieu d'une
  animation.
- Restructuration complète de la CSS (couches de corrections par version) **reportée** : gain faible, risque de
  régression visuelle réel ; à faire avec la phase 5 (UX), écran par écran, sous contrôle des captures.

### D-115 — Phase 4 : qualité de la lecture mesurée (3.9.0)
- **Banc de mesure** (`tests/qualite_ocr/`) : 6 dossiers fictifs (CIN avec zone MRZ, RIB, attestation de travail,
  autorisation) rendus en images à 8 niveaux de dégradation (propre, scan, de travers 4,5°, tourné 90° et 180°, basse
  résolution, flou, photo sombre) avec polices DejaVu fournies (rendu identique Linux / Windows). **Référence sans
  annotation manuelle** : chaque dossier est aussi analysé sur son texte exact ; tout écart vient de la lecture seule.
  Trois issues par champ : juste / prudent (vide, « à vérifier », signalé douteux, « illisible ») / **faux silencieux**
  (valeur différente présentée comme sûre). `tests/test_qualite_corpus.py` garantit que la référence texte reste juste.
- **CI** : la mesure tourne sur Windows après pytest ; exigés : ≥ 95 % de valeurs justes au global et **0 erreur
  silencieuse** ; rapport JSON en artefact `qualite-lecture` (30 jours), résumé en annotation.
- **Premiers résultats (Linux, 192 pièces)** : 96,5 % juste, 0 erreur silencieuse. Points faibles : n° de CIN écrit
  dans 69 % des cas seulement (le moteur n'écrit le n° que s'il est certain : prudence voulue) et **pages de travers
  (4,5°) : 82 %** — le moteur corrige les quarts de tour mais pas une inclinaison légère.
- **Redressement des pages de travers** (moteur `reader.py` : `skew_angle`, `_straighten`), **intégré avec l'accord
  explicite de l'utilisateur (14/12/2026)** après essai mesuré : angle estimé sans numpy (profil horizontal le plus
  net entre −8° et +8°, pas 0,5° puis 0,1°), appliqué au-delà de 0,8°, avant l'OSD (les quarts de tour restent à
  l'OSD). Résultat : pages de travers 82 % → 98,9 %, global 96,5 % → 98,6 %, autres niveaux inchangés, 0 erreur
  silencieuse ; ≈ 0,3 s de plus par page. Chaque page garde l'angle (`skew`) ; la visionneuse refait
  `_rotate(_straighten(_prepare(image), skew), rot)` pour que les zones surlignées restent alignées ; pages lues avant
  (sans `skew`) : inchangées. Référence moteur régénérée : analyse identique sur les 16 contrats, seul le texte brut
  d'une page (3 variantes) change. `mesurer.py --sans-redressement` mesure le moteur d'avant pour comparaison.
  Tests : `tests/test_redressement.py`.
- **Fiabilité réelle** (`services/fiabilite.py`, tableau de bord « Lecture correcte par champ ») : sur les dossiers
  validés, valeur lue par l'OCR comparée à la valeur finale (correction active sinon valeur lue acceptée) ; corrections
  « auto : » exclues ; taux affiché à partir de 10 dossiers validés lus pour le champ ; « non lu » = valeur saisie
  faute de lecture. Calcul à la demande, rien n'est stocké, suit le filtre global.

### D-116 — Phase 5 : ergonomie et accessibilité (3.10.0)
- **Choix de l'utilisateur (14/12/2026)** : toutes les options d'apparence sont gardées (3 thèmes × clair / sombre,
  couleur libre, fond, logo) ; en contrepartie, chaque combinaison de thème est contrôlée automatiquement.
- **Audit automatique** (axe-core 4.10.3, MPL-2.0, `tests/e2e/vendor/` : outil de test, non livré, jamais chargé par
  l'application) ajouté au parcours de bout en bout : 13 écrans × 3 thèmes × clair / sombre = 78 contrôles, échec sur
  toute alerte « grave » ou « critique » (WCAG 2.1 AA). Tolérance documentée : `aria-required-children` sur `#grid`
  (balisage interne de Tabulator). La couleur libre n'est pas balayée : elle est déjà refusée si trop claire.
- **Audit initial** : 1 défaut de contraste (bouton « primary-soft » en sombre, 2,2:1 → couleur `--link`), 4 listes
  déroulantes et 4 cases à cocher sans nom, 1 barre de progression sans nom, 2 zones à défilement inaccessibles au
  clavier (désormais `tabindex=0` pour tout `.scroll`, dans `h()`), en-têtes de colonnes d'actions vides (texte
  « Actions » pour lecteur d'écran ; alerte mineure d'axe restante, non bloquante), boutons-icônes de la fiche
  nommés d'après le champ, lignes de la grille atteignables et ouvrables au clavier, filtres de la grille nommés.
- **Clics sur les 5 tâches réelles** (relevés sur le parcours fictif, chemin le plus court) :
  | Tâche | Chemin | Clics |
  |---|---|---|
  | Chercher un enseignant | Ctrl K, saisie, Entrée (depuis n'importe quel écran) | 0 clic, 2 touches |
  | Traiter une anomalie | À traiter → nom → 🔍 → ✎ + Enregistrer → Valider (passe seul au dossier suivant de la liste) | 5, puis 3 par dossier suivant |
  | Contrôler une lecture OCR | fiche → 🔍 sur le champ (page et zone surlignée) ; J / K pour le dossier suivant | 1 par champ |
  | Importer SI et pièces | Imports → fichier SI → correspondance → Valider ; « Choisir un fichier ZIP… » | 5 à 6 |
  | Exporter / partager | Exports → modèle → Télécharger ; Partages → Nouveau → Créer | 3 ; 3 à 4 |
  Conclusion : les parcours sont déjà courts ; le gain retenu est la place à l'écran de la fiche (filtre global replié,
  seulement sur la fiche : il ne sert qu'à l'ordre ◀ ▶) et l'usage au clavier. Pas de refonte de la CSS : risque de
  régression visuelle sans gain mesurable.

### D-117 — Phase 6 : documentation et méthode
- `ARCHITECTURE.md` : annexe B (évolutions 3.1 → 3.10, fichiers et décisions) ; `SECURITE.md` mis à jour à la 3.10.0
  (rapport d'incident, contrôle Windows, outils de test non livrés, `pip-audit` du 14/12/2026 : aucune vulnérabilité
  connue sur les 30 bibliothèques figées du runtime).
- Les 9 comptes rendus `LIVRAISON_*.md` sont regroupés sans modification dans `docs/LIVRAISONS.md`.
- `Guide_utilisation.pdf` régénéré (3.10.0, 34 pages) sur les captures du parcours complet sous Wine (données fictives).
- **Publication automatique** : nouveau job du contrôle Windows, sur la branche principale seulement, après les
  4 contrôles verts : version GitHub `v<VERSION>` + `ControleDossiers-<VERSION>.zip` + notes de la version. Jamais de
  remplacement d'une version publiée. Droit d'écriture limité à ce job (`contents: write`).
- Méthode inscrite dans `CLAUDE.md` : une branche de travail à la fois, « Rebase and merge », VERSION + notes + décision
  à chaque livraison.

### D-118 — N° de CIN : concordance zone MRZ / n° imprimé (3.11.0, accord de l'utilisateur le 15/12/2026)
- **Constat (banc D-115)** : n° de CIN juste à 83 % ; les 8 à 10 échecs viennent du chiffre de contrôle global de la
  MRZ mal lu (6 → 0, 4 → D) ou de « < » de remplissage lus C / E / K, alors que le n° est lu juste dans la MRZ **et**
  au recto (« N° … »). Une seconde lecture ciblée de la MRZ (liste blanche de caractères, agrandissement) a été essayée :
  gain irrégulier, non retenue.
- **Règle A6 modifiée (accord)** : n° certain aussi si le n° imprimé sur la carte est identique, caractère pour
  caractère, au n° de la zone MRZ **tel que lu** (`parse_mrz` → `brut`, sans conversion lettre ↔ chiffre ; la
  conversion pourrait faire concorder deux lectures fausses : test dédié). Recto et verso sur deux pages d'une même
  pièce comptent. Remplissage de la ligne 2 nettoyé ; prénom MRZ arrêté au premier « << ».
- **Mesure** : n° de CIN 83 % → 100 % ; global 98,9 % → 100 % ; 0 faux. Référence du moteur inchangée (fixtures).
  Limite assumée : deux zones mal lues à l'identique ne sont pas détectables (même principe que « même n° sur deux
  pièces »).

### D-119 — Dossier de pièces partagé : déplacés reconnus, absents signalés (3.12.0, choix de l'utilisateur le 15/12/2026)
- **Besoin** : le dossier Drive est partagé ; des collègues déplacent, renomment, suppriment des fichiers entre deux
  imports. Avant : un fichier déplacé devenait une nouvelle pièce (doublon) ; un fichier disparu restait sans signal.
- **Choix « Signaler »** : même contenu (SHA-256) qu'une pièce d'un import précédent du même dossier, absente de son
  ancien chemin → pièce **remplacée** par la nouvelle (`replaced_by`), rattachements manuels / retraits recopiés, pas
  de relecture (cache OCR par contenu). Pièce disparue → `document.absent_since` + anomalie `piece_absente`
  (« à vérifier ») ; jamais retirée ; le drapeau s'efface si le fichier revient.
- **« Même dossier »** : un import précédent est comparé seulement si au moins la moitié de ses pièces en vigueur sont
  retrouvées au même chemin (un petit ZIP d'ajouts ne signale rien). Si l'ancien chemin existe encore, la copie est
  une vraie copie : les deux pièces restent.
- **Schéma (migration 10)** : `document.absent_since`, `source_bundle.n_moved`, `source_bundle.n_absent` — ajouts de
  colonnes uniquement, compatibles avec les sauvegardes existantes. Import annulable depuis le journal des opérations.

### D-120 — Statuts à l'écran en pastilles (3.12.0, choix de l'utilisateur le 15/12/2026)
- **Demande** : codes couleurs « plus élégants, plus premium ». Trois maquettes (pastille, liseré, tonal) sur données
  fictives ; choix : **pastille**.
- **Écran** : `pill(st, texte)` (core.js) — disque plein avec icône (✓ ! ✕ ✎) + texte, teinte douce et bordure fine ;
  texte lu par les lecteurs d'écran (« conforme : … »). Pièce absente : pastille grise à icône rouge (distincte du non
  conforme). Lignes : liseré gauche 3 px (jaune = score < 80 %, bleu = validé puis modifié) au lieu de l'aplat. Score :
  mini-barre (vert ≥ 80, orange ≥ 50, rouge). Jetons `--p-*` redéfinis en sombre ; contrastes AA vérifiés (audit axe,
  3 thèmes × clair / sombre).
- **Inchangé** : les exports Excel / PDF gardent la palette du modèle (MASTER_PROMPT § 11 amendé), tests de couleurs
  Excel intacts. Les classes `.st-*` restent (teintes douces) pour le diagnostic.

### D-121 — Couche texte invisible ignorée, relecture après correction manuelle (3.13.0, accord du 16/12/2026)
- **Constat (capture de l'utilisateur, données non conservées)** : CIN nette non reconnue, n° non lu, même après
  « type imposé : Carte d'identité ». Cause reproduite sur pièce fictive : PDF de copieur avec couche texte invisible
  (mode de rendu 3) de mauvaise qualité, prise pour du « texte natif fiable » (A2) ; Tesseract n'était jamais lancé et
  le reclassement recalculait sur ce même texte.
- **Règle A2 modifiée (accord)** : `reader.invisible_layer(page)` — caractères invisibles ≥ caractères visibles →
  page traitée comme scannée (OCR). `TEXT_VERSION = 2` sur les pages texte.
- **Pièces déjà lues** : pas d'invalidation globale du cache (l'historique des autorisations, la réserve… s'en
  servent). `engine.text_layer_stale` rouvre le PDF (sans OCR) : couche invisible → relu ; sinon marqué à jour.
  Appliqué par la file OCR (`fresh_pages`) et par `engine.read_all`.
- **Correction manuelle** : `reclass.refresh` (type de page) et `profiles.move_document` (changement d'enseignant) :
  recalcul immédiat si tout est à jour, sinon une lecture OCR « sélection » des dossiers concernés.

### D-122 — CIN nouvelle carte : position 15 de la MRZ et n° imprimé hors MRZ (3.14.0, 16/12/2026)
- **Constat** (capture de l'utilisateur relue en local, rien n'est conservé) : n° non écrit sur une CIN nette lue par
  l'OCR. (1) Ligne 1 de la MRZ : chiffre de contrôle du n° de document (position 15) lu « B » → contrôle global faux ;
  (2) `cin_from_front` prenait « B » + n° dans la ligne MRZ (verso au-dessus du recto) → pas de concordance (A6, 3.11).
- **Corrections de lecture, règle A6 inchangée** : position 15 convertie en chiffre (`_digits`) si lue lettre — le
  contrôle global reste seul juge ; lignes MRZ (≥ 3 « < ») exclues de la recherche du n° imprimé. 2 tests fictifs
  (échouent sans la correction). Bouton « Relancer l'OCR » sur la fiche (file « sélection » d'un dossier).

### D-123 — Place occupée et déplacement du dossier des données (3.15.0, accord du 17/12/2026)
- **Constat** : diagnostic « À vérifier » chez l'utilisateur, 1,8 Go libres sur C: (seuil 2 Go) ; données et
  sauvegardes sur C:, programme sur D:. Accord demandé et donné (« oui merci ») pour : détail de la place occupée et
  déplacement du dossier des données sur D:.
- **Pointeur** : le dossier par défaut (%LOCALAPPDATA%\ControleDossiers) garde toujours `server.json` (lu par le
  lanceur, inchangé) et `console.log` ; `emplacement.json` y indique le dossier des données s'il est ailleurs.
  `paths.data_dir()` le lit (résultat gardé en mémoire, `reset_cache` après bascule). Chemins des pièces : relatifs au
  dossier des données (aucune migration de la base).
- **Déplacement à chaud** (le lanceur n'attend que 90 s au démarrage : impossible de copier plusieurs Go à ce moment) :
  refus si lecture OCR ou sauvegarde complète en cours ; arrêt OCR (processus attendus), sauvegardes automatiques,
  partage ; base fermée ; journal technique fermé ; copie `copyfileobj` + fsync, vérification des tailles ; pointeur
  écrit ; base rouverte avec la clé gardée en mémoire (session conservée) + `quick_check` ; reprise des services ;
  enfin effacement de l'ancienne copie. Échec avant la fin de la bascule : copie partielle effacée, pointeur remis,
  base rouverte à l'ancien endroit. Pendant le déplacement, toute l'API répond 503 « moving » (sauf `/api/health` et
  `/api/data-location/status`, public : avancement seulement).
- **Fichier encore ouvert** lors de l'effacement : noté `a_nettoyer` dans le pointeur, effacé au démarrage suivant.
- **Destination refusée** : chemin relatif, lecteur réseau (UNC, type 4), amovible (2), CD (5), dossier synchronisé
  (OneDrive, Dropbox, Google Drive, iCloud), dossier du programme, dossier non vide, imbrication avec le dossier
  actuel, place < données + 500 Mo.
- **Disque devenu introuvable au démarrage** : le serveur ne démarre pas sur un dossier vide (on créerait un nouveau
  compte) ; message dans le journal du dossier par défaut, indiqué par le lanceur.
- **Tests** : 9 tests fictifs (`tests/app/test_dossier_donnees.py`), parcours e2e (Wine, Windows CI) : déplacement
  vers un dossier à accents, diagnostic au nouvel endroit (vraie lecture Tesseract), retour.

### D-124 — Statut Militaire et autorisation non requise (3.16.0, accord du 18/12/2026)
- **Demande** : ajouter « Militaire » à Privé/public ; pas d'autorisation exigée pour le privé, ni pour le public ou
  le militaire retraité ou ayant démissionné. Choix de l'utilisateur : Militaire détecté automatiquement + correction
  manuelle ; secteur inconnu = autorisation exigée ; affichage « Non requise » en vert ; preuve de démission =
  démission acceptée, engagement sur l'honneur ou attestation de l'Ordre, ces deux derniers « à vérifier ».
- **Moteur** (`extract.autorisation_exigee`, `engine`) : règle unique utilisée par le moteur et l'application ;
  type de pièce `ATT_DEMISSION` (mots-clés FR/AR forts, priorité basse : un contrat qui cite la démission reste un
  contrat) ; `MILITAIRE_KW`.
- **Application** (`services/dispense.py`) : statut calculé sur les valeurs affichées (corrections comprises), donc
  une correction du secteur met à jour la dispense sans relance OCR ; pièces manquantes ajustées partout (grille,
  fiche, anomalies, export Excel) ; confirmation stockée comme correction du pseudo-champ `_aut_dispense`
  (« confirmée »), donc historisée, annulable au journal des opérations, jamais écrasée.
- **Contrôle croisé SI** : Militaire est compatible avec un attendu « Public » (pas d'écart).

### D-125 — Corrections après le rapport d'incident du 18/12/2026 (3.16.1)
- « Pièces pas encore lues » (diagnostic, rapport) = pièces rattachées à un dossier (liens effectifs) sans lecture OCR
  gardée, même règle que la fiche ; fichiers en réserve et sans enseignant comptés à part (`piece_counts`).
- Ligne Système : `sys.getwindowsversion()` + `PROCESSOR_ARCHITECTURE` au lieu de `platform.platform()`, qui interroge
  WMI dans Python 3.12 (délai dépassé puis `KeyError: 'Architecture'` sur un PC réel).
- Visionneuse : mise en page de `ResizeObserver` reportée à l'image suivante ; l'avertissement « ResizeObserver loop »
  est ignoré par la capture des erreurs de l'écran et par le serveur (onglets ouverts avant la mise à jour).

### D-126 — Revue rapide par lot (3.17.0, feuille de route validée le 19/12/2026, chantier 1 sur 6)
- **File** : dossiers traités, non validés, dont la cellule du champ est « à vérifier » (orange, même statut que la
  grille) et non vide ; tri par score décroissant (les plus proches d'être complets d'abord), puis nom. Filtre global
  appliqué. Les dossiers validés sont exclus (une correction les ferait passer « Validé puis modifié »).
- **Enregistrer** = correction manuelle ordinaire (`apply_correction`, partagée avec la fiche) : mêmes contrôles
  (clé RIB, format CIN, cohérence des heures, libellés exacts des grades), journal des opérations, audit masqué.
  Commentaire « vérifié (revue rapide) » ou « corrigé (revue rapide) ».
- **Verdicts** (contrat, grade) : aucun choix présélectionné, valeur hors liste refusée par le serveur — sinon un
  simple Entrée aurait pu « confirmer » un verdict à vérifier, ou certifier « Conforme » par défaut.
- **Extrait** : page source = première page de `viewer.sources` (même ordre que la loupe) ; bande pleine largeur autour
  des zones repérées (`highlights`), hauteur limitée ; zone non repérée → page entière réduite. Pour le grade, le texte
  cherché est le grade du SI (le verdict n'est pas écrit sur la pièce).
- Pas de changement de règle métier ; pas de changement de schéma.

### D-127 — Relances aux enseignants (3.18.0, chantier 2 sur 6, réponses de l'utilisateur du 19/12/2026)
- **Contenu** (choix de l'utilisateur : « manquantes + non conformes ») : pièces manquantes d'après les observations du
  moteur, recoupées avec les valeurs affichées (une correction manuelle « Oui » retire la pièce) ; contrat « KO »
  (non signé / non légalisé) ; autorisation de l'année absente ou d'une autre année (sauf encadrants, « N/A ») ; RIB
  invalide. Dossiers validés exclus. Aucune règle métier modifiée : la liste ne fait que lire les statuts.
- **Langues** (choix : « au choix à chaque relance ») : FR, AR, EN, cochées à chaque fois ; défaut réglable. Textes
  fixes, traduits dans le code (`services/relances.py`). Arabe : page RTL ; noms, dates, années et signataire en
  écriture latine isolés par U+202A…U+202C (LRE/PDF) — LRI/PDI s'affiche en carrés avec la police de secours.
- **Suivi** (choix : « garder la trace ») : nouvelle table `relance` (migration 11 : enseignant, date, canal lettre /
  courriel, langues, pièces demandées, échéance, commentaire), suivie par le journal des opérations (annulable),
  reportée lors d'une fusion de doublons ; l'annulation d'un import SI est refusée si ses enseignants ont été relancés.
  État : « complète » si plus aucune pièce demandée ne manque, sinon « en retard » après l'échéance, sinon « en attente ».
- **Délai** (choix : 8 jours) : réglable de 1 à 90 jours (`setting relances`).
- **Courriel** : aucun envoi par l'application (aucun appel réseau) ; lien `mailto:` vers la messagerie de
  l'ordinateur, texte copiable si la messagerie tronque. La trace n'est enregistrée que sur « Ouvrir la messagerie » ou
  « Copié, c'est envoyé ». Le journal d'audit ne contient ni CIN ni RIB (nombre d'enseignants, langues, canal).

### D-128 — Surveillance du dossier Drive (3.19.0, chantier 3 sur 6, réponses de l'utilisateur du 19/12/2026)
- **Sources** (choix : « les deux ») : un dossier synchronisé au choix et, en option, les nouveaux ZIP de
  « Téléchargements » (déposés après l'activation, ni importés — même nom et taille qu'un import réussi — ni écartés ;
  un ZIP de moins de 20 s est supposé en cours de téléchargement).
- **Action** (choix : « signaler + 1 clic ») : pastille sur l'onglet Imports et carte détaillée ; « Importer et lire »
  lance l'import ordinaire (D-119) puis une lecture « sélection » des seuls enseignants dont une pièce vient d'arriver.
  Si un traitement est déjà en cours, l'import se fait et la lecture est seulement proposée (message).
- **Fréquence** (choix : 15 min) : fil `surveillance`, réglable de 5 à 120 min, seulement application ouverte ;
  « Vérifier maintenant ». Vérification = `os.stat` (nom, taille, date) : rien n'est lu, un Drive « à la demande »
  n'est pas téléchargé.
- **Changements** : nouveau = chemin inconnu ; modifié = taille différente, ou date postérieure à la fois à la pièce et
  au dernier import de la surveillance, ou pièce marquée absente revenue ; disparu = règle D-119 (imports de ce dossier
  dont la moitié des pièces sont retrouvées). Point de départ = moment où le dossier est indiqué (un dossier recopié ou
  synchronisé a des dates récentes sans changement de contenu).
- **Préfixe** : un ZIP du Drive contient souvent le dossier lui-même (« Pièces/Nom/CIN.pdf ») ; le préfixe qui fait
  correspondre le plus de chemins connus est ajouté aux chemins du dossier, pour ne pas créer de doublons.
- **Import partiel** : `import_into(only=…)` ne lit que les fichiers changés ; les autres comptent comme présents.
- Réglages dans `setting surveillance` (pas de changement de schéma) ; dossier refusé s'il est (ou contient) le dossier
  du programme ou des données. Aucune règle métier modifiée ; aucun appel réseau.

### D-129 — Apprendre des corrections (3.20.0, chantier 4 sur 6, réponses de l'utilisateur du 19/12/2026)
- **Principe** : l'apprentissage ne touche que les **données des référentiels** (D-075), jamais les règles du moteur.
  Rien n'est appliqué sans accord : une proposition acceptée = `RF.save` dans une opération « referentiel » (nouvelle
  version commentée, annulable depuis le journal). Les corrections manuelles restent prioritaires.
- **Propositions** (choix de l'utilisateur) : mots-clés de classement, indices du nom de fichier, codes banques ;
  « erreurs fréquentes » à titre d'information seulement.
- **Seuil** (choix : 3 dossiers) : une proposition exige au moins 3 dossiers différents concernés.
- **Mots-clés** : n-grammes (1 à 3 mots) communs aux pages reclassées à la main (≥ 60 %), rares ailleurs ; on essaie les
  poids 4, 5, 6, 8 et on garde le premier qui reclasse bien ≥ 80 % des pages ; refus si les pages qui changeraient de
  type sans reclassement manuel dépassent 1/5 des pages corrigées. L'effet est **calculé sur les pages déjà lues**
  (cache OCR), en ne reclassant que les pages touchées. Deux candidats au même effet : on garde le plus précis (le plus
  long). `extract.classify` reçoit en option les mots-clés et indices à essayer (règle inchangée, valeurs par défaut
  identiques).
- **Indices du nom de fichier** : mots des noms de fichiers des pages reclassées, sans les mots du nom de
  l'enseignant, les mots vides et les extensions.
- **Codes banques** : corrections manuelles de la banque (hors corrections déduites) dont les 3 premiers chiffres du RIB
  sont les mêmes et dont le nom diffère du référentiel.
- **Erreurs fréquentes** : par champ, nombre de corrections ; pour le CIN et le RIB, seulement les substitutions de
  caractères (« O→0 »), **jamais les numéros** ; autres champs : couples « lu → corrigé » vus au moins 2 fois.
- **Après accord** (choix : proposer le recalcul) : bouton « Recalculer les dossiers déjà lus » (travail « recalcul »,
  lectures réutilisées). Proposition écartée : mémorisée dans `setting apprentissage` (pas de changement de schéma).
- Analyse mise en cache tant que corrections, reclassements, référentiels et pièces n'ont pas changé. Aucun appel
  réseau.

### D-130 — Mise à jour en un clic (3.21.0, chantier 5 sur 6, réponses de l'utilisateur du 19/12/2026)
- **Aucun appel réseau** : l'utilisateur télécharge le ZIP. L'application le repère dans « Téléchargements » (nom
  « ControleDossiers*.zip », plus récent que la version installée ; pastille sur « Réglages ») ou le reçoit par
  « Choisir le fichier… ». Ces ZIP ne sont jamais proposés comme ZIP de pièces par la surveillance (D-128).
- **Vérification** (choix : contrôle d'intégrité) : `MANIFEST.json` écrit à la fabrication (version, SHA-256 et taille
  de chaque fichier ; `build/ci/manifeste.py`). Refus si : pas un ZIP de l'application, version égale ou plus
  ancienne, fichier en trop ou manquant, chemin hors du dossier, taille différente, empreinte différente (calculée
  pendant l'extraction : au moindre écart, tout ce qui a été extrait est effacé). Refus aussi pendant un traitement
  OCR ou un import, ou s'il manque de la place (taille du programme + 200 Mo).
- **Même dossier** (choix de l'utilisateur) : extraction dans « <dossier>.nouvelle-<version> » (même disque, renommage
  instantané), sauvegarde de la base « avant-maj-<version> », puis l'**installeur** prend la main : c'est le lanceur de
  la NOUVELLE version, copié dans `<données>\maj` (Windows interdit de renommer le dossier d'un programme en cours),
  lancé détaché avec `--installer`. Il arrête l'application (`/api/system/stop`, D-049), renomme le dossier en
  « … (ancienne X) » puis le nouveau à sa place (renommages réessayés 60 s : antivirus, OneDrive), démarre la nouvelle
  version (sans navigateur ni message : la page ouverte attend la nouvelle instance et se recharge).
- **Réussite** : l'ancienne version est supprimée (choix : « supprimer après succès ») ; ce qui n'a pas pu l'être est
  noté dans `maj\resultat.json` et effacé au démarrage suivant (seuls les chemins nommés sont supprimés).
- **Échec** (la nouvelle version ne répond pas en 3 min, ou son lanceur s'arrête) : remise en place de l'ancienne
  version, **copie de la base d'avant la mise à jour** (les pièces, ajoutées sans écrasement, ne changent pas),
  redémarrage de l'ancienne version, message à l'ouverture. Journal : `maj\installeur.log` (aucune donnée personnelle).
- Résultat montré une fois à l'ouverture suivante et noté dans le journal d'audit (« mise à jour installée » /
  « mise à jour annulée »).
- **Essais** : tests unitaires (vérification, préparation, message, nettoyage) ; essai réel sous Wine et sur Windows
  (CI, dossier à accents) : version suivante installée, puis version qui ne démarre pas → retour automatique.
- La 3.21.0 elle-même s'installe à la main (les versions précédentes n'ont pas le bouton).

### D-131 — Export « prêt pour paiement » (3.22.0, chantier 6 sur 6, réponses de l'utilisateur du 20/12/2026)
- **Qui** (choix : validés et prêts) : vacataires actifs du filtre global (département, pôle, période) dont le dossier
  est **validé et non modifié depuis** ET **prêt pour paiement** au sens de l'A17, inchangé (contrat signé et
  légalisé, RIB certain à 100 %, autorisation de l'année). Les autres ne sont jamais « arrangés » : ils figurent dans
  la feuille « À compléter » avec la raison (non validé, modifié après validation, contrat, RIB, autorisation, total des
  heures absent, taux du grade non renseigné).
- **Montant** (choix : heures × taux par grade) : taux horaires saisis dans **Paramètres › Paiement**, un par grade
  (libellés exacts de la table des grades + grades du SI absents de la table, signalés). Le grade utilisé est celui du
  SI (jamais modifié), comparé sans tenir compte de la casse ni des espaces. Montant brut = total des heures (valeur
  affichée : correction sinon OCR) × taux, arrondi au centime. Réglages enregistrés dans le journal des opérations
  (annulables). Aucune retenue ni impôt : le service financier les applique.
- **Fichiers** (choix : format standard + état PDF) : Excel à 3 feuilles (« État de paiement » : N°, nom, prénom,
  matricule, CIN, grade SI, contrôle du grade, département d'attache, établissement, année, heures/semaine, semaines,
  total des heures, taux, montant, banque, RIB + total ; « À compléter » ; « Contrôle » : n° d'état, date, périmètre,
  totaux, montant en lettres, empreinte). **CIN et RIB complets dans l'Excel** (nécessaires au virement), **masqués sur
  l'état PDF** (4 derniers caractères) qui circule sur papier. État PDF : en-tête des relances, titre réglable, tableau,
  total, « Arrêté le présent état à la somme de … » (montant en lettres, orthographe traditionnelle), 2 à 4 cadres de
  signature réglables (par défaut : Établi par / Vérifié par / Visa de l'ordonnateur).
- **Empreinte** : 16 caractères tirés du SHA-256 des lignes (nom, prénom, CIN, RIB, heures, taux, montant) et des
  totaux, imprimée sur l'Excel et le PDF : deux fichiers de même empreinte portent sur les mêmes lignes.
- **N° d'état** « EP-<année>-<n° à 3 chiffres> » : un même contenu garde son numéro (l'Excel et le PDF d'un état ont le
  même n°) ; un contenu différent reçoit le numéro suivant. Historique (200 derniers) dans le réglage
  `etats_paiement` (pas de changement de schéma) et dans le journal d'audit (« export paiement » : n°, format, nombre,
  montant, empreinte ; aucun nom ni numéro).

### D-132 — Clôture d'année (3.23.0, feuille de route n° 2, chantier 1 sur 6, réponses de l'utilisateur du 20/12/2026)
- **Ce qui reste valable** (choix de l'utilisateur) : tout ce qui a été fourni (CIN, diplômes, CV, RIB certain,
  attestation de travail, contrat) ; **seule l'autorisation de l'année est à présenter de nouveau**. Elle est déjà
  rattachée à son année (A-règles des autorisations) : l'ancienne cesse de compter dès que l'année courante change.
  Une CIN expirée (note « CIN expirée le … » du moteur, calculée à la lecture) est redemandée par les relances
  (nouvelle pièce « cin_expiree »).
- **Validations gardées** (choix : « l'autorisation de l'année à présenter ») ; pour les heures (choix : « vérifier
  les heures ») : un dossier validé avant la clôture dont seules les valeurs de l'autorisation changent (date, total,
  heures/semaine, semaines, année) passe **« Validé – heures à confirmer »** au lieu de « Validé puis modifié ». Il
  compte parmi les validés, mais **pas sur l'état de paiement** tant que les heures ne sont pas confirmées (carte de
  l'onglet Revue, ou bouton de la fiche ; la confirmation est une nouvelle validation, annulable). Tout autre
  changement donne « Validé puis modifié » comme avant.
- **Relances** : un dossier validé l'année précédente peut être relancé (autorisation de la nouvelle année).
- **Archive** (choix : dans l'application + fichier) : nouvelle table `year_archive` (ajout seulement, migration 12) :
  lignes de la liste de l'année (valeurs affichées, statuts, verdicts, prêt pour paiement), indicateurs du tableau de
  bord, états de paiement édités depuis la clôture précédente ; compressée, dans la base chiffrée, en lecture seule
  (écran de consultation avec recherche, CIN et RIB masqués ; Excel de l'année). Fichier
  `sauvegardes\archives\Archive_annee_<année>.cdsave` : sauvegarde complète sans les pièces, restaurable avec le mot de
  passe de l'application.
- **Déroulé** : refus pendant un traitement OCR ou un import ; confirmation en tapant l'année ; sauvegarde
  « avant-cloture-<année> » ; archive + passage à l'année suivante dans **une opération du journal** (« Clôture
  d'année »). Annulable au journal **tant qu'aucun travail n'a été fait dans la nouvelle année** (import, lecture,
  correction, validation, relance…) ; sinon le message indique la sauvegarde d'avant clôture à restaurer.

### D-133 — Contrôles de cohérence entre dossiers (3.24.0, feuille de route n° 2, chantier 2 sur 6, réponses de l'utilisateur du 21/12/2026)
- **Quatre contrôles** (choix : les quatre), calculés avec les anomalies (`services/coherence.py`), sur les valeurs
  affichées (correction sinon OCR) de **tous** les dossiers actifs, même lors d'un calcul limité à un dossier :
  même RIB (24 chiffres) chez deux enseignants ; même n° de CIN (lu ou du SI) ; même fichier (empreinte du contenu)
  rattaché à deux dossiers ; heures incohérentes (h/semaine × semaines ≠ total à plus d'1 h près, ou total > plafond).
- **Empreinte** de l'anomalie = enseignant + type + groupe (hachage de la valeur et des autres dossiers) : si le groupe
  change, une nouvelle anomalie s'ouvre ; une anomalie ignorée reste ignorée tant que le groupe est le même. Quand la
  valeur est corrigée, l'anomalie se ferme automatiquement des deux côtés. Messages : autres dossiers nommés, CIN et
  RIB masqués (4 derniers caractères).
- **Paiement** (choix : « non, tant qu'ouverte ») : un dossier ayant une de ces anomalies ni traitée ni ignorée n'est
  pas repris sur l'état de paiement (raison « anomalie à traiter : … »). La règle « prêt pour paiement » (A17) et les
  règles du moteur sont inchangées.
- **Plafond** (choix : réglable, 200 h par défaut) : `plafond_heures` dans le référentiel des seuils (entier 1 à
  2 000), historisé comme les autres seuils.
- Les fixtures de test reçoivent chacune un RIB et un n° de CIN fictifs distincts (sinon elles partageraient le même
  RIB fictif et seraient bloquées) ; aucune assertion affaiblie.

### D-134 — Boucle relance → réception → re-vérification (3.25.0, feuille de route n° 2, chantier 3 sur 6, réponses de l'utilisateur du 21/12/2026)
- **Cycle de relances** d'un dossier : relances postérieures à la clôture qui a ouvert l'année et à la dernière
  validation ; une validation clôt le cycle (la relance suivante repart du n° 1). Rang = position dans le cycle. Calculé
  à la volée depuis les tables existantes (`relance`, `validation`, `document`, `document_link`) : **aucune
  modification du schéma**.
- **Réception** (choix : lire en priorité) : pièce importée ou rattachée (à la main, par la réserve) après la dernière
  relance. Les dossiers dont le cycle est en cours passent **en tête** de tout traitement OCR ; une fois lus, les
  anomalies sont recalculées comme d'habitude (aucune règle du moteur modifiée).
- **Suivi** (nouveaux états) : « Pièces reçues – lecture en attente » (pièce arrivée après le dernier traitement) ;
  « Réponse reçue – à revoir » (plus aucune des pièces demandées ne manque) ; « Réponse partielle » (une partie est
  arrivée, ou une pièce reçue ne suffit pas) ; « En retard » ; « En attente » ; « Sans réponse ».
- **Réponse complète** (choix : file « Réponses reçues ») : file à revoir dans Relances et sur l'Accueil ; **rien
  n'est validé automatiquement**.
- **Relance n° 2** (choix : proposée) : file « À relancer de nouveau » pour une réponse partielle (sans attendre
  l'échéance) ou une échéance dépassée. Lettres et courriels : objet « (relance n° N) » et introduction rappelant la
  date de la première relance ; pièces = celles encore à fournir (textes fixes FR / AR / EN).
- **Sans réponse** (choix : après 2 relances) : rang ≥ seuil, échéance dépassée, réponse incomplète → file « Sans
  réponse » et anomalie « Relances sans réponse » (à vérifier, non bloquante pour le paiement). Seuil `escalade` dans
  Paramètres › Relances (0 à 10, 0 : jamais). Comme l'état dépend de la date du jour, cette anomalie est mise à jour à
  l'ouverture de l'Accueil, d'À traiter et des Relances (`anomalies.sync_relances`), pas par le calcul par dossier.

### D-135 — Échéances et rappels sur l'Accueil (3.26.0, feuille de route n° 2, chantier 4 sur 6, réponses de l'utilisateur du 21/12/2026)
- **Sources** (choix : sauvegarde externe, calendrier de campagne, échéances des relances ; pas les CIN qui expirent) :
  `services/deadlines.py`. Aucune nouvelle table : calendrier (`echeances`), réglages (`rappels`), dernières
  sauvegardes (`last_full_export`, `external_copy`) dans `settings`, suivie par le journal des opérations.
- **Prévenance** (choix : 7 jours, réglable) : réglage général (0 à 90 j) et, pour le calendrier, délai propre à une
  échéance (0 à 365 j).
- **Échéance dépassée** (choix : reste en rouge) : affichée en rouge et en tête jusqu'à « Fait » ou « Reporter » ;
  ajout, report (libellé « ancienne date → nouvelle date »), fait / à refaire, suppression = opérations du journal
  (annulables) et entrées d'audit.
- **Relances** : cycles en cours (D-134) « en attente » ou « en retard », regroupés par date limite ; une relance en
  retard reste rouge jusqu'à la réponse ou la relance suivante.
- **Sauvegarde externe** : l'application ne peut pas savoir qu'un fichier a quitté le PC. Le compteur (30 jours par
  défaut, réglable 1 à 365) repart de la dernière **sauvegarde complète exportée par l'utilisateur** (les archives de
  clôture d'année ne comptent pas) ou de la dernière confirmation « Copiée hors du PC ». Sans aucune : rappel rouge
  « à faire » (seulement s'il y a des enseignants).
- **Affichage** (choix : Accueil + pastille) : carte « Échéances » en haut de l'Accueil, pastille sur l'onglet Accueil
  (rafraîchie toutes les 10 minutes et après chaque action). Rien n'est envoyé (pas de courriel, pas de notification
  système).

### D-136 — Durées de conservation et effacement contrôlé (3.27.0, feuille de route n° 2, chantier 5 sur 6, réponses de l'utilisateur du 21/12/2026)
- **Cadre** : loi 09-08. Les durées sont des **propositions techniques** à faire valider par le service juridique de
  l'université (ou la déclaration à la CNDP) ; elles sont réglables (1 à 50 ans).
- **Pièces et données du dossier** (choix : réglable, 10 ans par défaut ; anonymiser) : échéance = fin de l'année
  universitaire de référence (31 août) + N ans. Année de référence = dernière année d'une liste d'activité (lignes
  actives ou statut « actif » imposé par période) ; pour un vacataire jamais présent dans une liste : **année du dernier
  extrait SI qui le contenait** (choix de l'utilisateur), à défaut l'année de création du profil. Garde-fou ajouté : un
  enseignant **encore présent dans l'extrait SI actuel** (statut « actif ») n'est jamais proposé.
- **Anonymisation** (`services/retention.py`) : nom → code « ANON-<id> », prénom vidé ; CIN, passeport, matricule, RIB,
  date de naissance, courriel, téléphone, adresse, n° CNSS / Somme, sexe, handicap, date de recrutement vidés ou
  remplacés par « [effacé] » (extrait SI, listes d'activité, valeurs lues, corrections, instantanés de validation,
  relances, exclusions SI, doublons, brouillons d'import, anomalies d'autres dossiers qui les citent, lignes des archives
  d'année gardées, paramètres). **Gardés** : grade, département, pôle, statut, origine public, établissement,
  diplômes, spécialité, matières, heures et statuts des contrôles. Les noms de fichiers deviennent
  « ANON-…/piece-<n>.pdf ». Anomalies du dossier supprimées, liens vers les pièces désactivés.
- **Pièces** : fichier chiffré et lecture OCR en cache supprimés quand plus aucun dossier gardé ne les utilise ; pages
  (métadonnées OCR) supprimées ; `read_piece` refuse une pièce effacée avec un message clair.
- **Archives d'année** (choix : réglable, 10 ans après la clôture) : ligne `year_archive` et fichier
  `Archive_annee_<année>.cdsave` supprimés.
- **Déclenchement** (choix : proposition + confirmation) : Paramètres › Conservation liste l'échu ; rappel
  « Durée de conservation atteinte » sur l'Accueil (source « conservation » des rappels D-135) ; exclusion avec motif
  obligatoire (paramètre `conservation_exclusions`, opération du journal annulable) ; confirmation en tapant
  « EFFACER ». Refusé pendant un traitement OCR ou un import de pièces.
- **Filet de sécurité** (choix : copie gardée 30 jours) : sauvegarde complète chiffrée (format .cdsave, restaurable
  comme les autres) de la base + **des seules pièces effacées**, dans `<sauvegardes>/effacements/`, détruite
  automatiquement au bout de 30 jours (à l'ouverture, par le fil des sauvegardes automatiques et à chaque affichage).
- **Journal** (choix : anonymiser) : les lignes `op_change` qui portent ces dossiers (ou les citent) sont supprimées
  et leurs opérations deviennent **non annulables** (motif affiché) ; libellés et détails des opérations et du journal
  d'audit anonymisés (code). L'effacement lui-même est fait **hors** du mécanisme d'enregistrement (il y recopierait
  les données effacées) et figure au journal comme action sans retour possible (« Effacement (conservation) »).
- **Base** : `PRAGMA secure_delete`, puis `VACUUM` et point de contrôle du WAL : les anciennes valeurs ne restent pas
  dans les pages libres du fichier chiffré.
- **Sauvegardes automatiques** (choix : les laisser expirer) : non modifiées ; le procès-verbal indique la date à
  laquelle la dernière aura disparu (6 mois au plus). Copies hors application (clé USB, exports) : à détruire par
  leur détenteur (mentionné au procès-verbal).
- **Procès-verbal** : PDF n° PV-<année>-<n>, **sans donnée personnelle** (codes, nombres, années d'archive, durées,
  copie de sécurité et date de sa destruction), regénérable depuis l'historique (paramètre `effacements`).
- **Schéma** : aucun changement (pas de migration) ; tout tient dans `settings` (`conservation`,
  `conservation_exclusions`, `effacements`).

### D-137 — Fiabilité de la lecture du RIB et des heures (3.28.0, feuille de route n° 2, chantier 6 sur 6, réponses de l'utilisateur du 21/12/2026)
Règles métier modifiées **avec l'accord explicite de l'utilisateur** (Annexe A, A7 et A9) :
- **RIB du SI** (choix : compte comme 2ᵉ lecture) : `rib.check(..., si_rib=)` reçoit le RIB du dernier extrait SI
  (`ocr_queue._si_rib`, ignoré s'il est vide, en notation scientifique ou de clé fausse). Une lecture unique, clé
  exacte, titulaire retrouvé et **identique** au RIB du SI passe de 70 % à 100 % (note « identique au RIB de l'extrait
  SI (seconde lecture) »). Différente : rien ne change. Le titulaire reste obligatoire.
- **Clé fausse** (choix : proposer, à vérifier) : `one_digit_fixes` liste les valeurs à clé exacte obtenues en changeant
  un seul chiffre ; une valeur est retenue si elle est le RIB du SI ou si au moins deux lectures brutes **différentes**
  y mènent, et seulement si elle est la seule dans ce cas. Score 70 % au plus, note « à vérifier sur la pièce ».
- **3ᵉ lecture** (choix : oui, compte) : `reader._rib_lines` relit chaque ligne de ≥ 10 chiffres, recadrée sur les
  mots porteurs de chiffres (sinon « RIB : » devenait un chiffre), agrandie, seuillée, Tesseract `eng` en ligne unique
  avec liste blanche « 0123456789 » (6 zones au plus). Résultat `rib_text`, source « ocr3 » dans `rib.check`.
- **Heures** (choix : chercher puis déduire) : `extract.autorisation_fields` garde tous les nombres lus par champ ;
  combinaison cohérente cherchée d'abord, sinon total = h/sem × semaines en DOUTE (orange).
- **Cache** : `RIB_VERSION = 2` ; au prochain traitement, les fichiers qui contiennent une page bancaire sont relus
  une fois (fichier entier, comme pour les versions précédentes).
- **Référence du moteur** regénérée ; seul changement (dossier_texte) : total des heures vide → 48 (4 × 12, orange),
  score 56 → 59, la note « heures à saisir manuellement » devient « total des heures non lu : calculé 4 × 12 = 48, à
  vérifier » + « À vérifier : Total heures ».
- Tests : `tests/test_lecture_rib_heures.py` (dont une vraie lecture OCR d'une image floue fictive : 70 % avant, 100 %
  avec la 3ᵉ lecture), `tests/app/test_lecture_rib_si.py`. Schéma inchangé.

### D-138 — Compte rendu d'import (3.28.1, demande de l'utilisateur du 22/12/2026)
- Besoin : après « Importer et lire », voir les profils touchés et les nouvelles pièces. Aucune règle métier modifiée.
- **Rien de plus n'est enregistré** (pas de migration) : `services/import_report.py` retrouve tout dans la base —
  pièces créées par l'import (`document.bundle_id`), nature d'après la pièce remplacée (`replaced_by` : même contenu →
  « déplacée ou renommée », sinon « nouvelle version »), pièces disparues (`absent_since` posé pendant cet import,
  c.-à-d. entre son début et le début de l'import suivant), enseignants par les rattachements actifs (auto, manuel).
- **Avant / après** : résultat le plus récent calculé avant le début de l'import (les résultats précédents sont gardés,
  `is_current=0`) et résultat actuel s'il a été calculé depuis ; sinon « lecture en attente ». Effets comparés : pièces
  manquantes (note du moteur), score RIB, état du contrat et du grade, total des heures, année de l'autorisation.
  Les reculs sont signalés et listés en premier. Un recalcul ou une relance après l'import compte comme « après ».
- **Données sensibles** : le compte rendu ne montre que des pourcentages et des états, jamais un n° de CIN ou de RIB.
  L'export Excel est noté au journal des opérations (« le fichier a quitté l'application ») et au journal d'audit.
- API : `GET /api/import-reports`, `/api/import-reports/{id}`, `/api/import-reports/{id}/excel`.


### D-139 — Date et heure des fichiers du dossier Drive (3.28.2, demande et accord de l'utilisateur du 23/12/2026)
- Demande : date et heure du dépôt des nouveaux fichiers détectés. Choix de l'utilisateur : afficher **les deux dates**
  (« Date du fichier », « Arrivé sur ce PC ») et les **garder en base**. Aucune règle métier modifiée.
- L'heure de dépôt elle-même n'est connue que du site du Drive (l'application n'y accède pas : aucun appel réseau).
- **Schéma** : migration M13, ajout de `document.file_date` et `document.arrived_at` (NULL pour les pièces antérieures).
- **Arrivée** : date de création Windows (`st_birthtime`) si elle est postérieure au dernier moment où le fichier
  n'était pas là (vérification ou import précédents), car les sources se contredisent sur le fait que OneDrive
  recopie ou non la date de création d'origine ; sinon heure de la vérification (« repéré le ») ; « non connu » pour un
  fichier déjà présent à la première vérification. Mémorisée dans le réglage `surveillance_vus` jusqu'à l'import,
  réécrit seulement s'il change (une écriture par vérification déclencherait une sauvegarde automatique).
- **Autres imports** : ZIP ou chemin de dossier → date du fichier seule ; dossier envoyé par le navigateur → aucune (les
  dates de la copie temporaire sont celles de l'envoi).

### D-140 — Pièces reprises d'une année sur l'autre (3.29.0, feuille de route n° 3, chantier 1 sur 6, réponses de l'utilisateur du 23/12/2026)
- **Constat** : l'essentiel existait depuis la clôture d'année (D-132) : seule l'autorisation est redemandée. La
  proposition de la feuille de route (« contrat exigé chaque année ») contredisait cette décision : **le contrat reste
  valable** (choix confirmé).
- **CIN** (choix : ne rien changer) : l'expiration reste vérifiée à la lecture seulement. Limite connue : une carte
  valable à la lecture puis expirée n'est pas signalée ; la fiche et le guide disent que l'état date de la lecture.
- **Attestations** (choix : avertir après 2 ans) : anomalie « attestation_ancienne » (à vérifier, non bloquante), sans
  effet sur les pièces manquantes, les relances, la complétude ni le paiement. Date = la plus récente date passée des
  pages d'attestation (`extract.find_dates`, inchangé), gardée dans `result.extra_json` ; dossiers déjà traités :
  complétés au démarrage depuis le cache, sans relecture OCR. Une attestation sans date lisible empêche le signalement
  (elle peut être la plus récente).
- **Fiche** (choix : sur la fiche seulement) : carte « Pièces reprises », calculée à l'affichage. Année de réception =
  année universitaire de l'import (ou de l'arrivée sur le PC, D-139), ajustée par la date des clôtures ; une pièce
  déplacée ou renommée garde la date de l'original. Schéma inchangé, moteur inchangé.

### D-141 — Recherche dans le texte des pièces (3.30.0, feuille de route n° 3, chantier 2 sur 6, réponses de l'utilisateur du 24/12/2026)
- **Index** (choix : fichier séparé) : `data\recherche.db`, SQLCipher, même clé que la base. Non sauvegardé ; absent, abîmé,
  d'une autre clé ou d'un ancien format, il est refait en arrière-plan depuis `cache-v2`, sans relecture OCR. Schéma de la
  base inchangé. FTS5 « contentless » : mots normalisés et positions seulement, l'extrait est relu dans le cache
  chiffré. Mesuré : environ 33 Mo pour 60 000 pages de 150 mots.
- **CIN et RIB** (choix : cherchables, masqués) : suites de 5 chiffres ou plus gardées sans séparateurs, retrouvées en entier ou
  en partie ; extraits masqués sauf 4 caractères (téléphones et numéros des lignes codées compris, dates lisibles).
- **Périmètre** (choix : toutes les pièces lues) : dossiers, non attribuées, réserve. Exclues : versions remplacées, pièces
  supprimées ou effacées.
- **Tolérance** (choix : exacte puis approchante) : si moins de 10 pièces exactes, mots à 1 lettre près (4 à 7 lettres) ou 2 (8 et
  plus). **Pas d'approximation sur les numéros** : un CIN voisin est celui d'une autre personne.
- Normalisation = `extract.norm` du moteur (inchangé), plus l'article arabe facultatif.
- **Effacement** (D-136) : les mots des pièces effacées sont retirés de l'index dans la même opération (optimisation puis
  compactage du fichier). La demande tapée n'est ni dans l'adresse de la page ni dans un journal.

### D-142 — Dossier surveillé : liste périmée après un import (3.30.0, anomalie signalée le 24/12/2026)
- **Constat** : après « Importer et lire », l'écran se rafraîchissait 1,5 s après l'import, alors que la nouvelle
  vérification du dossier (plus de 2 000 fichiers) n'était pas finie : l'ancienne liste revenait, bouton actif, et n'était plus
  corrigée tant qu'on restait sur l'écran. Affichage seulement : un second import était refusé (« Rien de nouveau »), et un
  fichier déjà connu (même chemin, même contenu) n'est jamais enregistré deux fois.
- **Correction** : la vérification fait partie de l'import ; jusqu'à sa fin, l'écran affiche « Import en cours » sans liste ni
  bouton, et un second import est refusé. La carte suit aussi les vérifications faites en arrière-plan.

### D-143 — Déclaration sur l'honneur : jamais une autorisation (3.30.0, accord de l'utilisateur du 24/12/2026)
- **Constat** (compte rendu d'import de l'utilisateur) : une « … DSH.pdf » rangée dans « Autorisations et DSH 26-27 » était classée
  « Autorisation » : le moteur ne connaissait que « engagement sur l'honneur », et le nom du dossier parent donnait des
  points à « Autorisation ». Un dossier pouvait donc paraître avoir l'autorisation de l'année.
- **Règle** : page titrée « Déclaration sur l'honneur » ou fichier nommé « … DSH » → « Engagement sur l'honneur » (Annexe A3).
  Conséquence de la règle A7 bis, inchangée : public ou militaire avec un engagement seul → dispense **à confirmer**.
- **Règle écrite dans le code**, pas dans les mots-clés modifiables : elle s'applique aussi si le référentiel a été personnalisé.
- **Dossiers déjà lus** : recalculés une fois au démarrage depuis le cache, sans relecture OCR ; types imposés à la main
  respectés ; nombre de dossiers inscrit au journal d'audit.
- **Écarté** : ne plus tenir compte des noms de dossiers pour toutes les pièces (effets non mesurés sur les autres types).

### D-144 — Profils créés à partir des fichiers importés (3.31.0, demande de l'utilisateur du 24/12/2026)
- **Demande** : proposer la création des profils manquants à l'import ; seuls nom et prénom obligatoires ; listes de valeurs
  existantes ou saisie libre pour le reste ; grade dans la table seulement ; export Excel de la liste pour la communiquer.
- **Remplace** la règle D-095 « au moins un identifiant » : le test `test_profils.py` est modifié avec cet accord. Un profil sans
  identifiant (`identity_kind='nom'`) est reconnu par ses nom et prénom au prochain extrait SI (rapprochement déjà en place).
- **Nom proposé** : mots du nom du fichier, sinon du dossier parent, sans les mots qui décrivent la pièce. Regroupement par mots
  identiques seulement ; un nom très proche est signalé, jamais fusionné. Ordre nom / prénom incertain : signalé.
- **Homonyme** : création seulement après confirmation. **Lot** : tout est contrôlé avant la première écriture ; une seule
  opération, annulable depuis le journal.
- **Spécialité** : pas de colonne SI (schéma inchangé) ; gardée comme correction manuelle, que l'OCR ne remplace pas.
- **Périmètre** : fichiers non attribués et réserve ; rien n'est proposé avant le premier extrait SI. L'Accueil ne compte que
  les non attribués (la réserve est un choix de l'utilisateur).
- **Export** : sans CIN ni RIB (« CIN lue : oui / non » ; longs numéros masqués dans les noms de fichiers). Pas de réimport.
- **Compléter ensuite** : « Compléter le profil » sur la fiche, réservé aux profils créés à la main (`origin='manuel'`) ; les données
  SI restent non modifiables. Sans grade, l'export « Prêt pour paiement » écarte le dossier avec « grade non renseigné ».

### D-145 — Sauvegardes et pièces vérifiées automatiquement (3.32.0, choix de l'utilisateur du 24/12/2026)
- **Choix** : contrôle une fois par jour ; en cas de défaut, refaire et alerter ; sauvegarde complète vérifiée à la création et à la
  demande ; pièces du PC contrôlées peu à peu.
- **Contrôle d'une base** : copie temporaire, ouverture avec la clé, `cipher_integrity_check` + `integrity_check`, tables et
  comptages. Comptages comparés à l'application seulement si rien n'a changé depuis la sauvegarde.
- **Quelle sauvegarde** : la dernière faite par la base en cours (`last_backup`). Après restauration d'un autre PC, les anciens
  fichiers ont une autre clé : ils ne sont pas dits défectueux, une nouvelle sauvegarde est faite.
- **Défectueuse** : marquée, non restaurable, jamais supprimée par ce contrôle ; dans la règle de conservation, elle ne prend la place
  d'aucune bonne. Disque inaccessible ou plein : « vérification impossible », nouvel essai une heure après, fichier non marqué.
- **Sauvegarde complète** : base, trousseau, chaque pièce (déchiffrement + SHA-256). Base inutilisable : fichier supprimé, export en
  échec ; vaut aussi pour l'archive de clôture et la copie d'avant effacement (rien n'est effacé sans copie vérifiée). Pièces
  manquantes : base restaurable, avertissement. `manifest.json` gagne `partial` (format inchangé, anciens fichiers lisibles).
- **Pièces** : présence et taille de toutes, lecture d'un trentième par jour d'utilisation. Réimporter le même fichier remplace
  l'exemplaire absent ou abîmé (avant, un fichier présent mais abîmé n'était jamais réécrit).
- **Restauration** : base vérifiée avant toute écriture. **Schéma inchangé** : résultats dans `settings`, sans créer de sauvegarde.

### D-146 — Profils à créer : décider depuis l'aperçu (3.33.0, demandes de l'utilisateur du 24/12/2026)
- **Aperçu par personne** : pièces, types et CIN déjà lus, nom et prénom modifiables, puis créer, rattacher, mettre en réserve ou
  passer. Les listes sont refaites et la lecture OCR est proposée à la fermeture, pas à chaque décision.
- **Rattacher au profil reconnu** : bouton explicite (le libellé « ↳ C'est… » n'était pas compris comme une action). Les autres lignes
  où le même enseignant est reconnu sont proposées, non cochées : la ressemblance n'est pas une preuve. Par lot : seulement les
  lignes avec un seul enseignant possible, après relecture de la liste. Une seule opération annulable.
- **Fausses pistes** : une proposition de la réserve fondée sur un nom cité dans le texte n'est montrée que si elle partage un mot avec
  le nom du fichier ; sa vraie raison est affichée. Un enseignant dont nom et prénom sont un seul et même mot n'est plus cherché
  dans le texte des pièces.

### D-147 — Pages retirées ou déplacées (3.33.0, choix de l'utilisateur du 24/12/2026)
- **Choix** : page retirée mais remettable, fichier d'origine conservé chiffré (comme D-105) ; déplacement vers un autre
  enseignant possible ; fichiers extraits tels que modifiés.
- **Enregistrement** : type particulier « RETIREE » dans `page_type_override` (schéma inchangé, journal et annulation déjà en place).
  Reclasser toute une pièce ne remet pas ses pages retirées.
- **Effet** : la page est ôtée avant l'analyse du moteur (règles inchangées) et n'apparaît plus dans la fiche, l'aperçu, la recherche,
  la réserve, l'apprentissage ni les partages. Les sauvegardes gardent le fichier d'origine.
- **Extraction** : PDF reconstruit sans ces pages, dont le contenu n'y figure plus. Sans page retirée : fichier d'origine à l'octet près.
- **Déplacement** : nouvelle pièce « nom (p. 2-3).pdf », avec la lecture OCR et les types imposés déjà connus.
- **Exemplaires identiques** du même dossier : traités ensemble. Fichier renommé ou déplacé sur le Drive : pages retirées conservées.
  Fichier **modifié** sur le Drive : nouvelle version complète, à revoir (ses pages peuvent avoir changé).
- **Limites** : PDF seulement ; au moins une page doit rester (sinon supprimer ou déplacer le fichier entier).

### D-148 — Extrait SI repéré dans « Téléchargements » et compte rendu (3.34.0, choix de l'utilisateur du 24/12/2026)
- **Choix** : signaler puis importer sur un clic (comme D-128) ; nom seulement proche d'un profil existant : demander avant l'import.
- **Repérage** : fichiers .xlsx/.xlsm/.csv plus récents que le dernier import validé, du plus récent au plus ancien (15 au plus) ;
  retenu si ses titres de colonnes sont ceux du dernier import, à quelques colonnes près. Titres lus une seule fois par fichier.
  Même contenu que le dernier import : ignoré. Le tout premier extrait se choisit à la main (colonnes à vérifier).
- **Colonnes inchangées** : la correspondance mémorisée est reprise sans la redemander, réparation des accents comprise.
- **Rapprochement** : règles d'identité inchangées (matricule, CIN, passeport, nom complet). En plus, une ligne « nouvelle » qui
  ressemble (88 %, espaces ignorés, prénom composé incomplet) à un profil absent de l'extrait est soumise à l'utilisateur. Des
  identifiants différents des deux côtés : pas de question, sauf profil créé à la main au nom identique (CIN peut-être mal saisie).
- **Sans réponse** : nouvelle fiche et « Doublon probable à confirmer ». Jamais de fusion d'office. Un profil créé à la main proche
  d'un enseignant déjà connu du SI est aussi proposé, une seule fois.
- **Fichiers déjà reçus** : rattachement existant (noms, réserve) ; nombre par enseignant noté dans l'opération, pour le compte rendu.
  Lecture OCR des seuls dossiers touchés. Une fois la lecture lancée, l'import ne s'annule plus depuis l'historique (règle existante).
- **Extrait incomplet probable** : confirmation si plus de 10 enseignants et plus de 15 % des actifs en sont absents.
- **Schéma inchangé**. Données sensibles : le compte rendu dit « modifié », sans les valeurs.
- **Demandes de fusion** : l'utilisateur a donné son accord permanent (24/12/2026) pour qu'elles soient préparées dès qu'une version
  est vérifiée. La fusion reste son geste.

### D-149 — Jamais de sortie pour un profil absent de l'extrait SI (3.34.1, règle de l'utilisateur du 24/12/2026)
- **Règle** : « jamais faire sortir les profils manquants ». Remplace MASTER_PROMPT § 7.2 sur ce point. Les essais qui vérifiaient
  l'ancienne règle ont été adaptés à cette demande.
- **Effet** : un enseignant absent d'un extrait reste « actif » ; l'absence est notée (`si_change.kind='absent'`), avec un badge et une
  ligne du compte rendu. `si_import.n_exited` compte désormais les absents (schéma inchangé).
- **Statut « sorti »** : n'est plus jamais posé ; il ne reste que sur les profils d'imports antérieurs, à remettre actifs d'un clic
  (opération annulable), jamais d'office.
- **Fusion de doublons (D-041)** : la fiche gardée est celle du dernier extrait, et non plus la seule « active ».
- **Pour écarter quelqu'un** : supprimer le profil, ou le déclarer inactif pour une période.
- **Conservation (D-136)** : inchangée. Un absent du dernier extrait reste proposé à l'échéance (10 ans), un présent jamais.
- **Extrait incomplet probable** : l'avertissement reste, sans confirmation supplémentaire.

### D-150 — Même nom, numéro différent : question avant l'import, réunion groupée (3.34.2, anomalie signalée le 25/12/2026)
- **Constat** : un numéro corrigé dans le SI (CIN, matricule, passeport) créait une seconde fiche ; l'ancienne restait, « absente ». Le cas
  n'était signalé que dans « Doublons probables », au milieu des autres.
- **Avant l'import** : si le nom est identique et que l'ancien profil manque dans l'extrait, « Même personne ? » est demandé, avec les
  numéros masqués et la mention « à 1 ou 2 caractères près ». Toujours pas de fusion d'office (D-041) : deux homonymes existent.
- **Cas déjà importés** : le compte rendu rapproche les « nouveaux » et les « absents » de même nom ; décision groupée, rien de coché
  d'avance, une seule opération annulable. Après réunion, la personne compte comme « profil relié ».

### D-151 — Un numéro porté par plusieurs personnes n'identifie personne (3.34.3, anomalie signalée le 25/12/2026)
- **Constat** : des personnes de noms différents avec le même numéro dans l'extrait étaient ramenées à une seule fiche ; les lignes
  suivantes étaient écartées. Les boutons de « Doublons probables » n'avaient aucun effet sur elles.
- **Règle** : numéro partagé par des noms différents dans le fichier, ou valeur de remplissage (sans chiffre, que des zéros, 1111,
  123456) → ignoré pour reconnaître la personne et pour les exclusions définitives ; c'est le nom qui compte. Il n'est pas gardé
  sur la fiche, mais reste dans la ligne SI conservée et dans les contrôles de cohérence.
- **Numéro d'un profil au nom tout autre** : le profil n'est repris (renommé) que si l'ancien nom n'est pas ailleurs dans le fichier
  et si le nouveau nom n'a pas déjà une fiche. Il est alors signalé « à vérifier ».
- **Même personne sur deux lignes** : ligne ignorée, avec le numéro de la première ; plus de question.
- **Rattrapage** : réimporter le même fichier. Rien n'est corrigé d'office dans les fiches existantes.

### D-152 — Garder sa place dans les listes (3.34.4, demande du 25/12/2026)
- **Une seule règle, au centre** : toute zone redessinée par `fill()` garde le défilement de la page et de ses listes
  (`app/web/js/scrollkeep.js`), au lieu d'une correction liste par liste.
- **Repère** : la première ligne visible, reconnue par son contenu ; disparue, c'est la suivante. Autre filtre : la liste repart du haut.
- **Un geste de l'utilisateur passe toujours avant** ; changer d'onglet repart du haut, sauf au retour d'une fiche.

### D-153 — Fiches en double cherchées en permanence (3.35.0, anomalie signalée le 25/12/2026)
- **Constat** : deux fiches de même nom restaient côte à côte sans être signalées : la recherche (D-150) ne portait que sur les
  « nouveaux » et les « absents » du dernier import.
- **Règle** : l'état des fiches fait foi (`services/duplicates.py`), calculé à la demande, sans table nouvelle. Même nom ; nom très
  proche si l'une manque dans le dernier extrait ou est créée à la main ; même numéro et noms proches.
- **Homonymes** : deux fiches présentes dans le dernier extrait avec des numéros sans rapport sont « à vérifier », jamais cochées par « Tout ».
- **Toujours pas de fusion d'office** (D-041). « Personnes différentes » est mémorisé pour la paire et peut être revu.
- **Relecture** : une fiche réunie reçoit les pièces des deux ; son résultat est recalculé aussitôt (lectures en cache).
- Badge absent des partages et des exports : c'est une information de travail interne.
- **Deux lignes, même numéro, orthographe voisine** : une seule fiche (D-151), et désormais aucun avertissement « non importée ».

### D-154 — Éclairage inégal corrigé avant lecture (3.36.0, accord de l'utilisateur du 26/12/2026)
- **Origine** : essai demandé d'autres moteurs d'OCR. Unlimited OCR (Baidu) écarté : IA générative (exclue par le cahier des
  charges), carte graphique, arabe non garanti. PaddleOCR (PP-OCRv5, processeur seul) essayé hors dépôt sur documents fictifs :
  meilleur sur les photos à l'ombre et les fax, moins bon sur l'arabe net ; ≈ 1,7 fois plus lent, jusqu'à 250 Mo de plus, exige
  numpy. **Non retenu** : l'essentiel de l'écart venait de l'ombre, corrigeable sans nouveau moteur. À rouvrir si des fax ou des
  photos en arabe restent mal lus.
- **Correction** (`reader.even_light`, sans numpy) : fond de la feuille estimé en petit, page divisée par ce fond, zones sombres
  touchant le bord (table) blanchies. Déclenchée seulement si l'éclairage est inégal.
- **Deux lectures, la meilleure gardée** : un bandeau foncé à texte blanc ressemble à une ombre et serait effacé. Coût : le double de
  temps, sur ces pages seulement.
- **Contre-lecture du RIB** : seuil noir / blanc 210 au lieu de 165 sur ces seules pages (encre pâle) : 3 → 12 RIB justes sur 12.
- **Pièces déjà lues** : la confiance de l'OCR ne les trahit pas (page lue à moitié à 95 %) ; l'image est donc regardée en petit
  (≈ 10 à 25 ms), une seule fois, au prochain traitement du dossier (`engine.light_stale`, marque `lightv` dans le cache). Schéma inchangé.
- **Mesure** : niveau « photo_ombre » ajouté au banc (contrôlé sur Windows) : 39 % → 100 %, 6 valeurs fausses → 0 ; autres niveaux
  inchangés. Limite : l'arabe photographié à l'ombre passe de 0 à environ 50 % de mots exacts ; il reste à vérifier à l'œil.

### D-155 — Parcours de campagne et relance de la scolarité (3.37.0, réponses de l'utilisateur du 26/12/2026)
- **Demande** : l'utilisateur relance surtout la scolarité, qui relance les enseignants. La relance directe reste en option.
- **Choix de l'utilisateur** : organisation de l'état au choix et réglable (par département, un fichier par département, A à Z) ;
  aucune coordonnée d'enseignant ; délai de 8 jours, réglable à part (`delai_scolarite`) ; un nouvel état reprend tout ce qui manque.
- **Aucun changement de schéma** : une ligne `relance` par enseignant cité, canal `scolarite`, `comment` = « n° | année | périmètre ».
  Le cycle de D-134 s'applique tel quel (réception, lecture en priorité, partielle, retard, sans réponse, validation).
- **Numéro** « ES-AAAA-NNN » : le compteur avance hors du journal ; le n° d'un état annulé n'est jamais repris, car il a pu circuler.
  Un état est reproduit depuis ses lignes : même contenu, quels que soient le format et l'organisation demandés ensuite.
- **Rang par destinataire** : une première lettre à un enseignant signalé seulement à la scolarité n'est pas « relance n° 2 ».
  Le seuil « sans réponse » compte, lui, toutes les relances du cycle.
- **Dossier sans aucun fichier** : le moteur note « AUCUN FICHIER » sans détailler les pièces, et le dossier manquait donc aux
  relances. Toutes les pièces sont maintenant demandées, l'autorisation selon le verdict habituel. Règles du moteur inchangées.
- **Pièces reçues non lues** : dossier écarté de l'état et compté à part (réclamer une pièce déjà arrivée serait une erreur).
- **Parcours** (`services/campaign.py`) : six étapes comptées à l'instant, rien n'est enregistré. Son choix de période est celui du
  filtre global : la liste ouverte contient les dossiers comptés. Nouvel indicateur « À vérifier puis valider » (`a_verifier`) :
  dossier lu à qui rien ne manque, pas encore validé, ou à revalider.
- **PDF : lignes perdues au changement de page** (défaut trouvé en testant l'état) : MuPDF 1.26 pose parfois deux pages de contenu
  l'une sous l'autre quand les lignes d'un tableau ont des hauteurs différentes ; la seconde sort de la feuille, sans erreur. Le
  débordement est détecté et la page reposée un peu moins haute (`pdf.place_page`, tous les PDF). Essais fictifs : environ la moitié
  des documents touchés avant, 0 sur 3 058 après ; état de paiement (lignes courtes) : 0 sur 120 avant comme après.

### D-156 — Lecture plus rapide et temps restant plus juste (3.38.0, accord de l'utilisateur du 26/12/2026)
- **Mesure d'abord** (corpus fictif) : une page demande 1,6 à 2,6 s, dont environ la moitié dans Tesseract. Le rendu d'une page de PDF
  passait par un fichier PNG écrit puis relu (≈ 0,2 s) : supprimé (`reader._page_image`). Image identique au point près ; lectures
  identiques à l'octet près sur 24 documents (9 niveaux de qualité). Gain de temps processeur : ≈ 10 % sur un scan, non net sur une photo.
- **Lectures en parallèle conseillées** (`ocr_speed.advised_workers`) : jamais moins qu'avant ; au-delà de 4 cœurs, cœurs − 2, 8 au plus,
  environ 1 Go de mémoire par lecture (0,9 Go mesuré) après 4 Go gardés pour le PC. Le gain au-delà de 4 lectures n'a pas pu
  être mesuré ici (machine d'essai à 4 cœurs). Un nombre choisi par l'utilisateur n'est jamais remplacé.
- **Réglage appliqué à chaud** : les lectures en cours se terminent, puis la réserve de processus est reconstruite.
- **Temps restant** (`ocr_speed.Speed`) : durée moyenne des fichiers comparables (type, taille à un facteur 4 près) de CE traitement,
  divisée par le parallélisme observé. Pauses exclues ; un trou de plus de 30 s (veille) compte pour 30 s. Rien n'est enregistré.
- **Fichiers à lire** : recomptés au démarrage du traitement, un contenu partagé par deux dossiers compte une fois.
- **Écarté** : lire les cartes d'abord à l'endroit quand l'orientation détectée est douteuse. Gain estimé sous 10 %, mais cela
  toucherait aux règles de lecture.

### D-157 — Pas de mise en veille pendant une lecture (3.39.0, accord de l'utilisateur du 26/12/2026)
- **Moyen** : `SetThreadExecutionState` (veille du système seulement, l'écran peut s'éteindre), demandée par le fil de la file. Aucun
  réglage de Windows modifié ; la demande disparaît avec le fil, même après un arrêt brutal. Vaut aussi pour la lecture de fond (réserve).
- **Sur batterie** : jamais, et la demande est retirée si le PC est débranché (vérifié toutes les 20 s). En pause : retirée.
- **Réglage** `ocr_sans_veille`, oui par défaut. Schéma inchangé. Limite : la fermeture du capot et la veille demandée à la main
  restent décidées par Windows.

### D-158 — Scans de mauvaise qualité relus après nettoyage (3.40.0, demande de l'utilisateur du 28/12/2026)
- **Demande** : « améliorer drastiquement » la lecture des fichiers de mauvaise qualité restés illisibles ou mal lus, en
  trois étapes : nettoyer l'image avant la lecture, relire quand la confiance est basse, essayer un moteur plus fort.
- **Déjà en place avant la 3.40** : rendu 300 dpi et agrandissement des petites images (`_prepare`), redressement (D-115),
  éclairage inégal (D-154), quatre orientations, modèles `tessdata_best` pour fra/ara. Le banc courant était à 100 % : il ne
  mesurait plus rien. **7 niveaux très abîmés ajoutés** (`corpus.NIVEAUX_DIFFICILES`, `mesurer.py --difficiles`) : flou fort,
  25 % de la définition, encre pâle, copie sale, fax, photocopie de photocopie, photo envoyée par messagerie ; plus la part
  des **mots lus** et la durée par pièce. Le banc courant garde ses seuils ; le difficile a les siens, calés sur la mesure
  Windows de la 3.40 (87 % juste, 5 faux au plus) pour qu'un recul se voie.
- **Essai de 9 nettoyages** (hors dépôt, 56 pièces, part des mots lus) : le filtre médian gagne sur le fax (88 → 99 %), le
  renforcement des contours sur le flou fort (52 → 62 %) ; la binarisation adaptative, l'agrandissement × 2 et
  l'épaississement font perdre beaucoup ailleurs (copie sale : 99 → 0 à 10 %). **Retenus** : `_debruite` (médian 3 × 3,
  contraste, contours) et `_net` (contraste, contours), essayés seulement si la confiance de la page est < 80
  (`QUAL_CONF`), gardés seulement s'ils donnent au moins 5 % de texte sûr en plus (`QUAL_GAIN`). Seuil 85 essayé : même
  gain, deux fois plus de pages relues inutilement (cartes d'identité nettes à 82–85).
- **Garde-fou des nombres** (`_confirm_numbers`) : sur le flou fort, les deux nettoyages lisaient ensemble une date fausse
  avec assurance (« 06/11/2023 » pour « 08/11/2025 ») ; sans garde-fou, 4 valeurs fausses nouvelles. Un nombre de moins de
  10 chiffres de la lecture nettoyée doit être lu de même **au même endroit** (boîtes qui se recouvrent) dans la lecture
  brute, ou par deux relectures de son seul mot sur l'image non nettoyée (`ocr_digits`, 12 mots au plus par page) ; sinon
  ses chiffres deviennent « ? » : la valeur manque et la case est à vérifier. Une première version acceptait le nombre
  s'il figurait n'importe où dans la lecture brute : sur Windows, un « 10 » parasite confirmait une heure fausse. Le RIB (24 chiffres) garde sa propre clé. Plafonner la confiance de la page ne suffisait pas :
  les valeurs de l'autorisation ne dépendent pas de cette confiance (règle inchangée).
- **Erreur trouvée** : `reader._ink_mask` (encre bleue des zones manuscrites) était redéfinie plus bas par la fonction des
  signatures du même nom ; `ocr_digits` levait une erreur sur toute image en couleur et `extract_zones` rendait des zones
  vides (erreur avalée). Renommée `_pen_mask` ; test ajouté. Les zones manuscrites en couleur sont de nouveau lues.
- **Moteur plus fort** : `tessdata_best` déjà utilisé pour fra/ara. PaddleOCR déjà écarté (D-154). Revu sur les niveaux
  difficiles avec RapidOCR (modèles PP-OCR, onnxruntime, hors dépôt) : 23 % des mots sur le flou fort, 72 % sur le fax
  (Tesseract 3.40 : 67 % et 95 %), environ 220 Mo de plus (onnxruntime, opencv, numpy, qui plante sous Wine). Ses modèles
  par défaut ne lisent pas les accents, ce qui le pénalise ; même avec un modèle latin, le coût en taille et numpy reste.
  **Non retenu.**
- **Pièces déjà lues** (`engine.qual_stale`, marque `qualv`) : une page de confiance < 80 lue avant la 3.40 est relue une
  fois au prochain traitement ; les autres sont marquées à jour sans rouvrir la pièce. Schéma inchangé.
- **Mesure sur Windows** (contrôle Windows, avant / après sur le même commit) : niveaux difficiles 86,7 % → 88,6 % juste,
  prudents 71 → 67, valeurs fausses 13 → 5, mots lus 87,6 % → 89,0 % ; flou fort 51,1 → 60,0 % juste et 6 fausses → 0 ;
  fax 87,8 → 91,1 % et 4 fausses → 2 (heures par semaine, déjà fausses avant : Tesseract sous Windows lit mal ces chiffres de
  fax). Durée 2,56 → 4,26 s par pièce très abîmée. Banc courant : 100 % juste, 0 faux.
- **Mesure sous Linux** (4 processus) : difficiles 87,9 % → 89,4 % juste, prudents 69 → 65, fausses 7 → 2 (les 2 restantes
  existaient déjà, photocopie), mots lus 88,1 % → 89,9 % ; fax 88,9 → 95,6 %. Banc courant identique ; 1,55 → 1,72 s par
  pièce (cartes d'identité relues), 2,03 → 3,11 s par pièce très abîmée. Taille du paquet inchangée.
- **Limites** : le flou très fort reste mal lu (moins de 70 % des mots) ; l'arabe n'est pas dans le corpus fictif (rendu sans
  mise en forme des lettres) : le gain sur l'arabe abîmé n'est pas mesuré. Seule une relecture des vraies pièces ratées, sur le
  PC de l'utilisateur, avant et après la mise à jour, mesure le vrai gain.

### D-159 — Relecture des lectures faibles sans pièce sur ce PC (3.40.1, anomalie signalée par l'utilisateur le 29/12/2026)
- **Constat** : après la 3.40.0, le journal des erreurs citait de nombreux enseignants « Fichier(s) non lu(s) : X.pdf, X.pdf ».
  Cause trouvée dans le code : `fresh_pages` rendait la pièce « à relire » dès qu'une page de confiance < 80 avait été lue
  avant la 3.40 (`engine.qual_stale`), sans vérifier que la pièce était lisible sur ce PC. Pièce absente ou abîmée (D-145)
  ou effacée (D-136) : « pièce introuvable dans les données », fichier non lu, valeurs retirées du dossier. Avant la 3.40,
  la lecture en cache était gardée. Reproduit par un test (échoue sur la 3.40.0, passe sur la 3.40.1).
- **Correction** : comme pour l'éclairage (D-154), la pièce est d'abord ouverte ; si elle ne peut pas l'être, la lecture
  existante est gardée, sans marque `qualv`, pour être relue quand la pièce reviendra.
- **Nom en double** : le message listait chaque document ; un même fichier rattaché deux fois au même enseignant (deux
  imports, deux dossiers) apparaissait deux fois, sans raison. Le journal donne maintenant chaque nom une fois, « × n » et la
  raison (`ocr_queue.unread_summary`). Schéma inchangé.
- **À confirmer chez l'utilisateur** : la raison exacte affichée sur la fiche d'un enseignant cité (notes « fichier non lu »).
- **Pièces en double** (accord de l'utilisateur du 29/12/2026) : `bundles.teacher_documents` ne garde qu'un exemplaire par
  empreinte (rattaché à la main, sinon le plus ancien) ; ce choix se fait à la lecture des rattachements, sans rien écrire :
  il vaut aussi pour les dossiers déjà importés, et `copies=True` rend tous les exemplaires. Une pièce retirée l'est avec ses
  exemplaires automatiques (sinon l'autre copie reprenait sa place). Même nom, contenus différents : les deux restent, et la
  ligne du journal de la lecture le dit (`bundles.same_name_versions`). Choisi plutôt qu'un filtre à l'import, qui
  n'aurait pas traité les doublons déjà rattachés et aurait supprimé des lignes.

### D-160 — Une seule sauvegarde automatique, écrite d'un coup (3.40.2, demande de l'utilisateur du 29/12/2026)
- **Constat** : disque plein. Rétention D-092 : 48 dernières + 1 par heure (24 h), par jour (30 j), par semaine (6 mois),
  soit jusqu'à environ 120 copies complètes (70 à 90 Mo chacune chez l'utilisateur). Les copies d'étape à numéro
  (« avant-maj-3.40.1 », « avant-cloture-2025-2026 ») n'étaient pas reconnues par `_NAME` : ni listées, ni jamais effacées.
  Dossier des sauvegardes dans OneDrive : à chaque essai (toutes les 3 minutes) l'écriture était coupée et laissait un
  « .cdb.tmp » (jusqu'à 60 Mo) et son « -journal », jamais effacés (seul le .tmp du même nom l'était).
- **Demande** : « que chaque sauvegarde automatique écrase l'ancienne ». Règle (`retention_keep`) : la plus récente
  sauvegarde ordinaire bonne, la plus récente défectueuse (marquée, D-145), la plus récente de chaque famille d'étape
  (avant mise à jour, avant restauration, avant clôture, manuelle) de moins de 183 jours (D-136). « remplacement » compte
  comme ordinaire. Tests de rétention D-092 réécrits selon cette demande.
- **Écriture** (`_backup_to`) : dans un dossier hors du dossier local de l'application, la base est copiée d'abord dans
  `%LOCALAPPDATA%\ControleDossiers\sauvegarde_en_cours`, puis posée en « .part » et renommée (6 essais si le fichier est
  tenu). La nouvelle est complète avant que l'ancienne soit effacée ; en cas d'échec, rien ne reste. Dossier local : même
  écriture qu'avant, nettoyée en cas d'échec.
- **Ménage** : au démarrage (`BackupRunner.cleanup`, donc juste après la mise à jour) et après chaque sauvegarde ; les restes
  d'écritures coupées de plus d'une heure sont effacés. Avertissement dans Paramètres si le dossier semble synchronisé.
- **Conséquence acceptée** : un seul point de retour automatique. Guide régénéré (section 15) à partir des captures
  fictives déjà intégrées au guide précédent (aucune autre page changée).

### D-161 — Arrêt quand plus aucun onglet n'est ouvert (3.40.2, anomalie signalée par l'utilisateur le 29/12/2026)
- **Constat** : l'application est un serveur local (pythonw) affiché dans le navigateur. Fermer l'onglet ne l'arrêtait pas
  (choix d'origine : une lecture OCR continue sans onglet) ; seul « Quitter l'application » l'arrêtait. L'utilisateur
  devait tuer « Python » dans le Gestionnaire des tâches. Même après « Quitter », une lecture en cours retenait le programme
  (`ProcessPoolExecutor.shutdown(wait=False)` laisse finir la lecture en cours) et un contrôle des pièces pouvait le
  retenir jusqu'à 5 minutes.
- **Signe de vie** : l'interface appelle `GET /api/system/alive` toutes les 20 s (route publique, sans effet hors l'heure
  du dernier signe). Un onglet en arrière-plan en envoie au moins un par minute (navigateurs) : délai d'arrêt 180 s, ce qui
  couvre aussi un rechargement ou une mise à jour (la page reste ouverte).
- **Arrêt** (`runner.watch_tabs`) : sans signe depuis 180 s, même arrêt que « Quitter » (`api.auth._stop`), sauf pendant une
  lecture OCR en cours ou un déplacement des données : attente de leur fin. Jamais d'arrêt si aucun onglet ne s'est jamais
  manifesté (lancement sans navigateur, tests).
- **Arrêt propre** : la sauvegarde en cours d'écriture se termine (2 min au plus), la vérification est interrompue
  (5 s au plus), les processus de lecture sont arrêtés (lecture reprise au prochain lancement, comme annoncé par « Quitter »).

### D-162 — Fiche d'une dentiste vacataire : N° CIN, rang du signataire, espaces « ( », statut Privé (3.40.3, anomalies et règles de l'utilisateur du 30/12/2026)
- **Constat** (fiche réelle, données non reprises ici) : N° CIN « Oui » malgré un recto net ; grade « Professeur de
  l'enseignement supérieur - médecin dentiste » proposé sans pièce ; diplômes « Doctorat(en(Médecine( » ; Privé vide alors que
  l'attestation de l'Ordre dit « à titre privé » et que la déclaration sur l'honneur est reconnue.
- **N° CIN** (`reader._add_card`, `CARD_VERSION`) : la lecture PSM AUTO découpe la carte en blocs et laisse le coin du n° (et
  des dates). Page qui ressemble à une carte (recto « carte nationale », verso « valable jusqu'au », « état civil ») sans n° :
  lecture « texte épars » (PSM 11, fra puis eng) ; le n° trouvé est ajouté au texte. `extract.cin_from_front` accepte un n°
  de 2 lettres + 6 caractères dont au moins 4 chiffres et corrige O/S/B/I/Z → 0/5/8/1/2.
- **Règle du n° CIN changée** (règle de l'utilisateur du 30/12/2026, remplace celle de la 3.11 « n° écrit seulement s'il
  est certain, sinon Oui ») : une seule lecture de la carte (page classée CIN) suffit, car des dossiers n'ont que le recto ou
  le verso. Sûr : chiffre de contrôle ou même n° sur deux pages (la carte récente n'a pas de MRZ mais imprime le n° au verso).
  Une lecture : n° écrit (n° imprimé de préférence à une zone MRZ non vérifiée). Lectures discordantes, ou n° imprimé
  différent de la zone MRZ telle que lue : à vérifier. Un n° lu seulement dans une autre pièce (manuscrit) : inchangé.
  Le test `test_cin_numeros_differents_ou_convertis_reste_oui` devient `…_a_verifier`, avec cet accord écrit.
  Fichiers en cache : relus une fois si une page de carte n'a pas de n° (`engine._needs_sig`).
- **Rang du signataire** (`grades._signer_rank`) : rang écrit après « soussigné » ou « Le Président / Le Doyen… » et avant
  « atteste / certifie / déclare » = rang du signataire, ignoré. Rang après le verbe : celui de la personne (inchangé).
  Engagement et CV (`OWN`) : « Je soussigné » désigne la personne, rang compté.
- **Espaces** (`extract.fix_spaces`, appliqué à l'analyse) : un signe parmi ()[]{}|_~^ qui colle les mots (≥ 6 fois, plus
  de deux fois plus que les vraies espaces, parenthèse rarement refermée) redevient une espace. Un texte normal n'est pas touché.
- **Privé** (`engine._prive_indices`) : attestation de l'Ordre « à titre privé » → Privé, l'emporte sur un indice public
  (statut à vérifier, note au dossier) ; déclaration de non-appartenance à un établissement public → Privé quand aucun indice
  public. Les deux ensemble : sûr. Pas par `PRIVE_KW` : la déclaration est adressée à « l'Université Privée de Marrakech »,
  mot-clé qui aurait rendu Privé tout signataire. Le contrôle du grade ne dépend pas du statut (professeur passé au privé).
- **Sauvegarde automatique** (question de l'utilisateur du 30/12/2026 : plus de copie depuis 36 min) : comportement voulu,
  copie seulement si `db.changes > 0`. Correction au passage : `make_auto` remettait le compteur à zéro après la copie, en
  perdant les modifications faites pendant son écriture ; il garde maintenant celles-là.

### D-163 — Sigle « PES » : capitales seulement, jamais sur une page « Autre » (3.40.4, anomalie signalée le 30/12/2026)
- **Constat** (fiche réelle, données non reprises ici) : grade « Professeur de l'enseignement supérieur - médecin dentiste »
  toujours proposé après la 3.40.3 ; observations du moteur : « PES (Autre) ». La page « Autre » est une carte d'immatriculation
  CNSS (impression décalée, tampon et signature) : le motif `\bp\.?e\.?s\.?\b`, appliqué au texte mis en minuscules, prenait
  trois lettres de bruit pour le sigle.
- **Règle** (`grades._acronym`) : le sigle est cherché dans le texte d'origine, en capitales (« PES », « P.E.S. »), et ignoré
  sur une page « Autre ». Le titre en toutes lettres (« Professeur de l'enseignement supérieur », arabe compris) est inchangé.
- **Écarté** : un type de pièce « Carte CNSS » (colonnes, référentiels et écrans à revoir) ; la page reste « Autre ».

### D-164 — Chèque barré ou annulé accepté comme pièce RIB (3.41.0, demande de l'utilisateur du 30/12/2026)
- **Constat** (fiche réelle, données non reprises ici) : chèque fourni à la place du RIB, page classée « Autre », « RIB
  illisible » à 0 %. Le RIB n'est imprimé en clair nulle part : il est dans la ligne CMC-7 du bas (n° de chèque, code banque,
  code ville, n° de compte, clé) ; le « Numéro de compte » imprimé n'en donne qu'une partie (sans code ville ni clé).
- **Classement** (`extract.classify`, règle dans le code comme D-143) : « payez contre ce chèque », « chèque série » ou leur
  équivalent arabe → RIB.
- **Lecture** (`reader._add_cheque`, `CHEQUE_VERSION`) : bande sous la dernière ligne repère (« chèque série », « la signature
  ne doit pas… ») relue en chiffres seulement (eng, PSM 7 et 6, ×2 et ×3, adoucie ou non, seuillée ou non) → `cmc7`.
- **Validation** (`rib.cheque_candidates`) : fenêtre de 24 chiffres consécutifs, clé exacte, code banque connu **et** du groupe
  de la banque écrite sur le chèque ; sans banque lisible, le n° de compte imprimé doit être contenu dans le RIB (une suite à
  clé exacte peut naître du hasard parmi des dizaines de fenêtres). N° de compte imprimé contenu dans le RIB = seconde lecture
  indépendante (100 % si titulaire retrouvé), sinon 70 %. Ligne illisible : note dédiée, valeur « RIB illisible ».
- **Banque** : code 022 = « Saham Bank (ex-Société Générale Maroc) » (liste Bank Al-Maghrib vérifiée en nov. 2026), recoupé
  avec « Société Générale » écrit sur le chèque (même groupe).

### D-165 — Rang du CV seul non justifié ; mots distincts pour le rattachement ; boutons sur les doublons (3.41.1, 30/12/2026)
- **Règle de l'utilisateur** (30/12/2026) : « le grade sur le CV doit être appuyé par un justificatif, sinon il n'est pas
  justifié ». `grades.detect_facts` : un rang (PES, agrégé, habilité, assistant…) dont toutes les sources sont le CV
  (`SELF_DECLARED`) est retiré des faits et cité dans la note (« lu seulement sur le CV… non retenu »). Toute autre pièce
  lue (autorisation, attestation de travail, de l'Ordre, engagement, diplôme, autre) le justifie. Le grade « lu » affiché
  pour information reste celui du CV.
- **Rattachement** (`engine._distinct`, appelé par `match_files`) : chaque mot du nom et du prénom doit retrouver un mot
  différent du nom de fichier. Constat : un profil « Yassine Yassine » (même mot en nom et en prénom ; venu de l'extrait
  SI ou d'une saisie, origine non vérifiée) était rattaché aux fichiers d'un autre « Yassine ». Rattachement
  « possible » inchangé. Rattachements recalculés une fois au démarrage (`authorizations`, réglage `rattachements_mot_distinct`).
- **Boutons** : `bundles.confirm_link` et `profiles.move_document` acceptent un exemplaire écarté comme doublon (copies=True,
  D-159) ; avant, « Cette pièce n'est plus rattachée à ce dossier ».


### D-166 — « أستاذ محاضر » = professeur assistant ; sigle PES isolé sans effet sur une page qui écrit le rang (3.41.2, 31/12/2026)
- **Règle de l'utilisateur (31/12/2026)** : « أستاذ محاضر » (maître de conférences) correspond à professeur assistant, et non à
  professeur de l'enseignement supérieur. Ajouté au fait `PA` (`grades.FACTS`) et à la lecture du grade (`extract.grade_in`,
  `AR_GRADES`), en arabe et en français (« maître de conférences »). « Maître de conférences agrégé » reste agrégé.
- **Sigle PES** : sur une page qui écrit en toutes lettres un rang agrégé, habilité ou assistant, un « PES » isolé (bruit de
  lecture d'une écriture manuscrite) ne compte plus. Origine exacte du « PES » sur la fiche signalée non vérifiée (texte
  OCR de l'utilisateur non consulté).
- **Grade le plus élevé** (règle de l'utilisateur du 31/12/2026) : parmi les rangs justifiés par les pièces, le plus élevé
  l'emporte (`RANK_ORDER`, déjà en place) ; tests ajoutés sur plusieurs pièces. Le rang lu seulement sur le CV reste exclu (D-165).

### D-167 — La spécialité d'un diplôme de spécialité tranche la filière du grade (3.41.3, 31/12/2026)
- **Anomalie signalée** : spécialité Ophtalmologie (diplôme de spécialité médicale), grade proposé « … - médecin dentiste ».
  La profession venait du décompte des mots « dentiste / médecine dentaire » (le CV en citait, le diplôme de spécialité
  médicale ne contient pas le mot « médecin »), et à égalité dentiste l'emporte.
- **Règle** : si une pièce justificative (`SPEC_PROOF` : diplôme, autorisation, attestation de travail, attestation de l'Ordre)
  cite un diplôme de spécialité et une spécialité précise, le groupe de cette spécialité (`config.SPEC_GROUP`, médecin par
  défaut) fixe la filière médecin / dentiste / pharmacien. « Chirurgie (autre) » ne tranche pas. L'établissement émetteur
  garde la priorité qu'il avait (hors santé, faculté de médecine dentaire ou de pharmacie quand la filière est inconnue).
- Origine du niveau PES proposé sur la fiche signalée non vérifiée (texte OCR de l'utilisateur non consulté).

### D-168 — Refonte du contrôle du grade (3.42.0, validée par l'utilisateur le 31/12/2026)
- **Liste fermée** (`grades.PROPOSABLE`) : seuls les rangs PES, AGR, HAB, PA (lignes de la table correspondantes) peuvent
  être proposés. Les lignes de niveau 2 et 3 (santé publique, diplômes, métiers) confirment encore un grade SI identique,
  mais ne sont jamais proposées. Sans proposition : « Non justifié – à vérifier » (état NJ).
- **Sources du rang** : le diplôme ne donne jamais un rang (le rang écrit sur un diplôme est celui du doyen) ; le CV seul
  reste exclu (D-165). Le grade le plus élevé parmi les pièces retenues l'emporte (déjà le cas, règle confirmée D-166).
- **Lecture** : `PES` accepte « enseignement super / sup » tronqué ; « (MED) / (PHARM) / (DENT) » comptent pour la filière.
- **Écarts** : indicateur `grade_ecarts` (non conformes + non justifiés) et modèle d'export « Écarts de grade » ajouté une
  fois (réglage `export_template_ecarts_grade`), aussi sur une base existante.
- **Tests modifiés avec cet accord** : infirmière doctorante, grade SI PES ou Doctorat → « Non justifié – à vérifier » au lieu
  d'une proposition « Infirmier » ; instantané de référence régénéré (libellé « Non justifié – à vérifier » seulement) ;
  liste des modèles d'export d'origine (+ « Écarts de grade »).
