# Notes de version — Contrôle des dossiers vacataires

## 3.2.0 — refonte visuelle
- Nouvelle page d'accueil (connexion) qui présente l'application ; écran de premier lancement et « mot de passe oublié »
  assortis.
- Menu regroupé par étape (Pilotage, Préparer, Contrôler, Diffuser, Administrer) ; bandeau plus sobre ; boutons, champs,
  tableaux, indicateurs et fenêtres harmonisés ; lecture plus confortable. Couleurs des statuts inchangées.
- Utilisable sur téléphone ou tablette : menu ☰, filtre global repliable, journal des opérations en cartes.
- Aucune donnée ni fonction modifiée ; aucune migration.

## 3.1.0 — journal des opérations
**Nouveautés**
- Onglet **Journal des opérations** : toutes vos actions (corrections, validations, anomalies, imports SI, imports de
  pièces, rattachements, fusions, exclusions, listes d'activité, traitements OCR, référentiels, paramètres, modèles
  d'export, partages…) avec **Annuler**, **Rétablir** et, selon le cas, **Modifier**. Les opérations plus récentes qui
  dépendent de celle que vous annulez sont listées et annulées avec elle après votre confirmation. Aucune limite de
  durée ; rien n'est effacé du journal. Les actions sans retour possible (exports, instantanés, sauvegardes, mot de
  passe) y figurent pour information.
- Sur chaque fiche enseignant : « Opérations sur ce dossier (annuler / modifier) ».
- Visionneuse « plan technique » : fond quadrillé, cadre cyan, repères aux coins des zones, étiquettes plus lisibles.

**Migration des données** : automatique (tables du journal ajoutées). Les actions faites avant la 3.1 n'apparaissent
pas dans le journal.

## 3.0.0 — livraison finale (phase 4)
**Nouveautés**
- **Paramètres › Référentiels** : table des grades FR/AR, codes banques, mots-clés de classement des pièces, indices dans
  les noms de fichiers, seuil du score de fiabilité. Chaque modification crée une version (commentaire, date), toujours
  réversible (« Revenir à cette version », y compris aux valeurs d'origine). Un grade sans règle connue donne
  « Non justifié (contrôle manuel) ». « Tester le classement » sur un texte ; « Recalculer les dossiers déjà traités »
  (réutilise les lectures, rapide).
- **Paramètres › Apparence** : thème clair (par défaut) ou **sombre**, couleur principale (refusée si le texte blanc
  devient illisible), nom affiché, logo.
- **Paramètres › Général** : port local, **nouveau code de secours**, critères de priorité du tableau de bord.
- **Guide d'utilisation** (PDF, 25 pages, captures fictives), ouvrable depuis le bas de l'écran.
- Durcissement : tailles des fichiers reçus bornées, archives piégées refusées, corps de requête borné, journaux
  vérifiés sans CIN ni RIB, absence d'appel réseau vérifiée (voir `docs/SECURITE.md`).
- Test de charge : 4 000 enseignants et 60 000 pages fictifs (tableau de bord 0,2 s, grille 0,2 s côté serveur,
  1,5 s affichée dans le navigateur).

**Corrections**
- Lien de partage sans adresse réseau détectée : le nom du PC est proposé.

**Migration des données** : automatique au premier lancement (aucune table modifiée ; les référentiels d'origine restent
en vigueur tant que vous n'en enregistrez pas une nouvelle version).

## 2.3.0 — phase 3 (pilotage et diffusion)
- Tableau de bord (écran d'accueil) : 25 indicateurs cliquables, graphiques, évolution import après import, priorités,
  export PDF.
- Exports personnalisables (champs, ordre, Excel en couleurs / CSV / PDF, masquage CIN/RIB) et modèles enregistrés.
- Partage sur le réseau local en lecture seule (expiration, révocation, journal) ; instantané protégé par mot de passe.
- Migration : table `dashboard_snapshot` ajoutée.

## 2.2.1 — correctif
- Qualité de l'extrait SI : fiches suspectes, exclusions définitives mémorisées. Carte de reprise v1.8 réaffichée.

## 2.2.0 — phase 2 (fiche enseignant et traitement)
- Fiche enseignant avec visionneuse et zones surlignées ; corrections historisées ; validation ; À traiter ;
  contrôle croisé SI ↔ pièces ; journal d'audit filtrable ; sauvegardes toutes les 30 minutes et restauration ;
  reprise du fichier Excel v1.8 ; fusion des doublons.

## 2.1.0
- Listes d'activité par période, contrôle de l'autorisation de l'année universitaire, téléphones au format +212,
  alerte « RIB en notation scientifique ».

## 2.0.x — phase 1 (socle)
- Connexion et chiffrement, import SI (Excel/CSV) avec correspondance et écarts, import des pièces (ZIP ou dossier),
  traitement OCR en tâche de fond (reprise après coupure), liste des enseignants, export « Format modèle OCR »,
  paquet portable Windows.
