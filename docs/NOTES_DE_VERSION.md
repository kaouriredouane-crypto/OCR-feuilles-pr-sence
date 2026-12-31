# Notes de version — Contrôle des dossiers vacataires

## 3.42.0 — refonte du contrôle du grade
- **Liste fermée** (votre demande du 31/12/2026 : régler le grade une fois pour toutes) : le moteur ne propose plus que des grades universitaires (professeur de l'enseignement supérieur,
  agrégé, habilité, assistant / maître de conférences), chacun en médecin, médecin dentiste ou pharmacien selon la table.
  Il ne propose jamais un diplôme ni un métier (« Doctorat spécialité en médecine et pharmacie », « Infirmier »…).
- **Pièces qui donnent le grade** : attestation de travail ou de salaire, autorisation, attestation de l'Ordre, engagement,
  autre pièce (arrêté…). Le CV et les diplômes ne donnent jamais le grade ; les diplômes servent à la filière (médecin,
  dentiste, pharmacien). Parmi les pièces, le grade le plus élevé l'emporte.
- **Sans pièce fiable** qui donne le grade : « Non justifié – à vérifier », au lieu d'une proposition.
- **Lecture** : « PROFESSEUR DE L'ENSEIGNEMENT SUPER GRADE A (MED) », tronqué dans le tableau d'une attestation de
  salaire, est reconnu, et « (MED) », « (PHARM) », « (DENT) » donnent la filière.
- **Tableau des écarts** : nouveau modèle d'export « Écarts de grade » (Exports) et indicateur du tableau de bord : tous
  les enseignants dont le grade SI n'est pas confirmé (non conformes et à vérifier), avec la note du moteur.
- Les cas que vous avez signalés (grade lu seulement sur le CV, « أستاذ محاضر », ophtalmologue proposé dentiste,
  attestation de salaire tronquée) sont des tests. Relancez l'OCR du lot pour recalculer tous les grades.

## 3.41.3 — la spécialité du diplôme tranche médecin, dentiste ou pharmacien
- **Filière du grade** (anomalie signalée le 31/12/2026) : un professeur dont le diplôme de spécialité porte
  « Ophtalmologie » pouvait se voir proposer un grade « médecin dentiste », parce que son CV parlait de médecine dentaire
  (jury, encadrement). Désormais, la spécialité écrite sur un diplôme de spécialité, une autorisation, une attestation de
  travail ou une attestation de l'Ordre tranche la filière : médecin, médecin dentiste ou pharmacien.
- Pensez à relancer l'OCR des enseignants concernés pour recalculer leur contrôle du grade.

## 3.41.2 — « أستاذ محاضر » lu comme professeur assistant
- **Grade en arabe** (votre règle du 31/12/2026) : « أستاذ محاضر » (maître de conférences) est lu comme professeur assistant,
  et non plus ignoré. « Maître de conférences » en français aussi ; « maître de conférences agrégé » reste agrégé.
- **Sigle « PES »** : sur une page qui écrit le rang en toutes lettres (assistant, habilité, agrégé), un « PES » isolé sorti
  du bruit de lecture ne fait plus proposer « Professeur de l'enseignement supérieur ».
- **Grade le plus élevé** (votre règle du 31/12/2026) : quand plusieurs pièces justifient des grades successifs (assistant
  puis professeur de l'enseignement supérieur, par exemple), le moteur retient le plus élevé. C'était déjà le cas ; c'est
  maintenant vérifié par des tests. Un grade lu seulement sur le CV reste non justifié.
- Pensez à relancer l'OCR des enseignants concernés pour recalculer leur contrôle du grade.

## 3.41.1 — grade du CV justifié par une pièce, profil « Prénom Prénom », boutons de rattachement
- **Grade lu sur le CV** (votre règle du 30/12/2026) : un rang lu seulement sur le CV (par exemple « Professeur de
  l'enseignement supérieur ») n'est plus pris en compte. Il doit être appuyé par une pièce justificative : autorisation,
  attestation de travail, attestation de l'Ordre, engagement, diplôme ou autre pièce. Sinon, le grade n'est pas proposé, et
  les observations du moteur le disent (« lu seulement sur le CV, sans pièce justificative »).
- **Profil au même mot en nom et en prénom** (par exemple « Yassine Yassine ») : il prenait tous les fichiers où ce mot
  apparaît une seule fois, ceux d'autres enseignants compris. Désormais, chaque mot du nom et du prénom doit se retrouver à
  un endroit différent du nom de fichier. Les rattachements sont recalculés une fois au démarrage de cette version.
- **« C'est bien lui » et « Changer d'enseignant… »** : sur une pièce présente en double (même contenu importé deux fois),
  ces boutons affichaient « Cette pièce n'est plus rattachée à ce dossier : rechargez la fiche ». Ils fonctionnent.

## 3.41.0 — chèque annulé accepté comme RIB
- **Chèque à la place du RIB** (votre demande du 30/12/2026) : une page portant « Payez contre ce chèque » ou « Chèque série »
  est classée comme pièce RIB, et non plus « Autre ».
- **RIB lu sur la ligne codée du bas** : la ligne de chiffres du bas du chèque contient le code banque, le code ville, le
  numéro de compte et la clé. La bande située sous « Chèque série » est relue en chiffres seulement, en plusieurs passes.
  Un RIB n'est retenu que si sa clé est exacte et que son code banque est celui de la banque écrite sur le chèque.
- **Score** : RIB retrouvé aussi dans le « Numéro de compte » imprimé et titulaire retrouvé = 100 % ; sinon 70 %, à
  vérifier. Si la ligne du bas reste illisible, la fiche le dit (« chèque fourni à la place du RIB… à saisir à la main »).
- **À savoir** : cette ligne est écrite dans une police spéciale, faite de barres. Sa lecture dépend beaucoup de la qualité
  du scan : un chèque scanné net, à 300 points par pouce, a de bien meilleures chances d'être lu.
- **Dossiers déjà lus** : les fichiers contenant un chèque sont relus une fois.

## 3.40.4 — plus de grade de professeur tiré d'une carte CNSS
- **Grade proposé** : sur une page non reconnue (« Autre »), par exemple une carte d'immatriculation à la CNSS, quelques
  lettres sorties du bruit de lecture (impression décalée, tampon, signature) pouvaient se lire « pes » et faire proposer
  « Professeur de l'enseignement supérieur ». Le sigle PES ne compte plus qu'écrit en capitales (« PES », « P.E.S. »), et
  jamais sur une page « Autre ». Le titre écrit en toutes lettres compte toujours, sur toutes les pages.
- **Dossiers déjà lus** : recalculés à la prochaine analyse, sans relecture OCR (« Relancer l'OCR » sur la fiche).

## 3.40.3 — N° CIN, grade proposé, diplômes et statut Privé mieux lus
- **N° CIN** : sur la carte d'identité récente, le numéro est imprimé sans « N° » en bas à droite du recto, près de la photo.
  La lecture de la page laissait parfois ce coin de côté, et la fiche affichait « Oui ». Quand le numéro manque, la carte
  est relue mot par mot, au recto comme au verso (le verso de la carte récente l'imprime en haut à gauche).
- **N° CIN, nouvelle règle** (la vôtre, du 30/12/2026) : une seule lecture de la carte suffit, recto ou verso, car certains
  dossiers n'ont qu'une face. Avant, le numéro n'était écrit que confirmé, sinon « Oui ». Il est sûr quand deux lectures
  concordent (recto et verso, ou zone codée de l'ancienne carte) ; quand elles ne concordent pas, il est écrit à vérifier.
  Un 5 lu « S » ou un 0 lu « O » dans le numéro est corrigé.
- **Grade proposé** : dans « Je soussigné Pr X, Professeur de l'enseignement supérieur, … atteste que Dr Y … », le rang est
  celui du signataire. Il était pris pour celui de la personne, et un grade de professeur pouvait être proposé sans pièce.
  Dans une pièce que la personne signe elle-même (engagement, CV), son rang compte toujours.
- **Diplômes** : certains PDF rendent chaque espace par « ( » (« Doctorat(en(Médecine(Dentaire »). Les espaces sont
  rétablies avant la lecture des valeurs.
- **Statut Privé** (vos règles du 30/12/2026) : « autorisé(e) à exercer … à titre privé » dans l'attestation de l'Ordre donne
  Privé, même si une autre pièce montre un poste public (ancien poste) : le statut est alors à vérifier. La déclaration sur
  l'honneur de non-appartenance à un établissement public suffit à elle seule, quand aucune pièce ne montre un poste public.
  Le grade n'en dépend pas : un professeur passé au privé garde le grade que ses pièces justifient.
- **Sauvegarde automatique** : rappel, elle n'est faite que si des données ont changé depuis la précédente (toutes les
  3 minutes au plus). Une modification faite pendant l'écriture de la copie était oubliée : la copie suivante attendait la
  modification d'après. Elle compte désormais pour la suivante.
- **Dossiers déjà lus** : les fichiers dont la carte d'identité n'avait pas de numéro sont relus une fois ; le reste est
  recalculé à la prochaine analyse, sans relecture OCR.

## 3.40.2 — une seule sauvegarde automatique, qui remplace la précédente
- **Fin du disque plein** : la sauvegarde automatique ne garde plus qu'une copie. Chaque nouvelle remplace la précédente,
  une fois écrite en entier : si l'écriture est coupée, la précédente reste intacte. Avant, jusqu'à environ 120 copies
  complètes de la base étaient gardées (48 dernières, une par heure, par jour et par semaine sur 6 mois).
- **S'y ajoutent seulement** la dernière copie faite avant une mise à jour, avant une restauration, avant une clôture, et
  la dernière faite avec « Sauvegarder maintenant » (6 mois au plus). Les copies d'avant mise à jour n'étaient jamais effacées.
- **Ménage au démarrage** : dès l'ouverture de cette version, les anciennes copies en trop et les restes d'écritures coupées
  (« .cdb.tmp », « .cdb.tmp-journal ») sont effacés, sans rien vous demander.
- **Dossier synchronisé (OneDrive)** : la copie est d'abord écrite sur le PC, puis posée dans le dossier d'un coup, avec un
  nouvel essai si OneDrive tient le fichier. Plus de fichiers ratés toutes les 3 minutes. Paramètres › Sauvegardes vous
  signale un dossier synchronisé.
- **Onglet fermé = application arrêtée** : fermer l'onglet du navigateur laissait le programme tourner en arrière-plan
  (« Python » dans le Gestionnaire des tâches), avec une sauvegarde toutes les 3 minutes. Désormais, sans onglet ouvert depuis
  3 minutes, l'application s'arrête d'elle-même, comme avec « Quitter l'application ». Pendant une lecture OCR, elle la
  termine d'abord, puis s'arrête.
- **« Quitter l'application » plus rapide** : une sauvegarde en cours d'écriture se termine, puis tout s'arrête, y compris
  les lectures en cours (elles reprennent au prochain lancement). Avant, une lecture longue gardait le programme en marche.
- **À savoir** : il n'y a plus qu'un point de retour automatique, la dernière sauvegarde. Pour garder un état précis,
  utilisez « Sauvegarder maintenant » ou la sauvegarde complète.

## 3.40.1 — plus de « fichiers non lus » à tort, et les pièces en double comptées une fois
- **Correction** : la 3.40.0 voulait relire une fois les pages mal lues auparavant. Quand la pièce n'était plus sur ce PC
  (copie absente ou abîmée), le fichier passait « non lu » et ses valeurs disparaissaient du dossier. Désormais, la lecture
  existante est gardée, et la page sera relue quand la pièce sera de nouveau là.
- **Journal des erreurs** : chaque fichier non lu est cité une seule fois, avec la raison, et « × 2 » s'il est rattaché deux
  fois au même enseignant.
- **Pièces en double** : un même fichier rattaché deux fois au même enseignant (deux imports, deux dossiers) ne compte plus
  qu'une fois, sans rien vous demander. Aussi pour les dossiers déjà importés. Rien n'est effacé.
- **Même nom, contenu différent** : les deux pièces sont gardées, et le journal de la lecture le signale pour que vous
  choisissiez la bonne sur la fiche.
- **Dossiers touchés** : relancez la lecture des enseignants signalés : leurs valeurs reviennent.

## 3.40.0 — les scans de mauvaise qualité sont mieux lus
- **Pages mal lues relues** : quand une page est lue avec peu d'assurance (fax, scan flou, copie sale, photo envoyée par
  messagerie), l'application nettoie l'image (points parasites enlevés, contraste et contours renforcés) et la relit. La
  nouvelle lecture n'est gardée que si elle donne nettement plus de texte sûr. Une page bien lue est lue exactement comme avant.
- **Moins de valeurs fausses** : un nombre de la lecture nettoyée (date, heures, semaines, n° de CIN) qui n'est confirmé par
  aucune autre lecture n'est pas repris : la case reste à remplir ou « à vérifier », au lieu d'une valeur fausse présentée
  comme sûre. Sur nos scans d'essai très abîmés (fictifs, lus sur un vrai Windows), les valeurs fausses passent de 13 à 5,
  les scans très flous sont lus justes à 60 % au lieu de 51 %, et les fax à 91 % au lieu de 88 %.
- **Zones manuscrites en couleur** : les chiffres écrits à la main sur une page en couleur (formulaire en arabe) n'étaient pas
  lus à cause d'une erreur dans le programme. C'est corrigé.
- **Pièces déjà lues** : celles dont une page était mal lue sont relues une fois, nettoyées, quand leur dossier est retraité.
  Les autres ne sont pas relues.
- **Un peu plus long** : environ 10 % de temps en plus sur des scans normaux, et environ deux tiers en plus sur les pages très
  abîmées, seules relues. Taille du dossier inchangée.
- **Pour mesurer chez vous** : relancez la lecture du même lot de pièces mal lues avant et après la mise à jour, et comparez
  les cases remplies et les « à vérifier ».

## 3.39.0 — le PC ne se met plus en veille pendant une lecture
- **Lecture en cours** : Windows ne met plus le PC en veille tout seul. À la fin, en pause ou si vous quittez l'application, la
  veille redevient normale. L'écran peut s'éteindre comme d'habitude.
- **Seulement quand le PC est branché**, pour ne pas vider la batterie. Fermer le capot d'un portable peut toujours le mettre en
  veille : laissez-le ouvert.
- **Au choix** : Paramètres › Général › Traitement OCR, case « Empêcher la mise en veille » (cochée au départ).

## 3.38.0 — lecture plus rapide et temps restant plus juste
- **Davantage de lectures en même temps** sur les PC puissants : jusqu'à 8 au lieu de 4, selon les cœurs et la mémoire. Un PC à
  4 cœurs garde le même réglage. Si vous aviez choisi un nombre vous-même, il est conservé : voyez la valeur conseillée dans
  Paramètres › Général › « Lectures en parallèle ».
- **Réglage pris en compte tout de suite**, même pendant un traitement : augmentez le soir, réduisez en journée.
- **Pages scannées en PDF** : une conversion inutile a été supprimée. Les lectures obtenues sont exactement les mêmes.
- **Temps restant** : il tient compte de la taille des fichiers qui restent. Les pauses, la veille du PC et les traitements
  précédents ne le faussent plus. Il s'affiche aussi pendant un recalcul.
- **« Fichiers à lire »** : un même fichier présent dans deux dossiers n'est plus compté deux fois.

## 3.37.0 — votre campagne en 6 étapes, et la relance de la scolarité
- **Accueil, « Votre campagne »** : importer, régler les questions, lire, vérifier, relancer, exporter. Chaque étape montre ce qu'il
  reste et ouvre la bonne liste. Rien n'est bloquant. Périmètre au choix : toute la base, ou les actifs d'une période.
- **Relances, « Qui relancer ? »** : la scolarité (proposée d'abord) ou les enseignants directement, comme avant.
- **État pour la scolarité** : un document numéroté avec chaque enseignant et ses pièces manquantes ou non conformes, en Excel ou PDF.
  Organisation au choix : par département, un fichier par département, ou de A à Z. Ni CIN, ni RIB, ni coordonnées.
- **Suivi adapté** : date limite propre à la scolarité (8 jours, réglable), réponses comptées pour chaque état, rappel sur l'Accueil.
  L'état suivant reprend tout ce qui manque encore, avec le n° de relance et la date de la première demande.
- **Dossiers sans aucun fichier** : ils apparaissent maintenant dans les relances, avec toutes les pièces à fournir. Avant, ils
  n'y figuraient pas.
- **Pièces reçues mais pas encore lues** : ces dossiers ne sont pas mis dans l'état ; l'application propose de lancer la lecture.
- **Documents PDF de plusieurs pages** : dans certains tableaux aux lignes hautes, des lignes pouvaient disparaître au changement de
  page. C'est corrigé pour tous les PDF. L'état de paiement n'a pas montré ce défaut dans nos essais (120 états fictifs).
- **À régler une fois** : Paramètres › Relances, nom et adresse courriel de la scolarité, en-tête et signataire.

## 3.36.0 — les photos prises à l'ombre sont mieux lues
- **Photos de téléphone avec une ombre** : l'éclairage est corrigé avant la lecture, et la table autour de la feuille est ignorée.
  Vaut aussi pour les cartes très teintées et les pages à colonne de couleur.
- **Sans risque pour les autres pages** : un scan normal est lu exactement comme avant. Une page concernée est lue des deux façons ;
  la nouvelle lecture n'est gardée que si elle donne plus de texte sûr.
- **Pièces déjà importées** : celles qui ont une ombre sont repérées et relues une fois quand leur dossier est retraité. Vos
  corrections et validations sont gardées. Pour en profiter partout, utilisez « Tout relancer » dans Traitement OCR.
- **La pièce affichée ne change pas** : la correction sert seulement à la lecture.

## 3.35.0 — les fiches en double sont cherchées en permanence
- **Toutes les fiches sont comparées entre elles**, à tout moment, et plus seulement les « nouveaux » d'un import : même nom, nom très
  proche, même numéro. Les doublons créés par d'anciens imports apparaissent donc aussi.
- **Où les voir** : badge « Doublon probable » dans Enseignants, bandeau sur la fiche, rappel sur l'Accueil, et carte « Fiches en
  double probables » dans Imports, pour les réunir en une fois.
- **Après la réunion**, le dossier est relu avec les pièces des deux fiches. Annulable dans « Opérations ».
- **Paires déclarées différentes** : consultables, avec un bouton « Revoir ».
- **« Personne non importée »** : plus d'avertissement pour une personne inscrite sur deux lignes de l'extrait avec le même numéro et
  une orthographe un peu différente. Elle a bien sa fiche ; aucun nouvel import n'est nécessaire.
- **Référentiels** : un texte saisi juste après « Revenir à cette version » n'est plus effacé.

## 3.34.4 — les listes restent où vous étiez
- **Après une action** (traiter, valider, corriger, annuler, réunir…), la liste ne remonte plus en haut : les lignes restent à leur place,
  et le texte tapé dans son champ de recherche est gardé. Vaut pour toutes les listes.
- **Retour depuis une fiche** : vous retrouvez la même ligne, avec les filtres, le tri et la recherche de l'onglet Enseignants.
- **« Valider la sélection »** ne recharge plus toute la page.

## 3.34.3 — plusieurs personnes avec le même numéro dans l'extrait
- **Correction** : quand plusieurs personnes portaient le même n° de CIN, matricule ou passeport dans le fichier du SI, une seule était
  gardée et les autres n'étaient pas importées. Chacune a maintenant sa fiche, reconnue par son nom.
- **À faire une fois** : importez de nouveau le même extrait. La carte « Doublons probables » nomme les personnes qui manquent.
- **Numéros à corriger dans le SI** : listés avant l'import, dans le compte rendu et dans son export Excel.
- **« Doublons probables »** ne contient plus que de vraies questions ; les fiches passées d'un nom à un tout autre sont à vérifier.

## 3.34.2 — même personne à la fois « nouvelle » et « absente »
- **Correction** : quand le n° de CIN (ou le matricule) d'un enseignant change dans l'extrait, il apparaissait deux fois : une fiche
  « nouvelle » et l'ancienne, « absente ». La question « Même personne ? » est maintenant posée avant l'import, avec ce qui diffère.
- **Cas déjà importés** : listés en haut du compte rendu de l'import. Cochez, puis « Même personne : réunir les cochés ». Pièces,
  corrections et validation sont regroupées sur une seule fiche, avec le nouveau numéro. Annulable en une fois.

## 3.34.1 — un enseignant absent de l'extrait reste actif
- **Aucun profil ne sort plus** quand il manque dans un extrait du SI : il garde ses pièces, ses contrôles et sa place partout. Il
  porte seulement le badge « Absent du SI » et figure dans le compte rendu.
- **Profils sortis par d'anciens imports** : signalés dans le compte rendu de l'import, avec « Les remettre tous actifs » (annulable).
- **Enseignant de retour dans l'extrait** : comparé à sa dernière ligne connue ; ses changements sont affichés.

## 3.34.0 — nouvel extrait des professeurs repéré tout seul
- **Dernier extrait téléchargé** : repéré dans « Téléchargements » à ses colonnes (son nom ne compte pas) et annoncé en haut de
  l'onglet Imports. « Voir ce qui change », puis « Importer et lire ».
- **Profils créés à la main** : reliés au SI si la CIN, le matricule, le passeport ou le nom complet est identique. Si le nom est
  seulement proche, l'application vous demande avant : « Même personne » ou « Deux personnes ».
- **Fichiers déjà reçus** : rattachés à leur enseignant dès qu'il arrive dans l'extrait ; leurs dossiers sont lus aussitôt.
- **Compte rendu de l'import des professeurs** : nouveaux, profils reliés, modifiés, sortis, fichiers rattachés, points à vérifier.
  Consultable pour chaque import et exportable en Excel. Les CIN, RIB et autres données sensibles n'y figurent pas.
- **Extrait peut-être incomplet** : avertissement si beaucoup d'enseignants en sont absents.

## 3.33.0 — décider depuis l'aperçu, pages supprimées ou déplacées une à une
- **Supprimer seulement certaines pages** d'un PDF : bouton **« ✂ Pages… »** au-dessus de la pièce (fiche et aperçu), cochez les
  pages, puis « Supprimer ». Le dossier est recalculé. Les pages supprimées restent visibles dans cette fenêtre et peuvent être
  remises.
- **Déplacer des pages vers un autre enseignant** (scan regroupant plusieurs personnes) : elles forment une nouvelle pièce dans
  son dossier.
- **Pièces extraites telles que modifiées** : un fichier téléchargé, seul ou dans un ZIP, ne contient plus les pages supprimées.
- **Imports › Profils à créer** : « Aperçu » montre les pièces d'une personne et permet de décider sur place : créer le profil,
  rattacher à un enseignant existant, mettre en réserve, passer à la suivante.
- **« Rattacher à NOM Prénom »** remplace « ↳ C'est… » quand un profil existant est reconnu. Les autres lignes qui ressemblent au
  même enseignant sont proposées en même temps ; « Rattacher les cochés au profil reconnu… » en traite plusieurs d'un coup.
- **Correction** : des enseignants seulement cités dans une pièce étaient affichés comme « nom très proche ». Ils ne le sont plus.
- Les exemplaires identiques d'un même fichier sont affichés une seule fois dans cette liste.

## 3.32.0 — sauvegardes vérifiées automatiquement
- **Une fois par jour**, la dernière sauvegarde automatique est essayée à part, sans toucher à vos données. Le résultat est dans
  **Paramètres › Sauvegardes** ; « Vérifier maintenant » lance le contrôle tout de suite.
- **Sauvegarde défectueuse** : une nouvelle est faite et vérifiée aussitôt, et l'Accueil vous le dit. La mauvaise est marquée.
- **Pièces enregistrées sur ce PC** : présence contrôlée chaque jour, contenu relu peu à peu en 30 jours d'utilisation. Une pièce
  absente ou abîmée est signalée ; réimporter le dossier ou le ZIP d'origine la remet en état.
- **Sauvegarde complète** : vérifiée dès sa création, pièces comprises (la préparation dure donc plus longtemps).
- **Vérifier un ancien fichier .cdsave** (clé USB, disque externe), avec le mot de passe valable à sa date, sans rien restaurer.
- **Restauration plus sûre** : une sauvegarde abîmée est refusée avant de toucher aux données.

## 3.31.0 — profils créés à partir des fichiers importés
- **Imports › Profils à créer** : quand des fichiers portent le nom d'une personne sans profil, l'application le propose, nom et
  prénom préremplis. Créez les profils un par un ou plusieurs à la fois ; leurs fichiers leur sont rattachés.
- **Seuls le nom et le prénom sont obligatoires**, ici et dans « + Ajouter un enseignant ». La CIN et le reste sont facultatifs.
- **Département, pôle, spécialité** : choisissez une valeur existante ou tapez-en une nouvelle. Le grade se choisit dans la
  table des grades.
- **Exporter la liste (Excel)** : toute la liste ou les lignes cochées, avec des colonnes à compléter. Aucun n° de CIN ni de RIB.
- **Fiche › Compléter le profil** : pour un profil créé à la main, ajoutez ensuite la CIN, le département, le grade… Dès que
  l'extrait SI contient la personne, ses données viennent du SI et ne se modifient plus ici.
- Si un profil au même nom existe déjà, l'application vous prévient avant d'en créer un second.

## 3.30.0 — recherche dans le texte des pièces
- **Nouvel onglet Recherche** : tapez un mot, un établissement, un n° de CIN ou un RIB ; l'application liste les pièces qui
  le contiennent, avec un extrait. Un clic ouvre la bonne page, passage surligné. Aussi depuis **Ctrl K**.
- Toutes les pièces lues sont couvertes : dossiers, fichiers non attribués et réserve.
- S'il y a peu de résultats, les pages contenant un mot très proche (faute de lecture) sont ajoutées, marquées « Approchant ».
- Dans les extraits, CIN, RIB et autres longs numéros sont masqués, sauf les 4 derniers caractères.
- **Au premier démarrage**, la recherche se prépare en arrière-plan à partir des lectures déjà faites : rien n'est relu, et
  l'application reste utilisable. L'index est chiffré et n'alourdit ni la base ni les sauvegardes.
- **Correction – Dossier Drive surveillé** : après « Importer et lire », les fichiers déjà importés pouvaient rester affichés comme
  nouveaux. L'écran affiche maintenant « Import en cours », puis la liste à jour. Aucun fichier n'a été importé en double.
- **Correction – Déclarations sur l'honneur (DSH)** : elles ne comptent plus comme des autorisations. Les dossiers déjà lus sont
  corrigés au premier démarrage, sans relecture ; certains redeviennent « autorisation à fournir » ou « dispense à
  confirmer ».

## 3.29.0 — pièces reprises d'une année sur l'autre
- **Fiche › Pièces reprises** : chaque pièce du dossier, l'année où elle a été reçue et son état (reste valable, à
  renouveler, à vérifier…). Un clic ouvre la pièce.
- **Attestation de travail ou de l'Ordre de plus de 2 ans** : signalée en orange sur la fiche et dans « À traiter ». Elle
  n'est pas redemandée et le dossier reste complet.
- Rappel, sans changement : tout ce qui a été fourni reste valable l'année suivante, contrat compris ; seule
  l'autorisation est redemandée chaque année.

## 3.28.2 — date et heure des fichiers du dossier Drive
- **Dossier Drive surveillé** : chaque fichier nouveau ou modifié est affiché avec sa **date du fichier** et son
  **arrivée sur ce PC** (date et heure), du plus récent au plus ancien.
- Ces dates sont gardées à l'import et visibles dans le **compte rendu d'import** (écran et Excel) et sur la **fiche**,
  au-dessus de la pièce. Les pièces importées avant cette version n'ont pas ces dates.

## 3.28.1 — compte rendu d'import
- **Imports › Compte rendu d'import** (et lien « voir le compte rendu » du dossier surveillé) : pour chaque import de
  pièces, les enseignants concernés, les pièces reçues (nouvelle, nouvelle version, déplacée ou renommée, disparue) et
  l'effet de la lecture comparé à l'état d'avant l'import (pièce reçue, RIB 70 % → 100 %, contrat devenu conforme…,
  reculs en rouge).
- Filtres : devenus complets, encore incomplets, en recul, lecture en attente ; export Excel (sans CIN ni RIB).

## 3.28.0 — lecture plus fiable du RIB et des heures
- **RIB** : une 3ᵉ lecture ciblée de la ligne du RIB (chiffres seuls, image agrandie) ; le **RIB de l'extrait SI**
  compte comme seconde lecture : s'il est identique (clé exacte, titulaire retrouvé), le RIB passe à **100 %**.
- **Clé RIB fausse** : si un seul chiffre corrigé grâce à la clé donne une valeur confirmée (SI ou autre lecture), elle
  est proposée à **70 %, à vérifier** sur la pièce, au lieu d'un RIB vide.
- **Heures** : si les trois nombres ne collent pas, une autre combinaison cohérente est cherchée parmi les nombres lus ;
  à défaut, le total est **calculé** (heures/semaine × semaines) et affiché **en orange**, à vérifier.
- Au prochain traitement OCR, les fichiers qui contiennent un RIB sont relus une fois (un peu plus long).

## 3.27.0 — durées de conservation et effacement contrôlé (loi 09-08)
- **Paramètres › Conservation** : deux durées réglables (10 ans par défaut) — dossiers et pièces après la dernière année
  d'activité (à défaut, le dernier extrait SI), archives d'année après la clôture. À faire valider par le service
  juridique.
- Ce qui arrive à échéance est **proposé** (rappel sur l'Accueil) ; vous pouvez **garder** un dossier avec un motif,
  puis vous confirmez en tapant **EFFACER**.
- Les dossiers effacés sont **anonymisés** (code ANON-…) : pièces et lecture OCR effacées, données nominatives
  remplacées, journal des opérations et journal d'audit anonymisés ; grade, département, heures et statuts gardés.
- **Copie de sécurité chiffrée gardée 30 jours** puis détruite automatiquement ; **procès-verbal PDF** sans donnée
  personnelle.

## 3.26.0 — échéances et rappels sur l'Accueil
- **Accueil › Échéances** : ce qui arrive dans les 7 prochains jours (réglable) et ce qui est dépassé, en rouge et en
  premier ; une pastille sur l'onglet Accueil (rouge si une échéance est dépassée).
- **Paramètres › Échéances** : votre **calendrier de campagne** (dépôt des dossiers, commission, état de paiement…).
  Une échéance dépassée reste en rouge jusqu'à « Fait » ou « Reporter » ; tout est noté au journal et s'annule.
- Rappels aussi pour les **échéances des relances** et la **sauvegarde externe** (tous les 30 jours, réglable :
  exportez une sauvegarde complète, copiez-la hors du PC, puis « Copiée hors du PC »).

## 3.25.0 — boucle relance → réception → nouvelle vérification
- Les pièces des enseignants relancés sont **lues en premier** ; dès qu'elles sont lues, le dossier est vérifié de
  nouveau et le suivi de la relance se met à jour tout seul.
- **Relances** : nouvelles files « Réponses reçues – à revoir » (tout est arrivé : vérifiez puis validez, rien n'est
  validé automatiquement), « À relancer de nouveau » (réponse partielle ou échéance dépassée) et « Sans réponse ».
- La lettre et le courriel deviennent **« relance n° 2 »** (puis 3…) : rappel de la date de la première relance, seules
  les pièces encore manquantes sont demandées (français, arabe, anglais).
- **Sans réponse** après 2 relances (réglable dans Paramètres › Relances, 0 : jamais) : anomalie « Relances sans
  réponse » dans À traiter. L'Accueil signale les réponses à revoir et les dossiers à relancer de nouveau.

## 3.24.0 — contrôles de cohérence
- **À traiter** compare désormais les dossiers entre eux : même RIB ou même n° de CIN chez deux enseignants, même
  fichier rattaché à deux dossiers, heures incohérentes (heures/semaine × semaines ≠ total, ou total au-dessus du
  plafond annuel). Le message nomme l'autre dossier ; CIN et RIB y sont masqués.
- Ces anomalies sont **bloquantes** : tant qu'elles sont ouvertes, le dossier n'est pas repris sur l'état de paiement.
  Corrigez la valeur (l'anomalie se ferme des deux côtés), ou marquez-la traitée ou ignorée avec un motif.
- **Paramètres › Référentiels › Seuils** : plafond annuel d'heures par enseignant (200 h par défaut).

## 3.23.0 — clôture d'année
- **Périodes › Clôture de l'année** : quand l'année est terminée, clôturez-la (en tapant l'année pour confirmer).
  Vos données sont sauvegardées, l'année est figée dans une archive en lecture seule (consultable, exportable en
  Excel) et un fichier d'archive chiffré est créé ; l'application passe à l'année suivante.
- Tout ce qui a été fourni reste valable : **seule l'autorisation de la nouvelle année est à présenter**. Les relances
  la demandent aussi aux dossiers validés l'an dernier ; une CIN expirée est redemandée.
- Les validations sont gardées. Quand l'autorisation de la nouvelle année arrive avec de nouvelles heures, le dossier
  passe « Validé – heures à confirmer » : confirmez les heures (onglet Revue ou fiche) avant de payer.
- La clôture s'annule depuis le journal des opérations tant que rien n'a été fait dans la nouvelle année.

## 3.22.0 — export prêt pour paiement
- **Paramètres › Paiement** : saisissez le taux horaire de chaque grade (et, si vous le souhaitez, le titre de l'état et
  les cadres de signature).
- **Exports › Prêt pour paiement** : seuls les dossiers **validés** (et non modifiés depuis) et **prêts pour paiement**
  (contrat signé et légalisé, RIB certain, autorisation de l'année) sont retenus. Montant brut = total des heures ×
  taux du grade. La carte affiche le nombre d'enseignants, les heures, le montant total et pourquoi les autres dossiers
  ne figurent pas.
- **Fichier Excel** pour le service financier (CIN et RIB complets, feuille « À compléter » avec ce qui manque,
  feuille « Contrôle ») et **état PDF à signer** (total en chiffres et en lettres, cadres de signature, CIN et RIB
  masqués). Les deux portent le même n° d'état (EP-2026-001…) et la même empreinte.

## 3.21.0 — mise à jour en un clic
- **Paramètres › Mise à jour** : téléchargez le ZIP de la nouvelle version (sans l'extraire), puis « Installer la
  version… ». Une pastille sur « Réglages » signale un ZIP plus récent arrivé dans Téléchargements ; « Choisir le
  fichier… » reste possible.
- Chaque fichier du ZIP est vérifié avant l'installation (ZIP incomplet, abîmé ou modifié : refusé), puis vos données
  sont sauvegardées. Le programme est remplacé **au même endroit** (raccourcis inchangés) et redémarre tout seul.
- L'ancienne version est supprimée dès que la nouvelle a démarré ; si la nouvelle ne démarre pas, l'ancienne est
  remise en place automatiquement avec vos données d'avant la mise à jour.
- L'application ne se connecte jamais à Internet : c'est vous qui téléchargez le ZIP.
- Cette version-ci s'installe encore à la main (extraire dans un nouveau dossier, comme avant). Les suivantes
  s'installeront en un clic.

## 3.20.0 — apprendre des corrections
- **Paramètres › Propositions** : l'application analyse vos corrections et propose d'enrichir les référentiels :
  mots-clés de classement et indices du nom de fichier (pages reclassées à la main dans au moins 3 dossiers), codes
  banques (même banque corrigée dans au moins 3 dossiers).
- Chaque proposition montre son effet sur les pages déjà lues avant d'être acceptée. **Rien n'est appliqué sans votre
  accord** ; une proposition acceptée devient une nouvelle version du référentiel, annulable depuis le journal des
  opérations, et le recalcul des dossiers déjà lus est proposé.
- **Erreurs de lecture fréquentes** (information) : champs les plus corrigés et erreurs typiques ; pour le n° de CIN et
  le RIB, seuls les caractères confondus (« O→0 ») sont indiqués, jamais les numéros.

## 3.19.0 — surveillance du dossier Drive
- **Imports › Dossier Drive surveillé** : indiquez le dossier partagé synchronisé sur ce PC (Google Drive pour
  ordinateur, OneDrive) ; l'application le vérifie toutes les 15 minutes (réglable) tant qu'elle est ouverte. Les
  nouveaux ZIP déposés dans « Téléchargements » peuvent aussi être repérés.
- La vérification ne regarde que les noms, tailles et dates : aucun fichier n'est ouvert ni téléchargé.
- Fichiers nouveaux, modifiés ou disparus, nouveaux ZIP : **pastille** sur l'onglet Imports et détail dans la carte.
  **Importer et lire** importe les seuls fichiers changés puis relit les seuls dossiers touchés. Rien n'est importé
  sans ce clic.
- Correction : contraste des suggestions de nom (« ↳ NOM Prénom ») en thème sombre.

## 3.18.0 — relances aux enseignants
- Nouvel onglet **Relances** (groupe « Contrôler ») : les dossiers non validés auxquels il manque une pièce, ou dont une
  pièce n'est pas conforme (contrat non signé ou non légalisé, RIB invalide, autorisation d'une autre année).
- **Lettres PDF ou Word** pour les enseignants cochés, en **français, arabe et/ou anglais** (au choix à chaque relance) ;
  **courriel** prérempli (adresse du fichier SI) à relire, puis ouvert dans votre messagerie.
- **Suivi** : chaque relance a une échéance (8 jours par défaut) et un état — en attente, en retard, complète ;
  compteurs « Jamais relancés » et « Relances en retard ». Historique sur la fiche et colonne « Relance » dans la liste.
- Réglages dans **Paramètres › Relances** (en-tête, ville, signataire, délai, langues par défaut). Une relance ne
  modifie jamais les valeurs du dossier et s'annule depuis le journal des opérations.

## 3.17.0 — revue rapide par lot
- Nouvel onglet **Revue rapide** (groupe « Contrôler ») : choisissez un champ (RIB, n° de CIN, contrat, grade,
  année…) et passez en revue, dossier après dossier, toutes les valeurs « à vérifier », sans ouvrir chaque fiche.
- L'extrait de la pièce autour de la zone lue (signature et cachet pour le contrat, ligne du RIB, bande de la CIN…)
  est affiché à côté de la valeur ; l'extrait suivant est préparé pendant que vous lisez.
- Clavier : **Entrée** enregistre, **C** modifie, **↓ / ↑** passe ou revient, **F** ouvre la fiche, **1 à 9** choisit
  un verdict. Pour le contrat et le grade, aucun verdict n'est présélectionné.
- Les dossiers les plus proches d'être complets passent d'abord ; les dossiers validés ne sont pas proposés. Chaque
  enregistrement est une correction manuelle (historisée, annulable au journal des opérations).

## 3.16.1 — corrections suite au rapport d'incident du 18/12/2026
- **Diagnostic › Pièces** : le nombre de « pièces pas encore lues » comptait aussi les fichiers en réserve et les
  fichiers sans enseignant. Il ne compte plus que les pièces rattachées à un dossier et jamais lues (comme la fiche) ;
  la réserve et les fichiers sans enseignant sont indiqués à part.
- **Diagnostic › Système** : sur certains PC, Windows mettait trop de temps à répondre sur le modèle du processeur et
  le diagnostic du démarrage enregistrait une erreur. Cette information n'est plus demandée à Windows.
- **Visionneuse** : l'avertissement « ResizeObserver loop… » du navigateur (sans conséquence) ne s'affiche plus comme
  une erreur de l'écran et n'est plus compté dans le diagnostic.

## 3.16.0 — statut Militaire, autorisation non requise
- **Privé/public** propose désormais **Militaire** (détecté sur les pièces : FAR, hôpital militaire, gendarmerie
  royale…, ou choisi à la main).
- **Autorisation non requise** (en vert) pour le **secteur privé**, et pour le **public ou militaire** dont le dossier
  contient une **attestation de retraite** ou une **démission acceptée** (nouveau type de pièce).
- Avec seulement un **engagement sur l'honneur** ou une **attestation de l'Ordre** : « Autorisation non requise ? –
  à confirmer » (orange). Sur la fiche, **« ✓ Confirmer : autorisation non requise »** la passe au vert ; votre
  confirmation est conservée (annulable, jamais écrasée par une relance de l'OCR).
- Secteur inconnu : l'autorisation reste exigée. Une dispense retire « Autorisation » des pièces manquantes.
- Corriger Privé/public suffit : la dispense est recalculée aussitôt, sans relancer l'OCR.
- Correction : la case « Inclure les pièces » de la sauvegarde complète ne se décoche plus si on la coche juste
  après « Sauvegarder maintenant ».

## 3.15.0 — place sur le disque, données déplaçables sur un autre disque
- **Paramètres › Emplacement des données** (nouvelle rubrique) : place occupée par l'application, rubrique par
  rubrique (pièces, lectures OCR gardées en mémoire, sauvegardes, base de données), et place libre sur le disque.
- **Déplacer les données** sur un autre disque de l'ordinateur (ex. D:\ControleDossiers) pour libérer C: : tout est
  copié, vérifié fichier par fichier, puis l'application reprend au nouvel endroit sans redémarrer ni vous
  déconnecter ; l'ancienne copie n'est effacée qu'après. En cas de problème pendant la copie, rien ne change : les
  données restent à l'ancien endroit. « Revenir au dossier par défaut » refait le chemin inverse. Les clés USB,
  lecteurs réseau et dossiers OneDrive / Dropbox sont refusés (la base s'y abîmerait).
- **Diagnostic** : la ligne « Dossier des données » indique aussi ce que l'application y occupe, et propose le
  déplacement quand la place manque.

## 3.14.0 — n° de CIN des nouvelles cartes, relance depuis la fiche
- **N° de CIN** : sur les nouvelles cartes, la bande du bas (verso) était souvent rejetée pour un seul caractère, le
  chiffre de contrôle du n° de document lu comme une lettre (« 8 » lu « B »). Cette position ne contient qu'un
  chiffre : elle est corrigée, et le chiffre de contrôle global vérifie toujours l'ensemble.
- Quand le verso est au-dessus du recto sur la même page, le n° imprimé « N° … » n'est plus confondu avec un morceau
  de la bande du bas : la concordance des deux numéros (3.11) fonctionne.
- **Fiche enseignant** : nouveau bouton **« ↻ Relancer l'OCR »** pour relire et recalculer ce seul dossier ; vos
  corrections et votre validation restent. Les dossiers déjà lus se recalculent sans relire les images (rapide).

## 3.13.0 — scans de copieur mieux lus
- **PDF scannés par un copieur** : beaucoup de copieurs ajoutent au PDF leur propre lecture du texte, invisible sous
  l'image et souvent fausse (cartes d'identité, RIB). L'application l'utilisait comme un texte fiable et ne lisait pas
  l'image. Désormais cette couche invisible est ignorée et l'image est lue par l'OCR de l'application. Les vrais PDF
  numériques (Word, attestations) sont toujours lus tels quels.
- **Après une correction manuelle** (type de page, « Changer d'enseignant… ») : si des pièces du dossier doivent être
  relues, leur lecture OCR est lancée aussitôt, puis le dossier est recalculé. Vos corrections de valeurs restent.
- **Pour les dossiers déjà traités** : « Relancer l'OCR » (ou un traitement) relit seulement les pièces concernées ;
  les autres restent en cache. La visionneuse indique pour chaque page « texte du PDF » ou « lue par l'OCR ».

## 3.12.0 — dossier de pièces partagé, nouveaux codes couleurs
- **Codes couleurs de contrôle redessinés** : chaque statut s'affiche en pastille, une icône pleine (✓ conforme,
  ! à vérifier, ✕ non conforme, ✕ gris pour une pièce absente, ✎ corrigé) avec le texte sur une teinte douce. Fini les
  aplats vifs : les lignes restent blanches, et « score < 80 % » ou « validé puis modifié » se lisent à un liseré jaune
  ou bleu à gauche de la ligne. Le score s'accompagne d'une petite barre. Même rendu dans la fiche, les périodes, le
  partage et l'instantané, dans les 3 thèmes, en clair comme en sombre. **L'export Excel garde ses couleurs d'origine.**
- **Fichiers déplacés ou renommés** : quand vous réimportez le dossier partagé (Drive…) et qu'un collègue a déplacé ou
  renommé une pièce, l'application la reconnaît à son contenu : pas de doublon, pas de nouvelle lecture OCR, et les
  rattachements faits à la main suivent la pièce.
- **Fichiers disparus** : une pièce qui n'est plus dans le dossier réimporté n'est **jamais retirée** automatiquement.
  Elle est signalée dans « À traiter » (« Pièce absente du dossier partagé ») et marquée « absente du dossier partagé »
  dans la visionneuse. Vous décidez : la garder (« Ignorer… ») ou la supprimer. Si elle revient, le signalement
  disparaît seul.
- Le résumé de l'import indique combien de fichiers ont été déplacés ou renommés et combien sont absents.
- Un ZIP de quelques fichiers ajoutés ne fait rien signaler : seul un réimport du même dossier compare les absences.

## 3.11.0 — n° de CIN mieux lu
- **N° de CIN** : il s'écrit maintenant aussi quand le chiffre de contrôle de la bande du bas de la carte est
  illisible, à condition que le numéro de cette bande et le numéro imprimé « N° … » sur la carte soient identiques
  (recto et verso compris, même sur deux pages). Sur les cartes d'essai abîmées, le numéro est trouvé dans 100 % des
  cas au lieu de 83 %, sans aucune erreur. Si les deux numéros diffèrent, la cellule reste « Oui » : à vérifier.
- Moins de remarques « nom sur la CIN différent » à tort (lettres parasites lues après le prénom).
- Les dossiers déjà lus gardent leurs résultats jusqu'à leur prochaine lecture (« Relancer l'OCR »).

## 3.10.0 — ergonomie et accessibilité
- **Fiche enseignant** : le filtre global est replié sur une ligne (« Filtre global ▾ », un clic le déplie) ; les
  valeurs lues et la visionneuse remontent dans l'écran.
- **Liste des enseignants au clavier** : Tab atteint les lignes, flèches haut / bas pour passer d'une ligne à l'autre,
  Entrée ouvre la fiche (comme le clic).
- **Lisibilité** : le bouton « Importer des pièces… » de la fiche était trop pâle en mode sombre (les 3 thèmes) ; il
  est maintenant lisible.
- **Lecteurs d'écran et clavier** : chaque bouton-icône de la fiche (🔍, ✎, 📎, ↺, ◀ ▶) dit à quel champ il
  s'applique ; listes déroulantes, cases à cocher et filtres de la grille ont un nom ; les tableaux qui défilent
  (journal d'audit, périodes…) se font défiler au clavier.
- À chaque modification, les 13 écrans sont contrôlés automatiquement dans les 3 thèmes, en clair et en sombre
  (contrastes, noms des boutons, accès au clavier), sur Windows.
- **Nouvelles versions à télécharger directement** : chaque version contrôlée sur Windows est publiée sur la page
  « Releases » du dépôt GitHub (`ControleDossiers-<version>.zip`). Guide d'utilisation mis à jour.

## 3.9.0 — qualité de la lecture mesurée
- **Tableau de bord › « Lecture correcte par champ »** : pour chaque champ (RIB, banque, n° de CIN, date, heures,
  année, spécialité, grade, contrat…), la part des dossiers validés où la valeur lue par l'OCR était la bonne, par
  exemple « RIB : 96 % (115/120) ». La mesure vient de vos propres vérifications : une valeur que vous avez corrigée
  compte comme une erreur de lecture, une valeur que vous avez dû saisir parce que rien n'avait été lu compte comme
  « non lu ». Elle s'affiche dès que 10 dossiers validés ont une valeur lue pour ce champ, et suit le filtre global.
- **Pages scannées de travers redressées** avant la lecture : sur les dossiers d'essai, une page inclinée de quelques
  degrés est maintenant lue juste à 99 % au lieu de 82 % (n° de CIN, RIB, dates, heures). Les zones surlignées de la
  visionneuse suivent. Les dossiers déjà lus gardent leurs résultats jusqu'à leur prochaine lecture.
- Chaque modification de l'application est maintenant contrôlée sur un jeu de dossiers fictifs abîmés exprès
  (scan, page de travers, tournée, floue, basse résolution, photo sombre) : au moins 95 % de valeurs justes et
  aucune valeur fausse présentée comme sûre.

## 3.8.1 — code assaini (aucun changement visible)
- Rien ne change à l'écran ni dans les résultats : le code de l'application a été rangé et vérifié.
- Le résultat du contrôle sur un jeu de dossiers fictifs est désormais figé : toute modification involontaire du moteur
  est détectée automatiquement, sur Linux comme sur Windows.
- Vérifications automatiques supplémentaires à chaque modification (qualité du code, types, interface).

## 3.8.0 — diagnostic et rapport d'incident
- **Paramètres › Diagnostic** : l'application vérifie elle-même Tesseract et ses dictionnaires, le processus de lecture
  (test de lecture réel), la place disque, la base, les sauvegardes et les erreurs récentes. Chaque point est marqué
  OK, À vérifier ou Erreur, avec la marche à suivre. Le diagnostic est aussi fait à chaque démarrage ; un problème
  s'affiche sur l'Accueil.
- **« Préparer le rapport d'incident »** : un ZIP à envoyer au support à la place des captures d'écran. Il ne contient
  aucune pièce, base ou mot de passe ; noms, noms de fichiers, CIN et RIB y sont masqués.
- Plus de bouton qui tourne sans fin : au-delà de 5 minutes sans réponse, un message explique quoi faire. La lecture des
  pièces depuis la fiche dit clairement quand elle continue en arrière-plan.
- Les erreurs de l'écran sont enregistrées (masquées) dans le journal technique et signalées une fois.
- Contrôle automatique sur un vrai Windows à chaque modification (dossier au nom accentué, vrai ControleDossiers.exe).

## 3.7.1 — import de pièces en vrac
- Fiche enseignant › **« ⇪ Importer des pièces… »** : un ou plusieurs fichiers, ou un ZIP, ajoutés d'un coup au dossier ;
  l'application propose ensuite de lancer la lecture OCR.

## 3.7.0 — animations et touches signature
- **Recherche rapide** : Ctrl K (ou « Rechercher » en haut) ouvre une fiche par nom, CIN ou matricule, ou va à un écran.
- **Valider** pose un tampon « Validé », puis ouvre le dossier suivant de la liste.
- Le nom cliqué dans la liste glisse jusqu'à la fiche ; J / K font glisser la fiche vers le dossier suivant / précédent.
- **Lecture en direct** pendant le traitement OCR (page balayée, fil des dossiers et fichiers lus) et liseré lumineux
  autour de la carte tant que l'OCR travaille.
- Correction du RIB : les chiffres se rangent par blocs et la clé est vérifiée pendant la saisie.
- Indicateurs qui comptent jusqu'à leur valeur, puis l'écart avec le calcul précédent ; zone source qui se dessine dans la
  visionneuse ; écrans vides illustrés.
- Tout s'arrête si Windows est réglé pour réduire les animations. Aucune règle de contrôle ne change.

## 3.6.0 — trois thèmes au choix
- **Paramètres › Apparence** : choisissez votre thème, **Majorelle** (bleu profond), **Merzouga** (sable et prune) ou
  **Tadelakt** (chaux et brun), chacun en mode clair ou sombre. Le thème s'affiche dès le clic ; « Enregistrer » le garde.
- Nouvelle présentation commune aux trois thèmes : menu en icônes à gauche (plus de place pour les données), panneaux
  arrondis, Accueil avec un bandeau coloré et des indicateurs en barres segmentées, icônes nettes partout.
- Les couleurs des statuts restent exactement celles de l'Excel. La couleur principale suit le thème, sauf si vous
  cochez « Choisir ma propre couleur ».

## 3.5.4 — lecture OCR dans un dossier au nom accentué
- Correction : l'application placée dans un dossier dont le nom contient des accents (ex. OneDrive « Université
  Privé… ») ne pouvait plus lire les pièces (« Failed to init API… tessdata »). Les fichiers concernés sont relus.

## 3.5.3 — lecture des pièces fiabilisée, suppression, fonds d'écran
- « Lire maintenant » : si la lecture d'un fichier fait tomber un processus, l'application le relance et relit le
  fichier ; un fichier vraiment illisible est signalé avec la raison sur la fiche.
- **Supprimer** une pièce ou un profil d'enseignant (annulable depuis le Journal des opérations).
- **Fonds d'écran** en thème clair et sombre (Paramètres › Apparence : Image ou Uni).

## 3.5.2 — sauvegarde complète corrigée
- « Exporter une sauvegarde complète » fonctionne avec de gros volumes de pièces : préparation en arrière-plan avec
  barre de progression, fichier enregistré dans le dossier des sauvegardes (emplacement affiché) puis bouton
  « Télécharger ». L'espace disque est vérifié avant de commencer.
- Fermeture plus sûre (Quitter, restauration) quand un calcul de démarrage est encore en cours.

## 3.5.1 — rattachements automatiques à vérifier
- La règle de rattachement automatique ne change pas, mais les cas douteux vous sont signalés : prénom avant le nom
  dans le nom du fichier (ex. « NOM Mohamed Amine » rattaché à AMINE Mohamed), ou fichier rattaché à plusieurs
  enseignants. Où : À traiter (« Rattachement automatique à vérifier »), bandeau sur la fiche, Accueil.
- Sur la fiche : « C'est bien lui » (plus jamais signalé) ou « Changer d'enseignant… ».

## 3.5.0 — fiche corrigée, extraction, profils et statuts manuels, Accueil, interface premium
**Corrections**
- « Appliquer » le type d'une page fonctionne aussi quand le dossier contient une pièce jamais lue : la lecture est
  lancée et le dossier recalculé. Les pièces jamais lues ont désormais leurs pages et le choix du type.
- Visionneuse : la rotation garde la page entière et centrée ; zoom à la molette (Ctrl), au double-clic, glisser
  pour se déplacer, « Largeur » / « Page ».

**Nouveautés**
- **Accueil** : nouvelle rubrique d'accueil (situation, anneaux de progression, à faire maintenant, activité récente).
- **Extraire les pièces** d'un enseignant (une, plusieurs ou toutes ; fichier ou ZIP).
- **Changer d'enseignant** une pièce mal rattachée ; **modifier le nom et le prénom** d'un profil.
- **Ajouter un enseignant** à la main (gardé, puis fusionné au SI quand il y apparaît).
- **Statut actif / inactif par période** (en cours ou passée) ; conflits avec les listes importées signalés.
- Interface plus fluide : transitions, animations, retours visuels (désactivés si Windows réduit les animations).

**Migration des données** : automatique (migration 9).

## 3.4.1 — sauvegardes automatiques toutes les 3 minutes
- Sauvegardes automatiques toutes les **3 minutes** (au lieu de 30), seulement si des données ont changé.
- On garde les 48 dernières, **une par heure sur 24 heures** (nouveau : une journée entière de points de retour), une par
  jour sur 30 jours et une par semaine sur 6 mois. Paramètres › Sauvegardes affiche le nouvel intervalle.
- Aucune migration de données.

## 3.4.0 — aperçu et réserve des fichiers non attribués
**Nouveautés (Imports › Fichiers non attribués)**
- **Aperçu** : bouton « Aperçu » (ou clic sur le nom) → le fichier s'affiche dans un panneau à droite (pages, zoom,
  rotation) avec « Rattacher » et « Mettre en réserve » ; « Suivant » / « Précédent » (ou les flèches du clavier).
- **La liste ne remonte plus en haut** : après « Rattacher » ou « Réserve », seule la ligne traitée disparaît.
- **Réserve** : pour les fichiers dont l'enseignant n'existe pas dans l'extrait SI (un par un, ou cochés avec un motif).
  Ils sont lus par l'OCR en arrière-plan puis, à chaque nouvel import SI : **rattachés automatiquement** si la
  correspondance est certaine (nom ET prénom dans le nom du fichier, ou n° de CIN de l'extrait trouvé dans le contenu),
  **proposés** sinon (« Confirmer » / « Rejeter »). « Remettre à traiter » pour sortir un fichier de la réserve.
- Suggestions « nom proche » sous le nom du fichier (clic = enseignant choisi).

**Migration des données** : automatique (migration 8 : réserve, propositions).

## 3.3.0 — reclassement des pièces, ajout manuel, tableau de bord « cabinet »
**Corrections**
- **Rattachement des fichiers non rattachés** (Imports) : choisir un enseignant dans la liste puis « Rattacher » ne
  donne plus « Choisissez un enseignant dans la liste proposée ». Même correction pour les noms non reconnus des listes
  d'activité.
- Note PDF du tableau de bord : plus de traits bleus parasites sur les pages 2 et suivantes.

**Nouveautés**
- **Reclasser une page** depuis la fiche : dans la visionneuse (🔍), sous la page, « Type de cette page » → par exemple
  **CV** pour un CV que l'OCR avait pris pour un diplôme ; cochez « toute la pièce » pour toutes ses pages. Le dossier est
  recalculé tout de suite (sans relire), le champ CV passe à « Oui ». « Classement automatique » rend le choix de l'OCR.
- **Ajouter une pièce sur un champ** : bouton 📎 à côté de CV, Diplôme, CIN, RIB, Contrat, Attestation, Pièce
  justificative, Autorisation → choisissez le fichier ; il est rattaché, classé dans ce type et lu par l'OCR.
- Les deux actions s'annulent depuis le Journal des opérations ; la correction manuelle d'un champ reste possible.
- **Tableau de bord refondu** (standards de reporting des cabinets, IBCS) : « Messages clés » en tête, 5 indicateurs
  phares avec écart et tendance (dont le nouveau **« Prêts pour paiement »** : contrat valide + RIB certain +
  autorisation de l'année), entonnoir de traitement, conformité par domaine, Pareto des pièces manquantes, fiabilité,
  évolution, matrice des départements (cliquable), indicateurs détaillés repliables. Note PDF en 4 pages (titre =
  constat principal).

**Migration des données** : automatique (migration 7 : types de page imposés, historique des indicateurs). Les
tendances se construisent à partir des prochains imports et lectures.

## 3.2.0 — refonte visuelle
- Nouvelle page d'accueil (connexion) qui présente l'application ; écran de premier lancement et « mot de passe oublié »
  assortis.
- Menu regroupé par étape (Pilotage, Préparer, Contrôler, Diffuser, Administrer) ; bandeau plus sobre ; boutons, champs,
  tableaux, indicateurs et fenêtres harmonisés ; lecture plus confortable. Couleurs des statuts inchangées.
- Utilisable sur téléphone ou tablette : menu ☰, filtre global repliable, journal des opérations en cartes.
- Aucune donnée ni fonction modifiée ; aucune migration.

## 3.1.0 — journal des opérations
**Nouveautés**
- Onglet **Journal des opérations** : toutes vos actions (corrections, validations, anomalies, imports SI, imports de
  pièces, rattachements, fusions, exclusions, listes d'activité, traitements OCR, référentiels, paramètres, modèles
  d'export, partages…) avec **Annuler**, **Rétablir** et, selon le cas, **Modifier**. Les opérations plus récentes qui
  dépendent de celle que vous annulez sont listées et annulées avec elle après votre confirmation. Aucune limite de
  durée ; rien n'est effacé du journal. Les actions sans retour possible (exports, instantanés, sauvegardes, mot de
  passe) y figurent pour information.
- Sur chaque fiche enseignant : « Opérations sur ce dossier (annuler / modifier) ».
- Visionneuse « plan technique » : fond quadrillé, cadre cyan, repères aux coins des zones, étiquettes plus lisibles.

**Migration des données** : automatique (tables du journal ajoutées). Les actions faites avant la 3.1 n'apparaissent
pas dans le journal.

## 3.0.0 — livraison finale (phase 4)
**Nouveautés**
- **Paramètres › Référentiels** : table des grades FR/AR, codes banques, mots-clés de classement des pièces, indices dans
  les noms de fichiers, seuil du score de fiabilité. Chaque modification crée une version (commentaire, date), toujours
  réversible (« Revenir à cette version », y compris aux valeurs d'origine). Un grade sans règle connue donne
  « Non justifié (contrôle manuel) ». « Tester le classement » sur un texte ; « Recalculer les dossiers déjà traités »
  (réutilise les lectures, rapide).
- **Paramètres › Apparence** : thème clair (par défaut) ou **sombre**, couleur principale (refusée si le texte blanc
  devient illisible), nom affiché, logo.
- **Paramètres › Général** : port local, **nouveau code de secours**, critères de priorité du tableau de bord.
- **Guide d'utilisation** (PDF, 25 pages, captures fictives), ouvrable depuis le bas de l'écran.
- Durcissement : tailles des fichiers reçus bornées, archives piégées refusées, corps de requête borné, journaux
  vérifiés sans CIN ni RIB, absence d'appel réseau vérifiée (voir `docs/SECURITE.md`).
- Test de charge : 4 000 enseignants et 60 000 pages fictifs (tableau de bord 0,2 s, grille 0,2 s côté serveur,
  1,5 s affichée dans le navigateur).

**Corrections**
- Lien de partage sans adresse réseau détectée : le nom du PC est proposé.

**Migration des données** : automatique au premier lancement (aucune table modifiée ; les référentiels d'origine restent
en vigueur tant que vous n'en enregistrez pas une nouvelle version).

## 2.3.0 — phase 3 (pilotage et diffusion)
- Tableau de bord (écran d'accueil) : 25 indicateurs cliquables, graphiques, évolution import après import, priorités,
  export PDF.
- Exports personnalisables (champs, ordre, Excel en couleurs / CSV / PDF, masquage CIN/RIB) et modèles enregistrés.
- Partage sur le réseau local en lecture seule (expiration, révocation, journal) ; instantané protégé par mot de passe.
- Migration : table `dashboard_snapshot` ajoutée.

## 2.2.1 — correctif
- Qualité de l'extrait SI : fiches suspectes, exclusions définitives mémorisées. Carte de reprise v1.8 réaffichée.

## 2.2.0 — phase 2 (fiche enseignant et traitement)
- Fiche enseignant avec visionneuse et zones surlignées ; corrections historisées ; validation ; À traiter ;
  contrôle croisé SI ↔ pièces ; journal d'audit filtrable ; sauvegardes toutes les 30 minutes et restauration ;
  reprise du fichier Excel v1.8 ; fusion des doublons.

## 2.1.0
- Listes d'activité par période, contrôle de l'autorisation de l'année universitaire, téléphones au format +212,
  alerte « RIB en notation scientifique ».

## 2.0.x — phase 1 (socle)
- Connexion et chiffrement, import SI (Excel/CSV) avec correspondance et écarts, import des pièces (ZIP ou dossier),
  traitement OCR en tâche de fond (reprise après coupure), liste des enseignants, export « Format modèle OCR »,
  paquet portable Windows.
