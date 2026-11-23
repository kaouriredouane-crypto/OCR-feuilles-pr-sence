# Dossier de démarrage — comment lancer le projet avec Claude Code (sur le web)

Ce dossier contient tout ce dont Claude Code a besoin pour développer l'application locale de pilotage
de l'OCR des dossiers vacataires. Vous n'avez rien à installer sur votre PC de travail.

## Contenu
| Élément | À quoi il sert |
|---|---|
| `MASTER_PROMPT.md` | le cahier des charges complet (16 rubriques) — c'est le prompt principal |
| `CLAUDE.md` | les règles permanentes que Claude Code relit à chaque session |
| `docs/ANNEXE_A_REGLES_METIER.md` | toutes les règles validées ensemble (grades, contrats, RIB, CIN…) |
| `docs/ANNEXE_B_BUILD_WINDOWS.md` | comment fabriquer et tester la version Windows depuis le cloud |
| `moteur/` | le code source du moteur OCR actuel (version 1.8) |
| `referentiels/` | votre table des grades FR/AR et votre modèle Excel |
| `tests/` | 66 tests automatiques qui verrouillent les règles + documents fictifs de test |
| `build/` | scripts de fabrication du paquet Windows |

**Données personnelles** : aucun nom, CIN, RIB ni pièce réelle n'est inclus (documents de test fictifs).
Seule exception : la table des grades contient deux noms (lignes « Indemnité mensuelle »). Gardez donc le
dépôt **privé**.

## Étapes (une seule fois)
1. **Créer un dépôt GitHub privé** (github.com → New repository → nom : `controle-dossiers` → *Private*).
2. **Déposer le contenu de ce dossier** dans le dépôt : page du dépôt → *Add file* → *Upload files* →
   glisser tous les fichiers et dossiers décompressés → *Commit changes*.
3. Ouvrir **claude.ai/code** (dans le navigateur), connecter GitHub si demandé, choisir le dépôt `controle-dossiers`.
4. Coller ce message pour démarrer :

   > Lis entièrement MASTER_PROMPT.md, CLAUDE.md et les deux annexes du dossier docs/.
   > Lance les tests (tests/README.md), puis démarre la phase 0 et arrête-toi à la fin de la phase 0
   > pour que je valide l'architecture.

## Pendant le développement
- Claude Code s'arrête à la fin de chaque phase : lisez son résumé, testez le ZIP livré sur votre PC
  (extraire, double-cliquer sur `ControleDossiers.exe`), répondez avec vos remarques et des captures d'écran.
- Ne lui envoyez jamais de vraies pièces : si un cas pose problème, masquez les données personnelles.
- Si vous voulez changer une règle métier (grade, contrat, RIB…), dites-le explicitement : il doit mettre
  à jour la règle, l'annexe A et les tests ensemble.
