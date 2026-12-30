"""RIB (clé, double lecture, titulaire, banque) et CIN (zone MRZ, recto, règle « Oui ») — données FICTIVES."""
import pytest
from conftest import page
from ocr_dossiers import rib as R, extract as E


def fake_rib(prefix22):
    n = int(prefix22)
    return prefix22 + f"{97 - (n * 100 % 97):02d}"


def iban_of(r):
    cd = 98 - int(r + "221000") % 97
    return f"MA{cd:02d}{r}"


RIB1 = fake_rib("0074500000123456789012")       # Attijariwafa (007)
RIB2 = fake_rib("1457800000987654321098")       # Banque Populaire Marrakech Beni Mellal (145)


def test_cle_et_iban():
    assert R.rib_valid(RIB1) and R.iban_valid(iban_of(RIB1))
    assert not R.rib_valid(RIB1[:-1] + str((int(RIB1[-1]) + 1) % 10))


@pytest.mark.parametrize("texte,attendu", [
    (f"RIB : {RIB1[:3]} {RIB1[3:6]} {RIB1[6:22]} {RIB1[22:]}", (RIB1, False)),
    (f"RIB : {RIB1[:10]}O{RIB1[11:]}".replace("O", "O"), None),     # O à la place de 0 : corrigé si c'était un 0
    (f"IBAN {iban_of(RIB1)}", (RIB1, False)),
    (f"Code banque : {RIB1[:3]} Code ville : {RIB1[3:6]} N° compte : {RIB1[6:12]}/{RIB1[13:22]} Clé RIB : {RIB1[22:]}", (RIB1, True)),
])
def test_lectures(texte, attendu):
    c = R.candidates(texte)
    if attendu is None:
        assert c == [] or c[0]["rib"] == RIB1 or c[0]["corrige"] is None
    else:
        assert (c[0]["rib"], c[0]["corrige"]) == attendu, c


def test_iban_non_compte_deux_fois():
    c = R.candidates(f"RIB : {RIB1}\nIBAN {iban_of(RIB1)[:4]} {' '.join(iban_of(RIB1)[4:][i:i+4] for i in range(0, 24, 4))}")
    assert sorted(x["kind"] for x in c) == ["iban", "rib"]


def _pages(txt, alt=None, method="ocr", nom="FICTIF"):
    return [dict(page(f"Relevé d'identité bancaire\nTitulaire : M. {nom} Youssef\n{txt}", method=method, alt_text=alt),
                 typ="RIB", file="rib.pdf")]


def check(pages):
    from ocr_dossiers import engine
    return R.check(pages, "FICTIF", "Youssef", engine.tokens, engine._tok_match)


def test_score_100_rib_plus_iban():
    v, s, _ = check(_pages(f"RIB : {RIB1}\nIBAN : {iban_of(RIB1)}"))
    assert (v, s) == (RIB1, 100)


def test_score_100_deux_passes_ocr():
    v, s, _ = check(_pages(f"RIB : {RIB1}", alt=f"RIB {RIB1}"))
    assert (v, s) == (RIB1, 100)


def test_score_70_une_seule_lecture():
    v, s, n = check(_pages(f"RIB : {RIB1}"))
    assert (v, s) == (RIB1, 70) and any("une seule fois" in x for x in n)


def test_score_100_pdf_numerique():
    v, s, _ = check(_pages(f"RIB : {RIB1}", method="texte"))
    assert s == 100


def test_score_70_titulaire_absent():
    v, s, n = check(_pages(f"RIB : {RIB1}\nIBAN : {iban_of(RIB1)}", nom="AUTRE"))
    assert s == 70 and any("titulaire" in x for x in n)


def test_titulaire_colle_au_mot_suivant():
    v, s, _ = check([dict(page(f"Attestation de RIB\nM. YoussefFICTIFdétient le compte\nRIB : {RIB1}\nIBAN : {iban_of(RIB1)}"),
                          typ="RIB", file="r.pdf")])
    assert s == 100


def test_score_0_cle_fausse():
    bad = RIB1[:-2] + f"{(int(RIB1[-2:]) + 1) % 97:02d}"
    v, s, _ = check(_pages(f"RIB : {bad}"))
    assert s == 0 and "clé invalide" in v


def test_banque_code_et_texte():
    p = _pages(f"Attijariwafa bank\nRIB : {RIB1}\nIBAN : {iban_of(RIB1)}")
    assert R.bank(RIB1, 100, p)[:2] == ("Attijariwafa bank", "OK")
    p2 = _pages(f"CIH Bank\nRIB : {RIB2}")
    name, etat, note = R.bank(RIB2, 70, p2)
    assert name.startswith("Banque Populaire") and etat == "AV" and "CIH" in note


# ---------------------------------------------------------------- CIN
def mrz(cin, dob="800312", exp="300101", sex="F", nom="FICTIVE", prenom="SAMIRA", doc="ZZ1234567"):
    c = E.mrz_check
    l1 = f"IDMAR{doc}{c(doc)}{cin}".ljust(30, "<")
    l2 = f"{dob}{c(dob)}{sex}{exp}{c(exp)}MAR".ljust(29, "<")
    comp = l1[5:30] + l2[0:7] + l2[8:15] + l2[18:29]
    l2 = l2 + str(c(comp))
    l3 = f"{nom}<<{prenom}".ljust(30, "<")
    return f"{l1}\n{l2}\n{l3}"


def test_mrz_valide():
    m = E.parse_mrz(mrz("ZZ999999"))
    assert m["cin"] == "ZZ999999" and m["ok"]


def test_mrz_corrige_un_caractere_de_la_date():
    t = mrz("ZZ999999").replace("800312", "8(0312", 1)
    m = E.parse_mrz(t)
    assert m["dob_ok"] and m["naissance"].year == 1980


def test_recto_ignore_le_can():
    assert E.cin_from_front("CAN 012345\nN 1765432") == "I765432"


def _controle_illisible(t):
    """Chiffre de contrôle global (fin de la ligne 2) illisible."""
    l1, l2, l3 = t.split("\n")
    return "\n".join([l1, l2[:29] + "D", l3])


def test_mrz_remplissage_lu_comme_lettres():
    l1, l2, l3 = mrz("ZZ999999").split("\n")
    l2 = l2[:20] + "CEC" + l2[23:]                     # « <<< » lus « CEC » dans la zone de remplissage
    m = E.parse_mrz("\n".join([l1, l2, l3 + "ACEE"]))
    assert m["cin"] == "ZZ999999" and m["ok"]
    assert m["prenom"] == "SAMIRA"                     # pas de lettres parasites après le prénom


def test_cin_meme_numero_zone_mrz_et_carte(analyse):
    """3.11 : contrôle global illisible, mais le n° de la zone MRZ et le n° imprimé « N° … » sont identiques."""
    carte = "ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\nN° ZZ999999\n" + _controle_illisible(mrz("ZZ999999"))
    v, _, _, _ = analyse([("cin.jpg", [page(carte)])])
    assert v["cin"] == "ZZ999999"
    # recto et verso sur deux pages de la même pièce
    v, _, _, _ = analyse([("cin.pdf", [page("CARTE NATIONALE D'IDENTITE\nN° ZZ999999"),
                                       page(_controle_illisible(mrz("ZZ999999")), n=2)])])
    assert v["cin"] == "ZZ999999"


def test_cin_numeros_differents_ou_convertis_a_verifier(analyse):
    # 3.40.3 (D-162, règle de l'utilisateur du 30/12/2026, remplace « rien n'est écrit » de la 3.11) : une seule lecture
    # de la carte suffit ; deux lectures qui ne concordent pas : le n° imprimé est écrit, à vérifier
    carte = "CARTE NATIONALE D'IDENTITE\nN° ZZ999998\n" + _controle_illisible(mrz("ZZ999999"))
    v, doubt, _, _ = analyse([("cin.jpg", [page(carte)])])
    assert v["cin"] == "ZZ999998" and "cin" in doubt
    # n° imprimé lu « Z2999999 » (Z pris pour 2), zone MRZ « ZZ999999 » : pas de confirmation, à vérifier
    carte = "CARTE NATIONALE D'IDENTITE\nN° Z2999999\n" + _controle_illisible(mrz("ZZ999999"))
    v, doubt, _, _ = analyse([("cin.jpg", [page(carte)])])
    assert v["cin"] == "Z2999999" and "cin" in doubt


def test_cin_certain_sinon_oui(analyse):
    v, _, _, _ = analyse([("cin.jpg", [page("ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\nValable jusqu'au 01.01.2030\nN° B?X4.1", conf=55)])])
    assert v["cin"] == "Oui"
    v, _, _, _ = analyse([("cin.jpg", [page(mrz("ZZ999999"))])])
    assert v["cin"] == "ZZ999999"
    v, _, _, _ = analyse([("cv.pdf", [page("Curriculum vitae\nFormation\nExpériences professionnelles")])])
    assert v["cin"] == "Non"


def _doc_controle(chiffre):
    """N° de document fictif (nouvelle carte : lettres et chiffres) dont le chiffre de contrôle vaut `chiffre`."""
    return next(d for d in (f"ZZQ{i:05d}X" for i in range(1000)) if E.mrz_check(d) == chiffre)


def test_mrz_chiffre_de_controle_du_document_lu_comme_lettre(analyse):
    """3.14 : sur la nouvelle carte, le chiffre de contrôle du n° de document (position 15) lu « B » au lieu de « 8 »
    faisait échouer le contrôle global ; cette position ne contient qu'un chiffre."""
    doc = _doc_controle(8)
    l1, l2, l3 = mrz("ZZ999999", doc=doc).split("\n")
    assert l1[14] == "8"
    lu = "\n".join([l1[:14] + "B" + l1[15:], l2, l3])
    m = E.parse_mrz(lu)
    assert m["ok"] and m["cin"] == "ZZ999999"
    v, _, _, _ = analyse([("cin.jpg", [page("ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\n" + lu)])])
    assert v["cin"] == "ZZ999999"


def test_numero_imprime_jamais_pris_dans_la_zone_mrz(analyse):
    """3.14 : « N° » mal lu au recto ; la zone MRZ (chiffre de contrôle « B » collé au n°) n'est pas le n° imprimé.
    Le n° du recto, trouvé seul, concorde avec la zone MRZ telle que lue."""
    doc = _doc_controle(8)
    l1, l2, l3 = mrz("ZZ999999", doc=doc).split("\n")
    zone = "\n".join([l1[:14] + "B" + l1[15:], l2[:29] + "D", l3])       # contrôle global illisible en plus
    assert E.cin_from_front(zone) is None
    # verso (zone MRZ) au-dessus du recto sur la même page, comme sur un scan des deux faces
    carte = zone + "\nROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE\nvw ZZ999999 Valable jusqu'au 01.01.2030"
    assert E.cin_from_front(carte) == "ZZ999999"
    v, _, _, _ = analyse([("cin.jpg", [page(carte)])])
    assert v["cin"] == "ZZ999999"
