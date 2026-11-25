# Livraison phase 3 — Pilotage et diffusion (version 2.3.0)

## Ce qui est livré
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

## Comment tester (pas à pas)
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

## Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier (66) + application (138), Linux, Python 3.12 | **204 / 204 verts** |
| Même suite sous Wine avec le Python Windows du paquet | **204 / 204 verts** |
| Écritures dans le dossier de l'application après le parcours | aucune |
| Parcours complet dans un navigateur, paquet lancé par `ControleDossiers.exe` sous Wine : tout le parcours des phases 1-2 + tableau de bord (indicateur → grille, PDF vérifié), export personnalisé CSV + modèle, partage activé, lien ouvert par un « collègue » (CIN masquées), fiche partagée, journal, révocation, instantané ouvert depuis le disque (mauvais puis bon mot de passe) | ✅ 28 captures, dont `docs/captures/phase3/` |
| Mise à jour 2.2.1 → 2.3.0 avec données sous Wine | données conservées, migration M5, partage (serveur réseau sous Wine), exports Excel/PDF, instantané : OK |
| Le serveur de partage n'expose que `/s/<jeton>/…` ; l'application reste sur 127.0.0.1 ; partage désactivé = aucun port ouvert | vérifié par tests |

## Limites connues
- Les liens de partage ne fonctionnent que si l'application est **ouverte et déverrouillée** sur votre PC.
- Un lien n'est affiché qu'une fois (il n'est conservé que haché) : s'il est perdu, créez-en un autre et révoquez l'ancien.
- Instantané : un fichier copié ne peut pas être révoqué ; la date limite dépend de l'horloge de l'ordinateur qui
  l'ouvre. Communiquez le mot de passe par un autre canal que le fichier.
- Pièces partagées : visibles sous forme d'images des pages (un destinataire peut toujours faire une capture d'écran).
- La courbe « évolution » commence avec cette version (pas de points pour les imports antérieurs).

## Décisions prises
D-068 à D-074 dans `docs/DECISIONS.md` ; définitions des indicateurs : règle A17 de `docs/ANNEXE_A_REGLES_METIER.md`.
