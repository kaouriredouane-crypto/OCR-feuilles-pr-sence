# Livraison 3.4.1 — sauvegardes automatiques toutes les 3 minutes

## Ce qui est livré
| Demande | Réponse | État |
|---|---|---|
| Sauvegardes automatiques toutes les 3 minutes au lieu de 30 | Toutes les **3 minutes**, seulement si des données ont changé (copie chiffrée en arrière-plan) | ✅ |
| (conséquence) garder une journée de points de retour | Rétention : 48 dernières + **1 par heure sur 24 h** (ajout) + 1 par jour sur 30 jours + 1 par semaine sur 6 mois | ✅ |

## Comment vérifier
1. Extrayez `ControleDossiers.zip` dans un nouveau dossier, lancez `ControleDossiers.exe`, vérifiez « Version 3.4.1 ».
2. Paramètres › Sauvegardes : « Automatiques toutes les 3 minutes… ». Faites une modification, attendez 3 minutes :
   une nouvelle ligne apparaît dans « Sauvegardes automatiques ».

## Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier + application, Linux | **243 / 243 verts** (dont : intervalle de 3 minutes, palier horaire de la rétention, durée d'une sauvegarde sur la base de charge) ; parcours complet ✅ (41 captures, texte « toutes les 3 minutes » vérifié) ; même suite sous Wine avec le Python Windows du paquet : **243 / 243 verts** |
| Durée d'une sauvegarde (base fictive de 4 000 enseignants, 15,6 Mo) | 0,24 s sous Linux ; 0,47 s sous Wine (Python Windows du paquet) |
| Paquet Windows sous Wine : mise à jour 3.4.0 → 3.4.1 avec données, sauvegarde automatique au bout de 3 minutes | données conservées (8 enseignants, 1 validation) ; intervalle affiché : 3 min ; après une correction, **sauvegarde automatique créée au bout de 180 s** ; sans nouvelle modification pendant 200 s : **aucune** sauvegarde |
| Parcours complet sous Wine dans un espace réseau vide | ✅ réseau extérieur inaccessible pendant tout le parcours (41 captures) ; aucun fichier ajouté ni modifié dans le dossier de l'application |

## Bon à savoir
- Rien n'est copié si rien n'a changé : pas de sauvegarde inutile quand l'application est ouverte sans être utilisée.
- Espace disque : environ 128 fichiers au plus (au lieu de 104), chacun de la taille de la base (quelques Mo pour un
  millier d'enseignants).

## Décision
D-092 (`docs/DECISIONS.md`).
