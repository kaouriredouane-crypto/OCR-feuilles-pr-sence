# Livraison phase 2 — Fiche enseignant et traitement (version 2.2.1, 26/11/2026)

## Correctif 2.2.1 (26/11/2026)
- **Qualité de l'extrait SI** (Imports) : fiches suspectes (« . . », lignes de test, fiches vides) ; **exclusion
  définitive** mémorisée pour tous les imports suivants, ou « C'est un vrai vacataire » ; liste des exclusions avec
  réintégration ; aussi dans « À traiter » et sur la fiche.
- **Correction** : la carte « Reprise de votre fichier v1.8 » est maintenant affichée dans Imports (elle manquait en 2.2.0).
- Visionneuse : message « Aucune pièce rattachée » au lieu d'une image cassée.


## Ce qui est livré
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

## Comment tester (pas à pas)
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

## Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier (66) + application (127), Linux, Python 3.12 | **193 / 193 verts** (2.2.1) |
| Même suite sous Wine avec le Python Windows du paquet | **193 / 193 verts** (2.2.1) |
| Les 66 tests métier après la modification du moteur (coordonnées, Q6) | verts, inchangés |
| Résultats de l'application = moteur seul (équivalence) | identiques |
| Parcours complet navigateur sur le paquet lancé par `ControleDossiers.exe` sous Wine (import, OCR, fiche, zone de signature surlignée, correction refusée puis acceptée, validation, À traiter avec motif, sauvegarde, audit, périodes) | ✅ 20 captures (`docs/captures/phase2/`), dont qualité de l'extrait SI et reprise v1.8 |
| Mise à jour 2.1.0 → 2.2.0 avec données sous Wine | dossiers conservés, anomalies calculées, zones calculées à la demande (3,3 s puis immédiat) |
| Écritures dans le dossier de l'application | aucune |

## Limites connues
- La fusion « même personne » regroupe pièces, périodes, corrections et validation sur la fiche présente dans le SI ;
  l'autre fiche est archivée (« fusionnée ») et n'apparaît plus.
- Une restauration demande de se reconnecter (avec le mot de passe valable à la date de la sauvegarde).
- Une sauvegarde complète **sans les pièces**, restaurée sur un autre PC, demandera de réimporter le ZIP des pièces.
- Le contrôle établissement / spécialité est volontairement souple (simple information) pour éviter les fausses alertes.

## Décisions de la phase 2
D-059 à D-066 dans `docs/DECISIONS.md` ; règles A14 et A15 ajoutées à l'Annexe A.
