"""Clôture d'année (3.23, D-132) : archive, passage à l'année suivante, heures à confirmer, annulation. Fictif."""
import pytest

from .conftest import make_si_xlsx, si_row
from .test_relances import _result


@pytest.fixture
def an(unlocked, tmp_path):
    from server.services import overrides as OV
    from server.services import si_import as S
    db = unlocked.db
    rows = [si_row("FICTIF", "Amina", "ZZ600001", grade="Docteur"), si_row("FICTIF", "Omar", "ZZ600002", grade="Docteur")]
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    ids = {r["prenom"]: r["id"] for r in db.q("SELECT id, prenom FROM teacher")}
    db.set_setting("annee_courante", "2026-2027")
    for i, p in enumerate(ids):                     # RIB et CIN propres à chaque dossier (contrôles D-133)
        _result(db, ids[p], [], total_h="40", h_sem="4", semaines="10", annee="2026-2027",
                secteur="Public", rib=f"0074500000123456789012{i:02d}", cin=f"ZZ60000{i + 1}")
        with db.tx() as c:
            c.execute("INSERT INTO authorization_doc(teacher_id, annee, annee_source, created_at) "
                      "VALUES (?, '2026-2027', 'lue', datetime('now'))", (ids[p],))
    OV.validate(db, ids["Amina"])
    return unlocked, ids


def _badges(db, tid):
    from server.services import results as R
    return next(r for r in R.grid_rows(db, {"status": "tous", "segment": "tous"}) if r["id"] == tid)["badges"]


def test_cloture_archive_et_annee_suivante(an):
    from server.services import payment as PAY
    from server.services import year_close as YC
    st, ids = an
    db = st.db
    pv = YC.preview(db)
    assert pv["annee"] == "2026-2027" and pv["nouvelle"] == "2027-2028" and pv["valides"] == 1
    with pytest.raises(ValueError, match="tapez exactement"):
        YC.close(st, "2027")
    r = YC.close(st, "2026-2027")
    assert r["nouvelle"] == "2027-2028" and db.get_setting("annee_courante") == "2027-2028"
    import os
    assert os.path.isfile(os.path.join(YC.archive_dir(db), r["fichier"]))
    assert any(f.endswith("_avant-cloture-2026-2027.cdbak") or "avant-cloture-2026-2027" in f
               for f in os.listdir(os.path.dirname(YC.archive_dir(db))))
    # archive : lecture seule, CIN masquée à l'écran
    a = YC.archive_rows(db, "2026-2027", q="amina")
    assert a["n"] == 1 and a["rows"][0]["cin"].endswith("0001") and "ZZ6" not in a["rows"][0]["cin"]
    assert a["rows"][0]["pret_paiement"] is True and YC.archives(db)[0]["annee"] == "2026-2027"
    import io

    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(YC.archive_xlsx(db, "2026-2027")))
    assert wb.sheetnames == ["Année 2026-2027", "Indicateurs", "États de paiement"] and wb.active.max_row == 3
    # nouvelle année : validation gardée, seule l'autorisation manque
    assert "Validé" in _badges(db, ids["Amina"])
    PAY.save_settings(db, {"taux": {"Docteur": 200}})
    b = PAY.build(db)
    why = {e["prenom"]: e["raisons"] for e in b["excluded"]}
    assert why["Amina"] == ["autorisation de l'année absente ou non valable"]
    from server.services import relances as RL
    assert {x["teacher_id"]: x["items"] for x in RL.to_do(db)}[ids["Amina"]] == ["autorisation"]
    with pytest.raises(ValueError, match="déjà clôturée|tapez"):
        YC.close(st, "2026-2027")


def test_heures_a_confirmer_puis_paiement(an):
    from server.services import payment as PAY
    from server.services import year_close as YC
    st, ids = an
    db = st.db
    YC.close(st, "2026-2027")
    # autorisation 2027-2028 lue avec d'autres heures
    _result(db, ids["Amina"], [], total_h="52", h_sem="4", semaines="13", annee="2027-2028",
            secteur="Public", rib="007450000012345678901200", cin="ZZ600001")
    with db.tx() as c:
        c.execute("INSERT INTO authorization_doc(teacher_id, annee, annee_source, created_at) "
                  "VALUES (?, '2027-2028', 'lue', datetime('now'))", (ids["Amina"],))
    assert YC.BADGE in _badges(db, ids["Amina"])
    PAY.save_settings(db, {"taux": {"Docteur": 200}})
    why = {e["prenom"]: e["raisons"] for e in PAY.build(db)["excluded"]}
    assert why["Amina"] == ["heures de la nouvelle autorisation à confirmer"]
    h = YC.hours_to_confirm(db)
    assert [x["teacher_id"] for x in h] == [ids["Amina"]] and h[0]["avant"]["total_h"] == "40"
    assert h[0]["maintenant"]["total_h"] == "52"
    with pytest.raises(ValueError):
        YC.confirm_hours(db, [ids["Omar"]])                 # non validé : rien à confirmer
    assert YC.confirm_hours(db, [ids["Amina"]]) == 1
    assert "Validé" in _badges(db, ids["Amina"])
    assert [x["prenom"] for x in PAY.build(db)["lines"]] == ["Amina"] and PAY.build(db)["lines"][0]["montant"] == 10400
    # un autre changement que les heures reste « Validé puis modifié »
    _result(db, ids["Amina"], [], total_h="52", h_sem="4", semaines="13", annee="2027-2028",
            secteur="Public", rib_score=80, rib="007450000012345678901200", cin="ZZ600001")
    assert "Validé puis modifié" in _badges(db, ids["Amina"])


def test_annulation_au_journal_tant_que_rien_na_ete_fait(an):
    from server.services import operations as OPS
    from server.services import overrides as OV
    from server.services import year_close as YC
    st, ids = an
    db = st.db
    r = YC.close(st, "2026-2027")
    OPS.undo(db, r["op_id"])
    assert db.get_setting("annee_courante") == "2026-2027" and YC.archives(db) == [] and not YC.closures(db)
    r2 = YC.close(st, "2026-2027")                           # de nouveau, puis du travail dans la nouvelle année
    with OPS.operation(db, "validation", "Validation essai"):
        OV.validate(db, ids["Omar"])
    with pytest.raises(ValueError, match="restaurez la sauvegarde"):
        OPS.undo(db, r2["op_id"])


def test_cin_expiree_redemandee(an):
    from server.services import relances as RL
    _st, ids = an
    assert RL.items_from({"cin": "ZZ600001"}.get, {}, ["CIN expirée le 01/09/2026"], "ok") == ["cin_expiree"]
    assert "expiré" in RL.labels(_st.db)["cin_expiree"]


def test_api(an, client):
    from .conftest import login_client
    hd = login_client(client)
    o = client.get("/api/cloture").json()
    assert o["annee"] == "2026-2027" and o["archives"] == []
    assert client.post("/api/cloture", json={"annee": "x"}, headers=hd).status_code == 400
    r = client.post("/api/cloture", json={"annee": "2026-2027"}, headers=hd)
    assert r.status_code == 200, r.text
    assert client.get("/api/cloture/archives/2026-2027").json()["total"] == 2
    x = client.post("/api/cloture/archives/excel", json={"annee": "2026-2027"}, headers=hd)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    f = client.post("/api/cloture/archives/fichier", json={"annee": "2026-2027"}, headers=hd)
    assert f.status_code == 200 and len(f.content) > 1000
    assert client.get("/api/cloture/archives/1999-2000").status_code == 404
