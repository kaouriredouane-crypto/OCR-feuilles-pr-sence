# Livraison 3.4.0 — aperçu et réserve des fichiers non attribués

## Ce qui est livré
| Demande | Réponse | État |
|---|---|---|
| Avoir un aperçu du fichier pour trancher | Bouton **« Aperçu »** (ou clic sur le nom) : panneau à droite avec les pages, zoom, rotation, **Rattacher** / **Mettre en réserve**, **Suivant** / **Précédent** (flèches du clavier, Échap) | ✅ |
| Liste de réserve pour les fichiers dont l'enseignant n'existe pas dans la base | Carte **« Réserve »** : un fichier à la fois ou une sélection cochée (motif facultatif) ; visibles comme traités ; « Remettre à traiter » ; annulable | ✅ |
| Aux imports SI suivants : rattachement direct si l'enseignant correspond | Rattachement automatique si nom ET prénom dans le nom du fichier, ou n° de CIN de l'extrait trouvé dans le **contenu lu par l'OCR** (lecture de fond) ; listé dans « Rattachés depuis la réserve » + message après l'import | ✅ |
| Sinon, signaler une correspondance probable | Proposition « Correspondance possible : NOM Prénom (raison) » avec **Confirmer** / **Rejeter** (nom proche, nom et prénom trouvés dans le contenu) | ✅ |
| Après « Rattacher », la liste ne doit plus remonter en haut | Seule la ligne traitée disparaît, la position est conservée (vérifié automatiquement) | ✅ |

## Comment tester (pas à pas)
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

## Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier + application, Linux | RESULTATS_LINUX |
| Parcours complet (navigateur), Linux | RESULTATS_E2E |
| Paquet Windows sous Wine : mise à jour 3.3.0 → 3.4.0 avec données | RESULTATS_MAJ |
| Parcours complet sous Wine dans un espace réseau vide | RESULTATS_WINE |

## Bon à savoir
- La lecture de fond des fichiers en réserve n'a lieu que lorsqu'aucun traitement OCR n'est en cours ; elle reprend
  seule après un arrêt. Comptez de l'ordre d'une à quelques heures pour environ 475 fichiers scannés.
- Les rattachements automatiques depuis la réserve peuvent être annulés depuis le Journal des opérations, ou retirés
  depuis la fiche de l'enseignant (ils ne sont alors plus refaits).
- Les dossiers concernés sont recalculés au prochain traitement OCR (proposé après l'import SI).

## Décisions prises
D-090 et D-091 (`docs/DECISIONS.md`), règle A20 (Annexe A).
