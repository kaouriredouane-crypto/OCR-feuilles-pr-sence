# Livraison 3.5.0 — fiche corrigée, extraction, profils et statuts manuels, Accueil, interface premium

## Ce qui est livré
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

## Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier + application, Linux | **248 / 248 verts** (dont 5 nouveaux tests : profil manuel gardé puis fusionné, nom protégé, pièce changée d'enseignant + extraction, statut par période + conflit, reclassement d'une pièce jamais lue) ; même suite sous Wine : **248 / 248 verts** |
| Parcours complet (navigateur), Linux | ✅ 45 captures : accueil, profil ajouté, nom modifié, statut imposé, extraction ZIP, pièce changée d'enseignant, pièce jamais lue (pages, rotation dans le cadre vérifiée, type imposé → lecture → CV « Oui ») |
| Paquet Windows sous Wine : mise à jour 3.4.1 → 3.5.0 avec données | données conservées (8 enseignants, 1 validation) ; accueil, profil, renommage, statut par période, extraction (3 fichiers), pièce déplacée avec recalcul des deux dossiers |
| Parcours complet sous Wine dans un espace réseau vide | ✅ réseau extérieur inaccessible (45 captures) ; aucun fichier ajouté ni modifié dans le dossier de l'application |

## Bon à savoir
- Les fichiers extraits ne sont plus chiffrés : rangez-les en lieu sûr.
- Le cas AMINE Mohamed vient de la règle de rattachement automatique (nom ET prénom présents dans le nom du fichier,
  dans n'importe quel ordre) ; la règle n'a pas été modifiée sans votre accord. Pour l'éviter à l'avenir, il est possible
  d'exiger l'ordre « nom puis prénom » : dites-le moi si vous le souhaitez.

## Décisions prises
D-093 à D-100 (`docs/DECISIONS.md`), règle A21 (Annexe A).
