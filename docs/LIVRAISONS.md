# Comptes rendus de livraison (2.0 → 3.5)

Regroupement des neuf comptes rendus de livraison d'origine (phase 6 de la feuille de route, D-117), sans modification
du fond. Depuis la 3.6, chaque version est décrite dans `NOTES_DE_VERSION.md` (ce qui change pour vous) et
`DECISIONS.md` (choix techniques et preuves) ; le paquet de chaque version est publié automatiquement
(voir `ANNEXE_B_BUILD_WINDOWS.md`).

## Livraison phase 1 — Socle (23/11/2026, correctif 2.0.1 du 24/11/2026)

### Version 2.1.0 (25/11/2026) — vos demandes du 25/11
- **Nouvel onglet « Périodes et autorisations »** : année universitaire en cours, semestres (bornes par département),
  import des **listes de vacataires actifs** (modes compléter / remplacer, annulation), suivi par période (actifs,
  par pôle, nouveaux, n'interviennent plus, avec/sans autorisation), personnes non reconnues dans le SI.
- **Filtre global « Période »** (actifs de la période en cours, d'une année, d'un semestre) partout, y compris l'export.
- **Contrôle des autorisations par année universitaire** : colonne « Autorisation 2026-2027 », historique par
  enseignant (détail) et par année (onglet), règle A13 de l'Annexe A. Calculé aussi pour les dossiers déjà traités.
- **Téléphones au format +212** ; **RIB illisibles** (notation scientifique d'Excel) signalés.
- Exemple fictif de liste d'activité dans le dossier `exemples`.

### Correctif 2.0.5 (24/11/2026)
- Lecture OCR environ 30 % plus rapide (Tesseract limité à un fil par lecture parallèle), résultats identiques.
- Fichiers restant à lire recalculés au redémarrage (temps restant juste après reprise des lectures v1.8).

### Correctif 2.0.4 (24/11/2026)
- Temps restant du traitement OCR réaliste (l'ancien calcul le surestimait environ du double).
- « Reprendre les lectures » de la v1.8 possible pendant un traitement ; rappel au lancement d'un traitement.
- Essai de coupure brutale réussi (reprise automatique, aucun fichier déjà lu relu, aucune erreur).

### Correctif 2.0.3 (24/11/2026)
- Import du ZIP : plus d'erreur « Method Not Allowed » après une mise à jour (écrans toujours à jour).
- Extrait SI : lecture correcte des fichiers qui mélangent deux encodages ; les accents, apostrophes et l'arabe
  abîmés dans le fichier lui-même sont signalés et corrigés **si vous cochez** « Corriger ces accents à l'import ».

### Correctif 2.0.2 (24/11/2026)
- **Mise à jour sans piège** : si une autre copie de l'application est encore ouverte, la nouvelle la remplace
  automatiquement (à partir de la 2.0.2). Depuis la 2.0.1 ou avant, un message demande de cliquer d'abord sur
  « Quitter l'application ».

### Correctif 2.0.1 (24/11/2026)
- **Extrait SI en CSV** : l'« Erreur inattendue » est corrigée (CSV Texte Unicode, CSV Windows avec caractère
  spécial, CSV Macintosh… 9 variantes testées).
- **Pièces** : nouveaux boutons **Choisir un fichier ZIP…** et **Choisir un dossier…** (avec barre de progression).
- Avertissement clair tant que l'extrait SI n'est pas importé ; les pièces importées avant sont rattachées
  automatiquement dès la validation de l'extrait.
- Dossier **exemples** (fichiers fictifs) pour s'entraîner.
- En cas d'erreur imprévue, une **référence** s'affiche (sans donnée personnelle) : il suffit de me la recopier.


### Ce qui est livré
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

### Comment tester (pas à pas)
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

### Résultats des tests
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

### Limites connues
- **Pas encore de sauvegarde automatique** (phase 2) : en phase 1, testez sans craindre de perdre un travail important.
- Doublons probables : la décision est enregistrée, la **fusion** des fiches arrive en phase 2.
- La fiche enseignant complète (visionneuse, corrections, validation) arrive en phase 2 ; en phase 1, le détail est en lecture.
- Le format du champ date « Nouveaux depuis le » suit la langue de Windows (jj/mm/aaaa sur un Windows français).
- Firefox n'est pas testé automatiquement ici (Chrome et Edge le sont, par leur moteur commun).
- Envoyer un ZIP de 1,2 Go par le bouton « envoyer » est plus lent que d'indiquer son chemin : préférez le chemin proposé.

### Décisions prises pendant la phase 1
D-033 à D-044 dans `docs/DECISIONS.md` (copie chiffrée de tous les fichiers du ZIP, JavaScript standard sans Alpine,
icônes Unicode, code précompilé et aucune écriture dans le dossier, modèle d'export construit sans modifier le
référentiel, télémétrie FastAPI désactivée, bouton Quitter au lieu d'une icône de notification, etc.).

## Livraison phase 2 — Fiche enseignant et traitement (version 2.2.1, 26/11/2026)

### Correctif 2.2.1 (26/11/2026)
- **Qualité de l'extrait SI** (Imports) : fiches suspectes (« . . », lignes de test, fiches vides) ; **exclusion
  définitive** mémorisée pour tous les imports suivants, ou « C'est un vrai vacataire » ; liste des exclusions avec
  réintégration ; aussi dans « À traiter » et sur la fiche.
- **Correction** : la carte « Reprise de votre fichier v1.8 » est maintenant affichée dans Imports (elle manquait en 2.2.0).
- Visionneuse : message « Aucune pièce rattachée » au lieu d'une image cassée.


### Ce qui est livré
| Fonction | État |
|---|---|
| **Fiche enseignant** : identité, badges, verdicts, valeurs, observations, autorisations, périodes, données SI, historique complet | ✅ |
| **Visionneuse des pièces** : pages telles que le moteur les a lues, zoom, rotation ; clic 🔍 sur une valeur → page source avec la **zone surlignée** (case de signature du vacataire, zone de légalisation, ligne du RIB, zone MRZ de la CIN, texte) | ✅ |
| **Corrections manuelles** historisées : RIB vérifié (clé modulo 97, **refusé si faux**, banque déduite, score 100 % « saisie manuelle vérifiée »), date jj/mm/aaaa, heures cohérentes, année, CIN, grade au libellé exact de la table ; annulation | ✅ |
| **Valider le dossier** (+ commentaire), « Validé puis modifié » (bleu), validation groupée depuis la grille | ✅ |
| Raccourcis : **J / K** dossier suivant / précédent, **Ctrl + Entrée** valider | ✅ |
| **À traiter** : anomalies par type et gravité (grades, contrats, RIB 0 % / 70 %, banque, pièces manquantes, écarts SI ↔ pièces, RIB du SI illisible, corrections contredites, nouveaux non traités, autorisation de l'année) ; « traitée » / « ignorée » avec **motif obligatoire** ; filtre global appliqué | ✅ |
| **Contrôle croisé SI ↔ pièces** : CIN, RIB, banque, établissement, spécialité, privé/public (N° de Somme, CNSS), **date de naissance et sexe** lus sur la CIN | ✅ |
| **Journal d'audit** filtrable (action, texte, dates) et **exportable** (Excel) | ✅ |
| **Sauvegardes** automatiques toutes les 30 min si changement (rétention 48 / 1 par jour 30 j / 1 par semaine 6 mois), « Sauvegarder maintenant », **sauvegarde complète .cdsave** (avec ou sans pièces), **restauration** (avec sauvegarde préalable), dossier réglable | ✅ |
| **Reprise de votre fichier Excel v1.8** : valeurs différentes proposées comme corrections à confirmer, NOTE / VALIDATION → validations | ✅ |
| **Fusion des doublons** « même personne » | ✅ |
| Connexion : bouton 👁 et avertissement Verr. Maj | ✅ |
| Tableau de bord, exports personnalisables, partages | ⏳ phase 3 |

### Comment tester (pas à pas)
1. Extrayez `ControleDossiers.zip` (version **2.2.0**) dans un nouveau dossier, double-cliquez sur `ControleDossiers.exe`
   (il remplace la version ouverte ; vos données sont conservées et complétées automatiquement), connectez-vous.
   Vérifiez en bas à gauche « Version 2.2.0-phase2 ».
2. **Enseignants** → cliquez sur une ligne : la **fiche** s'ouvre. Cliquez sur 🔍 à côté de « Contrat » : la page de
   signature s'affiche avec la case du vacataire (orange) et la zone de légalisation (bleue). La première ouverture d'une
   page lue avant cette version prend quelques secondes (calcul des zones), puis c'est immédiat.
3. Corrigez une valeur avec ✎ (essayez un RIB faux : il est refusé), puis **Valider le dossier**. Revenez à la grille :
   badge « Validé ». Modifiez ensuite une valeur : ligne **bleue** « Validé puis modifié ». Touches **J / K** pour passer
   d'un dossier à l'autre.
4. **À traiter** : cliquez une file (ex. « Contrat non signé ou non légalisé »), ouvrez une fiche, marquez une anomalie
   « Traitée » ou « Ignorer » (motif obligatoire).
5. **Imports** → « Reprise de votre fichier de l'ancienne version (v1.8) » : choisissez votre Excel v1.8, regardez les
   propositions, décochez ce que vous ne voulez pas, « Appliquer la sélection ».
6. **Paramètres** → Sauvegardes : « Sauvegarder maintenant », puis « Exporter une sauvegarde complète » **avec les pièces**
   et rangez le fichier hors du PC.
7. **Journal d'audit** : filtrez par action, exportez.

### Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier (66) + application (127), Linux, Python 3.12 | **193 / 193 verts** (2.2.1) |
| Même suite sous Wine avec le Python Windows du paquet | **193 / 193 verts** (2.2.1) |
| Les 66 tests métier après la modification du moteur (coordonnées, Q6) | verts, inchangés |
| Résultats de l'application = moteur seul (équivalence) | identiques |
| Parcours complet navigateur sur le paquet lancé par `ControleDossiers.exe` sous Wine (import, OCR, fiche, zone de signature surlignée, correction refusée puis acceptée, validation, À traiter avec motif, sauvegarde, audit, périodes) | ✅ 20 captures (`docs/captures/phase2/`), dont qualité de l'extrait SI et reprise v1.8 |
| Mise à jour 2.1.0 → 2.2.0 avec données sous Wine | dossiers conservés, anomalies calculées, zones calculées à la demande (3,3 s puis immédiat) |
| Écritures dans le dossier de l'application | aucune |

### Limites connues
- La fusion « même personne » regroupe pièces, périodes, corrections et validation sur la fiche présente dans le SI ;
  l'autre fiche est archivée (« fusionnée ») et n'apparaît plus.
- Une restauration demande de se reconnecter (avec le mot de passe valable à la date de la sauvegarde).
- Une sauvegarde complète **sans les pièces**, restaurée sur un autre PC, demandera de réimporter le ZIP des pièces.
- Le contrôle établissement / spécialité est volontairement souple (simple information) pour éviter les fausses alertes.

### Décisions de la phase 2
D-059 à D-066 dans `docs/DECISIONS.md` ; règles A14 et A15 ajoutées à l'Annexe A.

## Livraison phase 3 — Pilotage et diffusion (version 2.3.0)

### Ce qui est livré
| Fonction | État |
|---|---|
| **Tableau de bord** (écran d'accueil) : 25 indicateurs par groupe (population, dossiers, contrats, grades, RIB, contrôles), **chacun cliquable** → liste exacte dans la grille (bandeau « Retirer ce filtre ») | ✅ |
| Graphiques : pièces manquantes les plus fréquentes, avancement de la validation, secteur public / privé, score moyen par département, **évolution import après import** (enseignants, nouveaux, sortis, % complets) | ✅ |
| **Priorités** : dossiers à traiter en premier, critères au choix (« Critères… ») ; clic → fiche | ✅ |
| Filtre global (département, pôle, période, statut, population) appliqué partout ; **export PDF** du tableau de bord (indicateurs, graphiques, priorités) | ✅ |
| **Exports personnalisables** : champs à cocher (identité, extrait SI, contrôle des pièces, statuts, périodes, autorisations), **ordre** ↑ ↓, restriction à un indicateur, **Excel en couleurs** / CSV / PDF, **masquage CIN / RIB** (coché par défaut) | ✅ |
| **Modèles d'export** enregistrables, modifiables, supprimables ; fournis : « Paie », « COMEX », « Dossiers incomplets » ; un modèle reste valable si le SI renomme ses colonnes | ✅ |
| **Partage sur le réseau local** : interrupteur « Partage actif », liens en lecture seule (rubriques, périmètre figé, expiration, CIN/RIB masqués sauf case, pièces sur option), **révocation en un clic**, **journal des consultations** (date, IP, rubrique), liste des liens et statut | ✅ |
| **Instantané protégé** : un fichier HTML chiffré par mot de passe, à envoyer par messagerie, ouvrable sans réseau, avec date limite | ✅ |
| Export « Format modèle OCR » | inchangé |
| Paramètres avancés, guide utilisateur PDF, tests de charge | ⏳ phase 4 |

### Comment tester (pas à pas)
1. Extrayez `ControleDossiers.zip` (version **2.3.0**) dans un nouveau dossier et double-cliquez sur
   `ControleDossiers.exe` (il remplace la version ouverte ; vos données sont conservées). Connectez-vous : le
   **Tableau de bord** s'affiche. Vérifiez en bas à gauche « Version 2.3.0-phase3 ».
2. Cliquez sur un indicateur (ex. « Non signés ») : la grille n'affiche que ces enseignants. « Retirer ce filtre ».
3. Changez le département en haut : tout le tableau de bord suit. « Exporter en PDF ».
4. « Critères… » (carte Priorités) : décochez / cochez, enregistrez.
5. **Exports** → « Export personnalisé » : choisissez le modèle « Paie », ajoutez un champ, montez-le avec ↑, format
   Excel, « Télécharger ». Ouvrez le fichier : couleurs et feuille « Légende ». Essayez « Enregistrer comme nouveau modèle ».
6. **Partages** → « Activer le partage ». Windows peut afficher l'alerte du pare-feu : cochez **seulement
   « Réseaux privés »** puis « Autoriser l'accès ». Créez un lien (ex. destinataire « Test », rubriques Tableau de bord
   + Liste), copiez-le, ouvrez-le **sur un autre PC du même réseau** (ou sur ce PC). Revenez : « Journal » montre la
   consultation ; « Révoquer » : le lien affiche aussitôt « Lien indisponible ». « Désactiver le partage » en fin d'essai.
7. **Partages** → « Instantané protégé » : titre, mot de passe (10 caractères au moins), « Créer l'instantané ». Ouvrez
   le fichier téléchargé (double-clic) : il demande le mot de passe, puis affiche le tableau de bord et la liste.

### Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier (66) + application (138), Linux, Python 3.12 | **204 / 204 verts** |
| Même suite sous Wine avec le Python Windows du paquet | **204 / 204 verts** |
| Écritures dans le dossier de l'application après le parcours | aucune |
| Parcours complet dans un navigateur, paquet lancé par `ControleDossiers.exe` sous Wine : tout le parcours des phases 1-2 + tableau de bord (indicateur → grille, PDF vérifié), export personnalisé CSV + modèle, partage activé, lien ouvert par un « collègue » (CIN masquées), fiche partagée, journal, révocation, instantané ouvert depuis le disque (mauvais puis bon mot de passe) | ✅ 28 captures, dont `docs/captures/phase3/` |
| Mise à jour 2.2.1 → 2.3.0 avec données sous Wine | données conservées, migration M5, partage (serveur réseau sous Wine), exports Excel/PDF, instantané : OK |
| Le serveur de partage n'expose que `/s/<jeton>/…` ; l'application reste sur 127.0.0.1 ; partage désactivé = aucun port ouvert | vérifié par tests |

### Limites connues
- Les liens de partage ne fonctionnent que si l'application est **ouverte et déverrouillée** sur votre PC.
- Un lien n'est affiché qu'une fois (il n'est conservé que haché) : s'il est perdu, créez-en un autre et révoquez l'ancien.
- Instantané : un fichier copié ne peut pas être révoqué ; la date limite dépend de l'horloge de l'ordinateur qui
  l'ouvre. Communiquez le mot de passe par un autre canal que le fichier.
- Pièces partagées : visibles sous forme d'images des pages (un destinataire peut toujours faire une capture d'écran).
- La courbe « évolution » commence avec cette version (pas de points pour les imports antérieurs).

### Décisions prises
D-068 à D-074 dans `docs/DECISIONS.md` ; définitions des indicateurs : règle A17 de `docs/ANNEXE_A_REGLES_METIER.md`.

## Livraison finale — phase 4 : Paramètres et finitions (version 3.0.0)

Livrables (MASTER_PROMPT § 14) : `ControleDossiers.zip` (dossier portable, ≈ 130 Mo, sans donnée réelle),
`Guide_utilisation.pdf` (25 pages, captures fictives ; aussi dans le ZIP et ouvrable depuis l'application),
`NOTES_DE_VERSION.md` (aussi dans le ZIP).

### Ce qui est livré
| Fonction | État |
|---|---|
| **Paramètres › Référentiels** : table des grades FR/AR (règle reconnue affichée pour chaque libellé), codes banques, mots-clés de classement (+ « Tester le classement »), indices de nom de fichier, seuil du score — **historisés et réversibles**, « Recalculer les dossiers déjà traités » | ✅ |
| **Paramètres › Apparence** : thème clair (défaut) ou sombre, couleur principale (contrôle de lisibilité), nom affiché, logo | ✅ |
| **Paramètres › Général** : mot de passe, **nouveau code de secours**, lectures OCR en parallèle, **port local**, critères de priorité | ✅ |
| **Guide d'utilisation PDF** en français, illustré (installation, SmartScreen, raccourci, première connexion, imports, traitement, fiche, corrections, exports, partages et pare-feu, sauvegardes, problèmes courants) | ✅ |
| **Notes de version** | ✅ |
| **Durcissement sécurité** : fichiers reçus bornés, archives piégées refusées, corps de requête borné, absence d'appel réseau vérifiée, journaux sans CIN ni RIB, audit des dépendances (aucune vulnérabilité connue) — `docs/SECURITE.md` | ✅ |
| **Test de charge** 4 000 enseignants / 60 000 pages fictifs | ✅ |

### Comment tester (pas à pas)
1. Extrayez `ControleDossiers.zip` dans un **nouveau** dossier, double-cliquez sur `ControleDossiers.exe` : il remplace la
   version ouverte ; vos données sont conservées. Vérifiez en bas à gauche « Version 3.0.0 ». Cliquez sur
   « Guide d'utilisation (PDF) » en bas de l'écran.
2. **Paramètres › Référentiels** : choisissez « Table des grades FR/AR », « + Ajouter un grade », saisissez un libellé,
   « Enregistrer une nouvelle version » (avec un commentaire). La colonne « Règle reconnue » indique comment le libellé est
   compris. Dans l'historique, « Revenir à cette version » sur « Origine » rétablit la table livrée.
3. **Référentiels › Mots-clés** : collez le texte d'une page dans « Tester le classement ».
4. **Paramètres › Apparence** : essayez le thème sombre, puis revenez au thème clair ; ajoutez éventuellement votre logo.
5. **Paramètres › Général** : « Créer un nouveau code de secours… » si vous souhaitez remplacer l'ancien (notez le nouveau).

### Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier (66) + application (153), Linux, Python 3.12 | **219 / 219 verts** |
| Même suite sous Wine avec le Python Windows du paquet | **219 / 219 verts** (dont le test de charge) |
| Parcours complet dans un navigateur, paquet lancé par `ControleDossiers.exe` sous Wine, **dans un espace réseau vide** (aucune interface réseau hormis la boucle locale) : 10 onglets, import, OCR, fiche, corrections, validation, À traiter, périodes, tableau de bord, exports, partage ouvert par un « collègue », révocation, instantané, référentiels, apparence, sauvegarde, audit | ✅ 32 captures ; réseau extérieur inaccessible pendant tout le parcours |
| Mise à jour 2.3.0 → 3.0.0 avec données sous Wine | données conservées (7 enseignants, validation, modèles, partages), référentiels d'origine en vigueur, recalcul depuis le cache en moins d'une seconde |
| Démarrage (Wine, PC de test) | 5,6 à 5,8 s (exigence : < 10 s) |
| Écritures dans le dossier de l'application | aucune (vérifié fichier par fichier) |

### Définition de « terminé » (MASTER_PROMPT § 15)
- [x] Les 10 onglets fonctionnent selon le § 7, en français, sur le paquet portable testé sous Wine.
- [x] Tous les tests passent (règles métier + nouveaux tests), y compris le test de charge.
- [x] Aucun appel réseau sortant à l'exécution (vérifié), aucune API payante, aucun CDN.
- [x] Connexion, chiffrement au repos, code de secours, expiration de session opérationnels.
- [x] Partages : jeton, expiration, révocation, masquage par défaut, journal ; serveur LAN coupé par défaut.
- [x] Sauvegardes 30 min (si changement) + rétention + restauration testée.
- [x] Nouveaux / modifiés / sortis gérés partout (badges, filtres, KPI, historique).
- [x] Exports personnalisables + modèles + export « Format modèle OCR » identique à l'existant.
- [x] Guide utilisateur et notes de version livrés ; `docs/` à jour (architecture, décisions, Annexe A).

### Limites connues
- Le programme n'est pas signé numériquement (avertissement SmartScreen au premier lancement, expliqué dans le guide).
- La durée de l'OCR de 60 000 pages réelles dépend du PC (estimation affichée pendant le traitement) ; le test de
  charge porte sur tout le reste de l'application.
- Le thème sombre est une option ; le thème clair reste conseillé pour un travail prolongé sur les pièces.
- Modifier un référentiel ne change pas les verdicts déjà calculés tant que vous ne lancez pas « Recalculer ».

### Décisions prises
D-075 à D-080 dans `docs/DECISIONS.md` ; règle A18 dans l'Annexe A ; mesures de sécurité dans `docs/SECURITE.md`.

## Livraison 3.1.0 — journal des opérations et visionneuse « plan technique »

### Ce qui est livré
| Fonction | État |
|---|---|
| **Onglet « Journal des opérations »** : toutes les actions, filtrables (type, état, dates, texte) ; **Annuler**, **Rétablir**, **Modifier**, **Ouvrir** | ✅ |
| **Dépendances** : les opérations plus récentes qui dépendent de celle annulée sont listées et annulées ensemble, après confirmation ; tout ou rien | ✅ |
| Actions couvertes : corrections, retours à la valeur lue, validations (seules ou groupées), anomalies, imports SI (et leur annulation), imports de pièces, rattachements de fichiers, doublons et fusions, exclusions / réintégrations SI, listes d'activité, périodes, traitements OCR (dont recalcul), référentiels, apparence et paramètres, critères de priorité, modèles d'export, partages, reprise v1.8 | ✅ |
| **Modifier** : correction (valeur, commentaire), validation (commentaire), anomalie (motif), exclusion (motif), rattachement (autre enseignant) | ✅ |
| Actions sans retour possible (exports, instantanés, sauvegardes, mot de passe, port local) affichées avec leur raison | ✅ |
| **Fiche enseignant** : « Opérations sur ce dossier (annuler / modifier) » | ✅ |
| **Visionneuse « plan technique »** (maquette validée) | ✅ |
| Guide d'utilisation : nouveau chapitre 19 (28 pages) ; notes de version | ✅ |

### Comment tester (pas à pas)
1. Extrayez `ControleDossiers.zip` dans un nouveau dossier, lancez `ControleDossiers.exe` (vos données sont conservées),
   vérifiez « Version 3.1.0 » en bas à gauche.
2. Ouvrez une fiche, corrigez une valeur (✎), puis validez le dossier.
3. Onglet **Journal des opérations** : sur la ligne de la correction, **Annuler**. La fenêtre indique que la validation
   (plus récente) en dépend et propose d'annuler les 2 opérations : confirmez. La fiche revient à la valeur lue, sans
   validation.
4. En haut du journal, la ligne « Annulation : … » : **Rétablir**. La correction et la validation reviennent.
5. Sur une correction en vigueur : **Modifier**, changez la valeur, enregistrez.
6. Sur la fiche : déroulez « Opérations sur ce dossier ».
7. Cliquez 🔍 à côté de « Contrat » : la visionneuse « plan technique » montre les zones avec leurs étiquettes.

### Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier (66) + application (163), Linux | **229 / 229 verts** (dont 10 tests du journal : annuler, rétablir, cascade, liste périmée refusée, import SI, import de pièces, modifier, actions irréversibles, isolement des fils, refus sans modification) |
| Même suite sous Wine (Python Windows du paquet) | **229 / 229 verts** (deux passages complets) |
| Parcours complet sous Wine dans un espace réseau vide (35 captures), dont annulation avec dépendance puis rétablissement | ✅ réseau extérieur inaccessible pendant tout le parcours ; aucune écriture dans le dossier de l'application |
| Mise à jour 3.0.0 → 3.1.0 avec données sous Wine | données conservées (7 enseignants, validation) ; journal vide au départ (actions antérieures non journalisées) ; correction puis annulation : valeur revenue |
| Test de charge (4 000 enseignants) avec l'enregistrement du journal actif | seuils tenus (import SI 4 000 lignes < 10 s, tableau de bord < 2 s) |

### Limites connues
- Les actions faites avant la 3.1 ne figurent pas dans le journal. Si une donnée créée avant la 3.1 dépend d'une
  opération que vous voulez annuler, l'annulation est refusée avec un message clair, sans rien modifier.
- Le journal grossit avec les actions (un import SI de 4 000 lignes ≈ quelques Mo) ; la sauvegarde l'inclut.
- Annuler un traitement OCR rend les résultats précédents ; les pages déjà lues restent en cache (relecture inutile).

### Décisions prises
D-081 à D-085 (`docs/DECISIONS.md`), règle A19 (Annexe A).

## Livraison 3.3.0 — reclassement des pièces, ajout manuel, tableau de bord « cabinet »

### Ce qui est livré
| Demande | Réponse | État |
|---|---|---|
| Rattacher un fichier non attribué donnait « Choisissez un enseignant dans la liste proposée » | Cause trouvée (liste de suggestions partagée, vidée au moment du choix) ; liste propre à chaque ligne, choix mémorisé. Même correction dans Périodes et autorisations | ✅ |
| Un CV classé « diplôme » par l'OCR → champ CV « Non » : pouvoir changer l'affectation de la pièce | Visionneuse de la fiche : **« Type de cette page »** (ou toute la pièce) → CV… ; dossier recalculé aussitôt, sans relecture ; page marquée ✎ ; annulable | ✅ |
| Modifier le champ | Inchangé : correction manuelle ✎ toujours possible et prioritaire | ✅ |
| Importer un fichier directement sur un champ | Bouton **📎** à côté des champs liés à une pièce → fichier rattaché, classé dans ce type, lu par l'OCR ; annulable | ✅ |
| Tableau de bord premium, KPI niveau grands cabinets, davantage de KPI | Refonte selon IBCS (ISO 24896) : messages clés, 5 indicateurs phares avec écart et tendance, **Prêts pour paiement**, entonnoir, conformité, Pareto, matrice des départements, note PDF de synthèse | ✅ |

### Comment tester (pas à pas)
1. Extrayez `ControleDossiers.zip` dans un nouveau dossier, lancez `ControleDossiers.exe` (vos données sont conservées),
   vérifiez « Version 3.3.0 » en bas à gauche.
2. **Rattachement** : Imports › « Fichiers non attribués » : tapez 2 lettres du nom, choisissez dans la liste,
   « Rattacher » : le fichier disparaît de la liste.
3. **Reclassement** : ouvrez la fiche du dossier dont le CV a été pris pour un diplôme, cliquez 🔍 à côté de
   « Diplôme » (ou ouvrez la pièce dans la liste des pièces), sous la page choisissez « CV », cochez « toute la pièce »
   si besoin, « Appliquer » : le champ CV passe à « Oui ».
4. **Ajout** : sur une fiche où une pièce manque, cliquez 📎 à côté du champ, choisissez le fichier, « Ajouter et
   lire » ; attendez « Pièce lue » : le champ est mis à jour.
5. **Tableau de bord** : lisez les « Messages clés », cliquez sur « Prêts pour paiement » (liste exacte), cliquez sur
   une ligne de la matrice des départements (filtre), puis « Exporter en PDF ».
6. Journal des opérations : les lignes « Reclassement de pièce » et « Pièce ajoutée à la main » ont un bouton Annuler.

### Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier + application, Linux | **236 / 236 verts** (dont 5 tests du reclassement et de l'ajout de pièce, tableau de bord « cabinet », PDF sans fonds fantômes) ; même suite sous Wine avec le Python Windows du paquet : **236 / 236 verts** |
| Parcours complet (navigateur), Linux | ✅ 39 captures : rattachement d'un fichier non attribué par la liste de suggestions, reclassement d'une page en CV (CV → « Oui », page marquée ✎) puis retour au classement automatique, ajout d'une pièce sur le champ CV (lue, CV → « Oui »), tableau de bord (≥ 5 graphiques, indicateur cliqué → liste exacte, note PDF) |
| Paquet Windows sous Wine : mise à jour 3.2.0 → 3.3.0 avec données | données conservées (7 enseignants, 1 validation, 24 opérations du journal) ; tableau de bord : 5 indicateurs phares, 5 messages clés, 3 départements ; reclassement d'une pièce en CV : CV « Non » → « Oui », annulation depuis le journal : « Non » ; note PDF générée |
| Parcours complet sous Wine dans un espace réseau vide | ✅ réseau extérieur inaccessible pendant tout le parcours (39 captures) ; aucun fichier ajouté ni modifié dans le dossier de l'application |

### À valider par vous
- **Définition de « Prêt pour paiement »** : contrat signé et légalisé **et** RIB certain (100 %) **et** autorisation de
  l'année présente. Dites-moi s'il faut ajouter (grade conforme ? dossier complet ? validation ?) ou retirer un critère.

### Limites connues
- Les courbes de tendance et les écarts « ▲ / ▼ » se construisent à partir des prochains imports SI et lectures OCR
  (les calculs antérieurs à la 3.3 ne contiennent pas tous les indicateurs : « première mesure »).
- Le reclassement recalcule le dossier à partir des lectures déjà faites ; si une pièce n'a jamais été lue, il
  s'appliquera à sa lecture.

### Décisions prises
D-087 à D-089 (`docs/DECISIONS.md`), règle A17 complétée (Annexe A).

## Livraison 3.4.0 — aperçu et réserve des fichiers non attribués

### Ce qui est livré
| Demande | Réponse | État |
|---|---|---|
| Avoir un aperçu du fichier pour trancher | Bouton **« Aperçu »** (ou clic sur le nom) : panneau à droite avec les pages, zoom, rotation, **Rattacher** / **Mettre en réserve**, **Suivant** / **Précédent** (flèches du clavier, Échap) | ✅ |
| Liste de réserve pour les fichiers dont l'enseignant n'existe pas dans la base | Carte **« Réserve »** : un fichier à la fois ou une sélection cochée (motif facultatif) ; visibles comme traités ; « Remettre à traiter » ; annulable | ✅ |
| Aux imports SI suivants : rattachement direct si l'enseignant correspond | Rattachement automatique si nom ET prénom dans le nom du fichier, ou n° de CIN de l'extrait trouvé dans le **contenu lu par l'OCR** (lecture de fond) ; listé dans « Rattachés depuis la réserve » + message après l'import | ✅ |
| Sinon, signaler une correspondance probable | Proposition « Correspondance possible : NOM Prénom (raison) » avec **Confirmer** / **Rejeter** (nom proche, nom et prénom trouvés dans le contenu) | ✅ |
| Après « Rattacher », la liste ne doit plus remonter en haut | Seule la ligne traitée disparaît, la position est conservée (vérifié automatiquement) | ✅ |

### Comment tester (pas à pas)
1. Extrayez `ControleDossiers.zip` dans un nouveau dossier, lancez `ControleDossiers.exe` (vos données sont conservées),
   vérifiez « Version 3.4.0 » en bas à gauche.
2. Imports › « Fichiers non attribués » : descendez au milieu de la liste, cliquez « Réserve » sur une ligne : la ligne
   disparaît, la liste ne bouge pas.
3. Cliquez « Aperçu » sur un fichier : le panneau s'ouvre ; « Suivant » ou flèche droite ; « Rattacher » ou « Mettre en
   réserve » : le fichier suivant s'affiche aussitôt.
4. Cochez plusieurs fichiers (ou la case de l'en-tête après un filtre), « Mettre en réserve la sélection… », motif.
5. Carte « Réserve » : la ligne « Contenu lu par l'OCR : x / y » avance en arrière-plan (cliquez « Actualiser »). Les
   propositions apparaissent en jaune : « Confirmer » ou « Rejeter ».
6. Au prochain import de l'extrait SI, un message indique les fichiers de la réserve rattachés automatiquement.

### Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier + application, Linux | **241 / 241 verts** (dont 5 nouveaux tests de la réserve : mise en réserve, retour, annulation ; CIN trouvé dans le contenu → rattaché ; nom et prénom → proposé, confirmer / rejeter ; import SI suivant ; lecture de fond) ; même suite sous Wine avec le Python Windows du paquet : **241 / 241 verts** |
| Parcours complet (navigateur), Linux | ✅ 41 captures, dont : liste de 23 fichiers, « Réserve » sur une ligne en bas de liste → **position conservée** ; aperçu (image affichée) → « Mettre en réserve » → le fichier suivant s'affiche ; sélection cochée + motif ; lecture de fond 22 / 22 ; CIN reconnu → rattaché ; proposition « ESSAI Omar » confirmée ; import SI suivant → « Réserve : 1 fichier(s) rattaché(s) automatiquement » |
| Paquet Windows sous Wine : mise à jour 3.3.0 → 3.4.0 avec données | données conservées (7 enseignants, 1 validation, 29 opérations du journal) ; envoi d'un ZIP de 23 fichiers fictifs, mise en réserve, aperçu d'un fichier non lu (image de la page) ; **lecture de fond par le paquet Windows : 23 fichiers en 9 s**, CIN reconnu → rattaché, 1 proposition |
| Parcours complet sous Wine dans un espace réseau vide | ✅ réseau extérieur inaccessible pendant tout le parcours (41 captures) ; aucun fichier ajouté ni modifié dans le dossier de l'application |

### Bon à savoir
- La lecture de fond des fichiers en réserve n'a lieu que lorsqu'aucun traitement OCR n'est en cours ; elle reprend
  seule après un arrêt. Comptez de l'ordre d'une à quelques heures pour environ 475 fichiers scannés.
- Les rattachements automatiques depuis la réserve peuvent être annulés depuis le Journal des opérations, ou retirés
  depuis la fiche de l'enseignant (ils ne sont alors plus refaits).
- Les dossiers concernés sont recalculés au prochain traitement OCR (proposé après l'import SI).

### Décisions prises
D-090 et D-091 (`docs/DECISIONS.md`), règle A20 (Annexe A).

## Livraison 3.4.1 — sauvegardes automatiques toutes les 3 minutes

### Ce qui est livré
| Demande | Réponse | État |
|---|---|---|
| Sauvegardes automatiques toutes les 3 minutes au lieu de 30 | Toutes les **3 minutes**, seulement si des données ont changé (copie chiffrée en arrière-plan) | ✅ |
| (conséquence) garder une journée de points de retour | Rétention : 48 dernières + **1 par heure sur 24 h** (ajout) + 1 par jour sur 30 jours + 1 par semaine sur 6 mois | ✅ |

### Comment vérifier
1. Extrayez `ControleDossiers.zip` dans un nouveau dossier, lancez `ControleDossiers.exe`, vérifiez « Version 3.4.1 ».
2. Paramètres › Sauvegardes : « Automatiques toutes les 3 minutes… ». Faites une modification, attendez 3 minutes :
   une nouvelle ligne apparaît dans « Sauvegardes automatiques ».

### Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier + application, Linux | **243 / 243 verts** (dont : intervalle de 3 minutes, palier horaire de la rétention, durée d'une sauvegarde sur la base de charge) ; parcours complet ✅ (41 captures, texte « toutes les 3 minutes » vérifié) ; même suite sous Wine avec le Python Windows du paquet : **243 / 243 verts** |
| Durée d'une sauvegarde (base fictive de 4 000 enseignants, 15,6 Mo) | 0,24 s sous Linux ; 0,47 s sous Wine (Python Windows du paquet) |
| Paquet Windows sous Wine : mise à jour 3.4.0 → 3.4.1 avec données, sauvegarde automatique au bout de 3 minutes | données conservées (8 enseignants, 1 validation) ; intervalle affiché : 3 min ; après une correction, **sauvegarde automatique créée au bout de 180 s** ; sans nouvelle modification pendant 200 s : **aucune** sauvegarde |
| Parcours complet sous Wine dans un espace réseau vide | ✅ réseau extérieur inaccessible pendant tout le parcours (41 captures) ; aucun fichier ajouté ni modifié dans le dossier de l'application |

### Bon à savoir
- Rien n'est copié si rien n'a changé : pas de sauvegarde inutile quand l'application est ouverte sans être utilisée.
- Espace disque : environ 128 fichiers au plus (au lieu de 104), chacun de la taille de la base (quelques Mo pour un
  millier d'enseignants).

### Décision
D-092 (`docs/DECISIONS.md`).

## Livraison 3.5.0 — fiche corrigée, extraction, profils et statuts manuels, Accueil, interface premium

### Ce qui est livré
| Demande | Réponse | État |
|---|---|---|
| « Appliquer » le type d'une page ne fait rien (1ʳᵉ capture) | Cause : une pièce du dossier jamais lue par l'OCR empêchait le recalcul. Désormais la lecture est lancée aussitôt, puis le dossier est recalculé avec le type choisi | ✅ |
| Fichiers sans option de changement de type (2ᵉ capture) | Pièce rattachée mais jamais lue : pages comptées, « non lue », type modifiable, bandeau + « Lire maintenant » | ✅ |
| Rotation : la page sort du cadre ; zoom peu pratique (3ᵉ capture) | Rotation centrée, page entière ; « Largeur » / « Page » ; Ctrl + molette sous le curseur, double-clic, glisser, % | ✅ |
| Extraire une, plusieurs ou toutes les pièces d'un vacataire | « ⤓ Extraire les pièces… » (fichier ou ZIP) et ⤓ sur la pièce affichée | ✅ |
| Statut actif / inactif modifiable par période (en cours ou passée) | « Statut actif / inactif par période… » sur la fiche ; conflits avec les listes importées signalés pour décision | ✅ |
| Ajouter un profil à la main | « + Ajouter un enseignant » ; gardé, puis fusionné au SI quand il y apparaît | ✅ |
| Affecter un fichier à un autre professeur (cas AMINE Mohamed) | « Changer d'enseignant… » ; le rattachement automatique ne le remet plus | ✅ |
| Modifier nom et prénom | ✎ à côté du nom ; gardé par les imports SI suivants | ✅ |
| Page d'accueil premium (rubrique) | Rubrique **Accueil**, premier écran après connexion | ✅ |
| UX premium, animations | Transitions de vue, silhouettes de chargement, verre dépoli, retours tactiles, apparitions élastiques, compteurs animés | ✅ |

### Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier + application, Linux | **248 / 248 verts** (dont 5 nouveaux tests : profil manuel gardé puis fusionné, nom protégé, pièce changée d'enseignant + extraction, statut par période + conflit, reclassement d'une pièce jamais lue) ; même suite sous Wine : **248 / 248 verts** |
| Parcours complet (navigateur), Linux | ✅ 45 captures : accueil, profil ajouté, nom modifié, statut imposé, extraction ZIP, pièce changée d'enseignant, pièce jamais lue (pages, rotation dans le cadre vérifiée, type imposé → lecture → CV « Oui ») |
| Paquet Windows sous Wine : mise à jour 3.4.1 → 3.5.0 avec données | données conservées (8 enseignants, 1 validation) ; accueil, profil, renommage, statut par période, extraction (3 fichiers), pièce déplacée avec recalcul des deux dossiers |
| Parcours complet sous Wine dans un espace réseau vide | ✅ réseau extérieur inaccessible (45 captures) ; aucun fichier ajouté ni modifié dans le dossier de l'application |

### Bon à savoir
- Les fichiers extraits ne sont plus chiffrés : rangez-les en lieu sûr.
- Le cas AMINE Mohamed vient de la règle de rattachement automatique (nom ET prénom présents dans le nom du fichier,
  dans n'importe quel ordre) ; la règle n'a pas été modifiée sans votre accord. Pour l'éviter à l'avenir, il est possible
  d'exiger l'ordre « nom puis prénom » : dites-le moi si vous le souhaitez.

### Décisions prises
D-093 à D-100 (`docs/DECISIONS.md`), règle A21 (Annexe A).
