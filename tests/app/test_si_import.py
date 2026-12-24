"""Import de l'extrait SI : détection des champs, écarts, identité, doublons, annulation (D-021, D-022, D-026)."""
import pytest

from .conftest import SI_HEADERS, make_si_csv, make_si_xlsx, si_row


def _import(db, path, mapping_fix=None):
    from server.services import si_import as S
    with open(path, "rb") as fh:
        iid = S.create_draft(db, path.rsplit("/", 1)[-1], fh.read())
    if mapping_fix:
        info = S.draft_info(db, iid)
        S.set_mapping(db, iid, {**info["mapping"], **mapping_fix})
    prev = S.preview(db, iid)
    S.commit(db, iid)
    return iid, prev


def test_detection_des_champs_sur_les_titres_reels():
    from server.services import si_import as S
    m = S.detect_mapping(S._unique(SI_HEADERS))
    inv = {f: h for h, f in m.items()}
    assert inv["nom"] == "Nom" and inv["prenom"] == "Prenom" and inv["grade"] == "Grade"
    assert inv["departement"] == "Departement d'attache"
    assert inv["cin"] == "N CNIE" and inv["passeport"] == "N passeport" and inv["rib"] == "RIB"
    assert inv["nom_ar"] == "Nom en arabe" and inv["prenom_ar"] == "Prenom en arabe"
    assert inv["email"] == "Adresse mail" and inv["adresse"] == "Adresse" and inv["telephone"] == "GSM"
    assert inv["statut"] == "Status" and inv["n_somme"] == "N Somme" and inv["n_cnss"] == "N CNSS"
    assert inv["origine_public"].startswith("Si vacataire")       # jamais pris pour « Privé/public » ni département
    assert inv["etab"].startswith("Etablissement") and inv["handicap"].startswith("Handicape")
    assert len(m) == len(SI_HEADERS)                               # toutes les colonnes reconnues


def test_csv_point_virgule_et_windows_1252(tmp_path):
    from server.services import si_import as S
    p = make_si_csv(tmp_path / "si.csv", [si_row("ÉLÈVE", "Zoé", "ZZ100001")], enc="cp1252")
    t = S.read_table("si.csv", open(p, "rb").read())
    assert t["headers"][0] == "Nom" and t["rows"][0][0] == "ÉLÈVE" and t["rows"][0][1] == "Zoé"
    p2 = make_si_csv(tmp_path / "si2.csv", [si_row("A", "B")], sep=",")
    assert S.read_table("si2.csv", open(p2, "rb").read())["rows"][0][:2] == ["A", "B"]


def test_xls_ancien_format_refuse_avec_message_clair():
    from server.services import si_import as S
    with pytest.raises(S.ImportErrorFR, match=r"\.xlsx"):
        S.read_table("vieux.xls", b"x")


def test_ecarts_nouveaux_modifies_absents_inchanges(unlocked, tmp_path):
    db = unlocked.db
    a = [si_row("FICTIF", "Youssef", "ZZ100001"), si_row("EXEMPLE", "Salma", "ZZ100002"),
         si_row("TESTEUR", "Karim", "ZZ100003")]
    _iid, p1 = _import(db, make_si_xlsx(tmp_path / "a.xlsx", a))
    assert p1["first_import"] and p1["counts"]["nouveaux"] == 3
    b = [si_row("FICTIF", "Youssef", "ZZ100001", grade="Professeur assistant"),      # modifié
         si_row("EXEMPLE", "Salma", "ZZ100002"),                                       # inchangé
         si_row("MODELE", "Hind", "ZZ100004")]                                         # nouveau ; Karim absent
    iid2, p2 = _import(db, make_si_xlsx(tmp_path / "b.xlsx", b))
    c = p2["counts"]
    assert (c["nouveaux"], c["modifiés"], c["inchangés"], c["absents"]) == (1, 1, 1, 1)
    assert p2["modifiés"][0]["changes"] == [{"field": "Grade", "old": "Médecin", "new": "Professeur assistant"}]
    karim = db.one("SELECT * FROM teacher WHERE nom='TESTEUR'")
    assert karim["status"] == "actif" and karim["exited_import_id"] is None           # jamais sorti (D-149)
    from server.services import results as R
    rows = {r["nom"]: r["badges"] for r in R.grid_rows(db, {})}
    assert "Absent du SI" in rows["TESTEUR"] and "Absent du SI" not in rows["FICTIF"]
    assert db.val("SELECT count(*) FROM teacher") == 4
    y = db.one("SELECT * FROM teacher WHERE nom='FICTIF'")
    assert y["grade_si"] == "Professeur assistant"
    # de retour : comparé à sa dernière ligne connue
    _iid3, p3 = _import(db, make_si_xlsx(tmp_path / "c.xlsx", b + [si_row("TESTEUR", "Karim", "ZZ100003", grade="PES")]))
    assert p3["counts"]["réintégrés"] == 0 and p3["counts"]["modifiés"] == 1
    assert p3["modifiés"][0]["changes"] == [{"field": "Grade", "old": "Médecin", "new": "PES"}]
    assert db.one("SELECT status FROM teacher WHERE nom='TESTEUR'")["status"] == "actif"


def test_colonnes_non_reconnues_conservees_et_comparees(unlocked, tmp_path):
    db = unlocked.db
    h = SI_HEADERS + ["Colonne maison"]
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Youssef", "ZZ1", **{"Colonne maison": "x"})], h))
    rec = db.one("SELECT raw_json FROM si_record")
    assert '"Colonne maison": "x"' in rec["raw_json"]
    _i, p = _import(db, make_si_xlsx(tmp_path / "b.xlsx", [si_row("FICTIF", "Youssef", "ZZ1", **{"Colonne maison": "y"})], h))
    assert p["modifiés"][0]["changes"][0]["field"] == "Colonne maison"


def test_identite_par_cin_meme_si_le_nom_change_et_doublon_signale(unlocked, tmp_path):
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Youssef", "ZZ100001")]))
    _i, p = _import(db, make_si_xlsx(tmp_path / "b.xlsx", [si_row("AUTRE", "Personne", "ZZ100001")]))
    assert p["counts"]["modifiés"] == 1 and p["counts"]["nouveaux"] == 0
    assert p["doublons"][0]["reason"] == "même CIN, noms différents"


def test_meme_nom_cin_differente_jamais_fusionne(unlocked, tmp_path):
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Youssef", "ZZ100001")]))
    _i, p = _import(db, make_si_xlsx(tmp_path / "b.xlsx", [si_row("Fictif", "YOUSSEF", "ZZ999999")]))
    assert p["counts"]["nouveaux"] == 1 and p["counts"]["absents"] == 1
    assert p["doublons"][0]["reason"] == "même nom, CIN différente"
    d = db.one("SELECT * FROM duplicate_candidate")
    assert d["teacher_a"] and d["teacher_b"] and d["teacher_a"] != d["teacher_b"] and d["state"] == "à confirmer"


def test_identite_par_nom_normalise_sans_cin(unlocked, tmp_path):
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("EL FICTIF", "Yôussef", "")]))
    _i, p = _import(db, make_si_xlsx(tmp_path / "b.xlsx", [si_row("yoUssef", "el-fictif", "")]))  # ordre, accents
    assert p["counts"]["inchangés"] == 0 and p["counts"]["modifiés"] == 1 and p["counts"]["nouveaux"] == 0


def test_cin_ajoutee_plus_tard_puis_matricule(unlocked, tmp_path):
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Youssef", "")]))
    _import(db, make_si_xlsx(tmp_path / "b.xlsx", [si_row("FICTIF", "Youssef", "zz 100001")]))
    t = db.one("SELECT * FROM teacher")
    assert t["cin_si"] == "ZZ100001" and db.val("SELECT count(*) FROM teacher") == 1
    h = ["Matricule"] + SI_HEADERS
    _import(db, make_si_xlsx(tmp_path / "c.xlsx", [si_row("FICTIF", "Youssef", "ZZ100001", Matricule="M-0001")], h))
    t = db.one("SELECT * FROM teacher")
    assert t["matricule"] == "M0001" and db.val("SELECT count(*) FROM teacher") == 1


def test_meme_identite_deux_fois_dans_le_fichier(unlocked, tmp_path):
    db = unlocked.db
    _i, p = _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Youssef", "ZZ1"),
                                                           si_row("FICTIF", "Youssef", "ZZ1")]))
    assert p["counts"]["nouveaux"] == 1 and p["counts"]["ignorées"] == 1


def test_annulation_du_dernier_import(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Youssef", "ZZ1", grade="Médecin")]))
    iid2, _ = _import(db, make_si_xlsx(tmp_path / "b.xlsx", [si_row("FICTIF", "Youssef", "ZZ1", grade="PES"),
                                                              si_row("MODELE", "Hind", "ZZ2")]))
    S.cancel(db, iid2)
    assert db.val("SELECT count(*) FROM teacher") == 1
    assert db.one("SELECT grade_si FROM teacher")["grade_si"] == "Médecin"
    assert db.one("SELECT state FROM si_import WHERE id=?", (iid2,))["state"] == "annulé"


def test_annulation_refusee_apres_traitement(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    iid, _ = _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Youssef", "ZZ1")]))
    with db.tx() as c:
        c.execute("UPDATE si_import SET processing_started=1 WHERE id=?", (iid,))
    with pytest.raises(S.ImportErrorFR, match="traitement"):
        S.cancel(db, iid)


def test_correspondance_memorisee_reutilisee(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    # l'utilisateur associe une colonne « Pôle maison » au champ pôle
    h = SI_HEADERS + ["Regroupement"]
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", [si_row("A", "B", "ZZ1", Regroupement="Santé")], h),
            mapping_fix={"Regroupement": "pole"})
    with open(make_si_xlsx(tmp_path / "b.xlsx", [si_row("A", "B", "ZZ1", Regroupement="Santé")], h), "rb") as fh:
        iid = S.create_draft(db, "b.xlsx", fh.read())
    assert S.draft_info(db, iid)["mapping"]["Regroupement"] == "pole"
    assert db.one("SELECT pole FROM teacher")["pole"] == "Santé"


def test_champs_obligatoires(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    with open(make_si_xlsx(tmp_path / "a.xlsx", [si_row("A", "B")]), "rb") as fh:
        iid = S.create_draft(db, "a.xlsx", fh.read())
    with pytest.raises(S.ImportErrorFR, match="Prénom"):
        S.set_mapping(db, iid, {"Nom": "nom"})


# CSV enregistrés de toutes les façons proposées par Excel (cas réel signalé le 24/11/2026)
_CSV = "Nom;Prenom;Grade;N CNIE\r\nFICTIF;Zoé;Médecin;ZZ1\r\nEXEMPLE;\"Salma; Ép.\";PES;ZZ2\r\n"


@pytest.mark.parametrize("nom,data", [
    ("CSV UTF-8 avec BOM", "﻿".encode() + _CSV.encode()),
    ("CSV UTF-8 sans BOM", _CSV.encode()),
    ("CSV Windows-1252", _CSV.encode("cp1252")),
    ("Windows-1252 avec octet non défini", _CSV.encode("cp1252") + b"A\x81B;X;Y;Z\r\n"),
    ("Texte Unicode (UTF-16, tabulations)", ("﻿" + _CSV.replace(";", "\t").replace('"Salma\t Ép."', "Salma, Ép.")).encode("utf-16-le")),
    ("UTF-16 sans BOM", _CSV.encode("utf-16-le")),
    ("CSV Macintosh (fins de ligne CR)", _CSV.replace("\r\n", "\r").encode("cp1252")),
    ("séparateur virgule", _CSV.replace(";", ",").replace('"Salma, Ép."', '"Salma; Ép."').encode()),
    ("caractère nul parasite", _CSV.encode() + b"X\x00;Y;Z;W\r\n"),
])
def test_csv_toutes_variantes_excel(nom, data):
    from server.services import si_import as S
    t = S.read_table("BDD PROF.csv", data)
    assert t["headers"] == ["Nom", "Prenom", "Grade", "N CNIE"], nom
    assert t["rows"][0][:2] == ["FICTIF", "Zoé"], nom
    assert t["rows"][1][0] == "EXEMPLE" and t["rows"][1][1].startswith("Salma"), nom


def test_fichier_illisible_message_clair_jamais_erreur_inattendue(unlocked):
    from server.services import si_import as S
    with pytest.raises(S.ImportErrorFR, match="Fichier Excel illisible|illisible"):
        S.create_draft(unlocked.db, "x.xlsx", b"PK\x03\x04 ceci n'est pas un vrai classeur")


def test_fichier_melangeant_utf8_et_windows_1252():
    """Cas réel (24/11/2026) : lignes UTF-8 et Windows-1252 mêlées, parfois dans une même cellule."""
    from server.services import si_import as S
    data = (b"Nom;Prenom; Departement d'attache\r\n" + "FICTIF;Zoé;Pôle Santé\r\n".encode() +
            "EXEMPLE;Hélène;Pôle Santé\r\n".encode("cp1252") + b"ESSAI;Omar;P\xc3\xb4le Sant\xe9\r\n" +
            "TEST;Ali;Ecole d’ingénierie\r\n".encode())
    rows = S.read_table("x.csv", data)["rows"]
    assert [r[2] for r in rows] == ["Pôle Santé"] * 3 + ["Ecole d’ingénierie"]
    assert rows[0][1] == "Zoé" and rows[1][1] == "Hélène"


def test_accents_abimes_dans_le_texte_corriges_seulement_sur_demande(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    # texte déjà abîmé DANS le fichier (UTF-8 valide de « PÃ´le ») : signalé, corrigé seulement si demandé
    p = make_si_xlsx(tmp_path / "a.xlsx", [si_row("FICTIF", "Zoé", "ZZ1", dep="PÃ´le Santé"),
                                           si_row("TEST", "Ali", "ZZ2", dep="Ecole dâ€™ingÃ©nierie")])
    with open(p, "rb") as fh:
        iid = S.create_draft(db, "a.xlsx", fh.read())
    info = S.draft_info(db, iid)
    assert info["encoding_issues"]["count"] == 2
    assert ["PÃ´le Santé", "Pôle Santé"] in info["encoding_issues"]["examples"]
    S.set_mapping(db, iid, info["mapping"], repair_encoding=False)
    assert S.preview(db, iid)["nouveaux"][0]["departement"] in ("PÃ´le Santé", "Ecole dâ€™ingÃ©nierie")
    S.set_mapping(db, iid, info["mapping"], repair_encoding=True)
    S.commit(db, iid)
    deps = sorted(r["departement"] for r in db.q("SELECT departement FROM teacher"))
    assert deps == ["Ecole d’ingénierie", "Pôle Santé"]


def test_reparation_ne_touche_pas_un_texte_correct():
    from server.services import si_import as S
    for v in ["Pôle Santé", "Médecine dentaire", "Ã la carte", "Faculté de médecine et de pharmacie", "الطب", ""]:
        assert S.fix_mojibake(v) == v


@pytest.mark.parametrize("texte", ["كلية الطب والصيدلة", "d’ingénierie", "‘a’ “b” « c »",
                                   "Pôle Santé", "Né à Fès – 1980…"])
@pytest.mark.parametrize("fois", [1, 2])
def test_reparation_arabe_apostrophes_guillemets_double_encodage(texte, fois):
    """Retour utilisateur du 24/11/2026 : apostrophes et arabe abîmés à l'extraction du SI (texte fictif)."""
    from server.services import si_import as S
    t = texte
    for _ in range(fois):          # simule l'export abîmé : UTF-8 relu en Windows-1252
        t = "".join(bytes([b]).decode("cp1252") if b not in (0x81, 0x8D, 0x8F, 0x90, 0x9D) else chr(b)
                    for b in t.encode("utf-8"))
    assert S.fix_mojibake(t) == texte
