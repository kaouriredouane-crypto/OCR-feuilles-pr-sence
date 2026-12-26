"""Relance de la scolarité et parcours de campagne (3.37, D-155). Données fictives uniquement."""
import datetime as dt
import io
import zipfile

import pytest

from .conftest import login_client, make_si_xlsx, si_row
from .test_relance_boucle import _piece
from .test_relances import _result, deux  # noqa: F401  (fixture)

TODAY = dt.date(2026, 12, 26)


def _dept(db, tid, name):
    with db.tx() as c:
        c.execute("UPDATE teacher SET departement=? WHERE id=?", (name, tid))


def _text(pdf):
    import re
    import unicodedata

    import fitz
    d = fitz.open(stream=pdf, filetype="pdf")
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", " ".join(p.get_text() for p in d)))


def test_dossier_sans_aucun_fichier_tout_est_a_fournir(deux):  # noqa: F811
    from server.services import relances as RL
    db, ids = deux
    _result(db, ids["Omar"], ["AUCUN FICHIER TROUVÉ pour cet enseignant"], cin="Non", cv="Non", diplome_ok="Non",
            contrat="Non", _contrat_etat=None, attest_m="Non", rib="Non", rib_score=0)
    items = {x["teacher_id"]: x["items"] for x in RL.to_do(db)}[ids["Omar"]]
    assert [c for c in items if c != "autorisation"] == ["cin", "cv", "diplome", "contrat", "attestation", "rib"]


def test_etat_numerote_suivi_deuxieme_relance_et_annulation(deux):  # noqa: F811
    from server.services import operations as OPS
    from server.services import relance_scolarite as RS
    from server.services import relances as RL
    db, ids = deux
    a, o = ids["Amina"], ids["Omar"]
    s = RS.summary(db, {})
    assert (s["n"], s["pieces"], s["nouveaux"], s["deja"]) == (1, 3, 1, 0)
    n1 = RS.create(db, {}, today=TODAY - dt.timedelta(days=20))
    assert n1 == "ES-2026-001"
    rel = db.one("SELECT * FROM relance")
    assert rel["channel"] == "scolarite" and rel["due_date"] == "2026-12-14"          # délai propre : 8 jours
    with db.tx() as c:
        c.execute("UPDATE relance SET created_at='2026-12-06T09:00:00+00:00'")
        c.execute("UPDATE result SET computed_at='2026-12-01 10:00:00'")
    x = {y["teacher_id"]: y for y in RL.to_do(db, today=TODAY)}[a]
    assert x["stage"] == "retard" and x["canal"] == "scolarite" and x["etat"] == n1
    # l'enseignant n'a jamais reçu de lettre : la première qui lui est adressée n'est pas « relance n° 2 »
    from server.services.results import grid_rows
    assert RL.rank_info(db, grid_rows(db, {"with_si": False}))[a][0] == 1
    # le CV arrive ; Omar devient incomplet : le 2e état ne garde que ce qui manque et ajoute Omar
    _result(db, a, ["Pièces manquantes : Diplôme"], diplome_ok="Non")
    _result(db, o, ["Pièces manquantes : CV"], cv="Non")
    n2 = RS.create(db, {}, today=TODAY)
    meta, lines = RS.load(db, n2)
    assert n2 == "ES-2026-002" and meta["due"] == "03/01/2027"
    assert {(y["prenom"], tuple(y["items"]), y["rang"]) for y in lines} == {("Amina", ("diplome",), 2), ("Omar", ("cv",), 1)}
    assert next(y for y in lines if y["prenom"] == "Amina")["premiere"] == "06/12/2026"
    # le premier état est toujours reproductible à l'identique ; ses réponses sont comptées
    assert RS.load(db, n1)[1][0]["items"] == ["cv", "diplome", "contrat_legal"]
    h = {e["numero"]: e for e in RS.history(db)}
    assert (h[n1]["pieces"], h[n1]["restantes"], h[n1]["partiels"]) == (3, 1, 1) and h[n2]["attente"] == 2
    # annulé en une fois ; le numéro n'est pas repris
    OPS.undo(db, db.val("SELECT id FROM operation ORDER BY id DESC LIMIT 1"))
    assert [e["numero"] for e in RS.history(db)] == [n1]
    assert RS.create(db, {}, [o], today=TODAY) == "ES-2026-003"
    assert RS.load(db, "ES-2026-003")[0]["perimetre"].endswith("(sélection de 1)")
    with pytest.raises(ValueError, match="introuvable"):
        RS.load(db, n2)


def test_pieces_recues_pas_encore_lues_hors_de_letat(deux):  # noqa: F811
    from server.services import campaign as CP
    from server.services import relance_scolarite as RS
    db, ids = deux
    assert CP.steps(db)["relancer"]["n"] == 1
    _piece(db, ids["Amina"], "FICTIF_Amina_CV.pdf", "2099-01-01T10:00:00+00:00")
    s = RS.summary(db, {})
    assert s["n"] == 0 and s["non_lus"] == 1
    with pytest.raises(ValueError, match="Aucune pièce manquante"):
        RS.create(db, {})
    c = CP.steps(db)
    assert c["relancer"]["n"] == 0 and c["lire"]["n"] == 1 and c["lire"]["jamais"] == 0


def test_perimetre_periode(deux):  # noqa: F811
    from server.services import activity as A
    from server.services import campaign as CP
    from server.services import periods as P
    from server.services import relance_scolarite as RS
    db, ids = deux
    _result(db, ids["Omar"], ["Pièces manquantes : CV"], cv="Non")
    y = P.current_year(db)
    A.set_override(db, ids["Omar"], y, "S1", True)
    f = {"periode": f"S:{y}:S1"}
    assert RS.summary(db, {})["n"] == 2 and RS.summary(db, f)["n"] == 1
    assert RS.summary(db, f)["perimetre"] == f"Enseignants actifs sur la période {y} S1"
    assert CP.steps(db, f)["total"] == 1 and CP.steps(db)["total"] == 2


def test_documents_sans_donnee_personnelle_et_organisations(deux):  # noqa: F811
    from openpyxl import load_workbook
    from server.services import relance_scolarite as RS
    from server.services import relances as RL
    db, ids = deux
    _dept(db, ids["Amina"], "Zoologie (fictif)")
    _dept(db, ids["Omar"], "Anatomie/Biologie (fictif)")
    _result(db, ids["Omar"], ["Pièces manquantes : CV"], cv="Non")
    RL.save_settings(db, {"scolarite_nom": "Scolarité (fictive)", "scolarite_email": "scolarite@exemple.ma"})
    doc = RS.draft(db, {}, today=TODAY)
    assert doc[0]["numero"] == "PROJET" and not db.q("SELECT id FROM relance")
    num = RS.create(db, {}, today=TODAY)
    doc = RS.load(db, num)
    txt = _text(RS.build_file(db, *doc, "pdf", "departement")[0])
    assert num in txt and "Scolarité (fictive)" in txt and "03/01/2027" in txt and "1re demande" in txt
    assert txt.index("Anatomie") < txt.index("Zoologie") and "Contrat à refaire signer" in txt
    data, name = RS.build_file(db, *doc, "xlsx", "alpha")
    ws = load_workbook(io.BytesIO(data))["État"]
    cells = [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]
    assert name == f"Etat_pieces_manquantes_{num}.xlsx" and "Amina" in cells
    for t in (txt, " ".join(cells)):
        assert "ZZ4000" not in t and "00745000" not in t                            # ni CIN ni RIB
    data, name = RS.build_file(db, *doc, "pdf", "fichiers")
    files = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert name.endswith(".zip") and [f.rsplit("/", 1)[1] for f in files] == [
        "01 - Anatomie-Biologie (fictif).pdf", "02 - Zoologie (fictif).pdf"]
    m = RS.mail(db, num)
    assert m["to"] == "scolarite@exemple.ma" and "2 enseignant(s) et 4 pièce(s)" in m["body"] and "FICTIF" not in m["body"]
    with pytest.raises(ValueError):
        RL.save_settings(db, {"organisation": "autre"})
    with pytest.raises(ValueError):
        RL.save_settings(db, {"delai_scolarite": 0})


def test_api_etat_echeance_et_parcours(client, tmp_path):
    from server.services import si_import as S
    from server.state import get_state
    h = login_client(client)
    db = get_state().db
    assert client.get("/api/campaign").json()["total"] == 0
    rows = [si_row("FICTIF", "Salma", "ZZ400003"), si_row("FICTIF", "Yassine", "ZZ400004"), si_row("FICTIF", "Rim", "ZZ400005")]
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    ids = {r["prenom"]: r["id"] for r in db.q("SELECT id, prenom FROM teacher")}
    _result(db, ids["Salma"], ["Pièces manquantes : CV"], cv="Non")
    _result(db, ids["Yassine"], [], aut_verdict="ok")
    c = client.get("/api/campaign").json()
    assert (c["total"], c["lire"]["n"], c["verifier"]["n"], c["relancer"]["n"], c["exporter"]["n"]) == (3, 1, 1, 1, 0)
    kpi = client.get("/api/teachers?kpi=a_verifier").json()
    assert [r["prenom"] for r in kpi] == ["Yassine"]                       # liste ouverte = dossiers comptés
    r = client.post("/api/relances/scolarite/resume", headers=h, json={})
    assert r.json()["n"] == 1 and r.json()["jamais_lus"] == 1
    r = client.post("/api/relances/scolarite/apercu", headers=h, json={"format": "pdf"})
    assert r.content[:5] == b"%PDF-" and client.get("/api/relances/scolarite").json()["etats"] == []
    num = client.post("/api/relances/scolarite", headers=h, json={}).json()["numero"]
    r = client.post(f"/api/relances/scolarite/{num}/fichier", headers=h, json={"format": "xlsx", "organisation": "fichiers"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert client.post(f"/api/relances/scolarite/{num}/fichier", headers=h, json={"format": "exe"}).status_code == 400
    assert client.post("/api/relances/scolarite/ES-1999-001/fichier", headers=h, json={}).status_code == 400
    assert num in client.get(f"/api/relances/scolarite/{num}/courriel").json()["subject"]
    c = client.get("/api/campaign").json()
    assert c["relancer"]["n"] == 0 and c["relancer"]["attente"] == 1
    rem = [x for x in client.get("/api/home").json()["echeances"] if x["kind"] == "relance"]
    assert not rem or "scolarité" in rem[0]["title"]
    f = client.get(f"/api/teachers/{ids['Salma']}/fiche").json()["relances"]["history"][0]
    assert f["channel"] == "scolarite" and f["ref"] == num
    row = next(x for x in client.get("/api/teachers").json() if x["id"] == ids["Salma"])
    assert row["relance"].startswith("Signalé à la scolarité le ")


def test_echeance_distincte_pour_la_scolarite(unlocked):
    from server.services import deadlines as DL
    x = [{"stage": "attente", "due_iso": "2026-12-28", "nom": "FICTIF", "prenom": p, "canal": c}
         for p, c in (("Un", "scolarite"), ("Deux", "lettre"))]
    rem = DL.reminders(unlocked.db, x, TODAY, has_data=False)
    assert {(r["title"], r["href"]) for r in rem} == {
        ("Réponse de la scolarité attendue pour 1 enseignant(s)", "#/relances?dest=scolarite"),
        ("Échéance de 1 relance(s)", "#/relances")}
