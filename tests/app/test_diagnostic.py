"""Phase 2 (D-113) : diagnostic de l'installation, rapport d'incident anonymisé, erreurs de l'écran, robustesse.

Données fictives uniquement (noms inventés, CIN / RIB fictifs).
"""
import io
import json
import logging
import os
import zipfile
from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool

import pytest

from .conftest import login_client, make_si_xlsx, si_row


def _diag():
    from server.services import diagnostic
    return diagnostic


def _by_id(res):
    return {i["id"]: i for i in res["items"]}


class _Pool:
    """Pool simulé : chaque appel à submit consomme le prochain résultat (valeur ou exception)."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def submit(self, fn, *a):
        self.calls += 1
        f = Future()
        o = self.outcomes.pop(0)
        if isinstance(o, BaseException):
            f.set_exception(o)
        else:
            f.set_result(o)
        return f


class _Runner:
    def __init__(self, *pools):
        self.pools = list(pools)
        self.resets = 0

    def _get_pool(self):
        return self.pools[0]

    def _reset_pool(self):
        self.resets += 1
        self.pools.pop(0)

    def stop(self):
        pass


@pytest.fixture
def journal(data_dir):
    """Journal technique écrit dans le dossier de données de ce test (setup_logging ne s'installe qu'une fois)."""
    from server import logs, paths
    root = logging.getLogger()
    old = [h for h in root.handlers if getattr(h, "_cd", False)]
    for h in old:
        root.removeHandler(h)
    logs.setup_logging()
    yield paths.sub("journaux", "app.log")
    for h in [h for h in root.handlers if getattr(h, "_cd", False)]:
        root.removeHandler(h)
        h.close()
    for h in old:
        root.addHandler(h)


def _flush():
    for h in logging.getLogger().handlers:
        h.flush()


OK = {"text": "CONTROLE 2026", "version": "tesseract 5.5.0", "tessdata": "/x"}


def test_diagnostic_rapide_tout_ok(unlocked):
    res = _diag().run(unlocked, deep=False)
    items = _by_id(res)
    assert set(items) >= {"programme", "dictionnaires", "donnees", "base", "sauvegardes", "pieces", "erreurs",
                          "systeme"}
    assert "lecture" not in items                                       # sans le test de lecture
    assert items["dictionnaires"]["status"] == "ok" and items["base"]["status"] == "ok"
    assert items["donnees"]["status"] in ("ok", "attention")           # place disque de la machine de test
    assert res["worst"] in ("ok", "attention") and _diag().last() is res


def test_diagnostic_lecture_ok_puis_pool_casse_reconstruit(unlocked):
    unlocked.ocr = _Runner(_Pool(OK))
    assert _by_id(_diag().run(unlocked))["lecture"]["status"] == "ok"
    r = _Runner(_Pool(BrokenProcessPool("arrêt")), _Pool(OK))       # 3.5.3 : un arrêt → réserve reconstruite
    unlocked.ocr = r
    assert _by_id(_diag().run(unlocked))["lecture"]["status"] == "ok" and r.resets == 1
    r = _Runner(_Pool(BrokenProcessPool("a")), _Pool(BrokenProcessPool("b")))
    unlocked.ocr = r
    it = _by_id(_diag().run(unlocked))["lecture"]
    assert it["status"] == "erreur" and "relancez" in it["remedy"]


def test_diagnostic_tesseract_refuse_le_chemin(unlocked):
    """La panne réelle de la 3.5.4 : Tesseract refuse un chemin de dictionnaires → erreur claire, pas un sablier."""
    unlocked.ocr = _Runner(_Pool(RuntimeError("Failed to init API, possibly an invalid tessdata path: C:\\x\\")))
    res = _diag().run(unlocked)
    it = _by_id(res)["lecture"]
    assert it["status"] == "erreur" and "Failed to init API" in it["detail"] and res["worst"] == "erreur"


def test_diagnostic_lecture_mal_lue_et_file_absente(unlocked):
    unlocked.ocr = _Runner(_Pool({"text": "~~~", "version": "t"}))
    assert _by_id(_diag().run(unlocked))["lecture"]["status"] == "attention"
    unlocked.ocr = None
    assert _by_id(_diag().run(unlocked))["lecture"]["status"] == "attention"


def test_diagnostic_dictionnaires_absents(unlocked, monkeypatch, tmp_path):
    from server import paths
    monkeypatch.setenv("CD_TESSDATA", str(tmp_path / "vide"))
    monkeypatch.setattr(paths, "ROOT_DIR", str(tmp_path))
    it = _by_id(_diag().run(unlocked, deep=False))["dictionnaires"]
    assert it["status"] == "erreur" and "tessdata" in it["detail"]
    td = tmp_path / "tessdata"
    td.mkdir()
    (td / "fra.traineddata").write_bytes(b"x" * 2_000_000)
    (td / "ara.traineddata").write_bytes(b"tronque")                 # dictionnaire abîmé
    it = _by_id(_diag().run(unlocked, deep=False))["dictionnaires"]
    assert it["status"] == "erreur" and "ara" in it["detail"] and "eng" in it["detail"]


def test_diagnostic_disque_plein_et_ecriture_impossible(unlocked, monkeypatch):
    import shutil
    real = shutil.disk_usage
    monkeypatch.setattr(shutil, "disk_usage", lambda p: real(p)._replace(free=100_000_000))
    items = _by_id(_diag().run(unlocked, deep=False))
    assert items["donnees"]["status"] == "erreur" and "Libérez" in items["donnees"]["remedy"]
    assert items["sauvegardes"]["status"] == "erreur"
    monkeypatch.setattr(shutil, "disk_usage", real)

    def refuse(*a, **k):
        raise PermissionError(13, "Accès refusé")
    folder = str(unlocked_dir())
    with monkeypatch.context() as m:
        m.setattr("builtins.open", refuse)
        it = _diag()._check_disk("donnees", "Dossier des données", folder)
    assert it["status"] == "erreur" and "Écriture impossible" in it["detail"]


def unlocked_dir():
    from server import paths
    return paths.data_dir()


def test_diagnostic_erreurs_recentes_comptees(unlocked, journal):
    logging.getLogger("cd.test").error("erreur fictive pour le diagnostic")
    _flush()
    assert os.path.exists(journal)
    assert _diag().recent_log_errors() >= 1
    assert _by_id(_diag().run(unlocked, deep=False))["erreurs"]["status"] == "attention"


# ------------------------------------------------------------------------------------------- anonymisation
SENSIBLES = ["BENFICTIF", "Zakaria", "ZAKARIA", "Benfictif", "ZZ123456", "007450000012345678901234",
             "Contrat_BENFICTIF", "Ahmed", "personne@exemple.ma", "0661234567", "Hélène", "HELENE", "ESSAIÉ"]


def test_anonymiseur_masque_noms_fichiers_chemins_cin_rib():
    an = _diag().Anonymiser(None, extra_names=("BENFICTIF", "Zakaria Hélène", "Essaié"))
    txt = ("lecture impossible : C:\\Users\\Ahmed\\Downloads\\Contrat_BENFICTIF_Zakaria.pdf ; "
           "Benfictif zakaria CIN ZZ123456 RIB 007450000012345678901234 tel 0661234567 "
           "mail personne@exemple.ma ; helene ESSAIE ; /home/Ahmed/x.docx ; ValueError dans fiche.py:120")
    out = an(txt)
    low = out.lower()
    for s in SENSIBLES + ["helene", "essaie"]:
        assert s.lower() not in low, (s, out)
    assert "[nom]" in out and "[fichier].pdf" in out and "[utilisateur]" in out and "fiche.py:120" in out
    assert "3456" in out and "1234" in out                              # 4 derniers caractères gardés


def test_rapport_incident_ne_contient_aucune_donnee_personnelle(unlocked, journal, tmp_path):
    from server import paths
    from server.services import si_import as S
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("BENFICTIF", "Zakaria Hélène", "ZZ123456")]), "rb") as fh:
        S.commit(unlocked.db, S.create_draft(unlocked.db, "si.xlsx", fh.read()))
    lg = logging.getLogger("cd.test")
    lg.error("lecture impossible : C:\\Users\\Ahmed\\Contrat_BENFICTIF_Zakaria.pdf (BENFICTIF Zakaria, ZZ123456, "
             "RIB 007450000012345678901234, personne@exemple.ma, 0661234567)")
    _flush()
    _diag().record_client_error({"kind": "fenêtre", "message": "Cannot read BENFICTIF Hélène ZZ123456",
                                 "source": "http://127.0.0.1/v/x/js/views/fiche.js", "line": 12, "view": "fiche"})
    data, name = _diag().build_report(unlocked)
    assert name.startswith("rapport_incident_") and name.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert sorted(z.namelist()) == ["LISEZ-MOI.txt", "activite.json", "diagnostic.json", "erreurs_ecran.json",
                                        "journal.txt"]
        contents = {n: z.read(n).decode("utf-8") for n in z.namelist()}
    blob = "\n".join(contents.values()).lower()
    for s in SENSIBLES:
        assert s.lower() not in blob, s
    assert "lecture impossible" in contents["journal.txt"] and "[nom]" in contents["journal.txt"]
    assert json.loads(contents["activite.json"])["enseignants"] == 1
    assert json.loads(contents["erreurs_ecran.json"])[-1]["view"] == "fiche"
    assert paths.VERSION in contents["LISEZ-MOI.txt"]


# --------------------------------------------------------------------------------------------- API et écran
def test_api_diagnostic_rapport_et_accueil(client, data_dir):
    hdr = login_client(client)
    r = client.get("/api/diagnostic?refresh=1&deep=0")
    assert r.status_code == 200 and r.json()["items"]
    assert client.get("/api/diagnostic").json()["at"] == r.json()["at"]          # dernier résultat gardé
    r = client.post("/api/diagnostic/report", headers=hdr)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "rapport_incident_" in r.headers["content-disposition"]
    zipfile.ZipFile(io.BytesIO(r.content)).testzip()
    from server.services import diagnostic
    diagnostic._LAST["result"] = {"items": [{"id": "lecture", "status": "erreur"}, {"id": "x", "status": "ok"}]}
    try:
        todo = {t["key"]: t for t in client.get("/api/home").json()["todo"]}
    finally:
        diagnostic._LAST["result"] = None
    assert todo["diagnostic"]["n"] == 1 and todo["diagnostic"]["grave"] is True
    assert todo["diagnostic"]["href"] == "#/parametres?onglet=diagnostic"


def test_api_diagnostic_exige_une_session(client, data_dir):
    assert client.get("/api/diagnostic").status_code == 401
    assert client.post("/api/diagnostic/report", headers={"X-Requested-With": "cd"}).status_code == 401


def test_erreurs_ecran_journalisees_masquees_et_limitees(client, journal):
    from server.services import diagnostic
    diagnostic.CLIENT_ERRORS.clear()
    diagnostic._RATE.clear()
    assert client.post("/api/client-error", json={"message": "x"}).status_code == 403     # sans en-tête : refusé
    h = {"X-Requested-With": "cd"}
    r = client.post("/api/client-error", headers=h, json={"kind": "promesse", "message": "échec CIN ZZ123456",
                                                          "stack": "a" * 10000, "line": 3})
    assert r.status_code == 200 and r.json()["ok"] is True                     # possible avant la connexion
    e = diagnostic.CLIENT_ERRORS[-1]
    assert "ZZ123456" not in e["message"] and len(e["stack"]) == 2000 and e["line"] == 3
    assert client.post("/api/client-error", headers=h, content=b"pas du json").status_code == 200
    oks = [client.post("/api/client-error", headers=h, json={"message": f"m{i}"}).json()["ok"] for i in range(25)]
    assert oks.count(True) == 18 and oks[-1] is False                           # 20 par minute au plus
    _flush()
    with open(journal, encoding="utf-8") as fh:
        journal = fh.read()
    assert "erreur de l'écran" in journal and "ZZ123456" not in journal


# ------------------------------------------------------------------------------------------- robustesse
def test_zip_endommage_message_clair(unlocked, tmp_path):
    from server.services import bundles as B
    bad = tmp_path / "pieces.zip"
    bad.write_bytes(b"PK\x03\x04" + os.urandom(2000))                          # ZIP tronqué / corrompu
    bid, th = B.start_import(unlocked, str(bad))
    th.join(60)
    b = unlocked.db.one("SELECT state, error FROM source_bundle WHERE id=?", (bid,))
    assert b["state"] == "erreur" and "endommagé" in b["error"]


def test_sauvegarde_complete_tronquee_refusee_proprement(unlocked, tmp_path):
    from server.services import backups
    out = tmp_path / "s.cdsave"
    backups.export_full(unlocked, str(out))
    data = out.read_bytes()
    cut = tmp_path / "coupee.cdsave"
    cut.write_bytes(data[: len(data) // 3])                                     # copie interrompue (clé USB retirée)
    with pytest.raises(ValueError, match="pas une sauvegarde complète"):
        backups.inspect(str(cut))
    with pytest.raises(ValueError):
        backups.restore_full(unlocked, str(cut), "mot de passe fictif 123")
    assert unlocked.db.val("SELECT count(*) FROM user_account") == 1           # base intacte


def test_cache_ocr_abime_relu_sans_planter(unlocked, caplog):
    from server.services import ocr_queue as Q
    Q.cache_put(unlocked, "ck-fictif", [{"page": 1, "text": "x"}])
    assert Q.cache_get(unlocked, "ck-fictif")[0]["text"] == "x"
    with open(Q.cache_path("ck-fictif"), "r+b") as fh:
        fh.seek(20)
        fh.write(b"\x00\x01\x02\x03")
    with caplog.at_level(logging.WARNING):
        assert Q.cache_get(unlocked, "ck-fictif") is None
    assert "cache OCR illisible" in caplog.text


@pytest.mark.ocr
def test_diagnostic_lecture_reelle_tesseract(unlocked):
    """Vrai processus de lecture + vrai Tesseract (même chemin que l'application)."""
    from server import paths
    from server.services.ocr_queue import OcrRunner
    unlocked.ocr = OcrRunner(unlocked, paths.tessdata_dir(), workers=1)
    try:
        it = _by_id(_diag().run(unlocked))["lecture"]
    finally:
        unlocked.ocr.stop()
    assert it["status"] == "ok", it


# ------------------------------------------------------------------------- 3.16.1 (rapport d'incident du 18/12/2026)
def test_pieces_non_lues_comptees_comme_sur_la_fiche(unlocked):
    """Avant 3.16.1, tout fichier sans page enregistrée (réserve, fichier sans enseignant) comptait « pas encore lu »."""
    from server.services import diagnostic
    from server.services.ocr_queue import cache_path
    db = unlocked.db
    with db.tx() as c:
        tid = c.execute("INSERT INTO teacher(nom, prenom, status) VALUES ('FICTIF','Compte','actif')").lastrowid
        ids = []
        for i in range(4):
            ids.append(c.execute("INSERT INTO document(rel_path, cache_key, sha256, size, ext, created_at) VALUES "
                                 "(?,?,?,1,'.pdf','')", (f"FICTIF/p{i}.pdf", f"ab{i:030d}", f"s{i}")).lastrowid)
        for d in ids[:2]:                                            # deux pièces du dossier : une lue, une non
            c.execute("INSERT INTO document_link(document_id, teacher_id, kind) VALUES (?,?,'manuel')", (d, tid))
        c.execute("INSERT INTO document_reserve(document_id, motif) VALUES (?, 'fictif')", (ids[2],))
    p = cache_path(f"ab{0:030d}")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as fh:
        fh.write(b"x")
    assert diagnostic.piece_counts(db) == {"a_lire": 1, "reserve": 1, "sans_enseignant": 1}
    item = _by_id(diagnostic.run(unlocked, deep=False))["pieces"]
    assert item["status"] == "ok"
    assert item["detail"].startswith("1 pièce(s) de dossier pas encore lue(s) ; 1 fichier(s) en réserve ; 1 fichier(s)")
    assert diagnostic._activity(db)["pieces_a_lire"] == 1


def test_ligne_systeme_sans_wmi(monkeypatch):
    """Sous Windows, platform.platform() interroge WMI, qui peut dépasser son délai : la ligne ne doit rien casser."""
    from server.services import diagnostic

    def boom(*a, **k):
        raise KeyError("Architecture")
    monkeypatch.setattr(diagnostic.platform, "platform", boom)
    monkeypatch.setattr(diagnostic.platform, "system", boom)
    import sys
    if sys.platform == "win32":                                  # Windows : version lue sans passer par platform/WMI
        assert diagnostic._system_name().startswith("Windows ")
    else:
        assert diagnostic._system_name() == "système inconnu"
    assert diagnostic._check_system()["status"] == "info"


def test_avertissement_resizeobserver_ignore(client, journal):
    from server.services import diagnostic
    diagnostic.CLIENT_ERRORS.clear()
    diagnostic._RATE.clear()
    h = {"X-Requested-With": "cd"}
    r = client.post("/api/client-error", headers=h,
                    json={"message": "ResizeObserver loop completed with undelivered notifications."})
    assert r.json()["ok"] is False and not diagnostic.CLIENT_ERRORS
