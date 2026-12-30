"""3.40.3 (D-162, anomalie signalée le 30/12/2026) : un PDF dont les espaces sont rendues « ( » donnait des diplômes
« Doctorat(en(Médecine(Dentaire( ». Textes fictifs."""
from conftest import page
from ocr_dossiers.extract import fix_spaces

CV = ("CURRICULUM VITAE\nFICTIVE Salma\nFORMATION\n2021 – Doctorat en Médecine Dentaire\n"
      "Université Fictive de Rabat – Rabat, Maroc\nEXPÉRIENCE\nDentiste au cabinet dentaire Fictif\n")


def test_espaces_rendues_par_une_parenthese():
    assert fix_spaces(CV.replace(" ", "(")) == CV


def test_texte_normal_jamais_touche():
    for t in (CV, "Article (1) : objet (voir annexe) du contrat (fictif) signé (ou non) le (date) (x) (y) (z)",
              "a_b c_d e_f g_h i_j k_l m_n o_p q_r s_t u_v w_x", "RIB : 0000 0000 [fictif] (copie)"):
        assert fix_spaces(t) == t


def test_diplomes_lisibles(analyse):
    v, _, _, _ = analyse([("CV_X.pdf", [page(CV.replace(" ", "("), method="texte", conf=100)])], None,
                         "FICTIVE", "Salma")
    assert v["diplomes"] == "2021 Doctorat en Médecine Dentaire Université Fictive de Rabat – Rabat, Maroc", v["diplomes"]
