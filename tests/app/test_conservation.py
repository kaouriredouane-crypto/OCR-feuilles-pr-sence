"""Durées de conservation et effacement contrôlé (3.27, D-136). Données fictives uniquement."""
import datetime as dt
import json
import os

import pytest

from .conftest import CONTRATS, login_client, make_si_xlsx, make_zip, si_row
from .test_relances import _result

LATER = dt.date(2040, 1, 15)          # bien après l'échéance (10 ans) des dossiers fictifs
RIB_A = "007450000012345678901285"    # clé valide (fictif)
RIB_B = "007450000012345678909918"


@pytest.fixture
def base(client, tmp_path):
    """A (FICTIF Youssef) et C (EXEMPLE Salma) sortent de l'extrait SI ; B (TESTEUR Karim) y reste."""
    from server.services import bundles as B
    from server.services import si_import as S
    from server.state import get_state
    hd = login_client(client)
    st = get_state()
    db = st.db
    rows = [si_row("FICTIF", "Youssef", "ZZ900001", grade="Docteur", **{"RIB": RIB_A, "Date de naissance": "01/02/1980"}),
            si_row("TESTEUR", "Karim", "ZZ900002", grade="Docteur", **{"RIB": RIB_B}),
            si_row("EXEMPLE", "Salma", "ZZ900003", grade="Docteur")]
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    z = make_zip(tmp_path / "p.zip", {
        "FICTIF Youssef/Contrat_FICTIF_Youssef_both.pdf": os.path.join(CONTRATS, "Contrat_FICTIF_Youssef_both.pdf"),
        "Contrat_TESTEUR_Karim_none.pdf": os.path.join(CONTRATS, "Contrat_TESTEUR_Karim_none.pdf"),
        "Contrat_EXEMPLE_Salma_inst.pdf": os.path.join(CONTRATS, "Contrat_EXEMPLE_Salma_inst.pdf")})
    _bid, th = B.start_import(st, z)
    th.join(120)
    ids = {r["prenom"]: r["id"] for r in db.q("SELECT id, prenom FROM teacher")}
    _result(db, ids["Youssef"], ["Contrat : signé (Contrat_FICTIF_Youssef_both.pdf p.2)"], cin="ZZ900001", rib=RIB_A,
            total_h="40", annee="2026-2027")
    _result(db, ids["Karim"], [], cin="ZZ900002", rib=RIB_B, total_h="30")
    _result(db, ids["Salma"], [], cin="ZZ900003", rib="007450000012345678900000")
    r = client.post(f"/api/teachers/{ids['Youssef']}/overrides", json={"field": "rib", "value": RIB_A,
                                                                         "comment": "relu sur la pièce"}, headers=hd)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/teachers/{ids['Youssef']}/validation", json={"comment": "dossier complet"}, headers=hd)
    assert r.status_code == 200, r.text
    # deuxième extrait SI : seul B reste → A et C en sont absents (restés actifs, D-149)
    with open(make_si_xlsx(tmp_path / "si2.xlsx", rows[1:2]), "rb") as fh:
        S.commit(db, S.create_draft(db, "si2.xlsx", fh.read()))
    return client, hd, st, ids


def _dump(db):
    out = []
    for t in [r["name"] for r in db.q("SELECT name FROM sqlite_master WHERE type='table'")]:
        for r in db.q(f"SELECT * FROM {t}"):
            out.append(json.dumps(r, ensure_ascii=False, default=str))
    return "\n".join(out)


def test_proposition_exclusion_et_effacement(base):
    from server import paths
    from server.services import bundles as B
    from server.services import deadlines as DL
    from server.services import operations as OPS
    from server.services import retention as RT
    client, hd, st, ids = base
    db = st.db
    a, b, c = ids["Youssef"], ids["Karim"], ids["Salma"]
    assert RT.due(db)["total"] == 0                               # rien avant 10 ans
    d = RT.due(db, LATER)
    got = {x["teacher_id"]: x for x in d["items"]}
    assert set(got) == {a, c}                                    # B est encore dans l'extrait SI : jamais proposé
    assert got[a]["source"] == "extrait SI" and got[a]["pieces"] == 1
    # rappel sur l'Accueil
    assert any(x["kind"] == "conservation" for x in DL.reminders(db, [], today=LATER))
    # exclusion : motif obligatoire
    with pytest.raises(ValueError, match="motif"):
        RT.set_exclusion(db, c, "  ")
    RT.set_exclusion(db, c, "contentieux en cours (fictif)")
    assert RT.due(db, LATER)["a_effacer"] == 1 and RT.due(db, LATER)["exclus"] == 1
    with pytest.raises(ValueError, match="EFFACER"):
        RT.erase(st, "effacer", LATER)
    piece = db.one("SELECT d.* FROM document d JOIN document_link l ON l.document_id=d.id WHERE l.teacher_id=?", (a,))
    piece_file = os.path.join(paths.data_dir(), piece["piece_path"])
    assert os.path.exists(piece_file)
    from server.services import ocr_queue as Q
    from server.services import textsearch as TS
    Q.cache_put(st, piece["cache_key"], [{"page": 1, "text": "motfictifunique FICTIF Youssef"}])
    TS.get(st).sync()
    assert TS.search(st, "motfictifunique")["total"] == 1
    rec = RT.erase(st, "EFFACER", LATER)
    assert not TS.get(st).rows("SELECT 1 FROM vocab WHERE term='motfictifunique'")      # 3.30 : effacé de l'index
    code = RT.code_of(a)
    assert rec["dossiers"] == 1 and rec["codes"] == [code] and rec["pieces"] == 1
    # plus aucune trace nominative de A, nulle part dans la base
    dump = _dump(db)
    for secret in ("Youssef", "ZZ900001", RIB_A, "1980", "youssef@exemple.invalid", "Contrat_FICTIF_Youssef"):
        assert secret.lower() not in dump.lower(), secret
    t = db.one("SELECT * FROM teacher WHERE id=?", (a,))
    assert t["nom"] == code and t["prenom"] == "" and t["cin_si"] is None and t["grade_si"] == "Docteur"
    res = json.loads(db.val("SELECT values_json FROM result WHERE teacher_id=? AND is_current=1", (a,)))
    assert res["total_h"] == "40" and res["rib"] == RT.ERASED            # heures gardées, RIB effacé
    assert not os.path.exists(piece_file)
    gone = db.one("SELECT * FROM document WHERE id=?", (piece["id"],))
    with pytest.raises(ValueError, match="effacée"):
        B.read_piece(st, gone)
    # B et C (exclu) intacts
    assert db.one("SELECT prenom FROM teacher WHERE id=?", (b,))["prenom"] == "Karim"
    assert db.one("SELECT prenom FROM teacher WHERE id=?", (c,))["prenom"] == "Salma"
    assert RIB_B in dump and "ZZ900003" in dump
    # journal : opérations de A non annulables, libellés anonymisés
    ops = [o for o in db.q("SELECT * FROM operation") if code in o["label"]]
    assert ops and all(not o["reversible"] for o in ops)
    with pytest.raises(ValueError, match="ne peut pas être annulée"):
        OPS.plan(db, ops[0]["id"])
    assert db.one("SELECT * FROM operation WHERE kind='effacement'")["reversible"] == 0
    # plus rien à effacer (C exclu) ; copie de sécurité présente puis détruite après 30 jours
    assert RT.due(db, LATER)["a_effacer"] == 0
    copie = os.path.join(RT.safety_dir(db), rec["copie"])
    assert os.path.isfile(copie)
    assert RT.purge_safety_copies(db, LATER + dt.timedelta(days=29)) == []
    assert RT.purge_safety_copies(db, LATER + dt.timedelta(days=30)) == [rec["copie"]]
    assert not os.path.exists(copie) and RT.runs(db)[0]["copie_detruite"]
    # procès-verbal PDF sans donnée personnelle
    r = client.post(f"/api/conservation/pv/{rec['numero']}", headers=hd)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    import fitz
    text = "".join(p.get_text() for p in fitz.open(stream=r.content, filetype="pdf"))
    assert rec["numero"] in text and code in text and "Salma" not in text and "Youssef" not in text
    assert "loi n° 09-08" in text and "sauvegardes automatiques" in text.lower()


def test_copie_de_securite_restaurable(base):
    """La copie d'avant effacement est une sauvegarde complète : elle contient la base et les pièces effacées."""
    import zipfile

    from server.services import retention as RT
    _client, _hd, st, ids = base
    rec = RT.erase(st, "EFFACER", LATER)
    with zipfile.ZipFile(os.path.join(RT.safety_dir(st.db), rec["copie"])) as z:
        names = z.namelist()
        man = json.loads(z.read("manifest.json"))
    assert "data/app.db" in names and man["with_pieces"] is True
    assert sum(1 for n in names if n.startswith("pieces/")) == 2       # A et C (C non exclu ici)


def test_archives_annee_supprimees_apres_duree(base):
    from server.services import retention as RT
    from server.services import year_close as YC
    _client, _hd, st, ids = base
    db = st.db
    db.set_setting("annee_courante", "2026-2027")
    YC.close(st, "2026-2027")
    f = os.path.join(YC.archive_dir(db), "Archive_annee_2026-2027.cdsave")
    assert os.path.isfile(f)
    RT.save_settings(db, {"archive_years": 20, "pieces_years": 30})
    assert RT.due(db, LATER)["archives"] == [] and RT.due(db, LATER)["items"] == []
    RT.save_settings(db, {"archive_years": 10})
    assert [x["annee"] for x in RT.due(db, LATER)["archives"]] == ["2026-2027"]
    rec = RT.erase(st, "EFFACER", LATER)
    assert rec["archives"] == ["2026-2027"] and rec["dossiers"] == 0
    assert not os.path.exists(f) and not YC.archives(db)
    with pytest.raises(ValueError):
        RT.save_settings(db, {"archive_years": 0})


def test_archive_gardee_anonymisee_et_api(base):
    from server.services import retention as RT
    from server.services import year_close as YC
    client, hd, st, ids = base
    db = st.db
    db.set_setting("annee_courante", "2026-2027")
    YC.close(st, "2026-2027")
    RT.save_settings(db, {"archive_years": 50})                        # l'archive est gardée
    r = client.get("/api/conservation", headers=hd).json()
    assert r["a_effacer"] == 0                                          # échéance pas encore atteinte aujourd'hui
    assert client.put("/api/conservation/reglages", json={"pieces_years": 0}, headers=hd).status_code == 400
    assert client.post("/api/conservation/effacer", json={"confirmation": "EFFACER"}, headers=hd).status_code == 400
    RT.erase(st, "EFFACER", LATER)
    rows = YC.archive(db, "2026-2027")["rows"]
    a = next(x for x in rows if x["id"] == ids["Youssef"])
    assert a["nom"] == RT.code_of(ids["Youssef"]) and a["prenom"] == "" and a["rib"] == RT.ERASED
    assert next(x for x in rows if x["id"] == ids["Karim"])["prenom"] == "Karim"
    assert "Youssef" not in json.dumps(rows, ensure_ascii=False)
