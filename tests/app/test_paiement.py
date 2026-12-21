"""Export « prêt pour paiement » (3.22, D-131) : sélection, montants, Excel, état PDF, empreinte, n° d'état. Fictif."""
import io

import pytest

from .conftest import make_si_xlsx, si_row
from .test_relances import _result


@pytest.fixture
def trois(unlocked, tmp_path):
    from server.services import overrides as OV
    from server.services import si_import as S
    db = unlocked.db
    rows = [si_row("FICTIF", "Amina", "ZZ500001", grade="Docteur"), si_row("FICTIF", "Omar", "ZZ500002", grade="Docteur"),
            si_row("FICTIF", "Sara", "ZZ500003", grade="Grade inconnu fictif")]
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    ids = {r["prenom"]: r["id"] for r in db.q("SELECT id, prenom FROM teacher")}
    db.set_setting("annee_courante", "2026-2027")
    for i, p in enumerate(ids):                     # RIB et CIN propres à chaque dossier (contrôles D-133)
        _result(db, ids[p], [], total_h="45,5", h_sem="3,5", semaines="13", banque="Banque fictive",
                rib=f"0074500000123456789012{i:02d}", cin=f"ZZ50000{i + 1}")
        with db.tx() as c:
            c.execute("INSERT INTO authorization_doc(teacher_id, annee, annee_source, created_at) "
                      "VALUES (?, '2026-2027', 'lue', datetime('now'))", (ids[p],))
    OV.validate(db, ids["Amina"])
    OV.validate(db, ids["Sara"])                     # validée, mais grade sans taux
    return db, ids


def test_selection_montants_et_raisons(trois):
    from server.services import payment as PAY
    db, ids = trois
    PAY.save_settings(db, {"taux": {"docteur": "300,50"}})        # casse indifférente, virgule décimale
    b = PAY.build(db)
    assert [x["prenom"] for x in b["lines"]] == ["Amina"]
    a = b["lines"][0]
    assert a["heures"] == 45.5 and a["taux"] == 300.5 and a["montant"] == 13672.75
    assert a["cin"] == "ZZ500001" and a["grade"] == "Docteur"
    why = {e["prenom"]: e["raisons"] for e in b["excluded"]}
    assert why["Omar"] == ["dossier non validé"]
    assert why["Sara"] == ["taux horaire du grade « Grade inconnu fictif » non renseigné"]
    p = PAY.preview(db)
    assert p["grades_sans_taux"] == ["Grade inconnu fictif"] and p["totals"]["exclus"] == 2
    # modification après validation : sort de l'état
    from server.services import overrides as OV
    OV.correct(db, ids["Amina"], "total_h", "50")
    assert "modifié après validation : à valider de nouveau" in {e["prenom"]: e["raisons"] for e in PAY.build(db)["excluded"]}["Amina"]


def test_pret_paiement_reste_la_regle_a17(trois):
    """Un dossier validé mais au RIB non certain n'est pas payé (définition A17 inchangée)."""
    from server.services import payment as PAY
    db, ids = trois
    PAY.save_settings(db, {"taux": {"Docteur": 300}})
    _result(db, ids["Amina"], [], total_h="45", rib_score=80, rib="007450000012345678901200", cin="ZZ500001")
    from server.services import overrides as OV
    OV.validate(db, ids["Amina"])
    b = PAY.build(db)
    assert not b["lines"]
    assert {e["prenom"]: e["raisons"] for e in b["excluded"]}["Amina"] == ["RIB non certain"]


def test_montant_en_lettres():
    from server.services import payment as PAY
    assert PAY.in_words(71) == "soixante et onze" and PAY.in_words(80) == "quatre-vingts"
    assert PAY.in_words(81) == "quatre-vingt-un" and PAY.in_words(200) == "deux cents"
    assert PAY.in_words(280000) == "deux cent quatre-vingt mille"
    assert PAY.in_words(2_000_000) == "deux millions"
    assert PAY.amount_in_words(13672.75) == "Treize mille six cent soixante-douze dirhams et soixante-quinze centimes"
    assert PAY.amount_in_words(1) == "Un dirham"
    assert PAY.money(13672.75) == "13\u202f672,75"
    with pytest.raises(ValueError):
        PAY.parse_amount("abc")


def test_excel_pdf_empreinte_et_numero(trois):
    import fitz
    from openpyxl import load_workbook
    from server.services import payment as PAY
    db, _ids = trois
    PAY.save_settings(db, {"taux": {"Docteur": 300}, "signatures": ["Établi par", "Visa fictif"]})
    x, n1 = PAY.export(db, {}, "xlsx")
    p, n2 = PAY.export(db, {}, "pdf")
    assert n1 == n2 and n1.startswith("EP-") and n1.endswith("-001")      # même contenu → même n° d'état
    wb = load_workbook(io.BytesIO(x))
    assert wb.sheetnames == ["État de paiement", "À compléter", "Contrôle"]
    ws = wb["État de paiement"]
    head = [c.value for c in ws[1]]
    assert head == PAY.COLUMNS
    assert ws.cell(2, head.index("RIB") + 1).value == "007450000012345678901200"   # complet dans l'Excel
    assert ws.cell(2, head.index("Montant brut") + 1).value == 13650
    ctl = {r[0].value: r[1].value for r in wb["Contrôle"].iter_rows()}
    fp = ctl["Empreinte (identique sur l'état PDF)"]
    assert ctl["Montant en lettres"] == "Treize mille six cent cinquante dirhams"
    import re
    import unicodedata
    txt = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", " ".join(pg.get_text() for pg in fitz.open(stream=p, filetype="pdf"))))
    assert fp in txt and "Visa fictif" in txt and "Treize mille six cent cinquante dirhams" in txt
    assert "007450000012345678901200" not in txt and "1200" in txt            # RIB masqué sur le PDF
    assert "ZZ500001" not in txt
    # contenu différent → nouveau numéro ; historique et audit
    PAY.save_settings(db, {"taux": {"Docteur": 310}})
    _x, n3 = PAY.export(db, {}, "xlsx")
    assert n3.endswith("-002") and [h["numero"] for h in PAY.history(db)] == [n3, n1]
    assert db.one("SELECT COUNT(*) n FROM audit_log WHERE action='export paiement'")["n"] == 3


def test_rien_a_payer_et_reglages_annulables(trois):
    from server.services import operations as OPS
    from server.services import payment as PAY
    db, _ids = trois
    with pytest.raises(ValueError, match="Aucun dossier"):
        PAY.export(db, {}, "xlsx")                                             # aucun taux saisi
    PAY.save_settings(db, {"taux": {"Docteur": 300}})
    op = db.one("SELECT id FROM operation WHERE kind='parametre' ORDER BY id DESC LIMIT 1")["id"]
    OPS.undo(db, op)
    assert PAY.settings(db)["taux"] == {}
    g = {x["grade"]: x["in_table"] for x in PAY.grades_for_rates(db)}
    assert g.get("Grade inconnu fictif") is False and any(g.values())


def test_api(trois, client):
    from .conftest import login_client
    hd = login_client(client)
    r = client.put("/api/payment/settings", json={"taux": {"Docteur": "250"}}, headers=hd)
    assert r.status_code == 200
    assert client.put("/api/payment/settings", json={"taux": {"Docteur": "-3"}}, headers=hd).status_code == 400
    p = client.get("/api/payment/preview").json()
    assert p["totals"]["n"] == 1 and p["totals"]["montant"] == 11375
    r = client.post("/api/payment/export", json={"format": "pdf"}, headers=hd)
    assert r.status_code == 200 and r.content[:4] == b"%PDF" and "Etat_paiement_EP-" in r.headers["content-disposition"]
    r = client.post("/api/payment/export", json={"format": "pdf", "departement": "Inexistant"}, headers=hd)
    assert r.status_code == 400
