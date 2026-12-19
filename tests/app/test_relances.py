"""Relances aux enseignants (3.18, D-127) : pièces à fournir, lettres FR / AR / EN, courriel, suivi. Données fictives."""
import datetime as dt
import io

import pytest

from .conftest import login_client, make_si_xlsx, si_row


def _result(db, tid, notes, **vals):
    from server.db import dumps
    base = {"grade_check": "Conforme", "_grade_etat": "OK", "cin": "ZZ400001", "contrat": "Oui – signé et légalisé",
            "_contrat_etat": "OK", "rib": "007450000012345678901234", "rib_score": 100, "secteur": "Privé",
            "cv": "Oui", "diplome_ok": "Oui", "attest_m": "Oui", "score": 70}
    base.update(vals)
    with db.tx() as c:
        c.execute("UPDATE result SET is_current=0 WHERE teacher_id=?", (tid,))
        c.execute("INSERT INTO result(teacher_id, computed_at, values_json, doubtful_json, notes_json, detail_json, "
                  "score, is_current, aut_scanned, extra_json) VALUES (?, datetime('now'), ?, '[]', ?, '[]', 70, 1, 1,"
                  " '{}')", (tid, dumps(base), dumps(notes)))


@pytest.fixture
def deux(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    rows = [si_row("FICTIF", "Amina", "ZZ400001"), si_row("FICTIF", "Omar", "ZZ400002")]
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    ids = {r["prenom"]: r["id"] for r in db.q("SELECT id, prenom FROM teacher")}
    _result(db, ids["Amina"], ["Pièces manquantes : CV, Diplôme"], cv="Non", diplome_ok="Non",
            contrat="Signé – NON légalisé", _contrat_etat="KO")
    _result(db, ids["Omar"], [])
    return db, ids


def test_pieces_a_fournir_et_correction_prise_en_compte(deux):
    from server.api.fiche import fiche
    from server.services import overrides as OV
    from server.services import relances as RL
    db, ids = deux
    todo = {x["teacher_id"]: x["items"] for x in RL.to_do(db)}
    assert todo == {ids["Amina"]: ["cv", "diplome", "contrat_legal"]}          # Omar : rien à demander
    OV.correct(db, ids["Amina"], "cv", "Oui")                                  # CV retrouvé à la main
    assert RL.items_of_fiche(fiche(db, ids["Amina"])) == ["diplome", "contrat_legal"]
    OV.correct(db, ids["Amina"], "contrat", "Non signé par le vacataire")      # verdict corrigé, toujours KO
    assert "contrat_legal" in RL.items_of_fiche(fiche(db, ids["Amina"]))


def test_rib_invalide_et_autorisation_de_lannee(deux):
    from server.services import relances as RL
    st = {"rib": "ko", "contrat": "ok"}
    vals = {"rib": "007450000012345678901299", "contrat": "Oui – signé et légalisé", "cv": "Oui"}
    assert RL.items_from(vals.get, st, [], "ko") == ["autorisation", "rib_valide"]
    vals["total_h"] = "N/A – Encadrement"                                       # encadrant : pas d'autorisation
    assert RL.items_from(vals.get, st, [], "ko") == ["rib_valide"]


def test_lettres_pdf_trois_langues_et_suivi_annulable(deux):
    import fitz
    from server.services import operations as OPS
    from server.services import relances as RL
    db, ids = deux
    RL.save_settings(db, {"signataire": "Le Doyen (fictif)", "ville": "Ville fictive", "delai": 8})
    t = db.one("SELECT * FROM teacher WHERE id=?", (ids["Amina"],))
    today = dt.date(2026, 12, 19)
    pdf = RL.letters_pdf(db, [(t, ["cv", "contrat_legal"])], ["fr", "ar", "en"], today)
    d = fitz.open(stream=pdf, filetype="pdf")
    assert d.page_count == 3                                                    # une page par langue
    import re
    import unicodedata

    def txt(pg):                                   # ligatures (« ﬁ ») et retours à la ligne de la mise en page
        return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", pg.get_text()))
    fr, en = txt(d[0]), txt(d[2])
    assert "27/12/2026" in fr and "Curriculum vitae" in fr and "Le Doyen (fictif)" in fr and "FICTIF Amina" in fr
    assert "no later than 27/12/2026" in en
    assert any("Naskh" in f[3] for f in d[1].get_fonts())                       # arabe : police arabe incluse
    docx = RL.letters_docx(db, [(t, ["cv"])], ["fr", "ar"], today)
    from docx import Document
    words = "\n".join(p.text for p in Document(io.BytesIO(docx)).paragraphs)
    assert "Curriculum vitae" in words and "سيرة ذاتية" in words
    with OPS.operation(db, "relance", "Relance fictive"):
        RL.record(db, [ids["Amina"]], {ids["Amina"]: ["cv", "diplome"]}, ["fr"], "lettre", today)
    h = RL.history(db, ids["Amina"], ["cv", "diplome"])
    assert h[0]["due"] == "27/12/2026" and h[0]["state"] in ("en attente", "en retard")
    rel = db.one("SELECT * FROM relance")
    assert RL.state_of(rel, ["cv"], dt.date(2027, 1, 5)) == ("en retard", ["cv"])
    assert RL.state_of(rel, [], dt.date(2027, 1, 5))[0] == "complète"
    OPS.undo(db, db.val("SELECT id FROM operation ORDER BY id DESC LIMIT 1"))
    assert not db.q("SELECT id FROM relance")


def test_texte_du_courriel(deux):
    from server.services import relances as RL
    db, ids = deux
    t = db.one("SELECT * FROM teacher WHERE id=?", (ids["Amina"],))
    subject, body = RL.mail_text(db, t, ["cv"], ["fr", "en"], dt.date(2026, 12, 19))
    assert subject == "Dossier de vacation – pièces à fournir / Visiting lecturer file – documents required"
    assert "- Curriculum vitae (CV) à jour" in body and "Dear Madam, Dear Sir," in body


def test_api_relances(client, data_dir, tmp_path):
    h = login_client(client)
    from server.services import si_import as S
    from server.state import get_state
    db = get_state().db
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Salma", "ZZ400003")]), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    tid = db.val("SELECT id FROM teacher")
    _result(db, tid, ["Pièces manquantes : CV"], cv="Non")
    lst = client.get("/api/relances").json()
    assert lst["items"][0]["items"] == ["cv"] and lst["items"][0]["last"] is None
    r = client.post("/api/relances/letters", headers=h, json={"teacher_ids": [tid], "langs": [], "format": "pdf"})
    assert r.status_code == 400 and "langue" in r.json()["detail"]
    r = client.post("/api/relances/letters", headers=h, json={"teacher_ids": [tid], "langs": ["fr", "ar"],
                                                              "format": "docx"})
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert client.get("/api/relances").json()["items"][0]["state"] == "en attente"
    m = client.get(f"/api/relances/mail/{tid}?langs=ar").json()
    assert "سيرة ذاتية" in m["body"]
    assert client.post(f"/api/relances/mail/{tid}", headers=h, json={"langs": ["ar"]}).status_code == 200
    f = client.get(f"/api/teachers/{tid}/fiche").json()["relances"]
    assert f["a_fournir"] == ["cv"] and [x["channel"] for x in f["history"]] == ["courriel", "lettre"]
    row = next(x for x in client.get("/api/teachers").json() if x["id"] == tid)
    assert row["relance"].startswith("Relancé le ") and row["relance"].endswith("(en attente)")
    r = client.put("/api/relances/settings", headers=h, json={"delai": 0})
    assert r.status_code == 400
    assert all("{" not in v for v in lst["labels"].values())          # année universitaire remplie à l'écran
    import re
    assert re.search(r"\b\d{4}-\d{4}$", lst["labels"]["autorisation"]), lst["labels"]["autorisation"]
