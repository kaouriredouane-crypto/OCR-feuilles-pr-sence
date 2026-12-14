"""Phase 2 : corrections manuelles, validation, anomalies, contrôle croisé SI ↔ pièces, visionneuse. Données fictives."""
import time

import pytest

from .conftest import make_si_xlsx, si_row


def _si(db, tmp_path, rows):
    from server.services import si_import as S
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))


def _result(db, tid, **vals):
    """Résultat OCR fictif (valeurs du moteur)."""
    from server.db import dumps
    base = {"grade_check": "Conforme", "_grade_etat": "OK", "cin": "ZZ100001", "contrat": "Oui – signé et légalisé",
            "_contrat_etat": "OK", "rib": "007450000012345678901234", "rib_score": 100, "banque": "Attijariwafa bank",
            "_banque_etat": "OK", "secteur": "Public", "score": 90, "total_h": None, "h_sem": None, "semaines": None}
    base.update(vals)
    with db.tx() as c:
        c.execute("UPDATE result SET is_current=0 WHERE teacher_id=?", (tid,))
        c.execute("INSERT INTO result(teacher_id, computed_at, values_json, doubtful_json, notes_json, detail_json, "
                  "score, is_current, aut_scanned, extra_json) VALUES (?, datetime('now'), ?, '[]', ?, '[]', 90, 1, 1, ?)",
                  (tid, dumps(base), dumps(vals.pop("_notes", [])), dumps(vals.pop("_extra", {}))))


@pytest.fixture
def one(unlocked, tmp_path):
    db = unlocked.db
    _si(db, tmp_path, [si_row("FICTIF", "Youssef", "ZZ100001", **{"Date de naissance": "12/04/1983",
                                                                  "Sexe (M-F)": "M", "N Somme": "1234567"})])
    tid = db.val("SELECT id FROM teacher")
    _result(db, tid)
    return db, tid


# ----------------------------------------------------------------------- corrections
def test_rib_cle_fausse_refuse_et_rib_valide_deduit_banque(one):
    from server.services import overrides as OV
    from server.services.results import displayed
    db, tid = one
    with pytest.raises(OV.CorrectionError, match="Clé RIB invalide"):
        OV.correct(db, tid, "rib", "011 780 0000123456789012 99")
    assert db.val("SELECT count(*) FROM override") == 0                                # rien d'enregistré
    from ocr_dossiers.rib import rib_valid
    rib = next(f"0117800000123456789012{k:02d}" for k in range(100) if rib_valid(f"0117800000123456789012{k:02d}"))
    new = OV.correct(db, tid, "rib", " ".join([rib[:3], rib[3:6], rib[6:22], rib[22:]]), "vu sur le RIB papier")
    assert new["rib"] == rib and new["rib_score"] == 100 and new["banque"] and new["_banque_etat"] == "OK"
    res = db.one("SELECT * FROM result WHERE teacher_id=? AND is_current=1", (tid,))
    vals, corr = displayed(res, db.q("SELECT * FROM override WHERE teacher_id=? AND active=1", (tid,)))
    assert vals["rib"] == rib and "rib" in corr and vals["banque"] == new["banque"]
    OV.revert(db, tid, "rib")                                                           # banque et score aussi
    vals, corr = displayed(res, db.q("SELECT * FROM override WHERE teacher_id=? AND active=1", (tid,)))
    assert vals["rib"] == "007450000012345678901234" and not corr
    assert db.val("SELECT count(*) FROM override") == 4                                 # historique conservé


def test_controles_date_heures_annee_cin_grade(one):
    from server.services import overrides as OV
    db, tid = one
    with pytest.raises(OV.CorrectionError, match="jj/mm/aaaa"):
        OV.correct(db, tid, "date", "2026-09-15")
    with pytest.raises(OV.CorrectionError, match="futur"):
        OV.correct(db, tid, "date", "01/01/2099")
    assert OV.correct(db, tid, "date", "15/09/2026")["date"].isoformat() == "2026-09-15"
    OV.correct(db, tid, "h_sem", "4")
    OV.correct(db, tid, "semaines", "10")
    with pytest.raises(OV.CorrectionError, match="incohérentes"):
        OV.correct(db, tid, "total_h", "50")
    assert OV.correct(db, tid, "total_h", "40")["total_h"] == 40
    with pytest.raises(OV.CorrectionError, match="2026-2027"):
        OV.correct(db, tid, "annee", "2026-2028")
    assert OV.correct(db, tid, "cin", "zz 123456")["cin"] == "ZZ123456"
    with pytest.raises(OV.CorrectionError, match="libellé exact"):
        OV.correct(db, tid, "grade_check", "Non conforme → proposé : Grade inventé")
    lab = OV.grade_choices()[1]
    assert OV.correct(db, tid, "grade_check", lab)["_grade_etat"] == "KO"
    with pytest.raises(OV.CorrectionError):
        OV.correct(db, tid, "score", "100")                                              # jamais corrigé à la main


def test_validation_puis_modification_et_ligne_bleue(one):
    from server.services import overrides as OV
    from server.services import results as R
    db, tid = one
    OV.validate(db, tid, "dossier complet")
    row = R.grid_rows(db)[0]
    assert "Validé" in row["badges"] and row["_row"] != "bleu" and OV.changed_since_validation(db, tid) == []
    OV.correct(db, tid, "secteur", "Privé")
    row = R.grid_rows(db)[0]
    assert "Validé puis modifié" in row["badges"] and row["_row"] == "bleu"
    assert OV.changed_since_validation(db, tid) == [("secteur", "Public", "Privé")]
    hist = OV.history(db, tid)
    assert any(e["type"] == "validation" for e in hist) and any("Privé/public" in e["text"] for e in hist)


# ----------------------------------------------------------------------- anomalies et contrôle croisé
def test_contradiction_apres_relance_ocr(one):
    from server.services import anomalies as AN
    from server.services import overrides as OV
    db, tid = one
    OV.correct(db, tid, "secteur", "Privé")
    AN.compute(db)
    assert not db.q("SELECT * FROM anomaly WHERE type='contradiction'")
    _result(db, tid, secteur="Public", cin="ZZ100001")                  # relance : même valeur OCR qu'avant
    AN.compute(db)
    assert not db.q("SELECT * FROM anomaly WHERE type='contradiction'")
    _result(db, tid, secteur="Public (fictif)")                          # relance : les pièces disent autre chose
    AN.compute(db)
    a = db.one("SELECT * FROM anomaly WHERE type='contradiction'")
    assert "Les pièces indiquent « Public (fictif) » (corrigé manuellement en « Privé »)" in a["message"]
    from server.services.results import displayed
    res = db.one("SELECT * FROM result WHERE teacher_id=? AND is_current=1", (tid,))
    assert displayed(res, db.q("SELECT * FROM override WHERE active=1"))[0]["secteur"] == "Privé"   # jamais écrasée


def test_ecarts_si_pieces_cin_rib_naissance_sexe_secteur(one):
    from server.services import anomalies as AN
    db, tid = one
    _result(db, tid, cin="ZZ999999", rib="011780000012345678901234", secteur="Privé",
            _extra={"naissance": "1983-04-21", "sexe": "F"})
    AN.compute(db)
    ecarts = {a["field"]: a for a in db.q("SELECT * FROM anomaly WHERE type='ecart_si'")}
    assert set(ecarts) == {"N° CIN", "Date de naissance", "Sexe", "Privé/public"}   # RIB SI vide : pas comparé
    assert ecarts["Date de naissance"]["severity"] == "bloquant" and "21/04/1983 (CIN)" in ecarts["Date de naissance"]["message"]
    _result(db, tid, _extra={"naissance": "1983-04-12", "sexe": "M"})                    # tout concorde
    AN.compute(db)
    states = {a["field"]: a["state"] for a in db.q("SELECT * FROM anomaly WHERE type='ecart_si'")}
    assert set(states.values()) == {"résolue automatiquement"}


def test_etats_traitee_ignoree_motif_obligatoire_et_conserves(one):
    from server.services import anomalies as AN
    db, tid = one
    _result(db, tid, rib_score=70, _notes=["Pièces manquantes : CV"])
    AN.compute(db)
    a = db.one("SELECT * FROM anomaly WHERE type='rib_70'")
    with pytest.raises(ValueError, match="motif est obligatoire"):
        AN.set_state(db, a["id"], "ignorée", " ")
    AN.set_state(db, a["id"], "ignorée", "RIB vérifié par téléphone")
    AN.compute(db)                                                       # recalcul : l'état est conservé
    assert db.one("SELECT state, reason FROM anomaly WHERE id=?", (a["id"],)) == \
        {"state": "ignorée", "reason": "RIB vérifié par téléphone"}
    s = AN.summary(db)
    assert s["rib_70"]["ignorée"] == 1 and s["pieces"]["ouverte"] == 1
    assert [r["type"] for r in AN.queue(db, "pieces")] == ["pieces"]


def test_rib_si_scientifique_et_nouveau_non_traite(unlocked, tmp_path):
    from server.services import anomalies as AN
    db = unlocked.db
    _si(db, tmp_path, [si_row("FICTIF", "Youssef", "ZZ1", RIB="1,45E+23")])
    AN.compute(db)
    assert {a["type"] for a in db.q("SELECT * FROM anomaly")} == {"nouveau_non_traite"}   # pas encore de résultat
    _result(db, db.val("SELECT id FROM teacher"))
    AN.compute(db)
    assert "rib_si" in {a["type"] for a in db.q("SELECT * FROM anomaly WHERE state='ouverte'")}


def test_mrz_naissance_et_sexe():
    from ocr_dossiers import extract as E
    from server.services import anomalies as AN

    def chk(s):
        return str(E.mrz_check(s))
    l1 = "IDMAR" + "ZZ1000016".ljust(10, "<") + "ZZ100001".ljust(15, "<")
    dob, exp = "830412", "301231"
    l2 = (dob + chk(dob) + "M" + exp + chk(exp) + "MAR").ljust(29, "<") + "0"
    text = "\n".join([l1[:30], l2[:30], "FICTIF<<YOUSSEF<<<<<<<<<<<<<<<"])
    docs = [{"id": 1, "rel_path": "cin.pdf"}]
    info = AN.mrz_info(docs, {1: [{"text": text, "page": 1}]}, [("cin.pdf", 1, "Carte d'identité", "", 100)])
    assert info == {"naissance": "1983-04-12", "sexe": "M"}


# ----------------------------------------------------------------------- visionneuse (vrai OCR)
@pytest.mark.ocr
def test_visionneuse_zones_signature_et_calcul_a_la_demande(unlocked, tmp_path):
    import os

    from server import paths
    from server.services import bundles as B
    from server.services import ocr_queue as Q
    from server.services import viewer as V

    from .conftest import CONTRATS, make_zip
    st = unlocked
    db = st.db
    _si(db, tmp_path, [si_row("FICTIF", "Nadia", "ZZ1")])
    z = make_zip(tmp_path / "p.zip", {"FICTIF Nadia/c.pdf": os.path.join(CONTRATS, "Convention_UPM_FICTIF_Nadia_complet.pdf")})
    bid, th = B.start_import(st, z)
    th.join(60)
    st.ocr = Q.OcrRunner(st, paths.tessdata_dir(), workers=1)
    st.ocr.start()
    jid = Q.create_job(st, "tout")
    for _ in range(400):
        if db.val("SELECT state FROM ocr_job WHERE id=?", (jid,)) == "terminé":
            break
        time.sleep(0.5)
    tid = db.val("SELECT id FROM teacher")
    src = V.sources(db, tid, "contrat")
    assert src and src[0]["typ"] == "CONTRAT"
    doc = db.one("SELECT * FROM document")
    png = V.page_png(st, doc, src[0]["page"], 900)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    hl = V.highlights(st, doc, src[0]["page"], "contrat", "", 900)
    kinds = {b["kind"] for b in hl["boxes"]}
    assert kinds == {"sig", "legal"} and all(0 <= b["x"] < hl["width"] and b["w"] > 0 for b in hl["boxes"])
    # page lue avant la v2.2 (sans boîtes) : calculées à la demande puis enregistrées dans le cache
    pages = Q.cache_get(st, doc["cache_key"])
    for p in pages:
        p.pop("hl_lines", None)
        for zz in p.get("sig") or []:
            for k in ("box", "legal_box", "label_box"):
                zz.pop(k, None)
    Q.cache_put(st, doc["cache_key"], pages)
    V._LRU.clear()
    hl2 = V.highlights(st, doc, src[0]["page"], "contrat", "", 900)
    assert {b["kind"] for b in hl2["boxes"]} == {"sig", "legal"}
    again = Q.cache_get(st, doc["cache_key"])
    assert any(p.get("hl_lines") for p in again)
    # verdicts inchangés par le calcul à la demande
    assert [z2.get("verdict") for p in again for z2 in p.get("sig") or []] == \
        [z2.get("verdict") for p in pages for z2 in p.get("sig") or []]
