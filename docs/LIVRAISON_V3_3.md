# Livraison 3.3.0 — reclassement des pièces, ajout manuel, tableau de bord « cabinet »

## Ce qui est livré
| Demande | Réponse | État |
|---|---|---|
| Rattacher un fichier non attribué donnait « Choisissez un enseignant dans la liste proposée » | Cause trouvée (liste de suggestions partagée, vidée au moment du choix) ; liste propre à chaque ligne, choix mémorisé. Même correction dans Périodes et autorisations | ✅ |
| Un CV classé « diplôme » par l'OCR → champ CV « Non » : pouvoir changer l'affectation de la pièce | Visionneuse de la fiche : **« Type de cette page »** (ou toute la pièce) → CV… ; dossier recalculé aussitôt, sans relecture ; page marquée ✎ ; annulable | ✅ |
| Modifier le champ | Inchangé : correction manuelle ✎ toujours possible et prioritaire | ✅ |
| Importer un fichier directement sur un champ | Bouton **📎** à côté des champs liés à une pièce → fichier rattaché, classé dans ce type, lu par l'OCR ; annulable | ✅ |
| Tableau de bord premium, KPI niveau grands cabinets, davantage de KPI | Refonte selon IBCS (ISO 24896) : messages clés, 5 indicateurs phares avec écart et tendance, **Prêts pour paiement**, entonnoir, conformité, Pareto, matrice des départements, note PDF de synthèse | ✅ |

## Comment tester (pas à pas)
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

## Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier + application, Linux | **236 / 236 verts** (dont 5 tests du reclassement et de l'ajout de pièce, tableau de bord « cabinet », PDF sans fonds fantômes) ; même suite sous Wine avec le Python Windows du paquet : **236 / 236 verts** |
| Parcours complet (navigateur), Linux | ✅ 39 captures : rattachement d'un fichier non attribué par la liste de suggestions, reclassement d'une page en CV (CV → « Oui », page marquée ✎) puis retour au classement automatique, ajout d'une pièce sur le champ CV (lue, CV → « Oui »), tableau de bord (≥ 5 graphiques, indicateur cliqué → liste exacte, note PDF) |
| Paquet Windows sous Wine : mise à jour 3.2.0 → 3.3.0 avec données | données conservées (7 enseignants, 1 validation, 24 opérations du journal) ; tableau de bord : 5 indicateurs phares, 5 messages clés, 3 départements ; reclassement d'une pièce en CV : CV « Non » → « Oui », annulation depuis le journal : « Non » ; note PDF générée |
| Parcours complet sous Wine dans un espace réseau vide | ✅ réseau extérieur inaccessible pendant tout le parcours (39 captures) ; aucun fichier ajouté ni modifié dans le dossier de l'application |

## À valider par vous
- **Définition de « Prêt pour paiement »** : contrat signé et légalisé **et** RIB certain (100 %) **et** autorisation de
  l'année présente. Dites-moi s'il faut ajouter (grade conforme ? dossier complet ? validation ?) ou retirer un critère.

## Limites connues
- Les courbes de tendance et les écarts « ▲ / ▼ » se construisent à partir des prochains imports SI et lectures OCR
  (les calculs antérieurs à la 3.3 ne contiennent pas tous les indicateurs : « première mesure »).
- Le reclassement recalcule le dossier à partir des lectures déjà faites ; si une pièce n'a jamais été lue, il
  s'appliquera à sa lecture.

## Décisions prises
D-087 à D-089 (`docs/DECISIONS.md`), règle A17 complétée (Annexe A).
