"""Vérification automatique des sauvegardes et des pièces (3.32, D-145). Données fictives."""
import datetime as dt
import os
import time
import zipfile

import pytest

from .conftest import login_client

PW = "mot de passe fictif 123"


def _teacher(st, nom="FICTIF"):
    with st.db.tx() as c:
        return c.execute("INSERT INTO teacher(nom, prenom, status, origin) VALUES (?, 'Essai', 'actif', 'manuel')",
                         (nom,)).lastrowid


def _pieces(st, tid, n=3):
    from server.services import reclass as RC
    for i in range(n):
        RC.add_document(st, tid, f"piece{i}.pdf", b"%PDF fictif " + bytes([65 + i]) * 3000, "auto")
    return [r["sha256"] for r in st.db.q("SELECT sha256 FROM document ORDER BY id")]


def _damage(path, at=None):
    """Change quelques octets, sans changer la taille."""
    with open(path, "r+b") as fh:
        n = fh.seek(0, 2)
        fh.seek(at if at is not None else n // 2)
        old = fh.read(16)
        fh.seek(at if at is not None else n // 2)
        fh.write(bytes(b ^ 0xFF for b in old))


def _last(st):
    from server.services import backups as BK
    return os.path.join(BK.backup_dir(st.db), st.db.get_setting("last_backup")["file"])


def test_bonne_sauvegarde_verifiee_sans_en_creer_une_nouvelle(unlocked):
    from server.services import backups as BK
    from server.services import verification as V
    st = unlocked
    _teacher(st)
    BK.make_auto(st)
    before = open(_last(st), "rb").read()
    r = V.check_last(st)
    assert r["state"] == "ok" and r["counts"]["teacher"] == 1 and not r["bad"] and not r["alert"]
    assert len(BK.list_auto(st.db)) == 1 and BK.list_auto(st.db)[0]["verified"]
    assert open(_last(st), "rb").read() == before                # la sauvegarde n'est pas modifiée
    assert st.db.changes == 0                                    # le résultat ne déclenche pas de sauvegarde
    assert not [f for f in os.listdir(os.path.join(os.environ["CD_DATA_DIR"], "tmp")) if f.startswith("verif-")]


@pytest.mark.parametrize("how", ["milieu", "debut", "tronquee", "vide"])
def test_sauvegarde_abimee_remplacee_marquee_et_gardee(unlocked, how):
    from server.services import backups as BK
    from server.services import verification as V
    st = unlocked
    _teacher(st)
    BK.make_auto(st)
    p = _last(st)
    if how == "milieu":
        _damage(p)
    elif how == "debut":
        _damage(p, 0)
    else:
        with open(p, "r+b") as fh:
            fh.truncate(0 if how == "vide" else os.path.getsize(p) // 2)
    r = V.check_last(st)
    name = os.path.basename(p)
    assert r["state"] == "ok" and r["file"] != name and r["alert"]["file"] == name
    lst = {b["name"]: b for b in BK.list_auto(st.db)}
    assert os.path.exists(p) and lst[name]["bad"] and lst[r["file"]]["verified"]      # gardée, marquée ; l'autre vérifiée
    assert V.todo(st.db)[0]["n"] == 1 and not V.todo(st.db)[0]["grave"]
    with pytest.raises(ValueError, match="pas utilisable"):                 # jamais restaurée par-dessus les données
        BK.restore_auto(st, name)
    assert st.db is not None and st.db.val("SELECT count(*) FROM teacher") == 1
    V.acknowledge(st.db)
    assert V.todo(st.db)[0]["n"] == 0 and V.defective(st.db)


def test_sauvegarde_incomplete_detectee(unlocked):
    """Fichier lisible mais auquel il manque des données : comparé à l'application quand rien n'a changé depuis."""
    from server.services import backups as BK
    from server.services import verification as V
    st = unlocked
    empty = open(BK.make_auto(st), "rb").read()
    _teacher(st)
    p = BK.make_auto(st)
    with open(p, "wb") as fh:
        fh.write(empty)
    r = V.check_last(st)
    assert r["state"] == "ok" and "manque des données" in r["alert"]["reason"]
    # des modifications depuis la sauvegarde : une différence est normale
    _teacher(st, "AUTRE")
    assert V.check_last(st)["bad"].keys() == {os.path.basename(p)}


def test_remplacement_aussi_defectueux_alerte_grave(unlocked, monkeypatch):
    from server.services import backups as BK
    from server.services import diagnostic as DG
    from server.services import verification as V
    st = unlocked
    BK.make_auto(st)
    real = BK._backup_to

    def bad(state, dest):
        real(state, dest)
        _damage(dest)
        return dest
    _damage(_last(st))
    monkeypatch.setattr(BK, "_backup_to", bad)
    r = V.check_last(st)
    assert r["state"] == "defectueuse" and len(r["bad"]) == 2
    assert V.todo(st.db)[0]["grave"] and DG._check_backups(st)["status"] == "erreur"
    monkeypatch.undo()
    assert V.check_last(st)["state"] == "ok"                      # disque réparé : la suivante est bonne


def test_dossier_inaccessible_n_est_pas_un_defaut(unlocked, monkeypatch):
    from server.services import backups as BK
    from server.services import verification as V
    st = unlocked
    BK.make_auto(st)

    def no(*a):
        raise OSError("disque absent")
    monkeypatch.setattr(V, "_copy", no)
    assert V.daily(st) is False                                   # nouvel essai dans une heure
    assert V.state_of(st.db)["state"] == "impossible" and not V.defective(st.db)
    monkeypatch.undo()
    assert V.daily(st) is True and V.state_of(st.db)["state"] == "ok"


def test_une_fois_par_jour(unlocked, monkeypatch):
    from server.services import verification as V
    st = unlocked
    calls = []
    real = V.check_last
    monkeypatch.setattr(V, "check_last", lambda s: calls.append(1) or real(s))
    V.daily(st)
    V.daily(st)
    assert len(calls) == 1
    old = (dt.datetime.now(dt.UTC) - dt.timedelta(days=1)).isoformat()
    V._store(st.db, V.CHECK, {**V.state_of(st.db), "at": old})
    V.daily(st)
    assert len(calls) == 2


def test_fil_de_fond_demarre_avec_les_sauvegardes_et_s_arrete(unlocked, monkeypatch):
    from server.services import backups as BK
    from server.services import verification as V
    monkeypatch.setenv("CD_VERIFY_DELAY", "0.1")
    r = BK.BackupRunner(unlocked)
    r.start()
    for _ in range(100):
        if V.state_of(unlocked.db).get("state") and unlocked.db.get_setting(V.PIECES):
            break
        time.sleep(0.05)
    r.stop(wait=True)
    assert V.state_of(unlocked.db)["state"] == "ok" and not r._v.is_alive()


def test_conservation_une_defectueuse_ne_prend_pas_la_place_d_une_bonne(tmp_path):
    """3.32 (D-145), adapté en 3.40.2 (D-160, une seule sauvegarde ordinaire gardée)."""
    from server.services import backups as BK
    now = dt.datetime(2026, 12, 24, 12, 0)
    day = [f"2026-12-10_{h:02d}h00m00.cdb" for h in (9, 18)]             # la dernière du 10/12 est défectueuse
    recent = [(now - dt.timedelta(minutes=3 * i)).strftime("%Y-%m-%d_%Hh%Mm%S") + ".cdb" for i in range(60)]
    for n in day + recent:
        (tmp_path / n).write_bytes(b"x")
    # 3.40.2 (D-160) : une seule bonne reste, la plus récente ; la défectueuse la plus récente aussi, marquée
    BK.apply_retention(str(tmp_path), now, bad={recent[0]: "abîmée"})
    assert sorted(os.listdir(tmp_path)) == sorted([recent[0], recent[1]])
    BK.apply_retention(str(tmp_path), now, bad={day[1]: "abîmée"})
    assert sorted(os.listdir(tmp_path)) == [recent[0]]


# ------------------------------------------------------------------ pièces du PC
def test_pieces_absentes_et_abimees_reperees_puis_remises_en_etat(unlocked, tmp_path):
    from server.services import bundles as B
    from server.services import verification as V
    st = unlocked
    _teacher(st)
    d = tmp_path / "src"
    d.mkdir()
    for i in range(4):
        (d / f"FICTIF Essai {i}.pdf").write_bytes(b"%PDF fictif " + bytes([65 + i]) * 3000)
    B.start_import(st, str(d))[1].join(30)
    assert V.check_pieces(st, everything=True, pause=0)["bad"] == {}
    shas = [r["sha256"] for r in st.db.q("SELECT sha256 FROM document ORDER BY id")]
    os.remove(V._full(shas[0]))
    _damage(V._full(shas[1]))                                     # même taille : vue seulement à la lecture
    with open(V._full(shas[2]), "r+b") as fh:
        fh.truncate(100)                                         # taille fausse : vue tout de suite
    r = V.check_pieces(st, everything=True, pause=0)
    assert r["bad"] == {shas[0]: "absente", shas[1]: "abîmée", shas[2]: "abîmée"}
    b = V.bad_pieces(st.db)
    assert b["n"] == 3 and b["items"][0]["teachers"][0]["name"] == "FICTIF Essai"
    assert V.todo(st.db)[1]["n"] == 3
    # réimport du même dossier : remises en état, aucun doublon
    B.start_import(st, str(d))[1].join(30)
    assert st.db.val("SELECT count(*) FROM document") == 4 and V.bad_pieces(st.db)["n"] == 0
    assert V.check_pieces(st, everything=True, pause=0)["bad"] == {}
    for doc in st.db.q("SELECT * FROM document"):
        assert B.read_piece(st, doc).startswith(b"%PDF fictif")


def test_toutes_les_pieces_lues_en_30_passages(unlocked, monkeypatch):
    from server.services import verification as V
    st = unlocked
    shas = _pieces(st, _teacher(st), 40)
    seen = []
    real = V._readable
    monkeypatch.setattr(V, "_readable", lambda s, k: seen.append(s) or real(s, k))
    for i in range(V.CYCLE):
        r = V.check_pieces(st, pause=0)
        if i == 0:
            assert r["read"] == 2 and r["cycle_at"] is None and r["n"] == 40
        if r["cycle_at"]:
            break
    assert set(seen) == set(shas) and len(seen) == 40
    seen.clear()
    _damage(V._full(sorted(shas)[-1]))                            # abîmée au tour suivant : trouvée, puis relue chaque jour
    for _ in range(V.CYCLE):
        r = V.check_pieces(st, pause=0)
    assert list(r["bad"]) == [sorted(shas)[-1]]


def test_piece_effacee_ou_remplacee_non_signalee(unlocked):
    from server.services import verification as V
    st = unlocked
    shas = _pieces(st, _teacher(st), 2)
    for s in shas:
        os.remove(V._full(s))
    with st.db.tx() as c:
        c.execute("UPDATE document SET piece_path=NULL WHERE sha256=?", (shas[0],))      # effacée (conservation)
        c.execute("UPDATE document SET replaced_by=1 WHERE sha256=?", (shas[1],))        # ancienne version
    assert V.check_pieces(st, everything=True, pause=0)["bad"] == {}


# ------------------------------------------------------------------ sauvegarde complète
def _rewrite(src, dst, change):
    """Copie du ZIP ; change(nom, contenu) renvoie le nouveau contenu, ou None pour retirer l'entrée."""
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst, "w") as b:
        for i in a.infolist():
            data = change(i.filename, a.read(i))
            if data is not None:
                b.writestr(i.filename, data)
    return str(dst)


def test_sauvegarde_complete_verifiee_a_la_creation(unlocked, tmp_path):
    from server.services import backups as BK
    st = unlocked
    _pieces(st, _teacher(st), 3)
    steps = []
    m = BK.export_full(st, str(tmp_path / "s.cdsave"), True, on_check=lambda *a: steps.append(a))
    assert m["check"]["state"] == "ok" and m["check"]["pieces"] == 3 and m["check"]["counts"]["teacher"] == 1
    assert steps[-1][:2] == (3, 3)


def test_sauvegarde_complete_inutilisable_supprimee(unlocked, tmp_path, monkeypatch):
    from server.services import backups as BK
    st = unlocked
    real = BK._backup_to
    monkeypatch.setattr(BK, "_backup_to", lambda s, d: _damage(real(s, d)))
    with pytest.raises(ValueError, match="inutilisable"):
        BK.export_full(st, str(tmp_path / "s.cdsave"))
    assert os.listdir(tmp_path) == [n for n in os.listdir(tmp_path) if n == "data"]


def test_fichier_cdsave_abime_ou_incomplet(unlocked, tmp_path):
    from server.services import backups as BK
    from server.services import verification as V
    st = unlocked
    shas = _pieces(st, _teacher(st), 3)
    out = str(tmp_path / "s.cdsave")
    BK.export_full(st, out, True)
    keys = V.open_full(out, PW)
    assert V.check_full(out, keys)["state"] == "ok"
    with pytest.raises(ValueError, match="incorrect"):
        V.open_full(out, "mauvais mot de passe")
    arc = f"pieces/{shas[0][:2]}/{shas[0]}.bin"
    r = V.check_full(_rewrite(out, tmp_path / "a", lambda n, d: None if n == arc else d), keys)
    assert (r["state"], r["absentes"], r["abimees"]) == ("attention", 1, 0)
    r = V.check_full(_rewrite(out, tmp_path / "b", lambda n, d: d[:-1] + b"\x00\x01" if n == arc else d), keys)
    assert (r["state"], r["absentes"], r["abimees"]) == ("attention", 0, 1)
    broken = _rewrite(out, tmp_path / "c", lambda n, d: d[:5000] + b"\x00" * 64 + d[5064:] if n == "data/app.db" else d)
    with pytest.raises(V.Defect):
        V.check_full(broken, keys)
    with pytest.raises(ValueError, match="rien n'a été changé"):          # restauration refusée, données intactes
        BK.restore_full(st, broken, PW)
    assert st.db.val("SELECT count(*) FROM document") == 3
    with open(out, "r+b") as fh:                                          # copie interrompue
        fh.truncate(os.path.getsize(out) // 2)
    with pytest.raises(ValueError):
        V.check_full(out, keys)


def test_api_verifier_un_fichier(client, tmp_path):
    from server.services import backups as BK
    from server.state import get_state
    h = login_client(client)
    st = get_state()
    out = str(tmp_path / "s.cdsave")
    BK.export_full(st, out, True)
    tmp = os.path.join(os.environ["CD_DATA_DIR"], "tmp")
    assert client.put("/api/backups/check/upload", content=b"pas un zip", headers=h).status_code == 400
    assert not [f for f in os.listdir(tmp) if f.endswith(".cdsave")]
    tok = client.put("/api/backups/check/upload", content=open(out, "rb").read(), headers=h).json()["token"]
    r = client.post("/api/backups/check", json={"token": tok, "secret": "mauvais"}, headers=h)
    assert r.status_code == 400 and "incorrect" in r.json()["detail"]
    r = client.post("/api/backups/check", json={"token": tok, "secret": PW}, headers=h)      # sans renvoyer le fichier
    assert r.status_code == 200
    for _ in range(100):
        j = client.get(f"/api/backups/check/{tok}").json()
        if j["state"] != "en cours":
            break
        time.sleep(0.05)
    assert j["state"] == "terminé" and j["result"]["state"] == "ok" and "path" not in j
    assert not [f for f in os.listdir(tmp) if f.endswith(".cdsave")]                         # copie effacée


def test_api_verifier_maintenant_et_accueil(client):
    from server.services import backups as BK
    from server.state import get_state
    h = login_client(client)
    st = get_state()
    _teacher(st)
    BK.make_auto(st)
    _damage(_last(st))
    r = client.post("/api/backups/verify", headers=h).json()
    assert r["backup"]["state"] == "ok" and r["backup"]["alert"]
    todo = {t["key"]: t for t in client.get("/api/home").json()["todo"]}
    assert todo["sauvegardes"]["n"] == 1 and "remplacée" in todo["sauvegardes"]["label"]
    assert client.post("/api/backups/verify/seen", headers=h).status_code == 200
    assert client.get("/api/backups").json()["check"]["backup"]["alert"] is None


def test_apres_restauration_d_un_autre_pc_les_anciennes_ne_sont_pas_dites_defectueuses(data_dir, tmp_path, monkeypatch):
    """Autre clé après la restauration d'un .cdsave : une nouvelle sauvegarde est faite et vérifiée."""
    from server import state as S
    from server.services import backups as BK
    from server.services import verification as V
    st = S.get_state()
    st.setup(PW)
    out = str(tmp_path / "s.cdsave")
    BK.export_full(st, out)
    monkeypatch.setenv("CD_DATA_DIR", str(tmp_path / "pc2"))
    S.reset_state()
    st2 = S.get_state()
    st2.setup("autre mot de passe 2")
    BK.make_auto(st2)
    BK.restore_full(st2, out, PW)
    st2.login(PW)
    r = V.check_last(st2)
    assert r["state"] == "ok" and not r["bad"] and not r["alert"]
    S.reset_state()
