"""Phase 2 : reprise du fichier Excel v1.8 (corrections à confirmer, validations), fusion des doublons, audit."""
import pytest

from .conftest import login_client, make_si_xlsx, si_row
from .test_fiche import _result, _si


def _v18(path, rows):
    """Fichier au format de travail v1.8 (titres réels, données fictives)."""
    from openpyxl import load_workbook
    from server.services.export_ocr import build_template
    build_template(str(path))
    wb = load_workbook(path)
    ws = wb.active
    hdr = {c.value: c.column for c in ws[2] if c.value}
    extra = ["NOTE / VALIDATION", "CONTRÔLE GRADE (C)", "RIB", "SCORE RIB", "BANQUE"]
    for h in extra:
        ws.cell(2, ws.max_column + 1 if h not in hdr else hdr[h], h)
    hdr = {c.value: c.column for c in ws[2] if c.value}
    for r, row in enumerate(rows, start=3):
        for h, v in row.items():
            ws.cell(r, hdr[h], v)
    wb.save(path)
    return str(path)


def test_reprise_v18_propose_puis_applique(unlocked, tmp_path):
    from ocr_dossiers.rib import rib_valid
    from server.services import migration as M
    from server.services import overrides as OV
    db = unlocked.db
    _si(db, tmp_path, [si_row("FICTIF", "Youssef", "ZZ100001"), si_row("EXEMPLE", "Salma", "ZZ100002")])
    y, s = (db.val("SELECT id FROM teacher WHERE nom=?", (n,)) for n in ("FICTIF", "EXEMPLE"))
    _result(db, y, secteur="Public")
    good = next(f"0117800000123456789012{k:02d}" for k in range(100) if rib_valid(f"0117800000123456789012{k:02d}"))
    p = _v18(tmp_path / "v18.xlsx", [
        {"Nom": "FICTIF", "Prenom": "Youssef", "Privé ou publique": "Privé", "RIB": good, "NOTE / VALIDATION": "ok vu"},
        {"Nom": "EXEMPLE", "Prenom": "Salma", "RIB": "011780000012345678901299", "TOTAL HEURES": 40},
        {"Nom": "INCONNU", "Prenom": "Personne", "Privé ou publique": "Public"}])
    summ = M.prepare(db, "v18.xlsx", open(p, "rb").read())
    assert summ["rows"] == 3 and summ["n_unknown"] == 1 and summ["n_validations"] == 1
    fields = {(x["nom"], x["field"]) for x in summ["proposals"]}
    assert ("FICTIF Youssef", "secteur") in fields and ("FICTIF Youssef", "rib") in fields
    assert db.val("SELECT count(*) FROM override") == 0                       # rien n'est appliqué sans confirmation
    r = M.apply(db)
    assert r["validations"] == 1 and r["corrections"] >= 2
    assert any(x["champ"] == "RIB" and "Clé RIB invalide" in x["raison"] for x in r["refusees"])   # mêmes contrôles
    assert OV.changed_since_validation(db, y) == []                            # validé après les corrections
    o = db.one("SELECT * FROM override WHERE teacher_id=? AND field='secteur' AND active=1", (y,))
    assert "Repris du fichier v1.8" in o["comment"]
    assert db.get_setting("migration_draft") is None
    with pytest.raises(ValueError, match="Aucune reprise"):
        M.apply(db)
    assert s


def test_fusion_meme_personne(unlocked, tmp_path):
    from server.services import merge
    from server.services import overrides as OV
    from server.services import results as R
    db = unlocked.db
    _si(db, tmp_path, [si_row("FICTIF", "Youssef", "ZZ100001")])
    old = db.val("SELECT id FROM teacher")
    _result(db, old)
    OV.validate(db, old, "validé avant la correction de CIN")
    _si(db, tmp_path, [si_row("FICTIF", "Youssef", "ZZ999999")])               # CIN corrigée dans le SI
    new = db.val("SELECT id FROM teacher WHERE cin_si='ZZ999999'")
    assert db.one("SELECT reason FROM duplicate_candidate")["reason"] == "même nom, CIN différente"
    keep, drop = merge.merge(db, old, new)
    assert keep == new and drop == old                                         # la fiche du dernier extrait SI
    assert db.one("SELECT status, merged_into FROM teacher WHERE id=?", (old,)) == {"status": "fusionné", "merged_into": new}
    assert db.one("SELECT id FROM result WHERE teacher_id=? AND is_current=1", (new,))          # résultat repris
    assert db.one("SELECT id FROM validation WHERE teacher_id=? AND active=1", (new,))          # validation reprise
    assert [r["id"] for r in R.grid_rows(db, {"status": "tous"})] == [new]                      # fiche fusionnée masquée
    _si(db, tmp_path, [si_row("FICTIF", "Youssef", "ZZ999999")])
    assert db.val("SELECT count(*) FROM teacher WHERE status='actif'") == 1                     # jamais réintégrée
    with pytest.raises(ValueError, match="déjà été fusionnée"):
        merge.merge(db, old, new)


def test_api_doublon_meme_personne_fusionne(client, tmp_path):
    h = login_client(client)
    for i, cin in enumerate(("ZZ100001", "ZZ999999")):
        p = make_si_xlsx(tmp_path / f"si{i}.xlsx", [si_row("FICTIF", "Youssef", cin)])
        with open(p, "rb") as fh:
            iid = client.post("/api/si-imports", files={"file": ("si.xlsx", fh.read())}, headers=h).json()["id"]
        client.post(f"/api/si-imports/{iid}/commit", headers=h)
    d = client.get("/api/duplicates").json()[0]
    r = client.patch(f"/api/duplicates/{d['id']}", json={"state": "même personne"}, headers=h).json()
    assert r["merged"] and len(client.get("/api/teachers?status=tous").json()) == 1


def test_journal_audit_filtres_et_export(client):
    h = login_client(client)
    client.post("/api/backups/now", headers=h)
    a = client.get("/api/audit").json()
    assert "sauvegarde manuelle" in a["actions"] and a["rows"][0]["action"] == "sauvegarde manuelle"
    assert {r["action"] for r in client.get("/api/audit?action=compte créé").json()["rows"]} == {"compte créé"}
    assert client.get("/api/audit?q=introuvable-xyz").json()["rows"] == []
    r = client.get("/api/audit/export")
    assert r.status_code == 200 and r.content[:2] == b"PK"
