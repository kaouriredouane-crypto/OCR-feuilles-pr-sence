"""Phase 4 : référentiels modifiables (grades, banques, mots-clés, indices de nom, seuil), historisés et réversibles.

Les règles du moteur ne changent pas : seules leurs données sont remplacées. La table des grades réelle n'est jamais
affichée par les tests (comptages seulement) ; les libellés ajoutés sont fictifs.
"""
import pytest

from .conftest import login_client


def test_grades_ajout_regle_inconnue_et_retour(unlocked):
    from server.services import overrides as OV
    from server.services import referentials as RF
    db = unlocked.db
    orig = RF.current(db, "grades")
    n = len(orig)
    assert n > 10 and RF.current_version(db, "grades") == 0
    rows = orig + [{"fr": "Grade fictif sans règle", "ar": ""}]
    v = RF.save(db, "grades", rows, "essai")
    assert v == 1 and len(RF.current(db, "grades")) == n + 1
    t = RF.grade_table(db)
    assert "Grade fictif sans règle" in [r[0] for r in t.rows]
    assert RF.grade_rule("Grade fictif sans règle") is None
    res = t.check("Grade fictif sans règle", [])
    assert res["verdict"] == "Non justifié (règle inconnue : contrôle manuel)"
    assert "Non conforme → proposé : Grade fictif sans règle" in OV.grade_choices()
    # contrôles de saisie
    with pytest.raises(ValueError, match="double"):
        RF.save(db, "grades", rows + [{"fr": "grade fictif sans règle"}])
    with pytest.raises(ValueError, match="vide"):
        RF.save(db, "grades", [])
    with pytest.raises(ValueError, match="Aucune modification"):
        RF.save(db, "grades", rows)
    # historique + retour aux valeurs d'origine (nouvelle version, rien n'est effacé)
    h = RF.history(db, "grades")
    assert [x["version"] for x in h] == [1, 0] and h[0]["current"]
    v2 = RF.restore(db, "grades", 0)
    assert v2 == 2 and len(RF.current(db, "grades")) == n
    assert "Grade fictif sans règle" not in [r[0] for r in RF.grade_table(db).rows]
    v3 = RF.restore(db, "grades", h[0]["id"])
    assert v3 == 3 and len(RF.current(db, "grades")) == n + 1


def test_banques_mots_cles_seuil_appliques_au_moteur(unlocked):
    from ocr_dossiers import config as C
    from ocr_dossiers import extract as E
    from ocr_dossiers import rib as RIBM
    from server.services import referentials as RF
    db = unlocked.db
    banks = RF.current(db, "banks") + [{"code": "999", "name": "Banque fictive"}]
    RF.save(db, "banks", banks)
    assert C.BANK_CODES["999"] == "Banque fictive"
    with pytest.raises(ValueError, match="3 chiffres"):
        RF.save(db, "banks", banks + [{"code": "12", "name": "X"}])
    # mot-clé saisi en clair → motif normalisé ; classement d'un texte fictif
    pat = RF.keyword_pattern("Attestation de présence (fictive)")
    assert pat == r"attestation de presence \(fictive\)"
    kw = RF.current(db, "keywords")
    assert E.classify("attestation de presence (fictive) a l'universite", "")[0] == "AUTRE"
    kw["ATT_TRAVAIL"].append([pat, 6])
    RF.save(db, "keywords", kw)
    assert E.classify("attestation de presence (fictive) a l'universite", "")[0] == "ATT_TRAVAIL"
    with pytest.raises(ValueError, match="Poids"):
        RF.save(db, "keywords", dict(kw, CV=[["curriculum", 50]]))
    with pytest.raises(ValueError, match="invalide"):
        RF.save(db, "keywords", dict(kw, CV=[["(curriculum", 5]]))
    hints = RF.current(db, "filename_hints")
    hints["RIB"].append("Relevé-Bancaire")
    RF.save(db, "filename_hints", hints)
    assert "relevebancaire" in C.FILENAME_HINTS["RIB"]
    RF.save(db, "thresholds", {"score_threshold": 70})
    assert C.SCORE_THRESHOLD == 70
    with pytest.raises(ValueError):
        RF.save(db, "thresholds", {"score_threshold": 0})
    assert RIBM.bank is not None
    # au redémarrage (nouveau déverrouillage) : les versions courantes sont réappliquées
    RF.reset_engine()
    assert "999" not in C.BANK_CODES and C.SCORE_THRESHOLD == 80
    RF.apply(db)
    assert C.BANK_CODES["999"] == "Banque fictive" and C.SCORE_THRESHOLD == 70


def test_moteur_remis_a_l_origine_entre_les_tests():
    from ocr_dossiers import config as C
    assert "999" not in C.BANK_CODES and C.SCORE_THRESHOLD == 80


def test_api_referentiels(client):
    hd = login_client(client)
    ov = client.get("/api/referentials").json()
    assert {o["kind"] for o in ov} == {"grades", "banks", "keywords", "filename_hints", "thresholds"}
    g = client.get("/api/referentials/grades").json()
    assert len(g["rules"]) == len(g["content"]) and g["history"][-1]["version"] == 0
    assert client.get("/api/referentials/inconnu").status_code == 400
    r = client.put("/api/referentials/thresholds", json={"content": {"score_threshold": 75}, "comment": "essai"}, headers=hd)
    assert r.status_code == 200 and r.json()["content"]["score_threshold"] == 75
    hist = r.json()["history"]
    r = client.post("/api/referentials/thresholds/restore", json={"version_id": 0}, headers=hd)
    assert r.json()["content"]["score_threshold"] == 80 and r.json()["version"] == 2
    assert client.post("/api/referentials/keywords/pattern", json={"text": "Évaluation"}, headers=hd).json()["pattern"] == "evaluation"
    t = client.post("/api/referentials/keywords/test", json={"text": "RELEVE D'IDENTITE BANCAIRE code banque", "filename": ""},
                    headers=hd).json()
    assert t["type"] == "RIB" and t["label"] == "RIB"
    log = [e["action"] for e in client.get("/api/audit").json()["rows"]]
    assert "référentiel modifié" in log and "référentiel restauré" in log
    assert hist[0]["comment"] == "essai"


def test_apparence_port_et_code_de_secours(client, data_dir):
    import base64
    import json
    import os

    import fitz
    hd = login_client(client)
    assert client.get("/api/appearance").json()["theme"] == "clair"
    r = client.put("/api/appearance", json={"primary": "#ffff66"}, headers=hd)
    assert r.status_code == 400 and "trop claire" in r.json()["detail"]
    assert client.put("/api/appearance", json={"theme": "rose"}, headers=hd).status_code == 400
    assert client.put("/api/appearance", json={"logo": "data:image/svg+xml;base64,PHN2Zy8+"}, headers=hd).status_code == 400
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 20, 10), False)
    png = "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode()
    r = client.put("/api/appearance", json={"primary": "#2E7D32", "theme": "sombre", "title": "  Faculté   fictive ", "logo": png},
                   headers=hd)
    a = r.json()
    assert a["primary"] == "#2e7d32" and a["theme"] == "sombre" and a["title"] == "Faculté fictive" and a["logo"] == png
    assert client.put("/api/appearance", json={"logo": ""}, headers=hd).json()["logo"] is None
    # port local : fichier de préférences non chiffré (lu avant la connexion), sans donnée personnelle
    assert client.put("/api/local-port", json={"port": 80}, headers=hd).status_code == 400
    assert client.put("/api/local-port", json={"port": 8742}, headers=hd).status_code == 400   # port du partage
    assert client.put("/api/local-port", json={"port": 9123}, headers=hd).json()["configured"] == 9123
    with open(os.path.join(str(data_dir), "preferences.json"), encoding="utf-8") as fh:
        assert json.load(fh) == {"port": 9123}
    from server.prefs import local_port
    assert local_port() == 9123
    # nouveau code de secours : mot de passe exigé ; l'ancien code ne fonctionne plus, le nouveau oui
    assert client.post("/api/auth/recovery-code", json={"password": "faux mot de passe"}, headers=hd).status_code == 401
    code = client.post("/api/auth/recovery-code", json={"password": "mot de passe fictif 123"}, headers=hd).json()["recovery_code"]
    from server.state import get_state
    ks = get_state().keystore
    assert ks.unlock_any("admin", code)


def test_themes_au_choix(client, data_dir):
    """Thèmes au choix (D-109) : Majorelle par défaut, Merzouga et Tadelakt, couleur du thème sauf choix explicite."""
    hd = login_client(client)
    a = client.get("/api/appearance").json()
    assert a["skin"] == "majorelle" and a["primary_custom"] is False
    assert client.put("/api/appearance", json={"skin": "rose"}, headers=hd).status_code == 400
    for skin in ("merzouga", "tadelakt", "majorelle"):
        r = client.put("/api/appearance", json={"skin": skin, "theme": "sombre"}, headers=hd)
        assert r.status_code == 200 and r.json()["skin"] == skin and r.json()["theme"] == "sombre"
        assert client.get("/api/appearance").json()["skin"] == skin
    # couleur choisie : gardée et signalée comme personnelle ; décochée : le thème reprend la main, la couleur reste mémorisée
    r = client.put("/api/appearance", json={"primary": "#2E7D32", "primary_custom": True}, headers=hd).json()
    assert r["primary"] == "#2e7d32" and r["primary_custom"] is True
    r = client.put("/api/appearance", json={"primary_custom": False}, headers=hd).json()
    assert r["primary_custom"] is False and r["primary"] == "#2e7d32"


def test_themes_reprise_ancienne_apparence(client, data_dir):
    """Une apparence enregistrée avant les thèmes : couleur d'origine → couleur du thème ; autre couleur → conservée."""
    from server.state import get_state
    hd = login_client(client)
    db = get_state().db
    db.set_setting("appearance", {"primary": "#1f4e79", "theme": "clair", "logo": None, "title": "", "background": "image"})
    a = client.get("/api/appearance").json()
    assert a["skin"] == "majorelle" and a["primary_custom"] is False
    db.set_setting("appearance", {"primary": "#6a1b9a", "theme": "sombre", "logo": None, "title": "", "background": "uni"})
    a = client.get("/api/appearance").json()
    assert a["primary_custom"] is True and a["primary"] == "#6a1b9a" and a["theme"] == "sombre"
    assert client.put("/api/appearance", json={"skin": "tadelakt"}, headers=hd).json()["primary_custom"] is True
