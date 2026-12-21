"""Échéances et rappels de l'Accueil (3.26, D-135). Données fictives uniquement."""
import datetime as dt

import pytest

from .conftest import login_client

TODAY = dt.date(2026, 12, 21)


@pytest.fixture
def app(client):
    hd = login_client(client)
    from server.state import get_state
    return client, hd, get_state().db


def test_calendrier_reste_rouge_jusqua_fait_ou_report(app):
    from server.services import deadlines as DL
    client, hd, db = app
    for title, date in (("Dépôt des dossiers (fictif)", "2026-12-18"), ("Commission (fictive)", "2026-12-26"),
                        ("État de paiement S2 (fictif)", "2027-03-15")):
        r = client.post("/api/echeances", json={"title": title, "date": date}, headers=hd)
        assert r.status_code == 200, r.text
    rem = {x["title"]: x for x in DL.reminders(db, [], today=TODAY, has_data=False)}
    assert rem["Dépôt des dossiers (fictif)"]["level"] == "ko"                       # dépassée : en rouge
    assert rem["Dépôt des dossiers (fictif)"]["when"] == "dépassée depuis 3 jours"
    assert rem["Commission (fictive)"]["level"] == "av" and rem["Commission (fictive)"]["when"] == "dans 5 jours"
    assert "État de paiement S2 (fictif)" not in rem                                 # trop loin (7 jours par défaut)
    assert list(rem)[0] == "Dépôt des dossiers (fictif)"                            # les dépassées d'abord
    late = rem["Dépôt des dossiers (fictif)"]["id"]
    # reportée : nouvelle date, tracée au journal (et annulable)
    r = client.put(f"/api/echeances/{late}", json={"date": "2026-12-30"}, headers=hd)
    assert r.status_code == 200 and r.json()["date"] == "2026-12-30"
    op = client.get("/api/operations").json()["rows"][0]
    assert "reportée" in op["label"] and "18/12/2026 → 30/12/2026" in op["label"]
    rem = {x["title"]: x for x in DL.reminders(db, [], today=TODAY, has_data=False)}
    assert "Dépôt des dossiers (fictif)" not in rem
    assert client.post(f"/api/operations/{op['id']}/undo", json={"ids": [op["id"]]}, headers=hd).status_code == 200
    assert next(e for e in DL.calendar(db) if e["id"] == late)["date"] == "2026-12-18"
    # faite : disparaît des rappels
    client.post(f"/api/echeances/{late}/fait", json={"done": True}, headers=hd)
    assert "Dépôt des dossiers (fictif)" not in {x["title"] for x in DL.reminders(db, [], today=TODAY, has_data=False)}
    # délai propre à une échéance
    s2 = next(e for e in DL.calendar(db) if e["title"].startswith("État"))
    client.put(f"/api/echeances/{s2['id']}", json={"lead": 90}, headers=hd)
    assert "État de paiement S2 (fictif)" in {x["title"] for x in DL.reminders(db, [], today=TODAY, has_data=False)}
    assert client.delete(f"/api/echeances/{s2['id']}", headers=hd).status_code == 200
    assert len(DL.calendar(db)) == 2


def test_validation_des_saisies(app):
    from server.services import deadlines as DL
    _client, _hd, db = app
    with pytest.raises(ValueError):
        DL.add(db, {"title": "  ", "date": "2026-12-30"})
    with pytest.raises(ValueError):
        DL.add(db, {"title": "Fictif", "date": "30/12/2026"})
    with pytest.raises(ValueError):
        DL.save_settings(db, {"lead": 91})
    with pytest.raises(ValueError):
        DL.save_settings(db, {"backup_days": 0})
    assert DL.save_settings(db, {"lead": 3, "backup_days": 14}) == {"lead": 3, "backup_days": 14}


def test_relances_groupees_par_echeance(app):
    from server.services import deadlines as DL
    _client, _hd, db = app
    items = [{"stage": "attente", "due_iso": "2026-12-24", "nom": "FICTIF", "prenom": "Un"},
             {"stage": "attente", "due_iso": "2026-12-24", "nom": "FICTIF", "prenom": "Deux"},
             {"stage": "retard", "due_iso": "2026-12-15", "nom": "FICTIF", "prenom": "Trois"},
             {"stage": "attente", "due_iso": "2027-01-20", "nom": "FICTIF", "prenom": "Loin"},
             {"stage": "reponse", "due_iso": "2026-12-22", "nom": "FICTIF", "prenom": "Répondu"}]
    rem = DL.reminders(db, items, today=TODAY, has_data=False)
    assert [(x["title"], x["level"], x["date"]) for x in rem] == [
        ("Échéance de 1 relance(s)", "ko", "2026-12-15"), ("Échéance de 2 relance(s)", "av", "2026-12-24")]
    assert rem[1]["detail"] == "FICTIF Un, FICTIF Deux" and rem[0]["href"] == "#/relances?vue=suivante"


def test_sauvegarde_externe(app):
    from server.services import deadlines as DL
    client, hd, db = app
    rem = DL.reminders(db, [], today=TODAY)
    assert rem[0]["kind"] == "sauvegarde" and rem[0]["level"] == "ko" and rem[0]["when"] == "à faire"
    db.set_setting("last_full_export", {"at": "2026-11-28T10:00:00+00:00"})       # +30 j = 28/12 : dans 7 jours
    x = DL.reminders(db, [], today=TODAY)[0]
    assert x["level"] == "av" and x["date"] == "2026-12-28" and x["when"] == "dans 7 jours"
    assert DL.reminders(db, [], today=dt.date(2026, 12, 29))[0]["level"] == "ko"
    r = client.post("/api/echeances/sauvegarde-copiee", headers=hd)                # « Copiée hors du PC »
    assert r.status_code == 200 and r.json()["last"][:10] == dt.date.today().isoformat()
    assert not [x for x in DL.reminders(db, [], today=dt.date.today()) if x["kind"] == "sauvegarde"]
    # une sauvegarde complète exportée remet aussi le compteur à zéro
    db.set_setting("external_copy", None)
    db.set_setting("last_full_export", None)
    r = client.post("/api/backups/export", json={"with_pieces": False}, headers=hd)
    assert r.status_code == 200
    assert DL.backup_state(db)["last"][:10] == dt.date.today().isoformat()


def test_accueil_et_pastille(app):
    client, hd, db = app
    client.post("/api/echeances", json={"title": "Commission (fictive)", "date": dt.date.today().isoformat()},
                headers=hd)
    home = client.get("/api/home").json()
    assert [x["title"] for x in home["echeances"]] == ["Commission (fictive)"]   # sans données : pas de sauvegarde
    assert home["echeances"][0]["when"] == "aujourd'hui"
    assert client.get("/api/echeances/rappels").json() == {"n": 1, "ko": 0}
    lst = client.get("/api/echeances").json()
    assert lst["settings"] == {"lead": 7, "backup_days": 30} and len(lst["items"]) == 1
