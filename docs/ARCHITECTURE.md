# Architecture — Application locale « Contrôle des dossiers vacataires »

Version : phase 0 validée le 23/11/2026 ; mise à jour phase 1 (décisions D-033 à D-044).
Les points marqués **[À VALIDER]** renvoient à `docs/QUESTIONS_OUVERTES.md`.

---

## 1. Vue d'ensemble

```
                PC Windows de l'utilisateur (aucune donnée ne sort, sauf partage LAN volontaire)
 ┌──────────────────────────────────────────────────────────────────────────────────────────┐
 │  ControleDossiers.exe (Go, sans console)                                                  │
 │    1. lit %LOCALAPPDATA%\ControleDossiers\server.json (port, pid)                         │
 │    2. si /api/health répond avec l'identifiant de l'appli → ouvre juste le navigateur      │
 │    3. sinon lance runtime\pythonw.exe app\main.py --serve, attend le port, ouvre le        │
 │       navigateur par défaut sur http://127.0.0.1:<port>                                   │
 │                                                                                           │
 │  pythonw.exe app\main.py  (processus serveur unique)                                       │
 │   ├─ thread principal : Uvicorn + FastAPI  ── écoute 127.0.0.1:<port> UNIQUEMENT           │
 │   │     API REST JSON (/api/...) + fichiers statiques (web/) + flux SSE de progression     │
 │   ├─ thread « file OCR » : lit la file persistée (table ocr_task), alimente                │
 │   │     ProcessPoolExecutor (cœurs − 1, max 4) ─► processus de lecture (moteur reader.py)  │
 │   ├─ thread « sauvegarde » : toutes les 3 min si la base a changé                          │
 │   └─ thread « partage » (seulement si « Partage actif ») : 2ᵉ Uvicorn lecture seule        │
 │         écoute 0.0.0.0:<port_partage>, routes /s/<jeton>/... uniquement                    │
 │                                                                                           │
 │  Navigateur (Edge/Chrome) : HTML/CSS/JS sans compilation, bibliothèques dans web/vendor/   │
 └──────────────────────────────────────────────────────────────────────────────────────────┘
```

### Dossier portable livré
```
ControleDossiers/
├── ControleDossiers.exe          lanceur Go (build/launcher, adapté en phase 1)
├── runtime/                      Python 3.12 Windows (conda-forge) + roues win_amd64 (Annexe B)
├── tessdata/                     fra, ara (best) ; eng, osd (standard)
├── app/
│   ├── main.py                   point d'entrée : --serve (défaut) | mode ligne de commande v1.x conservé
│   ├── server/                   FastAPI (voir § 5)
│   ├── ocr_dossiers/             MOTEUR v1.8 copié tel quel (aucune modification sans accord)
│   └── web/                      index.html, css/, js/, vendor/ (+ LICENCES)
├── referentiels/                 Table_grades_FR_AR.xlsx, Template_OCR.xlsx (valeurs initiales)
└── Guide_utilisation.pdf
```
Aucune écriture dans le dossier de l'application (il peut être en lecture seule, sur une clé USB, etc.).

### Données utilisateur : `%LOCALAPPDATA%\ControleDossiers\`
```
keystore.json        sels, paramètres Argon2id, clés de données enveloppées (aucun secret en clair)
server.json          port effectif, pid, identifiant d'instance (lu par le lanceur)
data\app.db          base SQLCipher (AES-256), mode WAL
data\recherche.db    index de recherche (3.30) : même clé que la base, non sauvegardé, refait depuis le cache s'il manque
cache-v2\ab\<sha1>.bin   cache des lectures OCR, un fichier chiffré AES-GCM par fichier source
pieces\ab\<sha256>.bin   copies chiffrées des pièces rattachées (visionneuse) [À VALIDER Q3]
sauvegardes\         sauvegardes automatiques (rétention § 7.3)
journaux\app.log     journal technique, CIN/RIB masqués, rotation 5 × 2 Mo
tmp\                 fichiers temporaires (exports en cours), vidé au démarrage
cache\               ANCIEN cache v1.x en clair (s'il existe) : jamais réutilisé tel quel [À VALIDER Q5]
```
Écritures atomiques partout : fichier temporaire dans le même dossier + `os.replace`. Jamais `shutil.copy2/copyfile`
(Wine) : `shutil.copyfileobj`.

---

## 2. Réutilisation du moteur (`ocr_dossiers`, v1.8)

Le moteur est une bibliothèque. Le serveur l'appelle, il ne le recopie ni ne le réécrit.

| Étape | Brique du moteur utilisée | Remarque |
|---|---|---|
| Lister un ZIP / dossier | `engine.Source` | réparation des noms cp437 incluse |
| Rattacher fichiers ↔ enseignants | `engine.match_files` | règles A1 inchangées (nom ET prénom, ≥ 88 %) |
| Clé de cache | `engine._cache_key` | même empreinte (SHA-1 + `CACHE_VERSION`) |
| « Faut-il relire ? » | `engine._needs_sig` | relecture ciblée signatures v3 / RIB v1 |
| Initialisation d'un processus | `engine._worker_init` | `reader.set_tessdata` |
| Lecture d'un fichier | `engine._read_job` (dans le processus) | identique au moteur |
| Analyse d'un enseignant | `engine.analyse_teacher` | **cœur métier**, appelé tel quel |
| Contrôle du grade | `grades.GradeTable(rows)` | construite depuis la version courante de la table (Paramètres) |
| RIB saisi à la main | `rib.rib_valid`, `rib.fmt`, `rib.bank` | clé mod 97, banque déduite |
| Export « Format modèle OCR » | `excel_io.write_results` | sur une copie du modèle (§ 6.7) |

**Pourquoi pas `engine.read_all` ?** Elle écrit le cache **en clair** dans `%LOCALAPPDATA%\ControleDossiers\cache`
(exigence § 9 : cache chiffré) et n'offre ni pause, ni reprise, ni progression par enseignant. Le serveur
reproduit donc sa boucle (≈ 30 lignes : lookup cache → `_needs_sig` → `ProcessPoolExecutor(_worker_init)` →
`_read_job`) avec un cache chiffré et une file persistée. Un test de non-régression vérifie que le résultat
est **identique** à `engine.read_all` sur les fixtures (mêmes pages, mêmes verdicts). `engine.run` n'est pas utilisée.

Les fonctions `_privées` du moteur utilisées sont figées par un test (`tests/test_engine_contract.py`, phase 1) :
si une future version du moteur les renomme, le test casse avant l'utilisateur.

**Coordonnées pour la visionneuse (phase 2) [À VALIDER Q6]** : le moteur calcule les boîtes (mots OCR, cases de
signature, zone de légalisation) mais ne les conserve pas (`_read_job` retire `lines` ; `signature_zones` ne
renvoie pas les rectangles). Proposition : modification **sans effet sur les règles** — `signature_zones` ajoute
`box`/`legal_box` à chaque zone et le processus de lecture conserve les boîtes de mots (compactées) dans le cache
chiffré. Les 66 tests restent inchangés ; on ajoute des tests. Sans cet accord : surlignage limité aux lignes de
texte retrouvées (RIB, MRZ), pas de cadre précis pour la signature et la légalisation.

---

## 3. Modèle de données (SQLite / SQLCipher)

Conventions : clés `INTEGER PRIMARY KEY`, dates en ISO 8601 UTC (affichées jj/mm/aaaa en heure locale), JSON
dans des colonnes `TEXT` (fonctions JSON1 de SQLite disponibles, vérifié sous Wine), suppression logique
uniquement (rien n'est effacé : on archive). Table `schema_version` + migrations numérotées et testées.

### 3.1 Comptes (préparé pour plusieurs comptes, un seul implémenté)
| Table | Colonnes principales |
|---|---|
| `user_account` | id, login, nom_affiché, rôle (`admin` seul pour l'instant), créé_le, dernière_connexion |

Le mot de passe n'est **pas** dans la base (elle est chiffrée, on ne peut pas la lire avant de se connecter) :
il est vérifié via `keystore.json` (§ 4).

### 3.2 Référentiel enseignants et imports SI
| Table | Colonnes principales |
|---|---|
| `teacher` | id, **identity_key** (unique), identity_kind (`matricule`/`cin`/`nom`), matricule, cin_si, nom, prenom, nom_norm, departement (copie SI du dernier import, jamais modifiée), pole, **status** (`actif`/`sorti`), first_import_id, last_seen_import_id, exited_import_id |
| `field_mapping` | id, version, créé_le, signature_titres (empreinte des titres de colonnes), mapping_json `{titre SI: champ métier}`, courant (bool) |
| `si_import` | id, importé_le, fichier, sha256, feuille, mapping_id, nb_lignes, nb_nouveaux, nb_modifiés, nb_sortis, nb_inchangés, **état** (`brouillon`/`validé`/`annulé`), traitement_lancé (bool : bloque l'annulation) |
| `si_record` | id, import_id, teacher_id, n_ligne, **raw_json** (toutes les colonnes, y compris non mappées), mapped_json (champs métier) — unique (import_id, teacher_id) |
| `si_change` | id, import_id, teacher_id, nature (`nouveau`/`modifié`/`sorti`/`réintégré`), champ, ancienne_valeur, nouvelle_valeur |
| `duplicate_candidate` | id, import_id, teacher_a, teacher_b, motif (`même nom, CIN différente` / `même CIN, noms différents`), état (`à confirmer`/`même personne`/`personnes différentes`), décidé_le |
| `relance` (3.18) | id, teacher_id, créé_le, canal (`lettre`/`courriel`), langues (`fr,ar,en`), pièces demandées (items_json), échéance, commentaire — suivie par le journal des opérations |

Identité (§ 8.1) : matricule SI › CIN (majuscules, sans espaces) › nom + prénom normalisés (accents, casse, ordre
des mots, séparateurs : réutilise `extract.ascii_tokens`). Champs métier reconnus automatiquement par le titre :
nom, prénom, grade, département d'attache, pôle, matricule, CIN, RIB, banque, e-mail, téléphone, établissement,
spécialité (liste extensible).

**Extrait SI actuel (titres reçus le 23/11/2026, Q8)** — correspondance proposée par défaut. Le nouveau SI en
déploiement pourra renommer ou ajouter des colonnes : la détection par titre + l'écran de correspondance + la
correspondance mémorisée et versionnée absorbent ces changements sans code.

| Titre SI | Champ métier | Usage |
|---|---|---|
| Nom · Prenom | `nom` · `prenom` | identité, rattachement des fichiers (moteur) |
| Grade | `grade` | contrôle du grade (moteur) — jamais modifié |
| Etablissement/Organisme d origine du vacataire | `etab_si` | contrôle croisé avec l'établissement lu |
| Diplomes universitaires | `diplomes_si` | contrôle croisé (information, comparaison souple) |
| Specialite | `specialite_si` | contrôle croisé (via le dictionnaire des spécialités) |
| Nom en arabe · Prenom en arabe | `nom_ar` · `prenom_ar` | affichage ; aide future au rattachement des pièces arabes |
| Sexe (M-F) · Date de naissance | `sexe` · `date_naissance` | contrôle croisé possible avec la MRZ de la CIN (Q13) |
| Adresse mail · GSM · Adresse | `email` · `telephone` · `adresse` | contact |
| N Somme | `n_somme` | indice « secteur public » (contrôle croisé Privé/public) |
| N CNSS | `n_cnss` | indice « secteur privé » |
| RIB | `rib_si` | contrôle croisé avec le RIB lu (chiffres seuls) ; banque SI déduite du code banque |
| Status | `statut_si` | à préciser (Q14) |
| Departement d'attache | `departement` | filtre partout — jamais modifié, jamais utilisé dans les contrôles |
| Si vacataire preciser s il est originaire d un etablissement public… (O-N) | `origine_public` | contrôle croisé avec Privé/public |
| N CNIE | `cin_si` | **clé d'identité**, contrôle croisé avec la CIN lue |
| N passeport | `passeport` | clé d'identité de repli (enseignants étrangers) |
| Date de recrutement | `date_recrutement` | information, filtres |
| Matieres enseignees | `matieres` | information |
| Handicape (…) | `handicap` | **donnée de santé** : conservée, jamais affichée dans la grille par défaut, exclue des partages et exports partagés sauf case explicite |

Attention : le titre « Si vacataire preciser… **public** … (O-N) » ne doit pas être pris pour la colonne
« Privé/public » du modèle Excel (motif `prive|public` du moteur) : le détecteur SI a ses propres règles, plus strictes.

**Identité sans matricule** : l'extrait actuel n'a pas de matricule unique. Résolution proposée (Q15) : une
personne est retrouvée d'un import à l'autre par la première clé disponible des deux côtés, dans l'ordre
matricule (si le nouveau SI en fournit un) › N CNIE › N passeport › nom + prénom normalisés. Quand une nouvelle
clé apparaît (ex. matricule du nouveau SI), elle est ajoutée à la fiche existante sans créer de doublon.
« N Somme » n'est pas utilisé comme clé (propre au secteur public, absent pour les autres).

### 3.3 Pièces et lecture
| Table | Colonnes principales |
|---|---|
| `source_bundle` | id, importé_le, nom_fichier, chemin_origine, sha256, taille, nb_fichiers, nb_ignorés |
| `document` | id, bundle_id, chemin_relatif, **cache_key** (= `engine._cache_key`), sha256, taille, extension, teacher_id (NULL = non attribué), rattachement (`auto`/`manuel`/`possible`/`non attribué`), piece_path (copie chiffrée), remplacé_par (même chemin dans un ZIP plus récent) |
| `page` | id, document_id, n_page, type (`CIN`, `RIB`, … `AUTRE`), méthode (`texte`/`ocr`), qualité, rotation, écriture, largeur, hauteur, dpi, sig_json, zones_json |

Le texte des pages reste dans le cache chiffré (`cache-v2`), pas dans la base (volume : 60 000 pages).

### 3.4 Traitement
| Table | Colonnes principales |
|---|---|
| `ocr_job` | id, créé_le, périmètre (`nouveaux+modifiés+incomplets`/`tout`/`sélection`), état (`en attente`/`en cours`/`en pause`/`terminé`/`annulé`), total, faits, erreurs, début, fin |
| `ocr_task` | id, job_id, teacher_id, état (`en attente`/`lecture`/`analyse`/`terminé`/`erreur`/`annulé`), nb_fichiers, nb_lus, message_erreur (lisible), début, fin |

Reprise : au démarrage, les tâches `lecture`/`analyse` repassent `en attente` ; les fichiers déjà en cache ne sont
pas relus. Aucune perte du travail fait.

### 3.5 Résultats, corrections, validations, anomalies
| Table | Colonnes principales |
|---|---|
| `result` | id, teacher_id, job_id, calculé_le, version_moteur, **values_json** (sortie brute de `analyse_teacher`), doubtful_json, notes_json, detail_json, score, grade_etat, contrat_etat, banque_etat, rib_score, courant (bool) — l'historique des résultats est conservé |
| `override` | id, teacher_id, champ, valeur_avant (affichée), **nouvelle_valeur**, valeur_ocr_au_moment, commentaire, vérifiée (ex. « saisie manuelle vérifiée » RIB), créé_le, user_id, active (bool ; une annulation crée une nouvelle ligne d'historique) |
| `validation` | id, teacher_id, validé_le, commentaire, user_id, **snapshot_json** (valeurs affichées au moment de la validation), active |
| `anomaly` | id, teacher_id, type, gravité, champ, message, **empreinte** (unique teacher+type+champ), état (`ouverte`/`traitée`/`ignorée`/`résolue automatiquement`), motif (obligatoire si traitée/ignorée), créé_le, mis_à_jour_le |

**Règle d'or** : valeur affichée = `override` actif s'il existe, sinon `result.values_json`. Une relance OCR crée un
nouveau `result` et ne touche jamais à `override`. Si la nouvelle valeur OCR ≠ `valeur_ocr_au_moment` et ≠ la
correction → anomalie « Les pièces indiquent X (corrigé manuellement en Y) ».
**Validé puis modifié** (bleu) : dossier validé dont une valeur affichée diffère du `snapshot_json`.
Les anomalies sont recalculées après chaque analyse / import / correction ; leur état (traitée, ignorée + motif)
est conservé grâce à l'empreinte.

### 3.6 Diffusion, paramètres, audit
| Table | Colonnes principales |
|---|---|
| `export_template` | id, nom, champs_json (ordre inclus), filtres_json, format (`xlsx`/`csv`/`pdf`), masquer_cin_rib, créé_le, modifié_le |
| `share` | id, destinataire, rubriques_json, filtres_json, montrer_cin, montrer_rib, pièces_téléchargeables, **token_hash** (SHA-256), créé_le, expire_le, révoqué_le, dernier_accès |
| `share_access` | id, share_id, le, ip, rubrique, chemin |
| `referential_version` | id, nature (`grades`/`banques`/`mots_cles`/`seuils`/`priorites`), version, contenu_json, commentaire, créé_le, courant — modification historisée et réversible |
| `settings` | clé, valeur_json, modifié_le |
| `audit_log` | id, le, user_id, action, objet_type, objet_id, détails_json (CIN/RIB masqués), ip |

Index prévus : `teacher(status, departement)`, `teacher(identity_key)`, `si_record(teacher_id, import_id)`,
`document(teacher_id)`, `page(document_id)`, `result(teacher_id, courant)`, `override(teacher_id, active)`,
`anomaly(état, type)`, `audit_log(le)`. Une vue matérialisée `teacher_grid` (une ligne par enseignant, valeurs
affichées + badges + statuts couleur) est reconstruite par enseignant à chaque changement : la grille et le
tableau de bord lisent cette table (objectif < 2 s pour 4 000 enseignants).

Badges : **Nouveau** (premier import = dernier import, ou depuis la date du filtre « Nouveaux depuis… »),
**Modifié SI** (`si_change` dans le dernier import), **Sorti**, **Validé**, **Corrigé** (override actif).

---

## 4. Sécurité et chiffrement **[À VALIDER Q1, Q2]**

### 4.1 Solution proposée
| Élément | Solution |
|---|---|
| Base de données | **SQLCipher 4** (AES-256-CBC + HMAC-SHA512 par page) via la roue `sqlcipher3-wheels` 0.5.7 (licence zlib, roue win_amd64 cp312). **Testé sous Wine** : chiffrement effectif (aucune donnée en clair dans le fichier), mode WAL, API de sauvegarde. |
| Cache OCR, pièces, sauvegardes | **AES-256-GCM** (`cryptography`, roue win_amd64, testée sous Wine), nonce aléatoire 96 bits par fichier, en-tête versionné, données associées = type + identifiant (empêche d'échanger deux fichiers). |
| Mot de passe | **Argon2id** (`argon2-cffi`) : 64 Mio, 3 passes, 4 fils (≈ 0,1 s mesuré sous Wine ; ajusté au démarrage si le PC est lent) |

Hiérarchie de clés :
```
mot de passe ──Argon2id(sel_mdp)──► KEK_mdp ─┐
                                              ├─ enveloppent (AES-GCM) ─► DEK (256 bits aléatoires, créée une fois)
code de secours ─Argon2id(sel_cs)─► KEK_cs  ─┘
DEK ──HKDF-SHA256──► clé SQLCipher (« raw key »), clé cache, clé pièces, clé sauvegardes
```
- Connexion = déverrouillage : si la DEK se déchiffre (tag GCM valide), le mot de passe est bon. Rien d'autre à
  stocker. Changer le mot de passe = ré-envelopper la DEK (instantané, rien à rechiffrer).
- **Code de secours** : 24 caractères (alphabet sans ambiguïté, groupés par 4), affiché **une seule fois** à la
  création du compte, imprimable ; il permet de définir un nouveau mot de passe, puis un nouveau code est généré.
- Verrouillage : 5 échecs → blocage 5 min, puis 15 min… (compteur dans `keystore.json`, signé par HMAC dérivé
  d'un secret local pour éviter la remise à zéro triviale).
- **Avertissement affiché à la création** : perte du mot de passe ET du code de secours = données irrécupérables
  (l'OCR peut être relancé, mais corrections et validations sont perdues).

### 4.2 Sessions et web
- Cookie de session aléatoire (256 bits), `HttpOnly`, `SameSite=Strict`, `Path=/` ; expiration après **30 min
  d'inactivité** (l'écran de connexion réapparaît, le travail de fond continue — voir Q2).
- CSRF : jeton par session envoyé dans l'en-tête `X-CSRF-Token` sur toute requête qui modifie, + contrôle des
  en-têtes `Host` et `Origin` (= `127.0.0.1:<port>` ou `localhost:<port>`, protection contre le *DNS rebinding*).
- En-têtes : `Content-Security-Policy: default-src 'self'; img-src 'self' data: blob:; object-src 'none';
  frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `Cache-Control: no-store` sur l'API. Pas de script en ligne (d'où la version CSP d'Alpine, § 8).
- Journaux : CIN/RIB masqués (4 derniers caractères) par un filtre de journalisation global ; aucune valeur
  sensible dans les messages d'erreur.
- Télémétrie : FastAPI 0.165 dépend désormais d'`opentelemetry-api`, qui **n'envoie rien** sans SDK ni exportateur
  (aucun n'est installé) ; on fixe en plus `OTEL_SDK_DISABLED=true` au démarrage. Test « aucun appel réseau
  sortant » (socket bloqué pendant toute la suite de tests d'API).

### 4.3 Partage (phase 3)
- **Lien LAN** : 2ᵉ serveur Uvicorn dans un fil séparé, `0.0.0.0:<port_partage>`, démarré seulement si « Partage
  actif », routes en lecture seule `/s/<jeton>/...` (aucune route d'écriture n'existe sur ce serveur). Jeton
  aléatoire 256 bits, stocké haché (SHA-256), expiration, révocation immédiate, rubriques + filtres, CIN/RIB
  masqués par défaut, pièces non téléchargeables sauf option, journal `share_access`. Le partage ne fonctionne que
  tant que l'application tourne et a été déverrouillée.
- **Instantané protégé** : fichier HTML autonome ; données chiffrées AES-GCM avec une clé dérivée du mot de passe de
  l'instantané par **PBKDF2-SHA256 (600 000 itérations)** — WebCrypto ne propose pas Argon2 ; déchiffrement dans le
  navigateur (`crypto.subtle`, disponible en `file://` sous Edge/Chrome — à vérifier en phase 3) ; date
  d'expiration affichée et vérifiée par la page ; texte honnête : « un fichier copié ne peut pas être révoqué ».

---

## 5. Serveur (`app/server/`)

```
app/server/
├── main.py            création de l'app FastAPI, middlewares (sécurité, session, CSRF, audit)
├── config.py          chemins (dossier appli, %LOCALAPPDATA%), port, version
├── crypto.py          keystore, Argon2id, enveloppe de clé, AES-GCM fichiers, HKDF
├── db.py              connexion SQLCipher (une par fil), migrations, transactions
├── models/            accès aux tables (SQL explicite, pas d'ORM)
├── services/
│   ├── si_import.py   lecture Excel/CSV, détection des champs, correspondance, écarts, doublons
│   ├── bundles.py     ZIP/dossier → documents, rattachement (engine.match_files), copie chiffrée
│   ├── ocr_queue.py   file persistée, pool de processus, cache chiffré, pause/reprise/annulation
│   ├── results.py     analyse_teacher → result, valeurs affichées, badges, teacher_grid
│   ├── overrides.py   corrections (contrôles : RIB mod 97, dates, heures, grade dans la table), validation
│   ├── anomalies.py   calcul des anomalies, contrôle croisé SI ↔ pièces
│   ├── exports.py     Excel couleurs / CSV / PDF, modèles, « Format modèle OCR » (excel_io)
│   ├── shares.py      partages LAN + instantanés
│   ├── backups.py     sauvegardes 3 min, rétention, restauration
│   └── audit.py
├── api/               routeurs FastAPI (un par onglet)
└── share_app.py       application du serveur de partage (lecture seule)
```
Pas d'ORM (moins de dépendances, SQL lisible et testable) ; validation des entrées par Pydantic (fourni avec
FastAPI). Une seule connexion d'écriture à la fois (verrou applicatif), lectures concurrentes (WAL).

### 5.1 API REST (préfixe `/api`, JSON, tout en français côté messages)
| Domaine | Points d'entrée |
|---|---|
| Système | `GET /health` (sans connexion : nom + version + id d'instance, pour le lanceur) · `POST /system/quit` |
| Compte | `GET /session` · `POST /auth/setup` (1ʳᵉ fois : mot de passe → code de secours) · `POST /auth/login` · `POST /auth/logout` · `POST /auth/recover` · `POST /auth/password` |
| Imports SI | `POST /si-imports` (envoi du fichier → brouillon + correspondance détectée) · `GET /si-imports/{id}` · `PUT /si-imports/{id}/mapping` · `GET /si-imports/{id}/preview` (nouveaux/modifiés/sortis/inchangés + doublons) · `POST /si-imports/{id}/commit` · `POST /si-imports/{id}/cancel` · `GET /si-imports` (historique) · `PATCH /duplicates/{id}` |
| Pièces | `GET /bundles/suggestion` (dernier ZIP de Téléchargements) · `POST /bundles` (chemin ou envoi) · `GET /bundles/{id}` · `GET /documents?non_attribues=1` · `PUT /documents/{id}/teacher` |
| Traitement | `POST /jobs` (périmètre) · `GET /jobs/current` · `POST /jobs/{id}/pause` · `/resume` · `/cancel` · `GET /jobs/{id}/errors` · `GET /events` (SSE : progression en direct) |
| Enseignants | `GET /teachers` (filtres, colonnes, tri ; JSON compact) · `GET /teachers/{id}` · `GET /teachers/{id}/history` · `POST /teachers/actions` (groupées) |
| Fiche | `POST /teachers/{id}/overrides` · `DELETE /overrides/{id}` (annulation historisée) · `POST /teachers/{id}/validation` · `DELETE /validations/{id}` · `GET /pages/{id}/image?zoom=` (PNG rendu par PyMuPDF) · `GET /pages/{id}/highlights` |
| À traiter | `GET /anomalies` (par type, filtres) · `PATCH /anomalies/{id}` (traitée/ignorée + motif) |
| Exports | `GET/POST/PUT/DELETE /export-templates` · `POST /exports` (→ fichier) · `POST /exports/ocr-template` |
| Partages | `GET/POST /shares` · `POST /shares/{id}/revoke` · `GET /shares/{id}/accesses` · `PUT /shares/active` · `POST /snapshots` |
| Tableau de bord | `GET /dashboard?filtres` · `POST /dashboard/pdf` |
| Paramètres | `GET/PUT /settings` · `GET/POST /referentials/{nature}` · `POST /referentials/{nature}/{version}/restore` |
| Audit | `GET /audit` · `GET /audit/export` |
| Sauvegardes | `GET /backups` · `POST /backups/export` · `POST /backups/restore` |

Filtre global (département d'attache / pôle / statut / nouveaux depuis…) : paramètres de requête communs à
toutes les listes, mémorisés côté navigateur (`sessionStorage`).

---

## 6. Traitements clés

### 6.1 Import SI
1. Lecture Excel (openpyxl, première feuille ou feuille choisie ; ligne de titres détectée) ou CSV (détection du
   séparateur `;`/`,`, encodage UTF-8/cp1252).
2. Détection des champs par les titres (règles du type `HEADER_RULES`) ; si les titres sont identiques à un import
   précédent (même signature), la correspondance mémorisée est proposée directement.
3. Écran de correspondance → confirmation → `field_mapping` versionnée. Colonnes non mappées conservées dans `raw_json`.
4. Calcul des écarts avec le dernier import validé : nouveaux, modifiés (champ par champ), sortis, inchangés,
   doublons probables → récapitulatif → validation de l'import (transaction unique).
5. Annulation du dernier import possible tant qu'aucun traitement n'a été lancé dessus (on restaure l'état
   précédent : statuts, champs SI ; l'import reste dans l'historique comme « annulé »).

### 6.2 Import ZIP et rattachement
`engine.Source` liste les fichiers → `engine.match_files` sur les enseignants **actifs** → `document`
(auto / possible / non attribué). Un fichier rattaché manuellement garde ce rattachement lors des imports suivants
(même chemin + même empreinte). Copie chiffrée des pièces rattachées dans `pieces\` (Q3).

### 6.3 File OCR
Périmètre proposé après import : nouveaux + modifiés + incomplets (option « tout relancer »). Pour chaque enseignant :
fichiers → cache chiffré (clé `engine._cache_key`, test `_needs_sig`) → sinon lecture dans un processus
(`_worker_init`, `_read_job`) → quand tous ses fichiers sont lus : `analyse_teacher(nom, prénom, fichiers_pages,
possibles, aujourd'hui, grade_SI, table)` → `result`, `teacher_grid`, anomalies. Progression par SSE ; temps
restant = moyenne glissante du temps par page × pages restantes. Pause = plus de nouvelle soumission (les lectures
en cours se terminent) ; annulation = tâches restantes annulées ; reprise automatique au démarrage **après la
première connexion** (la clé de données est nécessaire pour écrire).

### 6.4 Corrections et validation
Contrôles à la saisie : RIB → `rib.rib_valid` (refusé si clé fausse), banque déduite du code banque, score RIB
100 % « manuel » ; date jj/mm/aaaa ; heures : total = heures/semaine × semaines ; grade choisi dans la table.
Chaque correction est historisée (`override`), chaque validation fige un `snapshot_json`.

### 6.5 Contrôle croisé SI ↔ pièces
Champs comparés quand ils existent des deux côtés : CIN (N CNIE ; majuscules, sans espace ; seulement si la CIN
lue est certaine), RIB (chiffres seuls), banque (groupe bancaire `config.BANK_GROUP` du code banque du RIB SI vs
banque lue), établissement (sigles développés par `extract.etab_expand`, comparaison souple), spécialité (ramenée
au libellé du dictionnaire par `extract.specialite_in`), Privé/public (vs « N Somme », « N CNSS » et « originaire
d'un établissement public (O-N) »), diplômes (information seulement), et tout champ SI mappé sur un champ OCR.
Le grade a son propre contrôle (moteur). Écart = anomalie « écart SI ↔ pièces ».

### 6.6 Sauvegardes (validé, D-017)
Toutes les 3 min (30 min jusqu'à la v3.4.0) si un compteur de modifications a bougé : API de sauvegarde SQLCipher vers un fichier chiffré
(jamais de copie à chaud). Rétention (3.40.2, D-160) : une seule sauvegarde ordinaire + la dernière de chaque étape (6 mois au plus). « Exporter une
sauvegarde complète » / « Restaurer » (avec confirmation et sauvegarde préalable de l'état courant).

### 6.7 Export « Format modèle OCR »
Copie du modèle dans `tmp\` → Nom, Prénom, Département d'attache (C), Grade SI (D) [disposition réelle, D-031] →
`excel_io.write_results` avec les **valeurs affichées** (corrections incluses) → colonne NOTE / VALIDATION
remplie depuis `validation` → colonnes SI cochées ajoutées à droite (« SI – <titre> », D-031) → téléchargement. Mêmes couleurs, légende et feuille « Détail fichiers » que la v1.8.

---

## 7. Interface (`app/web/`)

Compatibilité (D-030) : Windows 10/11 64 bits ; Chrome, Edge, Firefox récents ; JavaScript standard ES2020,
aucune API propre à un navigateur ; le lanceur ouvre le navigateur par défaut.

- Une page unique `index.html`, 10 onglets (§ 7 du cahier des charges) en barre latérale gauche repliable,
  filtre global en haut, bannière de version + lien vers le guide en bas.
- Modules JS natifs (`<script type="module">`), un fichier par onglet, aucun outil de compilation.
- Palette des statuts identique à l'Excel (vert `#C6EFCE`, orange `#FFC000`, rouge `#FFC7CE`, jaune `#FFF2CC`,
  bleu `#DDEBF7`) **toujours doublée d'une icône ou d'un texte**. Typographie système (Segoe UI). Contraste AA.
  Utilisable en 1366 × 768. Raccourcis de la fiche : `J`/`K` (ou flèches) suivant/précédent, `Ctrl+Entrée` valider.
- Visionneuse : image PNG de la page rendue par le serveur (PyMuPDF, déjà embarqué) + calque SVG pour les zones
  surlignées ; zoom et rotation en CSS.

---

## 8. Bibliothèques JavaScript (copiées dans `web/vendor/` avec leur licence)

| Besoin | Choix | Licence | Taille | Raison / alternatives écartées |
|---|---|---|---|---|
| Interactivité | ~~Alpine.js~~ → **JavaScript standard** (D-034) | — | 0 | Déclaratif, sans compilation. Version CSP car la version standard exige `unsafe-eval`. Écartés : HTMX (rendu côté serveur → gabarits Jinja2 en plus, API JSON moins réutilisable pour le partage et les tests), Vue/React (trop lourds sans compilation). |
| Grille de données | **Tabulator 6.7.1** | MIT | ≈ 450 Ko | Défilement virtuel (4 000 lignes fluides), tri/filtres, choix et ordre des colonnes, sélection multiple, aucune dépendance. Écartés : AG Grid Community (> 1 Mo), Grid.js (pas de défilement virtuel). |
| Graphiques | **Chart.js 4** | MIT | ≈ 200 Ko | Suffisant (barres, secteurs, courbes), export PNG pour le PDF. Écarté : ECharts (≈ 1 Mo). |
| Visionneuse PDF | **aucune** : rendu PNG côté serveur (PyMuPDF) | — | 0 | Mêmes coordonnées que le moteur (rendu à DPI connu), fonctionne pareil pour PDF, images, DOCX ; évite PDF.js (≈ 3 Mo + *worker*). |
| Icônes | ~~Lucide~~ → **caractères Unicode** ✓ ⚠ ✗ (D-035) | — | 0 | Icônes en plus des couleurs (accessibilité). |

Export PDF (listes, tableau de bord) : côté serveur avec PyMuPDF (`fitz.Story`, HTML → PDF), graphiques envoyés
en PNG par le navigateur. Aucune dépendance Python supplémentaire. Excel : openpyxl ; CSV : module standard
(UTF-8 avec BOM, séparateur `;` pour Excel français).

---

## 9. Runtime Windows (vérifié en phase 0)

| Composant | Version | Vérification sous Wine 9.0 |
|---|---|---|
| Python (conda-forge, win-64) | 3.12.16 | OK (`python.exe` et `pythonw.exe`) |
| PyMuPDF | 1.26.7 (épinglé `==1.26.*`) | OK |
| tesserocr (Tesseract embarqué) | 2.13.0 / Tesseract 5.5.4 | OK |
| openpyxl, python-docx, rapidfuzz | 3.1.5, 1.2.0, 3.14.6 | OK |
| Pillow | 13.0.0 (épinglé `<14` : `getdata` utilisé par le moteur disparaît en 14) | OK |
| FastAPI / Starlette / Uvicorn / Pydantic | 0.165.0 / 1.10.0 / 0.54.0 / 2.14.4 | OK, serveur joint depuis Linux, `ProcessPoolExecutor` OK |
| argon2-cffi, cryptography | 25.1.0, 50.0.2 | OK (Argon2id 64 Mio ≈ 0,08 s ; AES-GCM) |
| sqlcipher3-wheels | 0.5.7 (SQLCipher 4.12, SQLite 3.51) | OK (chiffrement, WAL, sauvegarde) |
| numpy | **absent** (vérifié) | — |

Résultats de la phase 0 : 66/66 tests verts sous Linux (Python 3.12, 69 s) **et sous Wine avec le runtime Windows**
(96 s) ; traitement complet `main.py fichier.xlsx source.zip` (lecture parallèle multi-processus) sous Wine :
fichier Excel produit **identique cellule par cellule** à celui produit sous Linux.

---

## 10. Tests prévus

| Niveau | Contenu |
|---|---|
| Règles métier | les 66 tests existants, inchangés, verts à chaque commit (Linux + Wine avant livraison) |
| Contrat moteur | fonctions du moteur utilisées par le serveur ; équivalence lecture serveur ↔ `engine.read_all` |
| Unitaires | import SI (détection, correspondance, écarts, doublons, identité), corrections (RIB, dates, heures, grade), anomalies, chiffrement (enveloppe, mauvais mot de passe, code de secours, altération détectée), sauvegardes/rétention/restauration, partages (jeton, expiration, révocation, masquage) |
| API | chaque route : connexion requise, CSRF, entrées invalides, messages en français ; socket sortant bloqué |
| Bout en bout | Playwright/Chromium headless sur le serveur lancé sous Wine : première connexion, import SI, import ZIP, traitement, fiche, correction, validation, export |
| Charge | 4 000 enseignants / 60 000 pages fictifs générés : grille, tableau de bord < 2 s, import SI |
| Paquet | ZIP extrait, `ControleDossiers.exe` sous Wine + Xvfb, instance unique, captures |

Qualité : `ruff` sur le nouveau code (le moteur garde son style actuel : 54 remarques `ruff`, non corrigées car le
moteur n'est pas modifié sans accord), typage progressif.

---

## Annexe A — état réel à la version 3.0.0 (livraison finale)
Écarts et ajouts par rapport à l'architecture validée en phase 0 (détails dans `docs/DECISIONS.md`) :

| Ajout | Fichiers | Décision |
|---|---|---|
| Tableau de bord, indicateurs partagés avec la grille (`?kpi=`), instantanés d'évolution (table `dashboard_snapshot`, M5) | `services/dashboard.py`, `api/dashboard.py`, `web/js/views/dashboard.js` | D-068, D-069 |
| PDF (tableau de bord, listes, guide) avec `fitz.Story` | `services/pdf.py`, `build/guide/` | D-071, D-080 |
| Exports personnalisables et modèles (`export_template`) | `services/export_custom.py`, `web/js/views/exports.js` | D-072 |
| Serveur de partage (2ᵉ Uvicorn, lecture seule) et instantané chiffré | `share_app.py`, `services/shares.py`, `web/share/` | D-073, D-074 |
| Référentiels versionnés appliqués au moteur | `services/referentials.py`, `api/referentials.py` | D-075 |
| Préférences lisibles avant connexion (port local) | `prefs.py` | D-076 |
| Thème sombre facultatif, couleur, logo | `web/css/app.css`, `core.js:applyAppearance` | D-077 |
| Garde-fous des fichiers reçus | `fileio.py` | D-079 |
| Charge 4 000 / 60 000 fictifs | `tests/load/`, `tests/app/test_charge.py` | D-078 |
| Journal des opérations : déclencheurs avant/après, annuler/rétablir/modifier (tables `operation`, `op_change`, `op_teacher`, M6) | `opctx.py`, `services/operations.py`, `services/operation_edit.py`, `api/operations.py`, `web/js/views/operations.js` | D-081 à D-084 |


## Annexe B — évolutions 3.1 → 3.10 (phase 6 : état réel au 14/12/2026)
Ajouts depuis la 3.0.0, dans l'ordre des versions (détails et preuves dans `docs/DECISIONS.md`) :

| Ajout | Fichiers | Décision |
|---|---|---|
| Visionneuse « plan technique » : zones surlignées, rotation, zoom | `services/viewer.py`, `api/viewer.py`, `web/js/views/fiche_viewer.js`, `web/js/zoomview.js` | D-085, D-094 |
| Rattachement manuel, reclassement d'une page, pièce ajoutée sur un champ, pièce changée d'enseignant | `services/reclass.py`, `api/fiche.py` | D-087, D-096 |
| Réserve des fichiers non attribués (lecture de fond, détection aux imports SI) et aperçu | `services/reserve.py`, `web/js/views/imports_files.js`, `web/js/preview.js` | D-090, D-091, D-104 |
| Profils ajoutés à la main, fusion avec le SI ; statut actif / inactif par période | `services/profiles.py`, `services/merge.py`, `services/activity.py`, `services/periods.py` | D-095, D-097 |
| Profils proposés à partir des fichiers importés, création par lot, export Excel | `services/newprofiles.py`, `api/newprofiles.py`, `views/new_profiles.js`, `views/profile_form.js` | D-144, D-146 |
| Extraction des pièces ; suppression réversible d'une pièce ou d'un profil | `services/bundles.py`, `api/bundles.py` | D-100, D-105 |
| Sauvegardes toutes les 3 minutes, export de la sauvegarde complète en arrière-plan | `services/backups.py` | D-092, D-102, D-103 |
| Sauvegardes et pièces vérifiées chaque jour, contrôle d'un fichier .cdsave | `services/verification.py`, `api/backups.py`, `views/backup_check.js` | D-145 |
| Pages d'un PDF retirées, remises ou déplacées ; pièce extraite telle que modifiée | `services/pages.py`, `api/viewer.py`, `js/pages_dialog.js` | D-147 |
| Extrait SI repéré dans « Téléchargements », noms proches, compte rendu de l'import SI | `services/si_extract.py`, `api/imports.py`, `js/views/si_extract.js` | D-148 |
| Accueil, thèmes Majorelle / Merzouga / Tadelakt, animations | `web/js/views/accueil.js`, `web/css/themes.css`, `web/css/motion.css`, `web/js/motion.js` | D-098, D-099, D-106, D-109, D-110 |
| Dictionnaires Tesseract sous un chemin sans accent (nom court Windows, sinon copie) | `paths.py:tessdata_dir` | D-107 |
| Contrôle Windows à chaque modification (GitHub Actions), paquet et version publiés automatiquement | `.github/workflows/controle-windows.yml`, `build/ci/` | D-112, D-117 |
| Diagnostic, rapport d'incident anonymisé, délais côté écran | `services/diagnostic.py`, `api/diagnostic.py` | D-113 |
| Référence figée du moteur, analyse statique, interface découpée | `tests/test_reference_moteur.py`, `ruff.toml`, `mypy.ini`, `eslint.config.mjs` | D-114 |
| Redressement des pages de travers avant lecture (moteur, avec accord) ; banc de mesure de la lecture ; fiabilité réelle par champ | `moteur/ocr_dossiers/reader.py:skew_angle`, `tests/qualite_ocr/`, `services/fiabilite.py` | D-115 |
| Accessibilité contrôlée (axe-core, 13 écrans × 6 thèmes) ; grille au clavier ; filtre global replié sur la fiche | `tests/e2e/parcours.py:audit_accessibilite`, `web/js/core.js:h` | D-116 |

Organisation actuelle du code : `app/server/api/` (routes, 17 fichiers) → `app/server/services/` (logique, 30 fichiers)
→ `moteur/ocr_dossiers/` (règles métier, inchangées sans accord) ; interface `app/web/js/views/` (une vue par onglet,
17 fichiers) sur `core.js` (création d'éléments `h()`, appels d'API, apparence) et `app.js` (navigation, filtre global).
