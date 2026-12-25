"""3.34 (D-148) : extrait SI repéré dans « Téléchargements », profils créés à la main sans doublon, fichiers déjà reçus
rattachés, compte rendu. Données fictives."""
import datetime as dt
import json
import os
import time

import pytest

from .conftest import login_client, make_si_csv, make_si_xlsx, si_row
from .test_bundles_ocr_export import _setup

OLD = [si_row("MODELE", "Hind", "ZZ100001"), si_row("EXEMPLE", "Salma", "ZZ100002")]


@pytest.fixture()
def dl(tmp_path, monkeypatch):
    from server import paths
    d = tmp_path / "Downloads"
    d.mkdir()
    monkeypatch.setattr(paths, "downloads_dir", lambda: str(d))
    return d


@pytest.fixture()
def web(unlocked, client):
    client.headers.update(login_client(client))
    return client


def _age(p, seconds):
    t = time.time() + seconds
    os.utime(p, (t, t))


def _import(db, path):
    from server.services import si_import as S
    with open(path, "rb") as fh:
        return S.commit(db, S.create_draft(db, os.path.basename(path), fh.read()))


def _back(db, days=1):
    """Dernier import daté d'hier : ce qui est téléchargé maintenant est plus récent."""
    at = (dt.datetime.now(dt.UTC) - dt.timedelta(days=days)).isoformat(timespec="seconds")
    with db.tx() as c:
        c.execute("UPDATE si_import SET committed_at=? WHERE state='validé'", (at,))


def _find(db):
    from server.services import watch as W
    return W.scan_extract(db, W.settings(db))


def test_reperage_par_les_colonnes_pas_par_le_nom(unlocked, tmp_path, dl):
    db = unlocked.db
    make_si_xlsx(dl / "liste.xlsx", OLD + [si_row("AUTREMENT", "Zineb")])
    _age(dl / "liste.xlsx", -60)
    assert _find(db) is None                                        # premier extrait : choisi à la main
    _import(db, make_si_xlsx(tmp_path / "ancien.xlsx", OLD))
    _back(db)
    assert _find(db)["name"] == "liste.xlsx"
    make_si_xlsx(dl / "budget.xlsx", [{"Poste": "x"}], headers=["Poste", "Nom", "Montant"])
    (dl / "abime.xlsx").write_bytes(b"pas un classeur")
    for f in ("budget.xlsx", "abime.xlsx"):
        _age(dl / f, -30)
    assert _find(db)["name"] == "liste.xlsx"                        # autre tableau et fichier illisible ignorés
    make_si_csv(dl / "export (1).csv", OLD + [si_row("NOUVEAU", "Aya", "ZZ100003")])
    assert _find(db)["name"] == "liste.xlsx"                        # téléchargement peut-être en cours
    _age(dl / "export (1).csv", -25)
    assert _find(db)["name"] == "export (1).csv"                    # le plus récent


def test_extrait_deja_importe_ecarte_ou_trop_ancien(unlocked, tmp_path, dl):
    from server.services import watch as W
    db = unlocked.db
    p = make_si_xlsx(dl / "extrait.xlsx", OLD)
    _age(p, -60)
    _import(db, p)
    assert _find(db) is None                                        # téléchargé avant le dernier import
    _back(db)
    assert _find(db) is None                                        # même contenu
    q = make_si_xlsx(dl / "extrait2.xlsx", OLD + [si_row("NOUVEAU", "Aya")])
    _age(q, -40)
    r = W.scan(db)
    assert r["extract"]["name"] == "extrait2.xlsx" and W.pending(r) == 1
    W.ignore_zip(db, "extrait2.xlsx", os.path.getsize(q))
    assert W.scan(db)["extract"] is None
    W.save_settings(db, {"downloads": False})
    assert W.scan_extract(db, W.settings(db)) is None


def _manual(web, nom, prenom, **kw):
    r = web.post("/api/teachers", json={"nom": nom, "prenom": prenom, **kw})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_profils_a_la_main_sans_doublon_et_compte_rendu(unlocked, web, tmp_path, dl):
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "ancien.xlsx", OLD))
    _back(db)
    exact = _manual(web, "Fictif", "Jamal", cin="ZZ200001")
    near = _manual(web, "ELFICTIVE", "Nadia", cin="ZZ200002")
    other = _manual(web, "FICTAOUI", "Karim", cin="ZZ200003")
    p = make_si_xlsx(dl / "bdd.xlsx", [OLD[0], si_row("FICTIF", "JAMAL"), si_row("EL FICTIVE", "Nadia", "ZZ200002"),
                                       si_row("FICTAOUIA", "Karim"), si_row("TOUTNEUF", "Aya", "ZZ300001")])
    _age(p, -30)
    info = web.post("/api/si-extract/prepare").json()
    assert info["ready"] is True and info["filename"] == "bdd.xlsx"
    pv = web.get(f"/api/si-imports/{info['id']}/preview").json()
    assert {r["nom"] for r in pv["reliés"]} == {"FICTIF", "EL FICTIVE"}            # nom identique, CIN identique
    assert [q["nom"] for q in pv["questions"]] == ["FICTAOUIA"]
    q = pv["questions"][0]
    assert q["candidates"][0]["id"] == other and q["candidates"][0]["cin"] == "•••0003"
    r = web.put(f"/api/si-imports/{info['id']}/decisions", json={"decisions": {str(q["row"]): other}})
    assert r.status_code == 200
    imp = web.post(f"/api/si-imports/{info['id']}/commit?read=true").json()
    assert imp["linked"] == 3 and imp["n_new"] == 1
    names = db.q("SELECT id, nom, origin FROM teacher WHERE status='actif' ORDER BY id")
    assert len(names) == 6 and all(t["origin"] is None for t in names)              # aucun doublon
    rep = web.get(f"/api/si-reports/{imp['id']}").json()
    assert rep["counts"]["nouveau"] == 1 and rep["counts"]["relié"] == 3 and rep["counts"]["absent"] == 1
    assert {r["teacher_id"] for r in rep["rows"] if r["kind"] == "relié"} == {exact, near, other}
    assert next(r for r in rep["rows"] if r["teacher_id"] == other)["profil"] == "FICTAOUI Karim"
    assert "ZZ200003" not in json.dumps(rep) and "ZZ300001" not in json.dumps(rep)
    assert web.post("/api/watch/check").json()["result"]["extract"] is None
    x = web.get(f"/api/si-reports/{imp['id']}/excel")
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_deux_personnes_ou_sans_reponse(unlocked, web, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", OLD))
    a = _manual(web, "FICTAOUI", "Karim")
    b = _manual(web, "ESSAIMI", "Laila")
    p = make_si_xlsx(tmp_path / "b.xlsx", OLD + [si_row("FICTAOUIA", "Karim"), si_row("ESSAIMY", "Laila")])
    with open(p, "rb") as fh:
        iid = S.create_draft(db, "b.xlsx", fh.read())
    qs = {q["nom"]: q for q in S.preview(db, iid)["questions"]}
    assert set(qs) == {"FICTAOUIA", "ESSAIMY"}
    with pytest.raises(S.ImportErrorFR):
        S.set_decisions(db, iid, {qs["FICTAOUIA"]["row"]: a, qs["ESSAIMY"]["row"]: a})
    with pytest.raises(S.ImportErrorFR):
        S.set_decisions(db, iid, {qs["FICTAOUIA"]["row"]: 99999})
    S.set_decisions(db, iid, {qs["FICTAOUIA"]["row"]: 0})
    S.commit(db, iid)
    d = db.q("SELECT teacher_a, teacher_b, reason FROM duplicate_candidate")
    assert [(x["teacher_a"], x["reason"]) for x in d] == [(b, "nom très proche")] and d[0]["teacher_b"]     # à confirmer
    assert db.val("SELECT count(*) FROM teacher WHERE status='actif'") == 6


def test_profil_a_la_main_proche_d_un_enseignant_deja_connu(unlocked, web, tmp_path):
    db = unlocked.db
    p = make_si_xlsx(tmp_path / "a.xlsx", OLD)
    _import(db, p)
    m = _manual(web, "EXEMPLLE", "Salma")
    for _ in range(2):                                              # signalé une seule fois
        _import(db, p)
    d = db.q("SELECT * FROM duplicate_candidate")
    assert len(d) == 1 and d[0]["teacher_a"] == m and d[0]["teacher_b"] and "à la main" in d[0]["reason"]


def test_noms_differents_ou_papiers_differents_pas_de_question(unlocked, web, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", OLD))
    _manual(web, "FICTAOUI", "Karim", cin="ZZ400001")
    _manual(web, "DUPONTEL", "Omar")
    p = make_si_xlsx(tmp_path / "b.xlsx", OLD + [si_row("FICTAOUIA", "Karim", "ZZ400009"), si_row("TOUTAUTRE", "Omar")])
    with open(p, "rb") as fh:
        assert S.preview(db, S.create_draft(db, "b.xlsx", fh.read()))["questions"] == []


def test_fichiers_deja_recus_rattaches(unlocked, web, tmp_path, dl):
    """Pièces importées avant que leur enseignant n'existe : rattachées par l'import, comptées dans le compte rendu."""
    st = unlocked
    db = st.db
    _setup(st, tmp_path)
    tid = db.val("SELECT teacher_id FROM document_link WHERE active=1 AND kind='auto' LIMIT 1")
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    from server.services import bundles as B
    rows = [json.loads(r["raw_json"]) for r in db.q("SELECT raw_json FROM si_record WHERE import_id=(SELECT max(import_id) FROM si_record)")]
    with db.tx() as c:                                              # comme si le SI ne le connaissait pas encore
        c.execute("DELETE FROM document_link WHERE teacher_id=?", (tid,))
        c.execute("DELETE FROM si_record WHERE teacher_id=?", (tid,))
        c.execute("DELETE FROM teacher WHERE id=?", (tid,))
        c.execute("DELETE FROM si_change WHERE teacher_id=?", (tid,))
    B.rematch(db)
    _back(db)
    p = make_si_xlsx(dl / "bdd.xlsx", rows)
    _age(p, -30)
    info = web.post("/api/si-extract/prepare").json()
    imp = web.post(f"/api/si-imports/{info['id']}/commit").json()
    new = db.one("SELECT id FROM teacher WHERE name_key=? AND status='actif'", (t["name_key"],))["id"]
    rep = web.get(f"/api/si-reports/{imp['id']}").json()
    row = next(r for r in rep["rows"] if r["teacher_id"] == new)
    assert row["kind"] == "nouveau" and row["files"] >= 1 and rep["n_files"] >= 1 and row["pieces"] == row["files"]


def test_extrait_incomplet_signale(unlocked, tmp_path):
    from server.services import si_import as S
    db = unlocked.db
    mots = ["ALPHA", "BRAVO", "CHARLIE", "DELTA", "ECHO", "FOXTROT", "GOLF", "HOTEL", "INDIA", "JULIETT", "KILO", "LIMA", "MIKE"]
    rows = [si_row(m, "Test", f"ZZ5000{i:02d}") for i, m in enumerate(mots)]
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", rows))
    with open(make_si_xlsx(tmp_path / "b.xlsx", rows[:2]), "rb") as fh:
        assert S.preview(db, S.create_draft(db, "b.xlsx", fh.read()))["alerte_absents"] is True


def test_anciens_sortis_remis_actifs_et_annulable(unlocked, web, tmp_path):
    """3.34.1 (D-149) : aucun import ne fait sortir un profil ; ceux d'avant la règle redeviennent actifs d'un clic."""
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", OLD))
    _import(db, make_si_xlsx(tmp_path / "b.xlsx", OLD[:1]))
    assert db.val("SELECT count(*) FROM teacher WHERE status='actif'") == 2 and web.get("/api/si-exited").json() == []
    with db.tx() as c:                                              # état laissé par une version antérieure
        c.execute("UPDATE teacher SET status='sorti', exited_import_id=2 WHERE nom='EXEMPLE'")
    out = web.get("/api/si-exited").json()
    assert [t["nom"] for t in out] == ["EXEMPLE"]
    assert web.post("/api/si-exited/reactivate", json={"ids": [out[0]["id"]]}).json()["n"] == 1
    assert db.val("SELECT status FROM teacher WHERE nom='EXEMPLE'") == "actif"
    op = web.get("/api/operations").json()["rows"][0]
    assert op["kind"] == "reactivation" and op["reversible"]
    assert web.post(f"/api/operations/{op['id']}/undo", json={"ids": [op["id"]]}).status_code == 200
    assert db.val("SELECT status FROM teacher WHERE nom='EXEMPLE'") == "sorti"


def test_meme_nom_numero_corrige_question_avant_import(unlocked, tmp_path):
    """3.34.2 (D-150) : CIN corrigée dans le SI → question posée ; « même personne » garde une seule fiche."""
    from server.services import si_import as S
    db = unlocked.db
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", OLD))
    tid = db.val("SELECT id FROM teacher WHERE nom='EXEMPLE'")
    with open(make_si_xlsx(tmp_path / "b.xlsx", [OLD[0], si_row("EXEMPLE", "Salma", "ZZ100020")]), "rb") as fh:
        iid = S.create_draft(db, "b.xlsx", fh.read())
    q = S.preview(db, iid)["questions"]
    assert len(q) == 1 and q[0]["candidates"][0]["id"] == tid
    assert q[0]["candidates"][0]["differs"] == ["CIN différente (•••0002 → •••0020), à 1 ou 2 caractères près"]
    S.set_decisions(db, iid, {q[0]["row"]: tid})
    S.commit(db, iid)
    assert db.val("SELECT count(*) FROM teacher WHERE status='actif'") == 2
    assert db.val("SELECT cin_si FROM teacher WHERE id=?", (tid,)) == "ZZ100020"
    assert not db.q("SELECT 1 FROM duplicate_candidate") and not db.q("SELECT 1 FROM si_change WHERE kind IN ('absent','nouveau')"
                                                                       " AND import_id=?", (iid,))


def test_nouveau_et_absent_reunis_apres_coup(unlocked, web, tmp_path):
    db = unlocked.db
    a = OLD + [si_row("TESTEUR", "Karim", "ZZ100003")]
    _import(db, make_si_xlsx(tmp_path / "a.xlsx", a))
    old = {r["nom"]: r["id"] for r in db.q("SELECT id, nom FROM teacher")}
    imp = _import(db, make_si_xlsx(tmp_path / "b.xlsx", [OLD[0], si_row("EXEMPLE", "Salma", "ZZ900002"),
                                                         si_row("TESTEUR", "Karim", "ZZ900003")]))
    rep = web.get(f"/api/si-reports/{imp['id']}").json()
    assert rep["n_twins"] == 2 and rep["counts"]["nouveau"] == rep["counts"]["absent"] == 2
    assert "ZZ900002" not in json.dumps(rep) and "ZZ100002" not in json.dumps(rep)
    ids = [r["twin"]["duplicate_id"] for r in rep["rows"] if r["twin"] and r["kind"] == "nouveau"]
    r = web.post("/api/duplicates/decide", json={"ids": ids, "state": "même personne"}).json()
    assert r["merged"] == 2
    assert db.val("SELECT count(*) FROM teacher WHERE status='actif'") == 3
    assert db.val("SELECT status FROM teacher WHERE id=?", (old["EXEMPLE"],)) == "fusionné"      # fiche du dernier extrait gardée
    rep = web.get(f"/api/si-reports/{imp['id']}").json()
    assert rep["n_twins"] == 0 and rep["counts"]["relié"] == 2 and rep["counts"]["absent"] == 0
    op = web.get("/api/operations").json()["rows"][0]
    assert op["label"].startswith("2 fusion(s)") and op["reversible"]
    assert web.post(f"/api/operations/{op['id']}/undo", json={"ids": [op["id"]]}).status_code == 200
    assert db.val("SELECT count(*) FROM teacher WHERE status='actif'") == 5
    assert web.post("/api/duplicates/decide", json={"ids": ids[:1], "state": "personnes différentes"}).json()["n"] == 1
    assert web.get(f"/api/si-reports/{imp['id']}").json()["n_twins"] == 1
