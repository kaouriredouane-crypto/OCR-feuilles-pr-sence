# Questions ouvertes — fin de phase 0 (23/11/2026)

> **État au 23/11/2026 : toutes les questions ont reçu une réponse.** Historique conservé ci-dessous.

Chaque question indique ma **recommandation**. Répondez simplement « OK pour tout » ou par numéro (« Q3 : B »).

---

### Q1 — Chiffrement au repos (décision structurante) — ✅ VALIDÉE le 23/11/2026 : option A
**Recommandé : A.**
- **A. SQLCipher pour la base + AES-256-GCM pour le cache OCR, les pièces et les sauvegardes**, clé de données
  enveloppée par le mot de passe (Argon2id) ET par le code de secours. Testé sous Wine : fonctionne.
  *Risque* : la roue Windows `sqlcipher3-wheels` est maintenue par un développeur indépendant (licence zlib). Si
  elle disparaissait, la version figée dans le paquet continue de fonctionner ; plan B = option C.
- B. Tout en AES-GCM applicatif champ par champ dans une base SQLite normale : plus de recherche ni de tri indexés
  sur les champs chiffrés → tableau de bord et grille lents. Déconseillé.
- C. Base SQLite normale tenue en mémoire, enregistrée chiffrée (AES-GCM) à intervalles : simple, mais risque de
  perdre les dernières minutes en cas de coupure, et mémoire plus élevée. Plan B seulement.

### Q2 — Travail de fond après expiration de la session — ✅ VALIDÉE le 23/11/2026 : recommandation retenue
Après 30 min d'inactivité, l'écran se verrouille (connexion demandée). **Recommandé** : la clé de données reste en
mémoire du serveur tant que l'application est ouverte, pour que l'OCR, les sauvegardes et le partage LAN
continuent. Elle n'est jamais écrite sur disque ; « Quitter l'application » l'efface.
Alternative : tout s'arrête à l'expiration (l'OCR d'une nuit serait interrompu).

### Q3 — Conserver une copie des pièces ? — ✅ VALIDÉE le 23/11/2026 : option A
La visionneuse doit pouvoir afficher les pièces même si le ZIP a été déplacé ou supprimé de « Téléchargements ».
**Recommandé : A.**
- **A.** Copie **chiffrée** des seuls fichiers rattachés, dédupliquée (un fichier identique n'est stocké qu'une fois).
  Ordre de grandeur : 1 à 5 Mo par enseignant → 4 à 20 Go pour 4 000 enseignants. Pouvez-vous indiquer la taille
  d'un ZIP OneDrive actuel et son nombre d'enseignants ?
  *Information reçue le 23/11/2026* : un ZIP actuel pèse 1 253 109 Ko (≈ 1,2 Go). Avec le volume doublé
  (§ 10), l'option A occuperait **environ 2,5 à 3 Go** (déduplication entre ZIP successifs). En attente du choix A/B.
- B. On garde seulement le chemin du ZIP : pas de place utilisée, mais la visionneuse affichera « ZIP introuvable »
  s'il a été déplacé.

### Q4 — Format des sauvegardes (décision structurante) — ✅ VALIDÉE le 23/11/2026 : recommandation retenue
**Recommandé** :
- Sauvegardes automatiques (30 min, rétention demandée) : **base seule** (copie chiffrée cohérente via l'API de
  sauvegarde SQLCipher), dans `%LOCALAPPDATA%\ControleDossiers\sauvegardes` ou un dossier choisi dans Paramètres.
- « Exporter une sauvegarde complète » : un fichier `.cdsave` (ZIP) contenant la base chiffrée, le trousseau de
  clés enveloppées, et — case à cocher — les pièces chiffrées. Restauration possible avec le mot de passe **ou** le
  code de secours valables au moment de la sauvegarde. Le cache OCR n'est pas sauvegardé (il se reconstruit).

### Q5 — Ancien cache OCR de la version 1.x (suppression = décision à valider) — ✅ VALIDÉE le 23/11/2026 : reprise puis suppression proposée avec confirmation
La v1.8 a laissé un cache **en clair** dans `%LOCALAPPDATA%\ControleDossiers\cache` (texte complet des pièces lues).
**Recommandé** : au premier lancement, proposer « Reprendre les lectures déjà faites » → elles sont chiffrées dans le
nouveau cache (aucune relecture OCR, gain de plusieurs heures), puis proposer de **supprimer l'ancien dossier en
clair** (avec confirmation). Acceptez-vous cette reprise puis cette suppression proposée ?

### Q6 — Zones surlignées dans la visionneuse : petite modification du moteur (phase 2) — ✅ VALIDÉE le 23/11/2026 : modification autorisée (sans effet sur les règles)
Le moteur repère la case de signature, la zone de légalisation, les lignes RIB et MRZ, mais **ne garde pas leurs
coordonnées**. **Recommandé** : m'autoriser une modification **sans aucun effet sur les règles ni sur les verdicts**
— conserver ces coordonnées dans le résultat de lecture. Les 66 tests restent inchangés et verts ; j'en ajoute.
Le cache est relu une seule fois pour les pages de contrat (comme lors des évolutions v1.3–v1.8).
Sans accord : surlignage des seules lignes de texte retrouvées (RIB, MRZ), pas de cadre signature/légalisation.

### Q7 — Pôle — ✅ VALIDÉE le 23/11/2026 : colonne SI si elle existe, sinon table dans Paramètres
Le filtre « Pôle » (Santé : médecine, médecine dentaire, pharmacie ; autres pôles) : est-ce une **colonne de
l'extrait SI**, ou faut-il une table « Département d'attache → Pôle » à remplir dans Paramètres ?
**Recommandé** : si la colonne existe, l'utiliser ; sinon table de correspondance dans Paramètres.

### Q8 — Extrait SI — ✅ VALIDÉE le 23/11/2026 : titres reçus (ARCHITECTURE § 3.2), une seule feuille, Excel ET CSV acceptés
Pouvez-vous envoyer **seulement la ligne des titres** de l'extrait SI (aucune donnée), et préciser : Excel ou CSV ?
une seule feuille ? existe-t-il un **matricule** unique ? les colonnes CIN, RIB, banque y figurent-elles ?

### Q9 — Export « Format modèle OCR » — ✅ VALIDÉE le 23/11/2026
**Recommandé** : le fichier produit contient les **valeurs affichées** (corrections manuelles incluses), une
colonne « Département d'attache » juste après « Grade » (comme votre fichier de travail actuel), et la colonne
NOTE / VALIDATION remplie par « Validé le jj/mm/aaaa – commentaire ». D'accord ?

### Q10 — Reprise de votre travail v1.x (migration) — ✅ VALIDÉE le 23/11/2026 : phase 2
Import d'un Excel déjà produit par la v1.8 (valeurs + NOTE / VALIDATION → validations). **Recommandé** : en
phase 2 (avec les validations et les corrections), plutôt qu'en phase 1. D'accord ?

### Q11 — Poste de travail — ✅ réponse du 23/11/2026 : Windows 11 + Chrome, mais ne pas se limiter à un seul Windows ni à un seul navigateur
Version de Windows (10 ou 11) et navigateur par défaut (Edge, Chrome, Firefox) ? L'application vise Windows 10/11
et Edge/Chrome récents. Le PC a-t-il des restrictions (antivirus d'entreprise, exécutables bloqués) ?

### Q12 — Mot de passe — appliqué par défaut : 12 caractères minimum (D-027)
**Recommandé** : au moins 12 caractères (une phrase de passe est idéale), pas d'autre contrainte imposée.

---

## Questions ajoutées après réception des titres SI (23/11/2026)

### Q13 — Contrôle croisé date de naissance / sexe avec la CIN (nouveau contrôle) — ✅ VALIDÉE le 23/11/2026
La zone MRZ de la CIN contient la date de naissance (validée par chiffre de contrôle) et le sexe. Le moteur sait
lire la date (`extract.parse_mrz`) mais ne la compare à rien. **Recommandé** : ajouter un contrôle croisé SI ↔ CIN
(écart = anomalie « à vérifier »), sans modifier le moteur ni aucune règle existante. D'accord ?

### Q14 — Colonne « Status » — ✅ réponse du 23/11/2026 : Vacataire / Permanent (pas un indicateur de sortie)
Que contient-elle (ex. « Vacataire » / « Permanent », « Actif » / « Inactif ») ? Si elle indique un départ, faut-il
s'en servir pour le statut « Sorti », en plus de l'absence de la personne dans l'extrait ?

### Q15 — Identité d'un enseignant sans matricule (décision structurante) — ✅ VALIDÉE le 23/11/2026
**Recommandé** : N CNIE › N passeport › nom + prénom normalisés, avec ajout automatique d'un matricule si le
nouveau SI en fournit un (voir ARCHITECTURE § 3.2). Une CIN corrigée dans le SI entre deux imports est détectée
(même nom, CIN différente) et proposée comme « doublon probable » à confirmer, jamais fusionnée sans vous.

### Q16 — Enseignants « Permanent » dans l'extrait SI — ✅ VALIDÉE le 23/11/2026 : seulement conservés et filtrables
La colonne « Status » distingue Vacataire / Permanent. Les permanents doivent-ils être contrôlés comme les
vacataires (mêmes pièces attendues, même traitement OCR), ou seulement conservés et filtrables ?
**Recommandé** : tous conservés ; filtre « Statut SI » partout ; aucune règle de pièces modifiée sans votre accord.
