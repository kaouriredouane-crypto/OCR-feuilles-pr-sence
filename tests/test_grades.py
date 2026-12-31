"""Contrôle du grade (colonne « Contrôle grade ») — règles validées avec l'utilisateur (v1.1 → v1.7).
Chaque cas : texte de pièce FICTIF, grade SI, début attendu du verdict."""
import re
import pytest
from conftest import page

def att(t):
    return [("ATT_X.pdf", [page(t)])]

ATT_FMP = ("Université Cadi Ayyad\nFaculté de Médecine et de Pharmacie\nMarrakech\nATTESTATION DE TRAVAIL\n"
           "Le Doyen de la Faculté de Médecine et de Pharmacie atteste que\nM. X\n{rang}\nSpécialité : {sp}\n"
           "exerce ses fonctions à ce jour.\nFait à Marrakech le 10/09/2025")
ATT_DOYEN = ("ATTESTATION DE TRAVAIL\nLe Doyen de la Faculté atteste que\nPr. X\n{rang}\n{sp}\n"
             "est en fonction à ce jour.\nFait à Marrakech le 12/09/2025")
ATT_FS = ("Université Cadi Ayyad\nFaculté des Sciences Semlalia\nMarrakech\nATTESTATION DE TRAVAIL\n"
          "Le Doyen de la Faculté des Sciences Semlalia atteste que\nM. X\nProfesseur de l'Enseignement Supérieur\n"
          "Département de Biologie\nSpécialité : Biologie cellulaire et Biochimie\nexerce ses fonctions à ce jour.\n"
          "Fait à Marrakech le 10/09/2025")
ATT_FS_AR = ("جامعة القاضي عياض\nكلية العلوم السملالية\nمراكش\nشهادة العمل\nيشهد عميد كلية العلوم السملالية أن السيد X\n"
             "أستاذ التعليم العالي\nشعبة البيولوجيا\nحرر بمراكش في 10/09/2025")
ATT_FMD = ("Université Mohammed V\nFaculté de Médecine Dentaire de Rabat\nATTESTATION DE TRAVAIL\nLe Doyen atteste que M. X, "
           "Professeur de l'Enseignement Supérieur, exerce à ce jour.\nFait le 10/09/2025")
AUT_AR = ("جامعة القاضي عياض\nكلية الطب والصيدلة\nطلب إلقاء ساعات إضافية\nالاسم : X\nالإطار : {g}\nالتخصص : طب الأطفال\n"
          "العدد الإجمالي للساعات : 28\nحرر بمراكش يوم 03/06/2026")
PES_MED = "Professeur de l'enseignement supérieur - médecin"

CASES = [
    # --- profession déduite de la spécialité (v1.2)
    ("PES + Cardiologie → PES médecin conforme", ATT_DOYEN.format(rang="Professeur de l'Enseignement Supérieur", sp="Spécialité : Cardiologie"), PES_MED, "Conforme"),
    ("PES + Cardiologie, SI non-médecin → refus", ATT_DOYEN.format(rang="Professeur de l'Enseignement Supérieur", sp="Spécialité : Cardiologie"), "PES non-médecin", "Non conforme → proposé : Professeur de l'enseignement supérieur - médecin"),
    ("Pédiatrie sans le mot Spécialité", ATT_DOYEN.format(rang="Professeur de l'Enseignement Supérieur", sp="Pédiatrie"), PES_MED, "Conforme"),
    ("PA + Néphrologie, SI PA non médecin → refus", ATT_DOYEN.format(rang="Professeur Assistant", sp="Néphrologie"), "PA non médecin ", "Non conforme → proposé : Professeur assistant - médecin"),
    ("PES + Parodontologie → dentiste", ATT_DOYEN.format(rang="Professeur de l'Enseignement Supérieur", sp="Spécialité : Parodontologie"), PES_MED, "Non conforme → proposé : Professeur de l'enseignement supérieur - médecin dentiste"),
    ("Biochimie (médecin OU pharmacien) → profession non vérifiée", ATT_DOYEN.format(rang="Professeur de l'Enseignement Supérieur", sp="Spécialité : Biochimie"), "Professeur de l'enseignement supérieur - pharmacien", "Conforme (profession non vérifiée)"),
    ("PES sans profession lisible, SI PES non-médecin → accepté non vérifié", ATT_DOYEN.format(rang="Professeur de l'Enseignement Supérieur", sp=""), "PES non-médecin", "Conforme (profession non vérifiée)"),
    ("Arabe : أستاذ التعليم العالي + طب الأطفال", "السيد X\nأستاذ التعليم العالي\nالتخصص : طب الأطفال", PES_MED, "Conforme"),
    # --- établissement émetteur prioritaire (v1.6)
    ("Fac. Sciences + biologie, SI PES médecin → non-médecin", ATT_FS, PES_MED, "Non conforme → proposé : PES non-médecin"),
    ("Fac. Sciences + biologie, SI PES non-médecin → conforme", ATT_FS, "PES non-médecin", "Conforme"),
    ("Fac. Sciences en arabe", ATT_FS_AR, PES_MED, "Non conforme → proposé : PES non-médecin"),
    ("FMP + Cardiologie, SI non-médecin → médecin", ATT_FMP.format(rang="Professeur de l'Enseignement Supérieur", sp="Cardiologie"), "PES non-médecin", "Non conforme → proposé : Professeur de l'enseignement supérieur - médecin"),
    ("Fac. Médecine Dentaire → dentiste", ATT_FMD, PES_MED, "Non conforme → proposé : Professeur de l'enseignement supérieur - médecin dentiste"),
    # --- qualificatif arabe final (v1.7)
    ("أستاذ التعليم العالي المبرز = agrégé", AUT_AR.format(g="أستاذ التعليم العالي المبرز"), "Professeur agrégé - médecin", "Conforme"),
    ("المبرز, SI PES → agrégé proposé", AUT_AR.format(g="أستاذ التعليم العالي المبرز"), PES_MED, "Non conforme → proposé : Professeur agrégé - médecin"),
    ("أستاذ التعليم العالي seul = PES", AUT_AR.format(g="أستاذ التعليم العالي"), PES_MED, "Conforme"),
    ("أستاذ مبرز", AUT_AR.format(g="أستاذ مبرز"), "Professeur agrégé - médecin", "Conforme"),
    ("أستاذ التعليم العالي مساعد = assistant", AUT_AR.format(g="أستاذ التعليم العالي مساعد"), "Professeur assistant - médecin", "Conforme"),
    # --- 3.41.2 (D-166) : « أستاذ محاضر » = maître de conférences = professeur assistant
    ("أستاذ محاضر = assistant", AUT_AR.format(g="أستاذ محاضر"), "Professeur assistant - médecin", "Conforme"),
    ("أستاذ محاضر, SI PES → assistant proposé", AUT_AR.format(g="أستاذ محاضر"), PES_MED, "Non conforme → proposé : Professeur assistant - médecin"),
    ("الأستاذ المحاضر = assistant", AUT_AR.format(g="الأستاذ المحاضر"), "Professeur assistant - médecin", "Conforme"),
    ("FR : Maître de conférences = assistant", AUT_AR.format(g="Maître de conférences"), "Professeur assistant - médecin", "Conforme"),
    ("FR : Maître de conférences agrégé reste agrégé", AUT_AR.format(g="Maître de conférences agrégé"), "Professeur agrégé - médecin", "Conforme"),
    ("أستاذ التعليم العالي مؤهل = habilité", AUT_AR.format(g="أستاذ التعليم العالي مؤهل"), "Professeur habilité", "Conforme"),
    ("FR : Professeur agrégé de l'enseignement supérieur", AUT_AR.format(g="Professeur agrégé de l'enseignement supérieur"), "Professeur agrégé - médecin", "Conforme"),
    ("FR : Professeur de l'enseignement supérieur assistant", AUT_AR.format(g="Professeur de l'enseignement supérieur assistant"), "Professeur assistant - médecin", "Conforme"),
]


@pytest.mark.parametrize("titre,texte,si,attendu", CASES, ids=[c[0] for c in CASES])
def test_grade(analyse, titre, texte, si, attendu):
    v, _, _, _ = analyse(att(texte), si)
    assert v["grade_check"].startswith(attendu), v["grade_check"]


# --- infirmière doctorante (v1.5) : le rang du directeur de thèse n'est pas le sien
NURSE = [
    ("Licence_X.pdf", [page("ROYAUME DU MAROC\nMinistère de la Santé\nInstitut Supérieur des Professions Infirmières et Techniques de Santé ISPITS Marrakech\nDIPLOME DE LICENCE\nFilière : Soins infirmiers - Option : Infirmier polyvalent\nest délivré à Mme FICTIVE Samira\nFait à Marrakech le 10/07/2015")]),
    ("Master_X.pdf", [page("Université Cadi Ayyad\nFaculté de Médecine et de Pharmacie de Marrakech\nDIPLOME DE MASTER SPECIALISE\nSciences infirmières - Soins infirmiers en santé communautaire\nLe Doyen\nPr. AUTRE Karim\nProfesseur de l'Enseignement Supérieur\ndélivré à FICTIVE Samira le 15/07/2019")]),
    ("Attestation_doctorat_X.pdf", [page("Université Cadi Ayyad\nCentre d'Etudes Doctorales Sciences de la Santé\nATTESTATION D'INSCRIPTION\nLe Directeur du CEDoc atteste que Mme FICTIVE Samira\nest régulièrement inscrite en 3ème année du cycle de Doctorat\nFormation doctorale : Sciences infirmières et santé\nsous la direction du Pr. AUTRE Ahmed,\nProfesseur de l'Enseignement Supérieur en Médecine Communautaire\nFaculté de Médecine et de Pharmacie de Marrakech\nFait à Marrakech le 02/10/2025")]),
]


@pytest.mark.parametrize("si,attendu", [
    ("Master/DESA/DEA/Doctorant", "Conforme"),
    ("Infirmier (Bac+3)", "Conforme"),
    # 3.42.0 (D-168, refonte validée le 31/12/2026) : liste fermée, le moteur ne propose plus un diplôme ou un métier
    # comme grade ; le grade SI non confirmé est « à vérifier »
    (PES_MED, "Non justifié – à vérifier"),
    ("Doctorat", "Non justifié – à vérifier"),
])
def test_infirmiere_doctorante(analyse, si, attendu):
    v, _, _, _ = analyse(NURSE, si, "FICTIVE", "Samira")
    assert v["grade_check"].startswith(attendu), v["grade_check"]


def test_propositions_toujours_au_libelle_exact_de_la_table(analyse, table):
    labels = {r[0] for r in table.rows}
    for texte, si in [(AUT_AR.format(g="أستاذ التعليم العالي المبرز"), PES_MED),
                      (ATT_FMP.format(rang="Professeur de l'Enseignement Supérieur", sp="Biochimie"), "Professeur assistant - médecin"),
                      (ATT_FS, PES_MED)]:
        v, _, _, _ = analyse(att(texte), si)
        prop = v["grade_check"].split("proposé : ", 1)[1]
        parts = re.findall(r"« (.+?) »", prop) or [prop]
        assert all(p in labels for p in parts), prop


def test_grade_si_en_arabe_reconnu(table):
    row, score = table.match("أستاذ التعليم العالي - طبيب أسنان")
    assert row is not None and "dentiste" in row[0]


def test_toutes_les_lignes_de_la_table_ont_une_regle(table):
    assert all(r[2] is not None for r in table.rows), [r[0] for r in table.rows if r[2] is None]


# --- 3.40.3 (D-162, anomalie signalée le 30/12/2026) : « Je soussigné Pr Y, PES…, atteste que Dr X » : le rang est celui
# du signataire ; une jeune dentiste n'est pas « Professeur de l'enseignement supérieur - médecin dentiste »
STAGE = ("ATTESTATION DE STAGE\nJe soussigné Pr. AUTRE Youssef, Professeur de l'Enseignement Supérieur,\n"
         "chef du service d'Odontologie conservatrice, Faculté de Médecine Dentaire,\n"
         "atteste que Dr FICTIVE Salma, médecin dentiste, a effectué un stage dans le service.\nFait le 10/09/2025")
ORDRE = ("CONSEIL NATIONAL DE L'ORDRE DES MEDECINS DENTISTES\nATTESTATION D'INSCRIPTION\n"
         "Le Président du Conseil, Pr. AUTRE Karim, Professeur de l'Enseignement Supérieur,\n"
         "certifie que Dr FICTIVE Salma, chirurgien-dentiste, est inscrite au tableau de l'Ordre.\nFait le 03/01/2025")


@pytest.mark.parametrize("texte", [STAGE, ORDRE], ids=["soussigne", "president"])
def test_rang_du_signataire_ignore(analyse, texte):
    v, _, _, _ = analyse(att(texte), "Dentiste", "FICTIVE", "Salma")
    assert v["grade_check"].startswith("Conforme"), v["grade_check"]


def test_rang_apres_le_verbe_reste_celui_de_la_personne(analyse):
    texte = ("ATTESTATION DE TRAVAIL\nJe soussigné AUTRE Karim, Doyen de la Faculté de Médecine Dentaire, atteste que\n"
             "Pr. FICTIVE Salma, Professeur de l'Enseignement Supérieur, exerce à ce jour.\nFait le 10/09/2025")
    v, _, _, _ = analyse(att(texte), "Dentiste", "FICTIVE", "Salma")
    assert v["grade_check"].startswith("Non conforme → proposé : Professeur de l'enseignement supérieur - médecin dentiste")


def test_engagement_signe_par_la_personne(analyse):
    texte = ("ENGAGEMENT SUR L'HONNEUR\nJe soussignée Pr. FICTIVE Salma, Professeur de l'Enseignement Supérieur,\n"
             "Faculté de Médecine Dentaire, m'engage sur l'honneur à assurer les vacations.\nFait le 10/09/2025")
    v, _, _, _ = analyse([("Engagement_X.pdf", [page(texte)])], "Dentiste", "FICTIVE", "Salma")
    assert v["grade_check"].startswith("Non conforme → proposé : Professeur de l'enseignement supérieur - médecin dentiste")


# --- 3.40.4 (D-163, anomalie signalée le 30/12/2026) : carte d'immatriculation CNSS (page « Autre ») : un « pes » sorti
# du bruit de lecture (impression décalée, tampon) faisait proposer « Professeur de l'enseignement supérieur »
CNSS = ("N° d'immatriculation : رقم التسجيل\n000000000\nNom FICTIVE\nPrénom Salma\nDate de naissance 01/01/1990\n"
        "C.I.N. ZZ523456\npes Fy ; ——\nDate d'Immatriculation 01/01/2020\nPour le Directeur Général\n"
        "Chef de Service Relation Affiliés\nDirection Régionale Fictive")
ORDRE_DENT = ("ORDRE NATIONAL DES MEDECINS DENTISTES\nATTESTATION\nJe soussigné, le Président du Conseil Régional, atteste "
              "que Dr FICTIVE Salma est inscrite au Tableau de l'Ordre et autorisée à exercer la médecine dentaire.")


@pytest.mark.parametrize("bruit", ["pes", "PES", "P.E.S."])
def test_sigle_pes_sur_une_page_autre_ignore(analyse, bruit):
    files = [("Ordre_X.pdf", [page(ORDRE_DENT)]), ("CNSS_X.pdf", [page(CNSS.replace("pes", bruit))])]
    v, _, _, _ = analyse(files, "Dentiste", "FICTIVE", "Salma")
    assert v["grade_check"].startswith("Conforme"), v["grade_check"]


@pytest.mark.parametrize("sigle, attendu", [("PES", "Non conforme → proposé : Professeur de l'enseignement supérieur"),
                                            ("pes", "Conforme")])
def test_sigle_pes_en_capitales_sur_une_attestation(analyse, sigle, attendu):
    texte = ("ATTESTATION DE TRAVAIL\nFaculté de Médecine Dentaire\nLe Doyen atteste que\nPr. FICTIVE Salma\n"
             f"{sigle}\nest en fonction à ce jour.\nFait le 12/09/2025")
    v, _, _, _ = analyse(att(texte), "Dentiste", "FICTIVE", "Salma")
    assert v["grade_check"].startswith(attendu), v["grade_check"]


# --- 3.41.1 (D-165, règle de l'utilisateur du 30/12/2026) : le grade lu sur le CV doit être appuyé par une pièce
# justificative, sinon il n'est pas justifié
CV_PES = ("CURRICULUM VITAE\nPr FICTIF Youssef\nProfesseur de l'Enseignement Supérieur\nChirurgie générale\n"
          "Faculté de Médecine et de Pharmacie de Fictiveville\nFORMATION\n2005 Doctorat en médecine\n")


def test_rang_lu_seulement_sur_le_cv_non_justifie(analyse):
    v, _, notes, _ = analyse([("CV_X.pdf", [page(CV_PES)])], PES_MED, "FICTIF", "Youssef")
    assert not v["grade_check"].startswith("Conforme"), v["grade_check"]
    assert "Professeur de l'enseignement supérieur" not in v["grade_check"]
    assert any("lu seulement sur le CV" in n for n in notes), notes


def test_rang_du_cv_appuye_par_une_attestation(analyse):
    att_t = ("Université Fictive\nFaculté de Médecine et de Pharmacie\nATTESTATION DE TRAVAIL\nLe Doyen atteste que\n"
             "Pr. FICTIF Youssef\nProfesseur de l'Enseignement Supérieur\nexerce ses fonctions.\nFait le 10/09/2025")
    v, _, _, _ = analyse([("CV_X.pdf", [page(CV_PES)]), ("ATT_X.pdf", [page(att_t)])], PES_MED, "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Conforme"), v["grade_check"]


def test_sigle_pes_isole_sur_une_page_qui_ecrit_le_rang(analyse):
    """3.41.2 (D-166) : « أستاذ محاضر » écrit à la main, et un « PES » sorti du bruit de lecture sur la même page."""
    texte = AUT_AR.format(g="أستاذ محاضر") + "\nID PES 22"
    v, _, _, _ = analyse(att(texte), "Professeur assistant - médecin")
    assert v["grade_check"].startswith("Conforme"), v["grade_check"]


# --- règle de l'utilisateur du 31/12/2026 (D-166) : plusieurs pièces justifient des grades successifs : le plus élevé l'emporte
ATT_PES = ("Université Fictive\nFaculté de Médecine et de Pharmacie\nATTESTATION DE TRAVAIL\nLe Doyen atteste que\n"
           "Pr. FICTIF Youssef\nProfesseur de l'Enseignement Supérieur\nSpécialité : Pédiatrie\nexerce ses fonctions.\n"
           "Fait le 10/09/2025")


@pytest.mark.parametrize("ordre", ["autorisation d'abord", "attestation d'abord"])
def test_grade_le_plus_eleve_parmi_les_pieces(analyse, ordre):
    files = [("AUT_X.pdf", [page(AUT_AR.format(g="أستاذ مساعد"))]), ("ATT_X.pdf", [page(ATT_PES)])]
    if ordre == "attestation d'abord":
        files.reverse()
    v, _, _, _ = analyse(files, "Professeur assistant - médecin", "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Non conforme → proposé : Professeur de l'enseignement supérieur - médecin"), \
        v["grade_check"]
    v, _, _, _ = analyse(files, PES_MED, "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Conforme"), v["grade_check"]


def test_grade_le_plus_eleve_mais_pas_celui_du_cv_seul(analyse):
    files = [("AUT_X.pdf", [page(AUT_AR.format(g="أستاذ محاضر"))]), ("CV_X.pdf", [page(CV_PES)])]
    v, _, _, _ = analyse(files, "Professeur assistant - médecin", "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Conforme"), v["grade_check"]


# --- 3.41.3 (D-167, anomalie signalée le 31/12/2026) : la spécialité du diplôme de spécialité tranche la profession
DIP_OPHTA = ("Royaume du Maroc\nUniversité Fictive\nFaculté de Médecine et de Pharmacie de Fictiveville\n"
             "DIPLOME DE SPECIALITE MEDICALE\nLe Doyen atteste que FICTIF Youssef\n"
             "A obtenu le Diplôme de Spécialité Médicale le 24 juin 2004\nSpécialité : OPHTALMOLOGIE\n")
ATT_PES_SEUL = ("Université Fictive\nATTESTATION DE TRAVAIL\nLe Doyen atteste que\nPr. FICTIF Youssef\n"
                "Professeur de l'Enseignement Supérieur\nexerce ses fonctions.\nFait le 10/09/2025")
CV_JURY = ("CURRICULUM VITAE\nPr FICTIF Youssef\nMembre du jury du concours de la Faculté de Médecine Dentaire\n"
           "Encadrement des chirurgiens-dentistes résidents\nOdontologie et ophtalmologie : travaux communs\n")


def test_specialite_du_diplome_tranche_la_profession(analyse):
    files = [("CV_X.pdf", [page(CV_JURY)]), ("DIP_X.pdf", [page(DIP_OPHTA)]), ("ATT_X.pdf", [page(ATT_PES_SEUL)])]
    v, _, _, _ = analyse(files, "Professeur de l'enseignement supérieur - médecin dentiste", "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Non conforme → proposé : Professeur de l'enseignement supérieur - médecin"), \
        v["grade_check"]
    assert "dentiste" not in v["grade_check"], v["grade_check"]
    v, _, _, _ = analyse(files, PES_MED, "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Conforme"), v["grade_check"]


# --- 3.42.0 (D-168, refonte validée le 31/12/2026) : les cas signalés, en valeurs fictives
SALAIRE = ("Université Fictive -La Présidence\nATTESTATION DE SALAIRE\nLe Président de l'Université Fictive atteste que "
           "les émoluments ci-dessous sont servis\nMatricule Nom et Prénom Résidence\n0000000 FICTIF YOUSSEF FICTIVEVILLE\n"
           "CIN Grade Organisme\nX000000 PROFESSEUR DE L'ENSEIGNEMENT SUPER GRADE A (MED) 0000\n")
DIP_DOC = ("Université Fictive\nFaculté de Médecine et de Pharmacie\nDIPLOME DE DOCTORAT EN MEDECINE\n"
           "décerné à FICTIF Youssef\n")
DIP_SPEC_NEURO = ("Université Fictive\nFaculté de Médecine et de Pharmacie\nDIPLOME DE SPECIALITE MEDICALE\n"
                  "FICTIF Youssef a obtenu le Diplôme de Spécialité Médicale\nSpécialité : NEUROCHIRURGIE\n")


def test_cas_attestation_de_salaire_tronquee(analyse):
    """Grade écrit « PROFESSEUR DE L'ENSEIGNEMENT SUPER GRADE A (MED) » dans le tableau d'une attestation de salaire,
    diplômes de doctorat et de spécialité : le grade SI PES médecin est confirmé, aucun diplôme n'est proposé."""
    files = [("DIP1_X.pdf", [page(DIP_SPEC_NEURO)]), ("DIP2_X.pdf", [page(DIP_DOC)]),
             ("ATT_X.pdf", [page(SALAIRE)])]
    v, _, _, _ = analyse(files, PES_MED, "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Conforme"), v["grade_check"]


def test_cas_diplomes_seuls_jamais_proposes(analyse):
    """Seulement des diplômes (le grade de l'attestation illisible) : « à vérifier », jamais « Doctorat … » proposé."""
    files = [("DIP1_X.pdf", [page(DIP_SPEC_NEURO)]), ("DIP2_X.pdf", [page(DIP_DOC)])]
    v, _, _, _ = analyse(files, PES_MED, "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Non justifié – à vérifier"), v["grade_check"]
    assert "Doctorat" not in v["grade_check"]


def test_cas_rang_ecrit_sur_un_diplome_ignore(analyse):
    """Le rang du doyen signataire d'un diplôme ne donne pas le grade de la personne."""
    dip = DIP_DOC + "Le Doyen\nPr. AUTRE Karim\nProfesseur de l'Enseignement Supérieur\n"
    v, _, _, _ = analyse([("DIP_X.pdf", [page(dip)])], PES_MED, "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Non justifié – à vérifier"), v["grade_check"]


def test_cas_cv_seul(analyse):
    v, _, _, _ = analyse([("CV_X.pdf", [page(CV_PES)])], PES_MED, "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Non justifié – à vérifier"), v["grade_check"]


def test_cas_autorisation_ostad_mohadir(analyse):
    v, _, _, _ = analyse([("AUT_X.pdf", [page(AUT_AR.format(g="أستاذ محاضر"))])], PES_MED, "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Non conforme → proposé : Professeur assistant - médecin"), v["grade_check"]


def test_cas_ophtalmologue_jamais_dentiste(analyse):
    files = [("CV_X.pdf", [page(CV_JURY)]), ("DIP_X.pdf", [page(DIP_OPHTA)]), ("ATT_X.pdf", [page(ATT_PES_SEUL)])]
    v, _, _, _ = analyse(files, PES_MED, "FICTIF", "Youssef")
    assert v["grade_check"].startswith("Conforme"), v["grade_check"]
