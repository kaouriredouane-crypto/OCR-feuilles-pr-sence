# Livraison finale — phase 4 : Paramètres et finitions (version 3.0.0)

Livrables (MASTER_PROMPT § 14) : `ControleDossiers.zip` (dossier portable, ≈ 130 Mo, sans donnée réelle),
`Guide_utilisation.pdf` (25 pages, captures fictives ; aussi dans le ZIP et ouvrable depuis l'application),
`NOTES_DE_VERSION.md` (aussi dans le ZIP).

## Ce qui est livré
| Fonction | État |
|---|---|
| **Paramètres › Référentiels** : table des grades FR/AR (règle reconnue affichée pour chaque libellé), codes banques, mots-clés de classement (+ « Tester le classement »), indices de nom de fichier, seuil du score — **historisés et réversibles**, « Recalculer les dossiers déjà traités » | ✅ |
| **Paramètres › Apparence** : thème clair (défaut) ou sombre, couleur principale (contrôle de lisibilité), nom affiché, logo | ✅ |
| **Paramètres › Général** : mot de passe, **nouveau code de secours**, lectures OCR en parallèle, **port local**, critères de priorité | ✅ |
| **Guide d'utilisation PDF** en français, illustré (installation, SmartScreen, raccourci, première connexion, imports, traitement, fiche, corrections, exports, partages et pare-feu, sauvegardes, problèmes courants) | ✅ |
| **Notes de version** | ✅ |
| **Durcissement sécurité** : fichiers reçus bornés, archives piégées refusées, corps de requête borné, absence d'appel réseau vérifiée, journaux sans CIN ni RIB, audit des dépendances (aucune vulnérabilité connue) — `docs/SECURITE.md` | ✅ |
| **Test de charge** 4 000 enseignants / 60 000 pages fictifs | ✅ |

## Comment tester (pas à pas)
1. Extrayez `ControleDossiers.zip` dans un **nouveau** dossier, double-cliquez sur `ControleDossiers.exe` : il remplace la
   version ouverte ; vos données sont conservées. Vérifiez en bas à gauche « Version 3.0.0 ». Cliquez sur
   « Guide d'utilisation (PDF) » en bas de l'écran.
2. **Paramètres › Référentiels** : choisissez « Table des grades FR/AR », « + Ajouter un grade », saisissez un libellé,
   « Enregistrer une nouvelle version » (avec un commentaire). La colonne « Règle reconnue » indique comment le libellé est
   compris. Dans l'historique, « Revenir à cette version » sur « Origine » rétablit la table livrée.
3. **Référentiels › Mots-clés** : collez le texte d'une page dans « Tester le classement ».
4. **Paramètres › Apparence** : essayez le thème sombre, puis revenez au thème clair ; ajoutez éventuellement votre logo.
5. **Paramètres › Général** : « Créer un nouveau code de secours… » si vous souhaitez remplacer l'ancien (notez le nouveau).

## Résultats des tests
| Vérification | Résultat |
|---|---|
| Règles métier (66) + application (153), Linux, Python 3.12 | **219 / 219 verts** |
| Même suite sous Wine avec le Python Windows du paquet | **219 / 219 verts** (dont le test de charge) |
| Parcours complet dans un navigateur, paquet lancé par `ControleDossiers.exe` sous Wine, **dans un espace réseau vide** (aucune interface réseau hormis la boucle locale) : 10 onglets, import, OCR, fiche, corrections, validation, À traiter, périodes, tableau de bord, exports, partage ouvert par un « collègue », révocation, instantané, référentiels, apparence, sauvegarde, audit | ✅ 32 captures ; réseau extérieur inaccessible pendant tout le parcours |
| Mise à jour 2.3.0 → 3.0.0 avec données sous Wine | données conservées (7 enseignants, validation, modèles, partages), référentiels d'origine en vigueur, recalcul depuis le cache en moins d'une seconde |
| Démarrage (Wine, PC de test) | 5,6 à 5,8 s (exigence : < 10 s) |
| Écritures dans le dossier de l'application | aucune (vérifié fichier par fichier) |

## Définition de « terminé » (MASTER_PROMPT § 15)
- [x] Les 10 onglets fonctionnent selon le § 7, en français, sur le paquet portable testé sous Wine.
- [x] Tous les tests passent (règles métier + nouveaux tests), y compris le test de charge.
- [x] Aucun appel réseau sortant à l'exécution (vérifié), aucune API payante, aucun CDN.
- [x] Connexion, chiffrement au repos, code de secours, expiration de session opérationnels.
- [x] Partages : jeton, expiration, révocation, masquage par défaut, journal ; serveur LAN coupé par défaut.
- [x] Sauvegardes 30 min (si changement) + rétention + restauration testée.
- [x] Nouveaux / modifiés / sortis gérés partout (badges, filtres, KPI, historique).
- [x] Exports personnalisables + modèles + export « Format modèle OCR » identique à l'existant.
- [x] Guide utilisateur et notes de version livrés ; `docs/` à jour (architecture, décisions, Annexe A).

## Limites connues
- Le programme n'est pas signé numériquement (avertissement SmartScreen au premier lancement, expliqué dans le guide).
- La durée de l'OCR de 60 000 pages réelles dépend du PC (estimation affichée pendant le traitement) ; le test de
  charge porte sur tout le reste de l'application.
- Le thème sombre est une option ; le thème clair reste conseillé pour un travail prolongé sur les pièces.
- Modifier un référentiel ne change pas les verdicts déjà calculés tant que vous ne lancez pas « Recalculer ».

## Décisions prises
D-075 à D-080 dans `docs/DECISIONS.md` ; règle A18 dans l'Annexe A ; mesures de sécurité dans `docs/SECURITE.md`.
