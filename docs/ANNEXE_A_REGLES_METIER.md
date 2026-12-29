# Annexe A — Règles métier validées (moteur OCR v1.0 → v1.8)

Chaque règle a été demandée ou validée par l'utilisateur. Les tests correspondants sont indiqués entre crochets.
**Aucune de ces règles ne doit changer sans son accord.**

---

## A1. Sources et rattachement des fichiers
- Source = ZIP téléchargé depuis OneDrive (ou dossier) ; tous les sous-dossiers sont lus ; noms de fichiers ZIP
  non UTF-8 réparés (cp437 → utf-8 / cp850). Formats : PDF, JPG, JPEG, PNG, TIFF, BMP, WEBP, DOCX (+ images collées).
- Un fichier appartient à un enseignant si **nom ET prénom** apparaissent dans le nom du fichier **ou d'un dossier
  parent**, sans tenir compte des accents, de la casse, de l'ordre ni des séparateurs ; tolérance de frappe
  (similarité ≥ 88 % pour les mots de 5 lettres et plus).
- Fichier qui ne correspond qu'au nom (sans le prénom) : **non utilisé**, signalé « fichier possible à vérifier ».
- **Tous les fichiers d'un même enseignant sont lus** ; fichiers non attribués listés à part.
- **Pièces en double** (3.40.1, D-159, accord de l'utilisateur du 29/12/2026 [tests/app/test_doublons_pieces.py]) : un même
  contenu (même empreinte) rattaché plusieurs fois au même enseignant ne compte qu'une fois (exemplaire rattaché à la main,
  sinon le premier importé) ; retiré du dossier, il l'est avec ses exemplaires rattachés automatiquement. Même nom de
  fichier, contenus différents : les deux pièces sont gardées et signalées dans le journal de la lecture.

## A2. Lecture
- PDF avec couche texte **visible** (≥ 40 caractères) : texte natif (fiable à 100 %). Sinon rendu 300 dpi + OCR.
  **3.13 (D-121, accord de l'utilisateur)** : une couche texte surtout **invisible** (mode de rendu 3 : lecture posée
  sous l'image par un copieur ou un logiciel de numérisation) est ignorée ; la page est lue par l'OCR comme une page
  scannée. Une pièce lue avant cette règle est vérifiée (PDF rouvert, sans OCR) et relue seulement si elle a une telle
  couche [tests/test_couche_invisible.py].
- Correction manuelle (type de page imposé, pièce changée d'enseignant) : recalcul immédiat si toutes les pièces du
  dossier sont lues selon les règles actuelles ; sinon lecture OCR des pièces non lues ou à relire, puis recalcul
  [tests/app/test_relecture_correction.py].
- OCR Tesseract : détection d'orientation (OSD) ; on essaie la page telle quelle, puis la rotation OSD, puis (si la
  qualité reste < 60) les autres rotations ; on garde la meilleure. Langue `ara+fra` si écriture arabe détectée,
  sinon `fra+ara`. Modèles `tessdata_best` pour fra/ara.
- Avant l'OSD, une page légèrement de travers (inclinaison estimée entre 0,8° et 8°) est redressée (3.9,
  [tests/test_redressement.py]) ; l'angle est gardé par page (`skew`) pour la visionneuse.
- Éclairage inégal (papier sombre < 75 % du papier clair ; 3.36, D-154 [tests/test_eclairage.py]) : la page est lue telle
  quelle et avec l'éclairage corrigé (table autour de la feuille effacée) ; la lecture corrigée est gardée seulement si elle
  donne plus de texte sûr. Une page déjà lue avant cette règle est vérifiée sans OCR, et relue seulement si elle a une ombre.
- Lecture faible (confiance < 80 ; 3.40, D-158 [tests/test_relecture_faible.py]) : la page déjà redressée et tournée est
  relue après nettoyage (filtre médian puis contraste et contours, ou contraste et contours seuls) ; la lecture nettoyée
  est gardée seulement si elle donne au moins 5 % de texte sûr en plus. Chacun de ses nombres de moins de 10 chiffres
  doit se retrouver dans la lecture non nettoyée ou dans une relecture de son seul mot (chiffres seulement, image non
  nettoyée) ; sinon ses chiffres deviennent « ? » (valeur absente, donc à vérifier). Une page déjà lue avant cette
  règle est relue une fois si sa confiance enregistrée est faible.
- Cache des lectures par empreinte du fichier (+ version de lecture) : un fichier déjà lu n'est jamais relu ;
  seules les pages concernées par une nouvelle détection (signatures v3, RIB v2) sont relues ; en 3.28 (RIB v2)
  les fichiers qui contiennent une page bancaire sont relus une fois (3ᵉ lecture de la ligne du RIB).
- Arabe : l'OCR peut rendre les mots à l'envers ; normalisation des formes de alif/hamza/ta marbuta/ya.

## A3. Classement des pages (type de pièce)
Score par mots-clés FR/AR + indices du nom de fichier : CIN, RIB, CV, DIPLOME, AUTORISATION, ATT_TRAVAIL,
ATT_ORDRE, ATT_RETRAITE, ENGAGEMENT, CONTRAT, AUTRE. Règles particulières :
- Une décision de l'Ordre qui cite un diplôme reste « Attestation de l'Ordre ».
- **Déclaration sur l'honneur (DSH)** (règle du 24/12/2026, D-143) : une page titrée « Déclaration sur l'honneur » ou un fichier
  nommé « … DSH » est un « Engagement sur l'honneur », **jamais une autorisation**, même si elle cite l'autorisation ou se
  trouve dans un dossier « Autorisations… ». Un fichier nommé « … AUTORISATION DSH » est classé page par page, d'après le
  titre. [tests/test_declaration_honneur.py]
- Un CV liste beaucoup d'années en début de ligne → bonus CV (sauf document officiel).
- Page sans type qui suit un CV (texte natif) → CV ; page sans type qui suit un contrat → contrat.
- Le modèle réel UPM « **Convention d'encadrement à durée déterminée** » est un contrat
  (« UPM PEDAGOGIQUE SA », « Ci-après "Le Médecin" », « Toutes les parties de la convention doivent être
  paraphées… »). [test_contrats::test_classement_convention_upm]

## A4. Colonnes et valeurs (modèle Excel)
Colonnes retrouvées **par leur titre** (ligne 2), quelle que soit leur position ; colonnes absentes créées à la fin.
| Champ | Règle |
|---|---|
| Nom, Prénom, Grade | **saisis depuis le SI, jamais modifiés** |
| Département d'attache | **saisi depuis le SI, jamais modifié, jamais utilisé dans les contrôles** [test_excel] |
| Établissement (D) | autorisation / attestation de travail > CV (fonction actuelle, sigles développés : FMDR, FMPM…) ; le contrat n'est jamais une source |
| Diplômes (E) | liste « année libellé » tirée du CV (hors bac, thèse, participation…), sinon titres lus sur les diplômes |
| Spécialité (F) | dictionnaire de 78 spécialités FR/AR, priorité aux pièces officielles |
| N° CIN (G) | voir A6 |
| Privé/public (H) | mots-clés publics/privés + n° PPR (= public) |
| I | types trouvés parmi Engagement / Attestation de retraite / Attestation de l'Ordre / Autorisation, sinon « Non » |
| J Contrat | voir A8 |
| K Diplômes | Oui / Non / « À vérifier » (le CV cite des diplômes mais aucune copie reconnue) |
| L CV | Oui / Non |
| M | Attestation de travail / de l'Ordre, sinon « Non » |
| N–R Autorisation | voir A7 |
| S Observations | pièces manquantes, contradictions, valeurs douteuses, fichiers possibles, fichiers illisibles |
| T Score | moyenne des champs : 100 % confirmé (chiffre de contrôle, texte natif ou deux pièces concordantes), 70 % lu une fois, 30 % douteux, 0 % absent ; < 80 % = ligne jaune |
| NOTE / VALIDATION | notes de l'utilisateur : jamais modifiées (voir A11) |
| Contrôle grade | voir A5 |
| RIB, Score RIB, Banque | voir A9 |

Conflits entre pièces : pièces officielles > CV (autorisation > attestation travail/Ordre > CIN > CV) ; entre deux
pièces officielles, la plus récente ; chaque conflit est écrit dans les observations.

## A5. Contrôle du grade [test_grades]
- Le grade SI (colonne Grade) est comparé aux pièces ; verdict : **Conforme** (vert) / **Non conforme → proposé : …**
  (rouge, le grade SI est surligné en rouge) / **Non justifié** (orange). Le grade SI n'est jamais modifié.
- Le grade SI est rapproché de la table (libellé FR ou AR, tolérance de frappe ≥ 82 %).
- **Les grades proposés sont toujours au libellé exact de la table de correspondance** ; profession incertaine :
  « « libellé 1 » ou « libellé 2 » (profession à vérifier) ». [test_propositions_toujours_au_libelle_exact_de_la_table]
- Faits détectés dans les pièces de la personne (pas le contrat ni le RIB) : rang universitaire, profession,
  employeur public de santé, diplômes et métiers.
- **Priorité** : 1) rang universitaire (PES, habilité, agrégé, assistant…) ; 2) employeur public de santé
  (→ « Médecin de la santé publique ») ; 3) diplôme le plus élevé. Si plusieurs lignes restent possibles, le grade
  SI est accepté s'il en fait partie. Grade spécialiste > généraliste, dentiste spécialiste > dentiste, doctorat > master.
- Lignes « Indemnité mensuelle » : conformes dès que le PES est prouvé.
- **Rang qui appartient à quelqu'un d'autre** : ignoré s'il est sur la ligne (ou les 2 lignes précédentes) d'un
  directeur de thèse, encadrant, jury, rapporteur, visa, signature ; ou d'un bloc de signature (« Le Doyen / Pr Y /
  PES ») **sauf** si c'est l'émetteur (« Le Doyen … atteste que le Pr X, PES ») ; dans un document de doctorant,
  aucun rang n'est attribué à la personne. [test_infirmiere_doctorante]
- **Qualificatif final arabe/français prioritaire** : « أستاذ التعليم العالي **المبرز** » = agrégé (pas PES),
  « … مساعد » = assistant, « … مؤهل » = habilité ; « Professeur agrégé de l'enseignement supérieur » = agrégé ;
  « Professeur de l'enseignement supérieur assistant » = assistant. [test_grade ids « مبرز », « FR : … »]
- **Profession** (médecin / dentiste / pharmacien / non-médecin), dans cet ordre :
  1. **Établissement émetteur** de l'attestation de travail ou de l'autorisation (en-tête + phrase « Le Doyen de la
     Faculté … atteste que ») : faculté des sciences, des lettres, de droit, FST, ENS, ENSA, ENCG, EST, écoles
     d'ingénieurs (FR/AR) → **non-médecin** quelle que soit la spécialité ; faculté de médecine dentaire → dentiste ;
     faculté de pharmacie → pharmacien ; faculté de médecine et de pharmacie, CHU/CHR/hôpital, ministère de la Santé →
     santé (médecin ou pharmacien, précisé par la spécialité). [test_grade ids « Fac. … »]
  2. Mentions explicites (médecin, chirurgien-dentiste, pharmacien… ; « Médecin Colonel » d'un signataire ignoré).
  3. **Spécialité** (Cardiologie → médecin, Parodontologie → dentiste, Pharmacie galénique → pharmacien,
     Biochimie/Microbiologie → médecin OU pharmacien, Soins infirmiers/Kiné/Sage-femme → paramédical).
  4. Faculté citée dans les pièces ; discipline hors santé.
  5. **Paramédical** (infirmier, sciences infirmières, ISPITS, sage-femme, technicien de santé) → non-médecin, sauf
     diplôme de médecin/dentiste/pharmacien prouvé.
  - « Non-médecin » seulement sur **preuve positive** ; sinon « Conforme (profession non vérifiée) ».
- « Doctorant(e) » n'est jamais « Doctorat ».

## A6. CIN [test_rib_cin]
- Zone MRZ (verso) : n° CIN validé par le **chiffre de contrôle global** ; dates validées par leur chiffre de
  contrôle ; un caractère illisible n'est corrigé **que s'il était illisible et que la correction est unique**.
- Recto : « N° ZZ999999 » (jamais le « CAN 000000 ») ; confusions I/1, O/0, B/8, S/5 sur les lettres de tête.
- **Colonne G : le n° seulement s'il est certain** (chiffres de contrôle, ou même n° lu sur deux pages, ou — 3.11 —
  même n° lu dans la zone MRZ **et** imprimé « N° … » sur la carte, caractère pour caractère, sans conversion lettre ↔
  chiffre dans la zone MRZ) ; sinon « Oui » (carte présente) ; « Non » si aucune carte. CIN expirée → observation.
  Nom de la MRZ différent → observation.
- Zone de remplissage de la ligne 2 de la MRZ (positions 19 à 29, au moins 5 « < ») : C, E, K, A lus → « < » (3.11) ;
  prénom de la MRZ arrêté au premier « << » (lettres parasites ignorées).

## A7. Autorisation (N–R)
- Année universitaire « 20xx-20xx » ; heures en clair (FR/AR) ; **cohérence obligatoire : total = heures/semaine ×
  semaines** [tests/test_lecture_rib_heures.py] (3.28, D-137, accord de l'utilisateur du 21/12/2026) :
  - les trois valeurs lues et cohérentes → certaines ;
  - sinon, une **autre combinaison cohérente** est cherchée parmi tous les nombres lus pour chaque champ
    (1 ≤ h/sem ≤ 40, 1 ≤ semaines ≤ 52) : retenue « lue » (70 %) si elle est unique, orange s'il y en a plusieurs,
    avec la note « combinaison cohérente retenue parmi les nombres lus » ;
  - sinon, le **total est déduit** = heures/semaine × semaines, **en orange** avec une note « à vérifier » (si un total
    incohérent avait été lu, heures/semaine et semaines passent aussi en orange) ;
  - un total lu seul (sans heures/semaine ni semaines) n'est jamais complété.
- Formulaire arabe manuscrit : lecture des zones à gauche des libellés imprimés (encre bleue isolée) ; valeurs
  acceptées seulement plausibles et cohérentes ; sinon cases vides **orange** + « Autorisation présente – heures à
  saisir manuellement ». Heures/semaine et semaines ne sont jamais devinées (seul le total peut être calculé, ci-dessus).
- Encadrants de stage (« encadrement des stagiaires ») : O, P, Q = « N/A – Encadrement ».
- Date N = date valide la plus récente de l'autorisation ; dates futures ou < 2000 rejetées et signalées.

## A7 bis. Autorisation non requise (dispense) — 3.16, accord de l'utilisateur du 18/12/2026 [test_dispense_autorisation, tests/app/test_dispense.py]
- **Privé/public** prend trois valeurs : **Public**, **Privé**, **Militaire**. Militaire est détecté sur les pièces
  (Forces Armées Royales, FAR, hôpital militaire, HMIMV, santé militaire, gendarmerie royale, « militaire », et leurs
  équivalents arabes) ; il l'emporte sur « public » quand ses indices sont au moins aussi nombreux que ceux du privé.
  Correction manuelle possible comme pour les autres valeurs.
- **Secteur privé** : autorisation **non requise** (vert, « Autorisation non requise (secteur privé) »).
- **Public ou militaire** : autorisation **non requise** (vert) si le dossier contient une **attestation de retraite**
  ou une **démission acceptée** (nouveau type de pièce « Démission acceptée » : document officiel d'acceptation de la
  démission / radiation des cadres).
- **Public ou militaire avec seulement un engagement sur l'honneur ou une attestation de l'Ordre** : dispense
  **à confirmer** (orange, « Autorisation non requise ? (…) – à confirmer »). Un clic sur la fiche
  (« ✓ Confirmer : autorisation non requise ») la passe au vert ; la confirmation est conservée comme une correction
  manuelle (historisée, annulable, jamais écrasée par une relance OCR).
- **Secteur inconnu** : autorisation **exigée** (règle inchangée).
- Dispense : « Autorisation » retirée des pièces manquantes et les cases N–R ne comptent pas dans le score du dossier.
  Les verdicts de l'année (A13) affichent la dispense à la place de « Aucune autorisation ».

## A8. Contrat : signature du vacataire ET légalisation [test_contrats]
- **Contrat valide = signé par le vacataire ET signature légalisée.** La signature de l'université n'est pas exigée.
- Case du vacataire repérée par un libellé **imprimé** court : « Le Vacataire », « L'intervenant », « Le Professeur »,
  « **LE MEDECIN** », « Lu et approuvé » (faible), « المتعاقد »… ; établissement : « Le Président », « Pour
  l'Université », « UPM PEDAGOGIQUE SA »… Dans chaque colonne, le libellé **le plus bas** est retenu. Ne sont jamais
  des libellés : les mots écrits en encre bleue/rouge (manuscrit, cachets), les lignes d'articles, « ci-après »,
  « d'une/d'autre part », et le texte des cachets de légalisation (« par délégation », « légalisation », « en notre
  présence », « annexe administrative », « arrondissement », « conseil communal », « بتفويض », « مصادق »).
- Mesure de l'encre manuscrite après effacement du texte imprimé sûr, des traits et des cachets rouges ; l'encre
  bleue/violette compte toujours comme manuscrite. Si une **ligne de signature** est trouvée sous le libellé : la
  signature est mesurée **au-dessus** de la ligne (jusqu'à 0,6 % de page en dessous), la légalisation **en dessous**.
- Légalisation = cachets (bleus/rouges) dans la zone **ET** mention lue (« Légalisation de la signature »,
  « signature apposée », « en notre présence », « par délégation », « certifié conforme », « annexe administrative »,
  « conseil d'arrondissement/communal », « بتفويض », « مصادق », « تصحيح الإمضاء »…). Cachet seul ou mention seule = à vérifier.
- Page retenue : bloc final de signatures (ligne de signature / deux colonnes, la plus loin) ; plusieurs exemplaires :
  le meilleur fait foi. Nom de l'enseignant absent du contrat → observation.
- Verdicts J : **Oui – signé et légalisé** (vert) · **Non signé par le vacataire** (rouge) · **Signé – NON légalisé**
  (rouge) · **Signé – légalisation à vérifier** / **Signature à vérifier** / **Oui – signature et légalisation à
  vérifier** (orange) · **Non** (aucun contrat).
- Recette sur le contrat réel de l'utilisateur (reproduit fictivement dans les fixtures) : original → signé et
  légalisé ; sans signature → non signé ; sans légalisation → signé non légalisé ; ni l'un ni l'autre → non signé.

## A9. RIB et banque [test_rib_cin]
- RIB marocain = 24 chiffres (banque 3 + ville 3 + compte 16 + clé 2), **valide si divisible par 97** ; IBAN « MA »
  + 2 chiffres + RIB (ISO 13616). Lectures : ligne RIB, IBAN (retiré du texte avant la recherche du RIB pour ne pas
  compter deux fois la même chaîne), champs séparés (code banque / ville / compte / clé).
- Corrections : O→0, I→1, S→5, B→8 dans un groupe surtout numérique ; caractère illisible (« / », « ? ») complété
  par la clé **seulement si la solution est unique** (score plafonné à 70 %). Jamais de correction d'un chiffre lisible.
- **Score RIB 100 %** = clé exacte **ET** au moins deux lectures indépendantes concordantes (RIB + IBAN, deux passes
  OCR — la 2ᵉ passe est faite sur image binarisée avec le modèle `eng` —, deux pages/pièces) ou PDF numérique,
  **ET** nom du titulaire retrouvé (nom collé à un mot voisin accepté ; prénom exact + nom à ≥ 75 % accepté).
  Lectures indépendantes (3.28, D-137) : en plus des deux passes, une **3ᵉ lecture ciblée de la ligne du RIB**
  (recadrée sur les seuls groupes de chiffres, agrandie, chiffres uniquement) compte comme lecture indépendante ; le
  **RIB de l'extrait SI** (24 chiffres, clé exacte, pas en notation scientifique) compte comme 2ᵉ lecture : une lecture
  unique **identique** au RIB du SI, clé exacte et titulaire retrouvé, passe à 100 % (« identique au RIB de l'extrait
  SI ») ; s'ils diffèrent, rien ne change (70 %, écart SI signalé).
  **70 %** = à vérifier (une seule lecture, chiffre complété, deux RIB différents, titulaire non retrouvé).
  **Clé fausse corrigée** (3.28) : si **un seul chiffre** changé rend la clé exacte **et** que cette valeur est
  confirmée par le RIB du SI ou par une autre lecture (fausse elle aussi, mais différente) menant à la même valeur,
  elle est proposée à **70 %** (« un seul chiffre corrigé grâce à la clé RIB… à vérifier sur la pièce ») ; jamais
  100 % par ce chemin. Sans confirmation, ou si plusieurs valeurs sont possibles : 0 % comme avant.
  **0 %** = clé fausse (« … (clé invalide) »), illisible, ou pas de RIB (« Non », ajouté aux pièces manquantes).
- **Banque** = code banque (liste Bank Al-Maghrib, 60 codes dont 27 Banque Populaire régionales) recoupé avec le
  nom écrit sur la pièce ; vert si certain, orange si RIB incertain sans nom lisible, code inconnu ou nom différent.

## A10. Pièces manquantes et observations
Pièces attendues : CIN, CV, Diplôme, Contrat (signé et légalisé), Autorisation (sauf encadrants et dispenses A7 bis), Attestation
Ordre/travail, RIB. « AUCUN FICHIER TROUVÉ » si aucun fichier. Observations séparées par « | ».

- **Reprise d'une année sur l'autre** (application, D-132 et D-140, accords du 20/12/2026 et du 23/12/2026)
  [tests/app/test_cloture.py, tests/app/test_pieces_reprises.py] : toutes les pièces fournies restent valables l'année
  suivante, contrat compris ; seule l'autorisation est à fournir chaque année. L'expiration de la CIN est celle
  constatée à la lecture. Attestation de travail ou de l'Ordre : si la plus récente du dossier a **plus de 2 ans**, elle
  est signalée en orange « ancienne, à vérifier » ; elle n'est **pas redemandée** et le dossier reste complet. Date
  retenue : la plus récente date passée écrite sur l'attestation ; si une attestation du dossier n'a pas de date
  lisible, rien n'est signalé.

## A11. Protection des validations et mises à jour [test_excel]
- Une ligne marquée dans NOTE / VALIDATION : la note n'est jamais modifiée ; si les données changent, elles sont
  mises à jour, la ligne passe en **bleu** et les observations commencent par « MIS À JOUR le jj/mm/aaaa : champ
  (ancien → nouveau) » ; liste affichée en fin de traitement. Sans changement : ligne laissée intacte.
- Sauvegarde du fichier avant chaque mise à jour (5 dernières, noms uniques même dans la même seconde) ; fichier
  ouvert dans Excel → message « Fermez le fichier… ».

## A12. Couleurs
Vert `C6EFCE` conforme/certain · Orange `FFC000` douteux/à saisir · Rouge `FFC7CE` non conforme/non valide ·
Jaune `FFF2CC` score < 80 % · Bleu `DDEBF7` validé puis modifié · Texte rouge `C00000` pièce absente.

## A13. Autorisation de l'année universitaire en cours (application v2.1, demandée le 25/11/2026) [tests/app/test_periodes.py]
- Paramètre « Année universitaire en cours » (par défaut : septembre → août ; 2026-2027 à la date de la demande).
- Historique : toutes les pages classées « Autorisation » par le moteur sont relues avec `extract.autorisation_fields`
  (année, date, heures) ; consultable par enseignant et par année universitaire.
- Année d'une autorisation : celle écrite sur la pièce ; sinon déduite de sa date par la règle du moteur
  (A7 : à partir de juillet → année suivante), marquée « à vérifier ».
- Verdict (information indicative, **sans effet** sur les pièces manquantes ni sur le score) :
  **Autorisation AAAA-AAAA présente** (vert) · **… année déduite de la date – à vérifier** (orange) ·
  **Autorisation d'une année antérieure seulement (AAAA-AAAA)** (rouge) · **Autorisation présente – année illisible**
  ou **pour une autre année seulement** (orange) · **Aucune autorisation** (rouge).
- Encadrants de stage : même contrôle, sans exigence de volume horaire.

## A14. Contrôle croisé SI ↔ pièces (application v2.2, phase 2) [tests/app/test_fiche.py]
Tout champ présent des deux côtés est comparé, avec les valeurs affichées (corrections comprises) ; un écart crée une
anomalie « Écart SI ↔ pièces » :
- **N° CIN** (seulement si la CIN lue est certaine) et **RIB** (24 chiffres des deux côtés) : bloquant ;
- **Date de naissance** (MRZ de la CIN, validée par son chiffre de contrôle) : bloquant ; **sexe** (MRZ) : à vérifier ;
- **Banque** (par groupe bancaire) et **Privé/public** (attendu « Public » si N° de Somme ou établissement public
  « O », « Privé » si N° CNSS) : à vérifier ;
- **Établissement** et **spécialité** (comparaison souple) : information.
- RIB du SI en notation scientifique (« 1,45E+23 ») : signalé (chiffres perdus par Excel).

## A15. Corrections manuelles, validation et anomalies (application v2.2) [tests/app/test_fiche.py]
- Valeur affichée = correction active, sinon valeur OCR ; une relance ne l'écrase jamais ; si l'OCR trouve ensuite
  autre chose : anomalie « Les pièces indiquent X (corrigé manuellement en Y) ».
- RIB saisi : 24 chiffres, **refusé si la clé modulo 97 est fausse** ; banque déduite du code banque ; score 100 %
  « saisie manuelle vérifiée ». Date jj/mm/aaaa (2000 → aujourd'hui) ; heures : total = heures/semaine × semaines ;
  année AAAA-AAAA ; grade : verdict choisi parmi les **libellés exacts** de la table (le grade SI n'est jamais modifié).
- Validation : fige les valeurs ; toute modification ultérieure → « Validé puis modifié » (bleu `DDEBF7`), équivalent
  de la règle A11 de l'Excel.
- Anomalies : bloquant (aucun fichier, grade non conforme, contrat non signé / non légalisé, RIB 0 %) ; à vérifier
  (grade non justifié, contrat à vérifier, RIB 70 %, banque, pièces manquantes, écarts SI, correction contredite,
  nouveau non traité) ; information (autorisation de l'année, A13). « Traitée » / « ignorée » : motif obligatoire,
  état conservé aux recalculs ; une anomalie disparue passe « résolue automatiquement ».

## A16. Qualité de l'extrait SI : lignes suspectes et exclusions définitives (v2.2.1, demande du 26/11/2026) [tests/app/test_si_quality.py]
- Ligne suspecte : **identité invalide** (nom et prénom sans aucune lettre, ou l'un des deux manquant) ;
  **ligne de test probable** (nom ou prénom d'une seule lettre, nom ou prénom formé à lui seul d'un mot de test ou de
  remplissage : test, essai, demo, exemple, inconnu, nom, prénom…, ou xxx / zzz / null / toto n'importe où, lettres
  répétées) ; **fiche incomplète** (ni CIN, ni grade, ni département, ni contact).
- Signalée dans le récapitulatif d'import, dans « À traiter » (« Fiche SI suspecte ») et sur la fiche.
- Décision de l'utilisateur : **Exclure définitivement** (motif obligatoire ; fiche archivée « exclue », retirée de toute
  l'application ; CIN / matricule / passeport / nom brut mémorisés : la ligne est ignorée dans tous les extraits SI
  suivants, avec mention au récapitulatif ; réintégration possible) ou **C'est un vrai vacataire** (plus jamais proposé).

## A17. Indicateurs du tableau de bord (application v2.3, phase 3) [tests/app/test_dashboard.py]
Calculés sur les **valeurs affichées** (corrections comprises), avec le filtre global. Chaque indicateur ouvre la liste
exacte des enseignants comptés (même définition côté grille).
- **Dossier complet** : traité par l'OCR et sans « Pièces manquantes » ni « AUCUN FICHIER » ; le pourcentage est
  calculé sur les dossiers **traités**. **Incomplet** : traité avec au moins une pièce manquante.
- **Contrats** : valides (vert) ; « Non signé… » ; « … NON légalisé » ; à vérifier (orange) ; sans contrat (traité, « Non »).
- **Grades** : conformes ; « Non conforme… » ; « Non justifié… ». **RIB** : 100 % ; entre 1 et 99 % ; 0 % ou absent (traité).
- **Écarts SI ↔ pièces** : anomalie « écart » ouverte (A14). **Anomalie bloquante** : au moins une anomalie ouverte
  de gravité « bloquant ». **Autorisation** : verdict A13 de l'année universitaire en cours.
- **Nouveaux / Modifiés / Sortis** : par rapport au dernier import SI validé.
- **Priorités** : dossiers qui remplissent au moins un critère coché (par défaut : non signé, non légalisé, grade non
  conforme, RIB absent, pas encore traité, sans autorisation de l'année, écart SI) ; triés par nombre de critères.
- **Évolution import après import** : un point à chaque import SI validé et à chaque fin de lecture OCR (vacataires
  présents dans le SI, sans filtre) : enseignants, nouveaux, sortis, % de dossiers complets.
- **Prêt pour paiement** (v3.3) : contrat valide (signé et légalisé, ou corrigé « Oui – signé et légalisé ») **et**
  RIB certain (100 %) **et** autorisation de l'année universitaire en cours présente (A13). Taux sur l'effectif filtré.
- **Indicateurs phares** (v3.3) : prêts pour paiement (/ effectif), complets (/ traités), validés (/ effectif),
  couverture OCR = traités / effectif, anomalies bloquantes (nombre de dossiers). Écart = différence avec le dernier
  instantané dont les valeurs diffèrent (points de pourcentage) ; tendance = instantanés successifs (import SI, fin de
  lecture OCR), même périmètre (sans filtre, ou période en cours).
- **Autres indicateurs v3.3** : « Corrigés à la main » (au moins une correction manuelle) ; « Score de fiabilité sous
  le seuil » (ligne jaune de l'Excel) ; « Sans aucune pièce » (« AUCUN FICHIER »).
- **Entonnoir** : enseignants du SI → au moins une pièce rattachée → lus par l'OCR → complets → prêts pour paiement →
  validés. **Conformité par domaine** (parmi les traités) : pièces complètes, contrat valide, grade conforme, RIB
  certain, autorisation de l'année. **Pareto** : pièces manquantes triées, part cumulée. **Matrice des départements** :
  mêmes taux par département d'attache (donnée SI).
- **Reclassement d'une page** (v3.3) : le type imposé par l'utilisateur remplace le classement automatique de cette page
  (ou de toute la pièce) ; les règles A1 à A16 s'appliquent ensuite sans changement, continuité des pages comprise.

## A18. Référentiels modifiables (application v3.0, phase 4) [tests/app/test_referentials.py]
- L'utilisateur peut modifier, dans Paramètres › Référentiels, les **listes** utilisées par les règles : table des
  grades FR/AR, codes banques, mots-clés de classement (motif, poids 1 à 10), indices de nom de fichier, seuil du score
  (1 à 100 %). Les **règles** (A1 à A17) ne changent pas.
- Une ligne de la table des grades sans règle reconnue donne « Non justifié (règle inconnue : contrôle manuel) » ; le
  grade proposé reste toujours écrit au libellé exact de la table **en vigueur**.
- Chaque modification est versionnée, journalisée et réversible ; les verdicts existants ne changent qu'après
  « Recalculer les dossiers déjà traités ».

## A19. Journal des opérations (application v3.1) [tests/app/test_operations.py]
- Toute action de l'utilisateur modifiant les données est enregistrée et peut être **annulée** (retour à l'état
  d'avant) puis **rétablie**, sans limite de durée. Les opérations plus récentes qui en dépendent sont montrées et
  annulées avec elle, après confirmation ; sinon rien n'est modifié.
- Annuler une correction rend la valeur lue par l'OCR (ou la correction précédente) ; annuler une validation retire
  la validation ; annuler un import SI retire les nouveaux enseignants et rend les valeurs SI précédentes ; annuler un
  traitement OCR rend les résultats précédents. Les règles de contrôle (A1 à A18) ne changent pas.
- Une valeur affichée reste « correction manuelle si elle existe, sinon valeur OCR » ; une relance ne l'écrase jamais.

## A20. Réserve des fichiers non attribués (application v3.4) [tests/app/test_reserve.py]
- Un fichier non attribué peut être mis en réserve (enseignant absent de l'extrait SI) ; il reste surveillé.
- Il est lu une fois par l'OCR (arrière-plan, hors traitement) puis comparé aux enseignants **actifs** de l'extrait SI
  après chaque import validé, après chaque lecture et sur demande :
  * **rattachement direct** si : nom ET prénom dans le nom du fichier (règle A1 du rattachement, inchangée), ou un **seul**
    n° de CIN de l'extrait SI présent dans le texte lu (1 ou 2 lettres + 4 à 7 chiffres, espaces ignorés) ;
  * **proposition** si : nom (sans le prénom) dans le nom du fichier, nom et prénom présents dans le texte lu, ou
    plusieurs CIN de l'extrait dans le même fichier ;
  * un rattachement retiré à la main n'est jamais refait ; une proposition rejetée n'est jamais reproposée.
- Les verdicts des dossiers ne changent qu'au traitement suivant (règles A1 à A19 inchangées).

## A21. Profils et statuts gérés à la main (application v3.5) [tests/app/test_profils.py]
- **Profil ajouté à la main** : actif tant que l'extrait SI ne le contient pas (jamais « sorti » pour cette raison) ;
  fusionné au profil SI dès qu'un extrait contient la même personne.
- **Enseignant absent d'un extrait SI** : reste actif, signalé « Absent du SI » ; jamais « sorti » (3.34.1, D-149).
- **Nom / prénom saisis à la main** : prioritaires sur ceux du SI ; la colonne grade du SI et le département d'attache
  ne sont jamais modifiés par cette saisie.
- **Pièce changée d'enseignant** : le lien retiré n'est plus refait par le rattachement automatique (A1).
- **Rattachement automatique à vérifier** (v3.5.1) : lien seulement automatique dont le chemin place le prénom avant
  le nom, ou fichier rattaché à plusieurs enseignants → signalé ; confirmé à la main, il ne l'est plus. Règle A1 inchangée.
- **Statut par période** : statut imposé > listes d'activité, pour sa période (semestre ; à défaut l'année) ; une liste
  importée qui le contredit est signalée comme conflit, le statut imposé restant appliqué jusqu'à la décision.

## Historique des versions du moteur
1.0 OCR + Excel · 1.1 contrôle du grade (table FR/AR), CIN certaine sinon « Oui » · 1.2 profession déduite de la
spécialité · 1.3 contrats + signature · 1.4 modèle réel UPM + légalisation · 1.5 infirmière doctorante, RIB + score,
colonnes par titre, Département d'attache · 1.6 établissement émetteur, banque · 1.7 qualificatif arabe final
(« المبرز »), libellés exacts de la table · 1.8 texte des cachets jamais pris pour un libellé de signature,
correction MRZ non ambiguë, sauvegardes à nom unique.
2.2 (application, 26/11/2026, accord Q6) : coordonnées des cases de signature et de légalisation conservées pour la
visionneuse (`reader.signature_zones` : `box`, `legal_box`, `label_box` ; `img_size` par page) — **aucune règle ni aucun
verdict modifié**, les 66 tests inchangés et verts.
3.9 (application, 14/12/2026, accord de l'utilisateur) : redressement des pages de travers avant lecture
(`reader.skew_angle`, `_straighten`) — **aucune règle ni aucun verdict modifié** ; sur le corpus fictif dégradé
(tests/qualite_ocr), pages inclinées lues justes à 99 % au lieu de 82 %.
3.11 (application, 15/12/2026, accord de l'utilisateur) : **règle A6 modifiée** — n° de CIN certain aussi quand la
zone MRZ et le n° imprimé sur la carte concordent strictement ; remplissage MRZ nettoyé. Corpus fictif : n° de CIN
juste à 100 % au lieu de 83 %, aucune valeur fausse ; 3 tests ajoutés (`test_rib_cin.py`).
3.13 (application, 16/12/2026, accord de l'utilisateur) : **règle A2 modifiée** — couche texte invisible d'un PDF
scanné ignorée (page lue par l'OCR) ; une correction manuelle relance la lecture des pièces à relire. 6 tests ajoutés.
3.14 (application, 16/12/2026) : lecture de la MRZ des nouvelles cartes — chiffre de contrôle du n° de document lu
comme une lettre corrigé, n° imprimé jamais cherché dans les lignes MRZ — **règle A6 inchangée** ; 2 tests ajoutés.
3.16 (application, 18/12/2026, accord de l'utilisateur) : **règle A7 bis ajoutée** — statut Militaire ; autorisation
non requise pour le privé, et pour le public/militaire retraité ou dont la démission est acceptée ; engagement sur
l'honneur ou attestation de l'Ordre seuls : dispense à confirmer. Nouveau type de pièce « Démission acceptée ».
25 tests ajoutés ; banc de qualité OCR inchangé (100 % juste, 0 faux).
3.36 (application, 26/12/2026, accord de l'utilisateur) : **règle A2 complétée** — éclairage inégal corrigé avant lecture ;
aucun verdict modifié. Corpus fictif : photos à l'ombre lues justes à 100 % au lieu de 39 %, autres niveaux inchangés.
3.40 (application, 28/12/2026, demande de l'utilisateur) : **règle A2 complétée** — lectures faibles relues après
nettoyage, nombres non confirmés masqués ; zones manuscrites en couleur de nouveau lues (erreur de nom de fonction) ;
aucun verdict modifié. Corpus fictif très abîmé (7 niveaux ajoutés), sur Windows : 86,7 % → 88,6 % juste, valeurs
fausses 13 → 5 (Linux : 87,9 % → 89,4 %, 7 → 2) ;
corpus courant inchangé (100 % juste, 0 faux). 9 tests ajoutés.
3.40.1 (application, 29/12/2026, accord de l'utilisateur) : **règle A1 complétée** — pièces en double comptées une fois ;
**règle A2 corrigée** — une lecture faible n'est relue que si la pièce s'ouvre sur ce PC. 4 tests ajoutés.
