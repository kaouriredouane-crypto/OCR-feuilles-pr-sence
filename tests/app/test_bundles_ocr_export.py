"""ZIP → rattachement → file OCR → résultats → export « Format modèle OCR ».
Vérifie que l'application donne EXACTEMENT les résultats du moteur (même rattachement, mêmes valeurs)."""
import datetime as dt
import os
import time

import pytest

from .conftest import CONTRATS, make_si_xlsx, make_zip, si_row

TEACHERS = [("FICTIF", "Youssef", "ZZ100001"), ("EXEMPLE", "Salma", "ZZ100002"),
            ("TESTEUR", "Karim", "ZZ100003"), ("MODELE", "Hind", "ZZ100004"), ("ESSAI", "Omar", "ZZ100005"),
            ("FICTIF", "Nadia", "ZZ100006"), ("SANS", "Fichier", "ZZ100007")]
ZIP_ENTRIES = {
    "FICTIF Youssef/Contrat_FICTIF_Youssef_both.pdf": "Contrat_FICTIF_Youssef_both.pdf",
    "FICTIF Youssef/scan/Contrat_FICTIF_Youssef_both_gris.pdf": "Contrat_FICTIF_Youssef_both_gris.pdf",
    "Contrat_EXEMPLE_Salma_inst.pdf": "Contrat_EXEMPLE_Salma_inst.pdf",
    "Divers/Contrat_TESTEUR_Karim_none.pdf": "Contrat_TESTEUR_Karim_none.pdf",
    "Contrat_MODELE_Hind_vac_black.pdf": "Contrat_MODELE_Hind_vac_black.pdf",
    "Contrat_ESSAI_Omar_ar.pdf": "Contrat_ESSAI_Omar_ar.pdf",
    "Nadia/Convention_UPM_FICTIF_Nadia_complet.pdf": "Convention_UPM_FICTIF_Nadia_complet.pdf",
    "Contrat_numerique_vide.pdf": "Contrat_numerique_vide.pdf",            # non attribué
    "notes.txt": "Contrat_numerique_vide.pdf",                             # format ignoré
}


def _setup(st, tmp_path):
    from server.services import bundles as B
    from server.services import si_import as S
    p = make_si_xlsx(tmp_path / "si.xlsx", [si_row(n, p_, c) for n, p_, c in TEACHERS])
    with open(p, "rb") as fh:
        iid = S.create_draft(st.db, "si.xlsx", fh.read())
    S.commit(st.db, iid)
    z = make_zip(tmp_path / "pieces.zip", {k: os.path.join(CONTRATS, v) for k, v in ZIP_ENTRIES.items()})
    bid, th = B.start_import(st, z)
    th.join(120)
    b = st.db.one("SELECT * FROM source_bundle WHERE id=?", (bid,))
    assert b["state"] == "terminé", b["error"]
    return z


def _tid(db, nom, prenom):
    return db.one("SELECT id FROM teacher WHERE nom=? AND prenom=?", (nom, prenom))["id"]


def test_rattachement_identique_au_moteur(unlocked, tmp_path):
    from ocr_dossiers import engine
    from server.services import bundles as B
    st = unlocked
    z = _setup(st, tmp_path)
    src = engine.Source(z)
    by_t, possible, unassigned = engine.match_files([(n, p) for n, p, _ in TEACHERS], src.files)
    for i, (n, p, _c) in enumerate(TEACHERS):
        got = sorted(d["rel_path"] for d in B.teacher_documents(st.db, _tid(st.db, n, p)))
        assert got == sorted(name for name, _k in by_t[i]), (n, p)
    assert sorted(d["rel_path"] for d in B.unassigned(st.db)) == sorted(unassigned)
    b = st.db.one("SELECT * FROM source_bundle")
    assert b["n_ignored"] == 1
    # les pièces sont stockées chiffrées
    d = st.db.one("SELECT * FROM document LIMIT 1")
    raw = open(os.path.join(os.environ["CD_DATA_DIR"], d["piece_path"]), "rb").read()
    assert raw[:4] == b"CDE1" and b"%PDF" not in raw


def test_rattachement_manuel_et_retrait(unlocked, tmp_path):
    from server.services import bundles as B
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    doc = next(d for d in B.unassigned(db) if d["rel_path"] == "Contrat_numerique_vide.pdf")
    sans = _tid(db, "SANS", "Fichier")
    B.assign(db, doc["id"], sans)
    assert [d["rel_path"] for d in B.teacher_documents(db, sans)] == ["Contrat_numerique_vide.pdf"]
    B.rematch(db)                                                   # un nouveau calcul ne l'enlève pas
    assert len(B.teacher_documents(db, sans)) == 1
    y = _tid(db, "FICTIF", "Youssef")
    first = B.teacher_documents(db, y)[0]
    B.unassign(db, first["id"], y)
    B.rematch(db)                                                   # retiré à la main : jamais remis
    assert first["id"] not in [d["id"] for d in B.teacher_documents(db, y)]


def test_prefiltre_identique_a_match_files_sur_cas_difficiles():
    """La présélection ne doit jamais écarter un fichier que match_files aurait retenu."""
    from ocr_dossiers import engine
    from server.services.bundles import compute_matches
    teachers = [(1, "El Fictif", "Youssef"), (2, "Exemplee", "Salma"), (3, "Ben Testeur", "Karim"),
                (4, "Fictif", "Nadia"), (5, "Oubliée", "")]
    files = [("Dossiers/YOUSSEF_EL-FICTIF/cin.jpg", "a"), ("exemple salma rib.pdf", "b"),
             ("BEN_TESTEURR_KARIM.docx", "c"), ("fictif/Nadia.pdf", "d"), ("fictif.pdf", "e"),
             ("Oubliee_x.png", "f"), ("autre.pdf", "g")]
    auto, possible = compute_matches(teachers, files)
    by_t, poss, _u = engine.match_files([(n, p) for _i, n, p in teachers], files)
    for i, (tid, _n, _p) in enumerate(teachers):
        assert {k for k, s in auto.items() if tid in s} == {k for _n2, k in by_t[i]}
        assert {k for k, s in possible.items() if tid in s} == {k for n2, k in files if n2 in poss[i]}


@pytest.mark.ocr
def test_file_ocr_resultats_identiques_au_moteur_puis_export(unlocked, tmp_path):
    from ocr_dossiers import engine, grades
    from server import paths
    from server.services import export_ocr
    from server.services import ocr_queue as Q
    from server.services import results as R
    st = unlocked
    z = _setup(st, tmp_path)
    st.ocr = Q.OcrRunner(st, paths.tessdata_dir(), workers=2)
    st.ocr.start()
    jid = Q.create_job(st, "tout")
    for _ in range(600):
        if st.db.val("SELECT state FROM ocr_job WHERE id=?", (jid,)) == "terminé":
            break
        time.sleep(0.5)
    job = st.db.one("SELECT * FROM ocr_job WHERE id=?", (jid,))
    assert job["state"] == "terminé" and job["done"] == len(TEACHERS)

    # référence : le moteur seul (read_all + analyse_teacher)
    os.environ["LOCALAPPDATA"] = str(tmp_path / "lad")
    gt = grades.GradeTable.load(os.path.join(paths.referentiels_dir(), "Table_grades_FR_AR.xlsx"))
    src = engine.Source(z)
    by_t, possible, _u = engine.match_files([(n, p) for n, p, _ in TEACHERS], src.files)
    need = {k: n for fl in by_t.values() for n, k in fl}
    pages = engine.read_all(src, [(n, k) for k, n in need.items()], paths.tessdata_dir(), workers=2)
    today = dt.date.today()
    for i, (n, p, _c) in enumerate(TEACHERS):
        fp = [(name, pages[k]) for name, k in by_t[i]]
        ref = engine.analyse_teacher(n, p, fp, possible[i], today, "Médecin", gt)
        r = st.db.one("SELECT * FROM result WHERE teacher_id=? AND is_current=1", (_tid(st.db, n, p),))
        from server.db import loads
        assert loads(r["values_json"]) == ref[0], (n, p)
        assert set(loads(r["doubtful_json"])) == ref[1]
        assert loads(r["notes_json"]) == ref[2]

    # le cache est chiffré et réutilisé : une relance ne relit rien
    cdir = os.path.join(os.environ["CD_DATA_DIR"], "cache-v2")
    blobs = [os.path.join(dp, f) for dp, _d, fs in os.walk(cdir) for f in fs]
    assert blobs and all(open(b, "rb").read()[:4] == b"CDE1" for b in blobs)
    jid2 = Q.create_job(st, "tout")
    assert st.db.one("SELECT files_total FROM ocr_job WHERE id=?", (jid2,))["files_total"] == 0
    for _ in range(120):
        if st.db.val("SELECT state FROM ocr_job WHERE id=?", (jid2,)) == "terminé":
            break
        time.sleep(0.5)

    # grille
    rows = {(r["nom"], r["prenom"]): r for r in R.grid_rows(st.db)}
    assert rows[("SANS", "Fichier")]["obs"].startswith("AUCUN FICHIER")
    assert rows[("FICTIF", "Nadia")]["contrat"] == "Oui – signé et légalisé"
    assert rows[("FICTIF", "Nadia")]["_st"]["contrat"] == "ok"

    # export « Format modèle OCR » : disposition réelle + colonnes SI à droite
    from openpyxl import load_workbook
    out = str(tmp_path / "export.xlsx")
    ids = [r["id"] for r in R.grid_rows(st.db)]
    export_ocr.export(st.db, out, ids, si_columns=["RIB", "Adresse mail", "N CNIE"])
    ws = load_workbook(out).worksheets[0]
    hdr = [c.value for c in ws[2]]
    assert hdr[:26] == EXPECTED_HEADERS
    assert hdr[26:] == ["SI – RIB", "SI – Adresse mail", "SI – N CNIE"]
    from ocr_dossiers import excel_io
    col = excel_io.resolve_columns(ws)
    assert col["rib"] == "X" and col["departement"] == "C" and col["grade"] == "D"   # pas de confusion avec « SI – RIB »
    nad = next(r for r in range(3, ws.max_row + 1) if ws.cell(r, 2).value == "Nadia")
    assert ws[f"{col['contrat']}{nad}"].value == "Oui – signé et légalisé"
    assert ws[f"{col['contrat']}{nad}"].fill.fgColor.rgb.endswith("C6EFCE")
    assert ws.cell(nad, 29).value == "ZZ100006"
    assert "Détail fichiers" in load_workbook(out).sheetnames


EXPECTED_HEADERS = ['Nom', 'Prenom', " Departement d'attache", 'Grade', 'Etablissement/Organisme d origine du vacataire',
                    'Diplomes universitaires', 'Specialite', 'N° CIN', 'Privé ou publique',
                    "Engagement sur l'honneur ou attesation de retraite ou attestation de l'ordre ou autorisation",
                    'Contrat', 'Diplomes ', 'CV', "ATTESTATION DE L'ORDRE OU DE TRAVAIL", 'DATE', 'TOTAL HEURES',
                    'HEURES/SEMAINE', 'TOTAL SEMAINES', 'ANNEE', 'OBSERVATIONS', 'Score de fiabilité des données',
                    'NOTE / VALIDATION', 'CONTRÔLE GRADE (C)', 'RIB', 'SCORE RIB', 'BANQUE']


def test_meme_mot_en_nom_et_prenom_exige_deux_fois():
    """3.41.1 (D-165, anomalie signalée le 30/12/2026) : un profil « FICTIF Fictif » (même mot en nom et en prénom)
    prenait tous les fichiers où le mot apparaît une seule fois, ceux d'autres enseignants compris."""
    from ocr_dossiers import engine
    from server.services.bundles import compute_matches
    teachers = [(1, "Fictif", "Fictif"), (2, "EXEMPLE", "Fictif")]
    files = [("Autorisations/EXEMPLE Fictif.pdf", "a"), ("Scan/FICTIF Fictif.pdf", "b"), ("Fictif.pdf", "c")]
    auto, possible = compute_matches(teachers, files)
    assert auto == {"a": {2}, "b": {1}}
    assert {k for k, s in possible.items() if 1 in s} == {"a", "c"}                  # proposés, jamais rattachés
    by_t, _p, _u = engine.match_files([("Fictif", "Fictif")], files)
    assert [k for _n, k in by_t[0]] == ["b"]
