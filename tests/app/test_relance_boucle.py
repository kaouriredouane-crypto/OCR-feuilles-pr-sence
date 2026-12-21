"""Boucle relance → réception → re-vérification (3.25, D-134). Données fictives uniquement."""
import datetime as dt

import pytest

from .test_relances import _result, deux  # noqa: F401  (fixture)

TODAY = dt.date(2026, 12, 21)


def _relance(db, tid, items, at, due):
    from server.db import dumps
    with db.tx() as c:
        c.execute("INSERT INTO relance(teacher_id, created_at, channel, langs, items_json, due_date) "
                  "VALUES (?,?, 'lettre', 'fr', ?, ?)", (tid, at, dumps(items), due))


def _piece(db, tid, name, at):
    """Pièce fictive reçue (fichier importé et rattaché) à la date donnée."""
    with db.tx() as c:
        c.execute("INSERT INTO document(rel_path, cache_key, sha256, size, ext, created_at) VALUES (?,?,?,?,?,?)",
                  (name, "ck-" + name, "sha-" + name, 10, ".pdf", at))
        did = c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
        c.execute("INSERT INTO document_link(document_id, teacher_id, kind, created_at) VALUES (?,?, 'manuel', ?)",
                  (did, tid, at))


def _read_at(db, tid, at):
    with db.tx() as c:
        c.execute("UPDATE result SET computed_at=? WHERE teacher_id=? AND is_current=1", (at, tid))


def _stage(db, tid):
    from server.services import relances as RL
    return {x["teacher_id"]: x for x in RL.to_do(db, today=TODAY)}.get(tid)


def test_reception_lecture_reponse_partielle_puis_complete(deux):  # noqa: F811
    from server.services import relances as RL
    db, ids = deux
    a = ids["Amina"]
    asked = ["cv", "diplome", "contrat_legal"]
    _relance(db, a, asked, "2026-12-01T09:00:00+00:00", "2026-12-30")
    _read_at(db, a, "2026-11-30 10:00:00")
    assert _stage(db, a)["stage"] == "attente" and _stage(db, a)["rang"] == 1
    assert a in RL.priority_ids(db) and ids["Omar"] not in RL.priority_ids(db)      # lu en premier
    # pièces reçues, pas encore lues
    _piece(db, a, "FICTIF_Amina_CV.pdf", "2026-12-05T10:00:00+00:00")
    x = _stage(db, a)
    assert x["stage"] == "a_lire" and x["received"] == 1
    # lues : CV et diplôme arrivés, contrat toujours non légalisé → réponse partielle, relance n° 2 proposée
    _result(db, a, [], contrat="Signé – NON légalisé", _contrat_etat="KO")
    x = _stage(db, a)
    assert x["stage"] == "partielle" and x["items"] == ["contrat_legal"]
    rows = [r for r in __import__("server.services.results", fromlist=["x"]).grid_rows(
        db, {"status": "tous", "segment": "tous", "with_si": False}) if r["id"] == a]
    assert RL.rank_info(db, rows)[a] == (2, "01/12/2026")
    # tout est arrivé → « Réponse reçue – à revoir » (rien n'est validé automatiquement)
    _result(db, a, [])
    x = _stage(db, a)
    assert x["stage"] == "reponse" and x["items"] == [] and x["state"] == "complète"
    assert not db.val("SELECT count(*) FROM validation WHERE teacher_id=?", (a,))
    # validé : le cycle est clos, le dossier quitte la liste ; la relance suivante repartirait du n° 1
    with db.tx() as c:
        c.execute("INSERT INTO validation(teacher_id, validated_at, active) VALUES (?, ?, 1)",
                  (a, "2026-12-10T10:00:00+00:00"))
    assert _stage(db, a) is None and a not in RL.priority_ids(db)


def test_relance_n2_lettre_et_courriel(deux):  # noqa: F811
    from server.services import relances as RL
    db, ids = deux
    t = dict(db.one("SELECT * FROM teacher WHERE id=?", (ids["Amina"],)), _rang=2, _premiere="01/12/2026")
    subject, body = RL.mail_text(db, t, ["contrat_legal"], ["fr", "ar", "en"], TODAY)
    assert "relance n° 2" in subject and "reminder no. 2" in subject and "تذكير رقم 2" in subject
    assert "Nous vous avons écrit le 01/12/2026" in body and "We wrote to you on 01/12/2026" in body
    assert "manquent encore" in body
    import fitz
    pdf = RL.letters_pdf(db, [(t, ["contrat_legal"])], ["fr"], TODAY)
    txt = " ".join(fitz.open(stream=pdf, filetype="pdf")[0].get_text().split())
    assert "(relance n° 2)" in txt and "01/12/2026" in txt
    first = dict(t, _rang=1)                                       # 1re relance : texte d'origine inchangé
    assert "relance n°" not in RL.mail_text(db, first, ["cv"], ["fr"], TODAY)[0]


def test_sans_reponse_apres_deux_relances_reglable(deux):  # noqa: F811
    from server.services import anomalies as AN
    from server.services import relances as RL
    db, ids = deux
    a = ids["Amina"]
    _relance(db, a, ["cv", "diplome", "contrat_legal"], "2026-11-01T09:00:00+00:00", "2026-11-09")
    assert _stage(db, a)["stage"] == "retard"                      # 1 relance, échéance dépassée : relance n° 2
    _relance(db, a, ["cv", "diplome", "contrat_legal"], "2026-11-20T09:00:00+00:00", "2026-11-28")
    x = _stage(db, a)
    assert x["stage"] == "sans_reponse" and x["rang"] == 2 and x["premiere"] == "01/11/2026"
    AN.sync_relances(db)  # date du jour réelle (postérieure à l'échéance fictive)
    op = db.q("SELECT * FROM anomaly WHERE type='relance_sans_reponse' AND state='ouverte'")
    assert [r["teacher_id"] for r in op] == [a] and "2 relance(s) depuis le 01/11/2026" in op[0]["message"]
    AN.compute(db, [a])                                            # le calcul par dossier ne la referme pas
    assert db.val("SELECT state FROM anomaly WHERE type='relance_sans_reponse'") == "ouverte"
    RL.save_settings(db, {"escalade": 3})                          # réglable : 3 relances
    assert _stage(db, a)["stage"] == "retard"
    AN.sync_relances(db)
    assert db.val("SELECT state FROM anomaly WHERE type='relance_sans_reponse'") == "résolue automatiquement"
    RL.save_settings(db, {"escalade": 0})                          # 0 : jamais
    assert _stage(db, a)["stage"] == "retard"
    with pytest.raises(ValueError):
        RL.save_settings(db, {"escalade": 11})


def test_api_liste_et_accueil(client, tmp_path):
    """L'API de la liste et l'Accueil donnent les files de la boucle (aucune donnée réelle)."""
    from server.services import si_import as S
    from server.state import get_state

    from .conftest import login_client, make_si_xlsx, si_row
    login_client(client)
    db = get_state().db
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Nour", "ZZ400009")]), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    tid = db.val("SELECT id FROM teacher")
    _result(db, tid, ["Pièces manquantes : CV"], cv="Non")
    _relance(db, tid, ["cv"], "2026-11-01T09:00:00+00:00", "2026-11-09")
    items = client.get("/api/relances").json()["items"]
    assert items[0]["stage"] == "retard" and items[0]["stage_label"] == "En retard"
    todo = {t["key"]: t["n"] for t in client.get("/api/home").json()["todo"]}
    assert todo["relance_suivante"] == 1 and todo["reponses_recues"] == 0
