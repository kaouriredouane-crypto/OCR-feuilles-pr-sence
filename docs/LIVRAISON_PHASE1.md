# Livraison phase 1 — Socle (23/11/2026, correctif 2.0.1 du 24/11/2026)

## Version 2.1.0 (25/11/2026) — vos demandes du 25/11
- **Nouvel onglet « Périodes et autorisations »** : année universitaire en cours, semestres (bornes par département),
  import des **listes de vacataires actifs** (modes compléter / remplacer, annulation), suivi par période (actifs,
  par pôle, nouveaux, n'interviennent plus, avec/sans autorisation), personnes non reconnues dans le SI.
- **Filtre global « Période »** (actifs de la période en cours, d'une année, d'un semestre) partout, y compris l'export.
- **Contrôle des autorisations par année universitaire** : colonne « Autorisation 2026-2027 », historique par
  enseignant (détail) et par année (onglet), règle A13 de l'Annexe A. Calculé aussi pour les dossiers déjà traités.
- **Téléphones au format +212** ; **RIB illisibles** (notation scientifique d'Excel) signalés.
- Exemple fictif de liste d'activité dans le dossier `exemples`.

## Correctif 2.0.5 (24/11/2026)
- Lecture OCR environ 30 % plus rapide (Tesseract limité à un fil par lecture parallèle), résultats identiques.
- Fichiers restant à lire recalculés au redémarrage (temps restant juste après reprise des lectures v1.8).

## Correctif 2.0.4 (24/11/2026)
- Temps restant du traitement OCR réaliste (l'ancien calcul le surestimait environ du double).
- « Reprendre les lectures » de la v1.8 possible pendant un traitement ; rappel au lancement d'un traitement.
- Essai de coupure brutale réussi (reprise automatique, aucun fichier déjà lu relu, aucune erreur).

## Correctif 2.0.3 (24/11/2026)
- Import du ZIP : plus d'erreur « Method Not Allowed » après une mise à jour (écrans toujours à jour).
- Extrait SI : lecture correcte des fichiers qui mélangent deux encodages ; les accents, apostrophes et l'arabe
  abîmés dans le fichier lui-même sont signalés et corrigés **si vous cochez** « Corriger ces accents à l'import ».

## Correctif 2.0.2 (24/11/2026)
- **Mise à jour sans piège** : si une autre copie de l'application est encore ouverte, la nouvelle la remplace
  automatiquement (à partir de la 2.0.2). Depuis la 2.0.1 ou avant, un message demande de cliquer d'abord sur
  « Quitter l'application ».

## Correctif 2.0.1 (24/11/2026)
- **Extrait SI en CSV** : l'« Erreur inattendue » est corrigée (CSV Texte Unicode, CSV Windows avec caractère
  spécial, CSV Macintosh… 9 variantes testées).
- **Pièces** : nouveaux boutons **Choisir un fichier ZIP…** et **Choisir un dossier…** (avec barre de progression).
- Avertissement clair tant que l'extrait SI n'est pas importé ; les pièces importées avant sont rattachées
  automatiquement dès la validation de l'extrait.
- Dossier **exemples** (fichiers fictifs) pour s'entraîner.
- En cas d'erreur imprévue, une **référence** s'affiche (sans donnée personnelle) : il suffit de me la recopier.


## Ce qui est livré
| Fonction | État |
|---|---|
| Paquet portable `ControleDossiers.zip` (126 Mo) + `ControleDossiers.exe` | ✅ testé sous Wine |
| Première connexion : mot de passe (12 caractères min.) + code de secours affiché une fois | ✅ |
| Chiffrement : base SQLCipher, pièces, cache OCR (AES-256-GCM) ; session de 30 min ; blocage après 5 échecs | ✅ |
| Import de l'extrait SI (Excel ou CSV) : correspondance des colonnes, mémorisée ; toutes les colonnes conservées | ✅ |
| Écarts entre imports : nouveaux / modifiés champ par champ / sortis / inchangés ; doublons probables ; annulation | ✅ |
| Import du ZIP OneDrive (ou d'un dossier), dernier ZIP de Téléchargements proposé, rattachement (règle du moteur) | ✅ |
| Fichiers non attribués : rattachement à la main | ✅ |
| Traitement OCR en tâche de fond : proposition nouveaux / modifiés / incomplets, progression, temps restant, pause, reprise, annulation, reprise automatique après coupure, journal des erreurs | ✅ |
| Reprise des lectures de la v1.8 (aucune relecture) puis suppression de l'ancien dossier non chiffré | ✅ |
| Onglet Enseignants : grille, colonnes au choix (dont toutes les colonnes SI), tri, filtres, recherche, couleurs de l'Excel + icônes, badges, détail | ✅ |
| Export « Format modèle OCR » : votre disposition (Département avant Grade), couleurs, légende, détail + colonnes SI au choix | ✅ |
| Filtre global (département, pôle, statut, vacataires/permanents, nouveaux depuis…) | ✅ |
| Journal d'audit (consultation) | ✅ (filtres et export : phase 2) |
| Tableau de bord, fiche avec visionneuse, À traiter, partages, paramètres avancés, sauvegardes | ⏳ phases 2 à 4 |

## Comment tester (pas à pas)
1. Téléchargez `ControleDossiers.zip`, clic droit → **Extraire tout…** (par exemple dans `Documents`).
2. Ouvrez le dossier `ControleDossiers`, double-cliquez sur **ControleDossiers.exe**.
   Si Windows affiche « Windows a protégé votre ordinateur » : **Informations complémentaires** → **Exécuter quand même**.
3. Votre navigateur s'ouvre. Choisissez un mot de passe (au moins 12 caractères) et **notez le code de secours**.
4. **Traitement OCR** : si la carte « Lectures de l'ancienne version (v1.8) » apparaît, cliquez sur
   **Reprendre les lectures** (cela évite des heures de relecture), puis sur **Supprimer l'ancien dossier non chiffré**.
5. **Imports** → « 1. Extrait du SI » : choisissez votre fichier, **Lire le fichier**, vérifiez la correspondance des
   colonnes, **Continuer**, regardez le récapitulatif, **Valider l'import**.
6. « 2. Pièces des enseignants » : le dernier ZIP de Téléchargements est proposé → **Importer ce ZIP / dossier**
   (≈ 1 à 3 min pour 1,2 Go). Regardez la liste « Fichiers non attribués ».
7. **Traitement OCR** → **Traiter les N dossier(s) proposé(s)**. Vous pouvez fermer le navigateur : le traitement continue.
8. **Enseignants** : vérifiez les couleurs, les filtres, le bouton **Colonnes…**, cliquez sur une ligne pour le détail.
9. **Exports** → cochez éventuellement des colonnes SI → **Télécharger le fichier Excel**. Comparez avec votre fichier v1.8.
10. Pour arrêter : **Quitter l'application** (en haut à droite). Un nouveau double-clic relance tout, sans perte.

Merci de me renvoyer : vos remarques, des captures d'écran (sans données personnelles visibles), le temps de démarrage
et la durée du premier traitement.

## Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier (66 tests) + application (52 tests), Linux, Python 3.12 | **160 / 160 verts** (2.1.0) |
| Même suite sous Wine avec le Python Windows du paquet | **102 / 102 verts** (avant ajout du test de reprise v1.8, exécuté sous Linux) |
| Résultats de l'application = résultats du moteur seul (valeurs, cellules douteuses, observations) | identiques (test dédié) |
| Rattachement des fichiers = `engine.match_files` | identique (2 tests dédiés) |
| Parcours complet dans un navigateur sur le paquet lancé par `ControleDossiers.exe` sous Wine (ZIP choisi avant l'extrait SI, comme lors de votre test) | ✅ 12 captures (`docs/captures/phase2/` (captures mises à jour à chaque version)) |
| Démarrage du serveur sous Wine | ≈ 5 s |
| Second double-clic (instance unique) | rouvre le navigateur, pas de second serveur |
| Écoute réseau | 127.0.0.1 uniquement ; hôte étranger refusé (HTTP 400) |
| Écritures dans le dossier de l'application | aucune (vérifié après un parcours complet) |
| Données sur disque | chiffrées (base SQLCipher, fichiers `CDE1…`), aucune CIN dans le journal |
| Appels réseau sortants | aucun (test qui bloque toute connexion sortante) |

## Limites connues
- **Pas encore de sauvegarde automatique** (phase 2) : en phase 1, testez sans craindre de perdre un travail important.
- Doublons probables : la décision est enregistrée, la **fusion** des fiches arrive en phase 2.
- La fiche enseignant complète (visionneuse, corrections, validation) arrive en phase 2 ; en phase 1, le détail est en lecture.
- Le format du champ date « Nouveaux depuis le » suit la langue de Windows (jj/mm/aaaa sur un Windows français).
- Firefox n'est pas testé automatiquement ici (Chrome et Edge le sont, par leur moteur commun).
- Envoyer un ZIP de 1,2 Go par le bouton « envoyer » est plus lent que d'indiquer son chemin : préférez le chemin proposé.

## Décisions prises pendant la phase 1
D-033 à D-044 dans `docs/DECISIONS.md` (copie chiffrée de tous les fichiers du ZIP, JavaScript standard sans Alpine,
icônes Unicode, code précompilé et aucune écriture dans le dossier, modèle d'export construit sans modifier le
référentiel, télémétrie FastAPI désactivée, bouton Quitter au lieu d'une icône de notification, etc.).
