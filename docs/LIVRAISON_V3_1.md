# Livraison 3.1.0 — journal des opérations et visionneuse « plan technique »

## Ce qui est livré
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

## Comment tester (pas à pas)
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

## Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier (66) + application (163), Linux | **229 / 229 verts** (dont 10 tests du journal : annuler, rétablir, cascade, liste périmée refusée, import SI, import de pièces, modifier, actions irréversibles, isolement des fils, refus sans modification) |
| Même suite sous Wine (Python Windows du paquet) | **229 / 229 verts** (deux passages complets) |
| Parcours complet sous Wine dans un espace réseau vide (35 captures), dont annulation avec dépendance puis rétablissement | ✅ réseau extérieur inaccessible pendant tout le parcours ; aucune écriture dans le dossier de l'application |
| Mise à jour 3.0.0 → 3.1.0 avec données sous Wine | données conservées (7 enseignants, validation) ; journal vide au départ (actions antérieures non journalisées) ; correction puis annulation : valeur revenue |
| Test de charge (4 000 enseignants) avec l'enregistrement du journal actif | seuils tenus (import SI 4 000 lignes < 10 s, tableau de bord < 2 s) |

## Limites connues
- Les actions faites avant la 3.1 ne figurent pas dans le journal. Si une donnée créée avant la 3.1 dépend d'une
  opération que vous voulez annuler, l'annulation est refusée avec un message clair, sans rien modifier.
- Le journal grossit avec les actions (un import SI de 4 000 lignes ≈ quelques Mo) ; la sauvegarde l'inclut.
- Annuler un traitement OCR rend les résultats précédents ; les pages déjà lues restent en cache (relecture inutile).

## Décisions prises
D-081 à D-085 (`docs/DECISIONS.md`), règle A19 (Annexe A).
