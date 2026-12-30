"""Paramètres : colonnes du modèle Excel, mots-clés, dictionnaires.
Ce fichier peut être modifié sans toucher au reste du programme."""

VERSION = "1.8"
CACHE_VERSION = "1.1"     # ne change que si la lecture OCR change (garde le cache)

HEADER_ROW = 2          # ligne des titres dans le modèle
FIRST_DATA_ROW = 3

COL = {
    "nom": "A", "prenom": "B", "grade": "C", "etab": "D", "diplomes": "E", "specialite": "F",
    "cin": "G", "secteur": "H", "piece_i": "I", "contrat": "J", "diplome_ok": "K", "cv": "L",
    "attest_m": "M", "date": "N", "total_h": "O", "h_sem": "P", "semaines": "Q", "annee": "R",
    "obs": "S", "score": "T", "note": "U", "grade_check": "V", "rib": "W", "rib_score": "X",
}
# colonnes que le programme écrit (A, B, C = grade du SI, et U ne sont jamais modifiées)
OUTPUT_KEYS = ["grade_check", "etab", "diplomes", "specialite", "cin", "secteur", "piece_i", "contrat",
               "diplome_ok", "cv", "attest_m", "date", "total_h", "h_sem", "semaines", "annee",
               "obs", "score", "rib", "rib_score", "banque"]
LABELS = {"grade": "Grade", "grade_check": "Contrôle grade", "rib": "RIB", "rib_score": "Score RIB", "banque": "Banque", "etab": "Établissement", "diplomes": "Diplômes", "specialite": "Spécialité",
          "cin": "N° CIN", "secteur": "Privé/public", "piece_i": "Engagement/Ordre/Autorisation",
          "contrat": "Contrat", "diplome_ok": "Diplômes (pièce)", "cv": "CV",
          "attest_m": "Attestation Ordre/travail", "date": "Date autorisation",
          "total_h": "Total heures", "h_sem": "Heures/semaine", "semaines": "Total semaines",
          "annee": "Année"}

# Les colonnes sont retrouvées par leur TITRE (ligne 2), où qu'elles soient : vous pouvez ajouter ou
# déplacer des colonnes (ex. « Département »). Les colonnes absentes sont créées à la fin.
# (clé, motif sur le titre normalisé sans accents) — l'ordre compte
HEADER_RULES = [
    ("nom", r"^nom$"), ("prenom", r"^prenoms?$"), ("grade", r"^grade$"),
    ("departement", r"^departements?\b"),
    ("etab", r"^etablissement"), ("diplomes", r"diplomes? universitaires?"), ("specialite", r"^specialite"),
    ("cin", r"\bcin\b|\bcnie\b"), ("secteur", r"prive|public"), ("piece_i", r"^engagement"),
    ("grade_check", r"controle( du)? grade"), ("rib_score", r"score.*\brib\b|\brib\b.*score"),
    ("rib", r"\brib\b"), ("banque", r"^banques?$|^banque\b|^nom de (la )?banque"), ("score", r"^score"), ("contrat", r"^contrat"), ("diplome_ok", r"^diplomes?( \(piece\))?$"),
    ("cv", r"^cv$"), ("attest_m", r"attestation.*travail"), ("date", r"^date"), ("total_h", r"^total heures"),
    ("h_sem", r"heures ?(/|par) ?semaine"), ("semaines", r"^total semaines"), ("annee", r"^annee"),
    ("obs", r"^observation"), ("note", r"^note"),
]
NEW_HEADERS = {"note": "NOTE / VALIDATION", "grade_check": "CONTRÔLE GRADE (C)", "rib": "RIB",
               "rib_score": "SCORE RIB", "banque": "BANQUE"}

# --------------------------------------------------------------------------- banques (code = 3 premiers chiffres du RIB)
# Source : liste des codes établissements Bank Al-Maghrib (vérifiée nov. 2026).
BANK_CODES = {
    "001": "Bank Al-Maghrib", "002": "Arab Bank", "003": "CaixaBank", "005": "Union Marocaine de Banques",
    "007": "Attijariwafa bank", "011": "Bank of Africa (BMCE)", "013": "BMCI", "019": "Attijariwafa bank (ex-Wafabank)",
    "021": "Crédit du Maroc", "022": "Saham Bank (ex-Société Générale Maroc)", "023": "ABN AMRO Bank",
    "025": "Banque Marocaine d'Aide à l'Orientation", "026": "Union Internationale des Banques", "028": "Citibank Maghreb",
    "031": "Société Maghrébine de Dépôts et de Crédit", "045": "Bank Al Amal", "050": "CFG Bank", "054": "CDG Capital",
    "060": "Caisse de Dépôt et de Gestion", "070": "Banco Sabadell Maroc",
    "205": "Banque Nationale pour le Développement Économique", "225": "Crédit Agricole du Maroc", "230": "CIH Bank",
    "310": "Trésorerie Générale du Royaume", "350": "Al Barid Bank", "360": "Umnia Bank", "361": "BMCI Najmah",
    "362": "Bank Assafa", "363": "Dar Al Amane", "364": "Arreda", "365": "Al Akhdar Bank", "366": "Bank Al-Yousr",
    "511": "Crédit à la Consommation de France et du Maroc",
}
for _c, _r in {"048": "Securities Services", "101": "Centre Sud", "105": "El Hoceima", "109": "Beni Mellal",
               "117": "El Jadida Safi", "121": "Errachidia", "127": "Fès Taza", "130": "Jadida", "133": "Gharb",
               "140": "Khouribga", "143": "Laâyoune", "145": "Marrakech Beni Mellal", "148": "Meknès",
               "150": "Nador El Hoceima", "155": "Ouarzazate", "157": "Oujda", "159": "Safi", "163": "Berkane",
               "164": "Tanger Tétouan", "169": "Taza", "172": "Tétouan", "175": "Tiznit", "178": "Casablanca",
               "181": "Rabat Kénitra", "195": "Casa Est", "197": "Casa Sud"}.items():
    BANK_CODES[_c] = f"Banque Populaire ({_r})"
BANK_CODES["190"] = "Banque Centrale Populaire"
# nom de banque écrit sur la pièce -> groupe (pour recouper le code)
BANK_TEXT = [
    ("attijari", "ATTIJARI"), (r"wafa ?bank", "ATTIJARI"), (r"bank of africa|\bbmce\b", "BOA"),
    (r"\bbmci\b|najmah", "BMCI"), (r"credit du maroc", "CDM"), (r"societe generale|saham bank|\bsgmb\b", "SG"),
    (r"\bcih\b|credit immobilier et hotelier", "CIH"), (r"credit agricole", "CAM"),
    (r"banque populaire|chaabi|banque centrale populaire|\bbcp\b", "BP"), (r"al barid", "ABB"),
    (r"\bcfg\b", "CFG"), (r"umnia", "UMNIA"), (r"assafa", "ASSAFA"), (r"dar al amane", "DAA"),
    (r"al akhdar", "AKHDAR"), (r"al.?yousr", "YOUSR"), (r"arab bank", "ARAB"), (r"citibank", "CITI"),
    (r"tresorerie generale", "TGR"), (r"sabadell", "SABADELL"), (r"bank al amal", "AMAL"), (r"cdg capital", "CDGC"),
]
BANK_GROUP = {"007": "ATTIJARI", "019": "ATTIJARI", "011": "BOA", "013": "BMCI", "361": "BMCI", "021": "CDM",
              "022": "SG", "230": "CIH", "225": "CAM", "350": "ABB", "050": "CFG", "360": "UMNIA", "362": "ASSAFA",
              "363": "DAA", "365": "AKHDAR", "366": "YOUSR", "002": "ARAB", "028": "CITI", "310": "TGR",
              "070": "SABADELL", "045": "AMAL", "054": "CDGC"}
for _c in BANK_CODES:
    if BANK_CODES[_c].startswith(("Banque Populaire", "Banque Centrale Populaire")):
        BANK_GROUP[_c] = "BP"
GROUP_NAME = {"ATTIJARI": "Attijariwafa bank", "BOA": "Bank of Africa (BMCE)", "BMCI": "BMCI", "CDM": "Crédit du Maroc",
              "SG": "Saham Bank (ex-Société Générale Maroc)", "CIH": "CIH Bank", "CAM": "Crédit Agricole du Maroc",
              "BP": "Banque Populaire", "ABB": "Al Barid Bank", "CFG": "CFG Bank", "UMNIA": "Umnia Bank",
              "ASSAFA": "Bank Assafa", "DAA": "Dar Al Amane", "AKHDAR": "Al Akhdar Bank", "YOUSR": "Bank Al-Yousr",
              "ARAB": "Arab Bank", "CITI": "Citibank Maghreb", "TGR": "Trésorerie Générale du Royaume",
              "SABADELL": "Banco Sabadell Maroc", "AMAL": "Bank Al Amal", "CDGC": "CDG Capital"}

SCORE_THRESHOLD = 80     # en dessous : ligne surlignée
KEEP_BACKUPS = 5

# --------------------------------------------------------------------------- types de pièces
DOC_TYPES = ["CIN", "RIB", "CV", "DIPLOME", "AUTORISATION", "ATT_TRAVAIL", "ATT_ORDRE",
             "ATT_RETRAITE", "ATT_DEMISSION", "ENGAGEMENT", "CONTRAT", "AUTRE"]
DOC_LABEL = {"CIN": "Carte d'identité", "RIB": "RIB", "CV": "CV", "DIPLOME": "Diplôme",
             "AUTORISATION": "Autorisation", "ATT_TRAVAIL": "Attestation de travail",
             "ATT_ORDRE": "Attestation de l'Ordre", "ATT_RETRAITE": "Attestation de retraite",
             "ATT_DEMISSION": "Démission acceptée",
             "ENGAGEMENT": "Engagement sur l'honneur", "CONTRAT": "Contrat", "AUTRE": "Autre"}

# (motif regex sur texte normalisé sans accents, en minuscules ; poids)
KEYWORDS = {
    "CIN": [(r"carte nationale", 4), (r"idmar", 5), (r"valable jusqu", 4), (r"etat ?civil", 3),
            (r"البطاقة الوطنية", 4), (r"\bcan \d{6}", 4), (r"<<<<<", 2), (r"\bne le\b|\bnee le\b", 2),
            (r"(fils|fille) de", 2), (r"صالحة إلى غاية", 3)],
    "RIB": [(r"identite bancaire", 6), (r"\brib\b", 3), (r"\biban\b", 3), (r"swift", 2),
            (r"code banque", 3), (r"cle rib", 3), (r"n° ?compte", 2)],
    "CV": [(r"curriculum", 5), (r"parcours professionnel", 4), (r"experiences? professionnelles?", 4),
           (r"\bformations?\b", 2), (r"competences", 2), (r"langues", 2), (r"e-?mail", 1),
           (r"activites (pedagogiques|de recherche)", 3), (r"publications", 1), (r"\bcv\b", 2)],
    "DIPLOME": [(r"diplome de (doctorat|specialite)", 6), (r"doctorat en medecine", 4),
                (r"le doyen", 3), (r"est delivre", 2), (r"titulaire", 1), (r"دبلوم", 2),
                (r"الدكتوراة|الدكتوراه", 3), (r"vu le dahir portant loi", 2), (r"jury", 1),
                (r"diplome (national|universitaire)", 4), (r"certificat d'?etudes superieures", 3)],
    "AUTORISATION": [(r"\bautorisation\b", 5), (r"est autorise", 5), (r"ساعات إضافية", 5),
                     (r"إلقاء ساعات|القاء ساعات", 5), (r"ترخيص|رخصة", 4), (r"heures supplementaires", 3),
                     (r"encadrement des stagiaires", 4), (r"عدد الأسابيع|عدد الاسابيع", 3),
                     (r"للساعات", 2)],
    "ATT_TRAVAIL": [(r"t?testation de travail", 6), (r"est en fonction|en fonction", 3),
                    (r"شهادة العمل|شهادة إدارية", 5), (r"exerce (en qualite|actuellement)", 3),
                    (r"directeur de l'hopital", 1)],
    "ATT_ORDRE": [(r"ordre national des medecins", 6), (r"conseil (national|regional) de l'ordre", 6),
                  (r"ordre des (medecins|pharmaciens|chirurgiens)", 5), (r"الهيئة الوطنية للطبيبات", 6),
                  (r"الهيئة الوطنية للأطباء|الهيئة الوطنية لأطباء|هيئة الصيادلة", 6),
                  (r"inscrit au tableau", 4), (r"جدول (المجلس|الأطباء)", 3)],
    "ATT_RETRAITE": [(r"retraite", 4), (r"radie des controles", 6), (r"التقاعد", 5),
                     (r"admis a faire valoir ses droits", 6)],
    # 3.16 (D-124) : décision ou attestation d'acceptation de la démission (fonction publique ou militaire)
    "ATT_DEMISSION": [(r"accept(e|ee|ation)( de)? (la |sa |votre )?demission", 8), (r"demission (est )?acceptee", 8),
                      (r"قبول (طلب )?(ال)?استقالة", 8), (r"(ال)?استقالة", 3), (r"\bdemission\b", 3),
                      (r"cessation (definitive )?(de|des) fonctions", 2), (r"radie des cadres", 4)],
    "ENGAGEMENT": [(r"engagement sur l'honneur", 8), (r"m'engage", 4), (r"التزام", 4), (r"أتعهد", 5),
                   (r"je soussigne", 1)],
    "CONTRAT": [(r"contrat de (vacation|prestation|travail a duree|enseignement)", 8), (r"\bcontrat\b", 3),
                (r"entre les soussignes", 4), (r"\barticle (1|premier)\b", 1), (r"عقد", 3), (r"il a ete convenu", 3),
                (r"le present contrat", 4), (r"ci-?apres (denomme|designe|appele)", 3), (r"resiliation", 2),
                (r"en (deux|trois|2|3) exemplaires", 3), (r"lu et approuve", 2), (r"\bvacataire\b", 2),
                (r"les (deux )?parties", 2), (r"\bhonoraires?\b", 1), (r"العقد", 3), (r"المتعاقد", 3),
                (r"الطرف (الاول|الثاني)", 4), (r"قرئ وصودق عليه", 3),
                # modèle réel UPM : « Convention d'encadrement à durée déterminée »
                (r"convention d'?encadrement", 8), (r"\bconvention\b", 3), (r"entre[- ]les soussignes", 4),
                (r"la presente convention", 4), (r"a duree determinee", 3), (r"upm pedagogique", 4),
                (r"election de domicile", 3), (r"paraphees par les (deux )?parties", 6),
                (r"ci-?apres.{0,6}le medecin", 3), (r"medecin encadrant", 3), (r"d'(une|autre) part", 2),
                (r"rupture du contrat", 3), (r"exemplaires legalises", 4), (r"missions et attributions", 2)],
}
# indices dans le nom du fichier
FILENAME_HINTS = {
    "CIN": ["cin", "cnie", "identite"], "RIB": ["rib"], "CV": ["cv", "curriculum"],
    "DIPLOME": ["diplome", "diplomes", "doctorat"], "AUTORISATION": ["autorisation", "autorisations"],
    "ATT_TRAVAIL": ["travail"], "ATT_ORDRE": ["ordre"], "ATT_RETRAITE": ["retraite"],
    "ATT_DEMISSION": ["demission"],
    "ENGAGEMENT": ["engagement", "honneur"], "CONTRAT": ["contrat"],
}

# --------------------------------------------------------------------------- spécialités
# forme affichée : motifs (français sans accents, minuscules / arabe)
SPECIALITES = {
    "Gynécologie-Obstétrique": ["gynecolog", "obstetri", "أمراض النساء", "امراض النساء"],
    "Pédiatrie": ["pediatr", "طب الأطفال", "طب الاطفال"],
    "Cardiologie": ["cardiolog", "أمراض القلب"],
    "Chirurgie générale": ["chirurgie generale", "الجراحة العامة"],
    "Chirurgie pédiatrique": ["chirurgie pediatrique"],
    "Chirurgie cardio-vasculaire": ["chirurgie cardio"],
    "Neurochirurgie": ["neurochirurg", "جراحة الدماغ"],
    "Traumatologie-Orthopédie": ["traumatolog", "orthopedi", "جراحة العظام"],
    "Urologie": ["urolog", "المسالك البولية"],
    "Ophtalmologie": ["ophtalmolog", "طب العيون"],
    "ORL": ["oto-rhino", "\\borl\\b", "الأنف والأذن"],
    "Dermatologie": ["dermatolog", "الأمراض الجلدية"],
    "Pneumologie": ["pneumolog", "phtisiolog", "الأمراض الصدرية", "أمراض الرئة"],
    "Gastro-entérologie": ["gastro", "الجهاز الهضمي"],
    "Néphrologie": ["nephrolog", "أمراض الكلي"],
    "Neurologie": ["neurolog(?!.*chir)", "طب الأعصاب", "الأمراض العصبية"],
    "Psychiatrie": ["psychiatr", "الطب النفسي", "الأمراض العقلية"],
    "Endocrinologie": ["endocrinolog", "diabetolog", "الغدد"],
    "Médecine interne": ["medecine interne", "الطب الباطني"],
    "Rhumatologie": ["rhumatolog", "الروماتيزم"],
    "Hématologie": ["hematolog", "أمراض الدم"],
    "Oncologie": ["oncolog", "cancerolog", "radiotherap", "الأورام"],
    "Radiologie": ["radiolog", "imagerie medicale", "الأشعة"],
    "Anesthésie-Réanimation": ["anesthesi", "reanimation", "التخدير", "الإنعاش"],
    "Médecine d'urgence": ["medecine d'urgence", "urgentist"],
    "Anatomie pathologique": ["anatomie pathologique", "anatomopatholog"],
    "Biologie médicale": ["biologie medicale", "البيولوجيا الطبية"],
    "Microbiologie": ["microbiolog", "bacteriolog", "virolog"],
    "Parasitologie": ["parasitolog"],
    "Immunologie": ["immunolog"],
    "Biochimie": ["biochimi"],
    "Pharmacologie": ["pharmacolog"],
    "Toxicologie": ["toxicolog"],
    "Anatomie": ["\\banatomie\\b(?! patho)"],
    "Physiologie": ["physiolog"],
    "Histologie-Embryologie": ["histolog", "embryolog"],
    "Génétique": ["genetique"],
    "Médecine légale": ["medecine legale", "الطب الشرعي"],
    "Médecine du travail": ["medecine du travail", "طب الشغل"],
    "Santé publique / Épidémiologie": ["sante publique", "epidemiolog", "medecine communautaire"],
    "Médecine physique et réadaptation": ["medecine physique", "readaptation"],
    "Médecine générale": ["medecine generale", "medecin generaliste", "الطب العام"],
    "Néonatologie": ["neonatolog"],
    "Réanimation médicale": ["reanimation medicale"],
    "Médecine nucléaire": ["medecine nucleaire", "الطب النووي"],
    "Chirurgie thoracique": ["chirurgie thoracique"],
    "Chirurgie plastique et réparatrice": ["chirurgie plastique", "chirurgie reparatrice", "chirurgie esthetique"],
    "Chirurgie vasculaire": ["chirurgie vasculaire"],
    "Chirurgie viscérale": ["chirurgie viscerale", "chirurgie digestive"],
    "Maladies infectieuses": ["maladies infectieuses", "infectiolog"],
    "Allergologie": ["allergolog"],
    "Gériatrie": ["geriatr"],
    "Addictologie": ["addictolog"],
    "Stomatologie": ["stomatolog"],
    "Pédopsychiatrie": ["pedopsychiatr"],
    "Hépatologie": ["hepatolog"],
    "Angiologie": ["angiolog"],
    "Médecine aéronautique": ["medecine aeronautique"],
    "Médecine de famille": ["medecine de famille"],
    "Chirurgie (autre)": ["\\bchirurgie\\b(?! dentaire| buccale| orale)", "جراحه"],
    # dentaire
    "Prothèse conjointe": ["prothese conjointe", "prothese scellee"],
    "Prothèse adjointe": ["prothese adjointe"],
    "Odontologie conservatrice / Endodontie": ["odontologie conservatrice", "endodont"],
    "Parodontologie": ["parodontolog"],
    "Orthodontie": ["orthodont"],
    "Pédodontie": ["pedodont", "odontologie pediatrique"],
    "Chirurgie buccale": ["chirurgie buccale", "chirurgie orale"],
    "Implantologie": ["implantolog"],
    "Chirurgie maxillo-faciale": ["maxillo"],
    # pharmacie
    "Pharmacie galénique": ["galenique"],
    "Chimie thérapeutique": ["chimie therapeutique"],
    "Pharmacie clinique": ["pharmacie clinique"],
    "Pharmacognosie": ["pharmacognos"],
    "Pharmacie hospitalière": ["pharmacie hospitaliere"],
    "Hydrologie / Bromatologie": ["hydrolog", "bromatolog"],
    # paramédical / autres
    "Soins infirmiers": ["soins infirmiers", "infirmier"],
    "Kinésithérapie": ["kinesitherap"],
    "Sage-femme": ["sage-femme", "sage femme"],
}

# profession déduite de la spécialité (utilisée pour le contrôle du grade)
#   MED = médecin, DENT = médecin dentiste, PHARM = pharmacien, BIO = médecin ou pharmacien (biologistes),
#   PARA = paramédical (pas médecin)
SPEC_GROUP = {
    "DENT": ["Prothèse conjointe", "Prothèse adjointe", "Odontologie conservatrice / Endodontie", "Parodontologie",
             "Orthodontie", "Pédodontie", "Chirurgie buccale", "Implantologie"],
    "PHARM": ["Pharmacie galénique", "Chimie thérapeutique", "Pharmacie clinique", "Pharmacognosie",
              "Pharmacie hospitalière", "Hydrologie / Bromatologie"],
    "BIO": ["Biologie médicale", "Microbiologie", "Parasitologie", "Immunologie", "Biochimie", "Pharmacologie",
            "Toxicologie", "Génétique"],
    "PARA": ["Soins infirmiers", "Kinésithérapie", "Sage-femme"],
}
# disciplines hors santé : preuve positive d'un « non-médecin »
NON_SANTE_KW = [r"\bphysique\b(?! et readaptation)", r"\bchimie\b(?! therapeutique)", r"mathematique", r"informatique",
                r"economi", r"\bgestion\b", r"\bdroit\b", r"anglais", r"\bfrancais\b", r"\blangues?\b",
                r"communication", r"sociolog", r"philosoph", r"\bhistoire\b", r"geograph", r"architecture",
                r"\bgenie\b", r"statistique", r"faculte des sciences(?! de la sante| medicales)", r"\bfsjes\b",
                r"\bensa\b", r"ecole nationale (de commerce|d'architecture|des sciences appliquees)"]

# --------------------------------------------------------------------------- établissements
ACRONYMES = {
    "FMDR": "Faculté de Médecine Dentaire de Rabat",
    "FMDC": "Faculté de Médecine Dentaire de Casablanca",
    "FMPR": "Faculté de Médecine et de Pharmacie de Rabat",
    "FMPC": "Faculté de Médecine et de Pharmacie de Casablanca",
    "FMPM": "Faculté de Médecine et de Pharmacie de Marrakech",
    "FMPF": "Faculté de Médecine et de Pharmacie de Fès",
    "FMPO": "Faculté de Médecine et de Pharmacie d'Oujda",
    "FMPA": "Faculté de Médecine et de Pharmacie d'Agadir",
    "FMPT": "Faculté de Médecine et de Pharmacie de Tanger",
    "HMIMV": "Hôpital Militaire d'Instruction Mohammed V (Rabat)",
    "HMA": "Hôpital Militaire Avicenne (Marrakech)",
    "UIR": "Université Internationale de Rabat",
    "UM6SS": "Université Mohammed VI des Sciences de la Santé",
    "UPM": "Université Privée de Marrakech",
    "CHU": "CHU", "CHR": "CHR", "CHP": "CHP",
}

# --------------------------------------------------------------------------- public / privé
PUBLIC_KW = [r"\bppr\b", r"faculte de (medecine|pharmacie)", r"\bchu\b", r"\bchr\b", r"\bchp\b",
             r"centre hospitalier", r"hopital", r"ministere", r"forces armees", r"militaire",
             r"universite (cadi ayyad|mohammed v|hassan ii|sidi mohamed ben abdellah|ibn zohr|mohammed (premier|1er)|abdelmalek)",
             r"القطاع ?: ?العام", r"القطاع العام", r"وزارة الصحة", r"المركز الاستشفائي", r"جامعة القاضي عياض",
             r"\bfmdr\b|\bfmp[a-z]\b|\bhmimv\b", r"delegation du ministere", r"centre de sante"]
# 3.16 (D-124) : secteur militaire (Forces Armées Royales, santé militaire, Gendarmerie royale) ; l'emporte sur
# « Public » (un hôpital militaire est aussi public)
MILITAIRE_KW = [r"forces armees royales", r"forces armees", r"\bf\.?a\.?r\b", r"hopital militaire", r"\bhmimv\b",
                r"\bhmi\b", r"sante militaire", r"service de sante des far", r"gendarmerie royale", r"\bmilitaire\b",
                r"القوات المسلحة الملكية", r"المستشفى العسكري", r"العسكري", r"الدرك الملكي"]
PRIVE_KW = [r"clinique", r"cabinet", r"polyclinique", r"universite (privee|internationale)", r"\bupm\b",
            r"\buir\b", r"um6ss", r"secteur prive", r"القطاع ?: ?الخاص", r"القطاع الخاص", r"liberal",
            r"centre (de radiologie|d'imagerie) prive", r"a titre prive"]   # 3.40.3 (D-162) : attestation de l'Ordre
