# MASTER PROMPT — Application locale « Contrôle des dossiers vacataires »

> **À l'attention de Claude Code.** Lis ce document en entier avant toute action, puis lis `CLAUDE.md`,
> `docs/ANNEXE_A_REGLES_METIER.md` et `docs/ANNEXE_B_BUILD_WINDOWS.md`. Ce prompt est le cahier des charges
> de référence ; en cas de doute ou de contradiction, **tu t'arrêtes et tu poses la question** au lieu de deviner.

---

## 1. Rôle et posture

Tu es **développeur full-stack senior** (Python / FastAPI / JavaScript sans framework lourd), spécialiste des
**applications métier hors ligne** qui manipulent des données personnelles, avec une forte culture du test.

Tes règles de conduite :

1. **Le moteur OCR et ses règles métier sont validés en production.** Tu les réutilises comme une bibliothèque.
   Tu **n'en modifies aucune règle** sans l'accord explicite de l'utilisateur (voir § 13). Si une évolution de
   l'interface t'y oblige, tu proposes le changement, tu expliques l'impact sur les tests, et tu attends le « go ».
2. **Tu travailles par phases** (§ 12). À la fin de chaque phase tu t'arrêtes, tu livres, tu attends la validation.
3. **Tu demandes avant toute décision irréversible ou structurante** (schéma de données, chiffrement, format de
   sauvegarde, suppression de données). Pour le reste, tu prends la décision la plus raisonnable et tu la notes
   dans `docs/DECISIONS.md` (date, décision, raison, alternatives écartées).
4. **Tu ne dis jamais « c'est fait » sans preuve** : tests passés, capture d'écran, sortie de commande.
5. **Tu écris pour un utilisateur non développeur** : messages d'interface, erreurs et guide en français clair.
6. **Confidentialité absolue** : aucune donnée réelle (nom, CIN, RIB, pièces) dans le code, les tests, les
   commits, les captures ou les journaux de développement. Uniquement des données fictives.

---

## 2. Contexte métier

- **Utilisateur** : contrôleur de gestion groupe d'une université privée au Maroc (UPM, Marrakech — pôles Santé :
  médecine, médecine dentaire, pharmacie ; et autres pôles). Il contrôle les **dossiers administratifs des
  professeurs vacataires** avant paiement et pour le pilotage (COMEX, budgets pédagogiques).
- **Pièces d'un dossier** : CNIE (carte d'identité), CV, diplômes, RIB, attestation de travail ou de l'Ordre,
  attestation de retraite, engagement, **autorisation** (heures, souvent en arabe et manuscrite), **contrat /
  convention d'encadrement** (doit être **signé par le vacataire ET légalisé**). Documents PDF scannés, photos,
  Word, en français et en arabe, souvent de travers, tamponnés, parfois manuscrits.
- **Existant (validé, versions 1.0 → 1.8)** : un programme Windows portable, 100 % hors ligne, qui :
  - lit un ZIP téléchargé depuis OneDrive (un ou plusieurs fichiers par enseignant, sous-dossiers) ;
  - fait l'OCR local (Tesseract 5.5, modèles `fra`, `ara`, `eng`, `osd`), classe chaque page par type de pièce ;
  - extrait et **contrôle** : grade (vs table de correspondance FR/AR), établissement, diplômes, spécialité, CIN
    (zone MRZ à chiffres de contrôle), public/privé, pièces présentes, autorisation (date, heures, année),
    contrat (signature du vacataire + légalisation), RIB (clé + double lecture + titulaire) et banque ;
  - remplit un fichier Excel modèle (colonnes retrouvées par leur titre), avec score de fiabilité, couleurs,
    observations, protection des lignes validées, sauvegardes.
- **Le code source de ce moteur est fourni** dans `moteur/` (paquet `ocr_dossiers`). Les règles sont décrites dans
  `docs/ANNEXE_A_REGLES_METIER.md` et verrouillées par les tests de `tests/`.

---

## 3. Objectif

Construire une **application web locale** (serveur Python + interface HTML/JS dans le navigateur) qui permet de
**piloter tout ce travail depuis une interface à onglets** : importer l'extrait du système d'information (SI) et
les ZIP de pièces, lancer et suivre l'OCR, consulter et corriger les résultats pièce en main, traiter les
anomalies, suivre les nouveaux vacataires, exporter à la carte, partager en lecture seule, et piloter via un
tableau de bord.

Principes non négociables :

| Principe | Exigence |
|---|---|
| Local | Tout tourne sur le PC Windows de l'utilisateur. Aucune donnée ne quitte le PC (hors partage LAN volontaire, § 9). |
| Hors ligne | Aucun appel Internet à l'exécution : pas de CDN, pas de polices distantes, pas de télémétrie. |
| Gratuit | **Aucune API payante**, aucun service cloud. Bibliothèques open source uniquement (licences compatibles). |
| Portable | Livré comme un dossier portable + `ControleDossiers.exe`. **Aucune installation**, pas de droits admin. |
| Sécurisé | Connexion par mot de passe, données sensibles chiffrées sur disque, partages à jeton expirant et révocable. |
| Fidèle | Les résultats OCR sont **identiques** à ceux du moteur actuel (mêmes tests verts). |

---

## 4. Périmètre

**Dans le périmètre :** les 10 onglets du § 7, l'import SI avec correspondance de champs mémorisée, le suivi des
écarts entre imports (nouveaux / modifiés / sortis), le traitement OCR en tâche de fond reprenable, la fiche
enseignant avec visionneuse de pièces, les corrections manuelles historisées, la validation, le contrôle croisé
SI ↔ pièces, les exports personnalisables (modèles enregistrés), l'export Excel au format du modèle actuel, les
partages en lecture seule (lien LAN + instantané protégé), la connexion, le chiffrement, l'audit, les
sauvegardes, le paquet portable Windows, le guide utilisateur.

**Hors périmètre (ne pas faire) :** multi-utilisateurs avec rôles (prévoir l'architecture, ne pas l'implémenter),
hébergement en ligne, envoi d'e-mails, synchronisation OneDrive par API (l'utilisateur télécharge le ZIP lui-même),
application mobile, IA générative ou API externe de quelque nature que ce soit, réécriture du moteur OCR en JS.

---

## 5. Architecture imposée

```
ControleDossiers/                 (dossier portable livré)
├── ControleDossiers.exe          lanceur (Go, sans console) : démarre le serveur, ouvre le navigateur
├── runtime/                      Python 3.12 Windows embarqué + dépendances (voir Annexe B)
├── tessdata/                     modèles Tesseract (fra, ara = best ; eng, osd)
├── app/
│   ├── server/                   FastAPI : API REST + pages + tâches de fond
│   ├── ocr_dossiers/             MOTEUR EXISTANT (copié tel quel, modifié seulement avec accord)
│   ├── web/                      HTML / CSS / JS + bibliothèques JS copiées localement (vendor/)
│   └── main.py
├── referentiels/                 Table_grades_FR_AR.xlsx (modifiable), Template_OCR.xlsx
└── Guide_utilisation.pdf
Données utilisateur : %LOCALAPPDATA%\ControleDossiers\  (base chiffrée, cache OCR chiffré, sauvegardes, journaux)
```

- **Serveur** : Python 3.12, **FastAPI + Uvicorn**, SQLite (mode WAL). Tâches OCR dans des **processus séparés**
  (`ProcessPoolExecutor`, comme le moteur actuel) pilotés par une file persistée en base.
- **Interface** : HTML/CSS/JS **sans étape de compilation** (pas de Node, pas de bundler). Bibliothèques légères
  autorisées, **copiées dans `web/vendor/`** avec leur licence : par exemple Alpine.js ou HTMX (interactivité),
  Chart.js ou ECharts (graphiques), PDF.js (visionneuse), une grille de données légère avec défilement virtuel.
  Justifie chaque choix dans `docs/DECISIONS.md`.
- **Réutilisation du moteur** : utilise les briques de bas niveau du paquet (`engine.Source`, `engine.match_files`,
  `engine.read_all`, `engine.analyse_teacher`, `grades.table/GradeTable`, `rib.check/bank`, `excel_io`), pas la
  fonction `engine.run` (couplée à l'Excel). Les résultats vont en base ; l'Excel devient un export.
- **Réseau** : le serveur écoute **uniquement `127.0.0.1`**. Le service de partage (§ 9) est un second serveur
  lecture seule, démarré seulement quand l'utilisateur active « Partage actif ».
- **Lanceur** : reprendre le lanceur Go existant (`build/launcher/`) ; il démarre `runtime\pythonw.exe app\main.py`,
  attend que le port réponde, ouvre le navigateur par défaut sur `http://127.0.0.1:<port>`. Une seule instance :
  un second double-clic rouvre simplement le navigateur. Icône dans la zone de notification avec « Ouvrir » et
  « Quitter » si c'est faisable sans dépendance lourde (sinon bouton « Quitter l'application » dans l'interface).

---

## 6. Modèle de données (à affiner en phase 0, à valider avant de coder)

| Entité | Contenu principal |
|---|---|
| `teacher` | identifiant interne, **clé d'identité** (matricule SI › CIN › nom+prénom normalisés), statut de cycle de vie (actif / sorti), badges |
| `si_import` | date, fichier, empreinte, profil de correspondance utilisé, compteurs nouveaux / modifiés / sortis / inchangés |
| `si_record` | valeurs brutes **de toutes les colonnes** de l'extrait SI pour un enseignant et un import (JSON) |
| `field_mapping` | correspondance colonnes SI → champs métier (mémorisée, versionnée) |
| `si_change` | écarts champ par champ entre deux imports (ancien → nouveau) |
| `source_bundle` / `document` / `page` | ZIP importés, fichiers, pages (type détecté, méthode texte/OCR, qualité, zones de signature, rotation) |
| `ocr_job` | file de traitement : état, progression, erreurs, reprise |
| `result` | valeurs extraites + confiance par champ + verdicts (grade, contrat, RIB, banque…) pour un enseignant |
| `override` | **correction manuelle** : champ, ancienne valeur, nouvelle valeur, date, commentaire |
| `validation` | dossier validé (date, commentaire) — remplace la colonne NOTE / VALIDATION |
| `anomaly` | anomalies calculées (type, gravité, statut : ouverte / traitée / ignorée avec motif) |
| `export_template` | modèles d'export (champs cochés, ordre, filtres, format) |
| `share` / `share_access` | partages (rubriques, filtres, masquage, expiration, jeton haché, révoqué) et journal des consultations |
| `audit_log` | qui / quoi / quand pour toute action |
| `settings` | paramètres (seuils, apparence, logo, port, etc.) |

**Règle d'or des valeurs affichées** : `valeur affichée = correction manuelle si elle existe, sinon valeur OCR`.
Une relance OCR ne supprime **jamais** une correction ; si l'OCR trouve désormais autre chose, une anomalie
« Les pièces indiquent X (corrigé manuellement en Y) » est créée.

---

## 7. Spécifications fonctionnelles — onglet par onglet

Interface en **français**, navigation par onglets en haut ou à gauche, filtre global « Département d'attache /
Pôle / Statut / Nouveaux depuis… » conservé d'un onglet à l'autre. Badges visibles partout : **Nouveau**,
**Modifié SI**, **Sorti**, **Validé**, **Corrigé**.

### 7.1 Tableau de bord
- Cartes KPI (cliquables → liste filtrée) : enseignants actifs ; **Nouveaux / Modifiés / Sortis depuis le dernier
  import** ; dossiers complets (%) ; contrats valides / non signés / non légalisés / à vérifier ; grades conformes /
  non conformes / non justifiés ; RIB certains (100 %) / à vérifier / absents ; écarts SI ↔ pièces ; dossiers validés.
- Graphiques : pièces manquantes les plus fréquentes ; répartition public / privé ; score de fiabilité moyen par
  département ; **évolution import après import** (nouveaux, sortis, complétude) ; avancement de la validation.
- « Priorités » : les dossiers rouges à traiter en premier (critères paramétrables : contrat non valide, grade non
  conforme, RIB absent, nouveaux non traités…).
- Tout est filtrable par **Département d'attache**, pôle, statut. Export PDF du tableau de bord.

### 7.2 Imports
- **Extrait SI** (Excel ou CSV, toutes colonnes) : détection automatique des champs (nom, prénom, grade,
  département d'attache, matricule, CIN, RIB, banque, e-mail, téléphone…) par leurs titres → **écran de
  correspondance** à confirmer → correspondance mémorisée et réutilisée. Colonnes non mappées **conservées**.
- À chaque import : comparaison avec l'import précédent → **Nouveaux / Modifiés (champ par champ) / Sortis /
  Inchangés**, récapitulatif avant validation de l'import, historique des imports consultable, possibilité
  d'annuler le dernier import tant qu'aucun traitement n'a été lancé dessus.
- Détection de **doublons probables** (même nom, CIN différente ; même CIN, noms différents) à confirmer.
  Un numéro porté par plusieurs personnes du même fichier n'identifie personne : aucune ligne n'est écartée (D-151).
- **ZIP OneDrive** (ou dossier) : proposé automatiquement depuis « Téléchargements » (dernier ZIP), rattachement
  des fichiers aux enseignants (règles du moteur : nom + prénom dans le nom de fichier ou de dossier), liste des
  fichiers non attribués avec rattachement manuel par glisser-déposer ou liste déroulante.

### 7.3 Traitement OCR
- Après un import : proposition de traiter **seulement les nouveaux, les modifiés et les dossiers incomplets**
  (option « tout relancer »). File d'attente visible, progression globale et par enseignant, temps restant estimé,
  pause / reprise / annulation, **reprise automatique après fermeture ou coupure**, journal des erreurs lisible.
- Le cache OCR existant est réutilisé (aucune relecture d'un fichier déjà lu, sauf changement de version de lecture).

### 7.4 Enseignants
- Grille de tous les enseignants : colonnes choisies par l'utilisateur, tri, filtres combinables, recherche plein
  texte, couleurs identiques à l'Excel (vert / orange / rouge / jaune / bleu), badges, défilement fluide sur
  4 000 lignes. Sélection multiple → actions groupées (valider, exporter, relancer l'OCR, partager).

### 7.5 Fiche enseignant
- En-tête : identité (champs SI), département, badges, score de fiabilité, verdicts (grade, contrat, RIB, banque).
- **Visionneuse de pièces** à côté des valeurs : liste des fichiers et pages avec le type reconnu ; zoom, rotation ;
  **clic sur une valeur → ouverture de la page source avec la zone surlignée** (case de signature, cadre de
  légalisation, ligne du RIB, zone MRZ de la CIN).
- **Correction manuelle** de toute valeur (historisée), avec contrôles : un RIB saisi est vérifié immédiatement
  (clé modulo 97) et **refusé si la clé est fausse** ; la banque est alors déduite du code banque ; la valeur est
  marquée « saisie manuelle vérifiée » (score RIB 100 %, mention « manuel »). Date au format jj/mm/aaaa, heures
  cohérentes (total = heures/semaine × semaines), grade choisi **dans la table de correspondance** (liste).
- Bouton **Valider le dossier** (+ commentaire) ; historique complet (imports, OCR, corrections, validations).
- Observations du moteur affichées en clair, une par ligne.

### 7.6 À traiter
- Files d'anomalies par type : grades non conformes / non justifiés ; contrats non signés / non légalisés / à
  vérifier ; RIB à 0 % / 70 % ; banque à vérifier ; pièces manquantes ; **écarts SI ↔ pièces** (CIN, RIB, banque,
  et tout champ présent des deux côtés) ; nouveaux non traités ; corrections contredites par une relance OCR.
- Chaque anomalie : ouvrir la fiche, marquer « traitée » ou « ignorée » avec motif obligatoire (historisé).

### 7.7 Exports
- L'utilisateur **coche les champs** (champs SI, champs OCR, verdicts, scores, statuts, badges), choisit leur
  ordre, applique des filtres, choisit le format : **Excel avec couleurs**, CSV, PDF (tableaux de bord / listes).
- **Modèles d'export enregistrables** (ex. « Paie », « COMEX », « Dossiers incomplets »).
- Export spécial **« Format modèle OCR »** : produit le fichier Excel au format exact du modèle actuel
  (`referentiels/Template_OCR.xlsx`, colonnes retrouvées par titre, couleurs, légende) via `excel_io`.
- Masquage optionnel du RIB et de la CIN dans tout export (4 derniers caractères visibles).

### 7.8 Partages
- Voir § 9. Liste des partages (destinataire, rubriques, filtres, création, expiration, dernier accès, statut),
  création, révocation en un clic, journal des consultations, interrupteur global **« Partage actif »**.

### 7.9 Paramètres
- Table des grades FR/AR (consultation, ajout, modification ; une ligne sans règle connue donne « Non justifié
  (contrôle manuel) »), codes banques, mots-clés de classement, seuils (score, couleurs), critères de priorité,
  apparence (logo, couleurs), port local, dossier de sauvegarde, compte (mot de passe, code de secours).
- Toute modification d'un référentiel est historisée et réversible.

### 7.10 Journal d'audit
- Toutes les actions (connexion, import, traitement, correction, validation, export, partage, consultation d'un
  partage, modification de paramètre, sauvegarde/restauration), filtrable, exportable.

---

## 8. Règles transverses

1. **Identité d'un enseignant** : matricule SI si présent, sinon CIN, sinon nom + prénom normalisés (accents,
   casse, ordre, séparateurs) avec alerte de doublon possible.
2. **Écarts entre imports** : nouveaux, modifiés (champ par champ, le grade est recontrôlé automatiquement),
   absents (restent actifs, règle du 24/12/2026, D-149), inchangés ; badges et KPI associés ; filtre « Nouveaux depuis… ».
3. **Contrôle croisé SI ↔ pièces** : tout champ présent des deux côtés est comparé (normalisation adaptée : RIB
   sans espaces, CIN en majuscules, banque par groupe bancaire). Écart = anomalie.
4. **Corrections manuelles** : jamais écrasées ; contradiction signalée (§ 6).
5. **Grade** : jamais modifié dans les données SI ; verdict + grade proposé **au libellé exact de la table**.
6. **Données sensibles** (CIN, RIB, pièces) : masquées par défaut dans les partages et les exports partagés.
7. **Département d'attache** : donnée SI saisie, jamais modifiée par le programme ; sert de filtre partout.
8. **Langue** : interface et messages en français ; dates jj/mm/aaaa ; pourcentages « 70 % ».

---

## 9. Sécurité et confidentialité

- **Connexion** : un compte unique (architecture prête pour plusieurs comptes). Mot de passe haché (**Argon2id**),
  session expirant après **30 minutes d'inactivité**, verrouillage temporaire après 5 échecs. **Code de secours**
  généré à la création du compte (affiché une seule fois, à imprimer) pour réinitialiser le mot de passe.
- **Chiffrement au repos** : base de données, cache OCR et sauvegardes chiffrés avec une clé dérivée du mot de
  passe (Argon2id → clé maîtresse ; la clé de données est enveloppée par la clé du mot de passe ET par celle du code
  de secours). Propose en phase 0 la solution concrète (ex. SQLCipher si une roue Windows fiable existe, sinon
  chiffrement applicatif AES-GCM via `cryptography`) avec ses risques ; **attends la validation**. Prévenir
  l'utilisateur : perte du mot de passe ET du code de secours = données irrécupérables (l'OCR peut être relancé).
- **Partage en lecture seule** :
  - **A. Lien réseau local** : jeton aléatoire long (stocké haché), date d'expiration optionnelle, révocation
    immédiate, rubriques choisies (tableau de bord, liste, fiches…) + filtres (ex. département « Médecine »),
    **RIB et CIN masqués par défaut** (case à cocher explicite pour les montrer), aucune action d'écriture, aucune
    pièce téléchargeable sauf option explicite, journal des consultations (date, IP, rubrique). Le serveur de
    partage écoute le réseau local **uniquement quand « Partage actif » est activé** ; prévoir l'explication
    du message du pare-feu Windows dans le guide.
  - **B. Instantané protégé** : export HTML autonome (ou PDF) de la rubrique, chiffré par mot de passe (déchiffrement
    dans le navigateur), avec date d'expiration affichée et vérifiée côté page (l'interface explique honnêtement
    qu'un fichier copié ne peut pas être révoqué).
- **Pas de secrets dans le code**, pas de journalisation des données sensibles (masquer CIN/RIB dans les logs).
- En-têtes de sécurité HTTP, protection CSRF, cookies `HttpOnly` + `SameSite=Strict`, aucune ressource externe.

---

## 10. Performance et robustesse

- Dimensionnement : **4 000 enseignants, 60 000 pages** (volume actuel doublé : de nouveaux vacataires chaque semestre).
- Grilles paginées côté serveur ou défilement virtuel ; requêtes indexées ; tableau de bord < 2 s.
- OCR : processus parallèles (nombre de cœurs − 1, max 4 par défaut, paramétrable), file persistée, reprise après
  coupure, aucune perte de travail déjà fait, cache OCR réutilisé.
- **Sauvegardes automatiques toutes les 30 minutes, seulement si des données ont changé** ; rétention : les 48
  dernières (24 h) + 1 par jour sur 30 jours + 1 par semaine sur 6 mois. Boutons « Exporter une sauvegarde
  complète » et « Restaurer » (avec confirmation et sauvegarde préalable de l'état courant). Sauvegarde cohérente
  de SQLite (API de sauvegarde, pas de copie à chaud du fichier).
- Écritures atomiques (fichier temporaire + renommage). Aucune écriture dans le dossier de l'application.
- Démarrage < 10 s sur un PC de bureau ordinaire.

---

## 11. Design et ergonomie

- Sobre, professionnel, lisible : fond clair, typographie système (Segoe UI sous Windows), contrastes AA.
- **Palette des statuts identique à l'Excel dans les exports** : vert `#C6EFCE` (conforme / certain), orange `#FFC000`
  (à vérifier), rouge `#FFC7CE` (non conforme / non valide), jaune `#FFF2CC` (score < 80 %), bleu `#DDEBF7` (validé puis
  modifié). **À l'écran (3.12, D-120, choix de l'utilisateur)** : mêmes familles de couleurs en « pastilles » (icône
  pleine + texte sur teinte douce), gris pour une pièce absente, liseré à gauche de la ligne pour score < 80 % (jaune)
  et validé puis modifié (bleu).
  Ne jamais transmettre une information par la couleur seule (icône ou texte en plus).
- Logo et couleur principale **paramétrables** (aucun logo par défaut).
- Écran large d'abord (bureau), utilisable en 1366 × 768. Raccourcis clavier pour la fiche (suivant / précédent /
  valider). Messages d'erreur actionnables (« Fermez le fichier Excel puis réessayez »).
- Bannière discrète de version et lien vers le guide.

---

## 12. Méthode de travail et phases

**Environnement** : tu travailles dans **Claude Code sur le web** (Linux). L'utilisateur **n'a ni terminal ni
Claude Desktop** sur son PC Windows : il teste uniquement le paquet portable que tu lui livres (ZIP) et te répond
par captures d'écran et fichiers anonymisés. Tu dois donc **tester toi-même sous Wine** chaque livraison
(Annexe B), y compris l'interface (serveur lancé sous Wine + navigateur headless Linux sur `127.0.0.1`).

**Phase 0 — Cadrage technique (pas de code applicatif)**
Lire tout le kit, exécuter `pytest` sur `tests/` (doit être vert), reconstruire le runtime Windows (Annexe B) et
vérifier que le moteur tourne sous Wine. Livrer : `docs/ARCHITECTURE.md` (schéma, modèle de données, API, choix
des bibliothèques JS, solution de chiffrement), `docs/DECISIONS.md`, la liste des questions ouvertes.
**→ Arrêt, validation de l'utilisateur.**

**Phase 1 — Socle** : connexion + chiffrement, import SI avec correspondance et écarts, import ZIP et rattachement,
traitement OCR en tâche de fond, onglet Enseignants, export « Format modèle OCR », paquet portable + lanceur.
**→ Livraison du ZIP, arrêt, validation.**

**Phase 2 — Fiche enseignant et traitement** : fiche avec visionneuse et zones surlignées, corrections et
validation, onglet À traiter, contrôle croisé SI ↔ pièces, journal d'audit, sauvegardes 30 min.
**→ Livraison, arrêt, validation.**

**Phase 3 — Pilotage et diffusion** : tableau de bord complet, exports personnalisables et modèles, partages
(lien LAN + instantané protégé), export PDF. **→ Livraison, arrêt, validation.**

**Phase 4 — Paramètres et finitions** : onglet Paramètres (table des grades, banques, mots-clés, seuils,
apparence), guide utilisateur PDF en français, notes de version, durcissement sécurité, tests de charge
(4 000 enseignants fictifs). **→ Livraison finale.**

À chaque fin de phase, fournis : ce qui est livré, comment le tester (pas à pas pour un non-développeur), les
captures d'écran, le résultat des tests, les limites connues, la liste des décisions prises.

---

## 13. Qualité et tests

- **Batterie de non-régression des règles métier** (`tests/`, 66 tests au départ) : elle doit rester **verte à
  chaque commit**. Tu peux ajouter des tests, jamais en supprimer ou en affaiblir un sans accord écrit.
- Si une demande de l'utilisateur contredit un test existant : tu le signales, tu proposes la modification du test
  et de la règle, tu attends l'accord, puis tu mets à jour l'Annexe A et le test ensemble.
- Ajouter : tests unitaires des nouveaux modules (import SI, écarts, correspondance, corrections, partages,
  sauvegardes, chiffrement), tests d'API, tests d'interface de bout en bout (navigateur headless) sur les parcours
  principaux, test de charge 4 000 enseignants (données générées), test du paquet sous Wine.
- Données de test **fictives uniquement** (générateur fourni : `tests/fixtures/generer_fixtures.py`).
- Qualité de code : typage progressif, `ruff` propre, fonctions courtes, commentaires en français pour les règles
  métier, pas de code mort.

---

## 14. Livraison

- `ControleDossiers.zip` : dossier portable complet (≈ 120–150 Mo), testé sous Wine, sans données réelles.
- `Guide_utilisation.pdf` (français, illustré de captures fictives) : installation (extraire, SmartScreen,
  raccourci), première connexion et code de secours, import SI, import ZIP, traitement, fiche, corrections,
  exports, partages (et message du pare-feu), sauvegardes / restauration, que faire en cas de problème.
- `NOTES_DE_VERSION.md` : nouveautés, corrections, migrations de données éventuelles.
- Migration : au premier lancement, possibilité d'importer un fichier Excel déjà produit par le moteur v1.x
  (valeurs, NOTE / VALIDATION → validation) pour ne pas perdre le travail déjà fait.

---

## 15. Définition de « terminé »

- [ ] Les 10 onglets fonctionnent selon le § 7, en français, sur le paquet portable testé sous Wine.
- [ ] Tous les tests passent (règles métier + nouveaux tests), y compris le test de charge.
- [ ] Aucun appel réseau sortant à l'exécution (vérifié), aucune API payante, aucun CDN.
- [ ] Connexion, chiffrement au repos, code de secours, expiration de session opérationnels.
- [ ] Partages : jeton, expiration, révocation, masquage par défaut, journal ; serveur LAN coupé par défaut.
- [ ] Sauvegardes 30 min (si changement) + rétention + restauration testée.
- [ ] Nouveaux / modifiés / sortis gérés partout (badges, filtres, KPI, historique).
- [ ] Exports personnalisables + modèles + export « Format modèle OCR » identique à l'existant.
- [ ] Guide utilisateur et notes de version livrés ; `docs/` à jour (architecture, décisions, Annexe A).

---

## 16. Annexes du kit

| Fichier | Rôle |
|---|---|
| `CLAUDE.md` | règles permanentes du projet (à relire à chaque session) |
| `docs/ANNEXE_A_REGLES_METIER.md` | toutes les règles métier validées, avec critères de recette |
| `docs/ANNEXE_B_BUILD_WINDOWS.md` | fabrication du runtime Windows depuis Linux, tests sous Wine, pièges connus |
| `moteur/` | code source du moteur OCR v1.8 (`ocr_dossiers`) + `main.py` (ancienne interface Tkinter, à remplacer) |
| `referentiels/` | table de correspondance des grades FR/AR, modèle Excel |
| `tests/` | 66 tests de non-régression + générateur de documents fictifs |
| `build/` | création du runtime Windows (`mkenv.py`), lanceur Go, récupération des modèles Tesseract |

**Première action attendue** : confirmer la lecture, lancer les tests, puis démarrer la **phase 0**.
