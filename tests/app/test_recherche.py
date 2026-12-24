"""3.30 (D-141) : recherche dans le texte des pièces. Données fictives uniquement."""
import os

import pytest

from .conftest import login_client
from .test_bundles_ocr_export import _setup, _tid

CIN = "ZZ400001"
RIB = "007 450 0000123456789012 34"
TEXTES = {
    0: ["ATTESTATION DE TRAVAIL\nL'hôpital Ibn Fictif de Casab1anca certifie que le Dr FICTIF exerce.\nFait le 15/11/2025",
        f"Relevé d'identité bancaire\nRIB : {RIB}\nTitulaire FICTIF, né le 12/04/1983"],
    1: [f"ROYAUME FICTIF Carte nationale\nN° {CIN}\nI<MARZZ400001<<<<1234567\n", "كلية الطب والصيدلة\nالجامعة الخيالية"],
}


@pytest.fixture
def lu(unlocked, tmp_path):
    from server.services import ocr_queue as Q
    from server.services import textsearch as TS
    _setup(unlocked, tmp_path)
    docs = unlocked.db.q("SELECT * FROM document ORDER BY id")[:2]
    for i, d in enumerate(docs):
        Q.cache_put(unlocked, d["cache_key"], [{"page": n, "text": t, "method": "ocr"} for n, t in enumerate(TEXTES[i], 1)])
    assert TS.get(unlocked).sync() == 2
    return unlocked, docs


def _ids(st, q, **kw):
    from server.services import textsearch as TS
    return [(r["id"], r["page"], r["approchant"]) for r in TS.search(st, q, **kw)["rows"]]


def _txt(row):
    return "".join(x["t"] for x in row["extrait"])


def test_mots_accents_debut_expression_arabe(lu):
    st, (a, b) = lu
    assert _ids(st, "HOPITAL ibn") == [(a["id"], 1, False)] == _ids(st, "hôpit") == _ids(st, "l’Hôpital")
    assert _ids(st, "hopital bancaire") == []                       # deux pages différentes
    assert _ids(st, '"ibn fictif"') == [(a["id"], 1, False)] and _ids(st, "« fictif ibn »") == []
    assert _ids(st, "كليه الطب") == [(b["id"], 2, False)] == _ids(st, "جامعة") == _ids(st, "الخيالية")
    for q in ("", "  ", "--", '""'):
        with pytest.raises(ValueError):
            _ids(st, q)
    for q in ('mots:"x*', "NEAR(a b)", "a AND OR", "'; DROP TABLE page;--", "%", "x\x00y"):   # jamais d'erreur de syntaxe
        try:
            _ids(st, q)
        except ValueError:
            pass


def test_approchant_pour_les_mots_jamais_pour_les_numeros(lu):
    st, (a, _b) = lu
    assert _ids(st, "casablanca") == [(a["id"], 1, True)] and _ids(st, "Casab1anca") == [(a["id"], 1, False)]
    assert _ids(st, "ZZ400002") == [] == _ids(st, "ibm")


@pytest.mark.parametrize("q", [CIN, "zz 400001", "400001", "n° ZZ400001"])
def test_cin_cherchable_masquee(lu, q):
    from server.services import textsearch as TS
    st, (_a, b) = lu
    r = TS.search(st, q)["rows"]
    assert [x["id"] for x in r] == [b["id"]]
    assert "400001" not in _txt(r[0]) and "0001" in _txt(r[0]) and "1234567" not in _txt(r[0])


@pytest.mark.parametrize("q", [RIB, RIB.replace(" ", ""), "0000123456789012", "007.450", "123456789012"])
def test_rib_cherchable_masque_date_lisible(lu, q):
    from server.services import textsearch as TS
    st, (a, _b) = lu
    r = TS.search(st, q)["rows"][0]
    assert r["id"] == a["id"] and r["page"] == 2
    t = _txt(r)
    assert "123456" not in t and "007" not in t and "12/04/1983" in t
    assert any(x["hit"] for x in r["extrait"])


def test_masque():
    from server.services.textsearch import mask
    assert mask("CIN ZZ400001 le 12/04/1983, 2026-2027, 40 heures") == "CIN ••••0001 le 12/04/1983, 2026-2027, 40 heures"
    assert mask("né 12/04/1983 007450000012345678901234") == "né 12/04/1983 " + "•" * 20 + "1234"
    assert mask("CIN Z12345") == "CIN ••2345" and mask("de 400001") == "de ••0001"
    assert mask("٤٠٠٠٠١") == "••٠٠٠١"


def test_perimetre_enseignant_et_pieces_retirees(lu):
    from server.services import textsearch as TS
    from server.services.profiles import delete_document
    st, (a, b) = lu
    tid = _tid(st.db, "FICTIF", "Youssef")
    with st.db.tx() as c:
        c.execute("UPDATE document_link SET active=0 WHERE document_id IN (?,?)", (a["id"], b["id"]))
        c.execute("INSERT INTO document_link(document_id, teacher_id, kind, active) VALUES (?,?,'manuel',1) ON CONFLICT "
                  "DO UPDATE SET active=1", (a["id"], tid))
    r = TS.search(st, "fictif", scope="dossiers")["rows"]
    assert [x["id"] for x in r] == [a["id"]] and r[0]["enseignants"][0]["id"] == tid and r[0]["pages"] == [1, 2]
    assert [x["id"] for x in TS.search(st, "fictif", scope="libres")["rows"]] == [b["id"]]
    delete_document(st, b["id"])
    assert _ids(st, "royaume") == []                                 # aussitôt, avant même la mise à jour de l'index
    TS.get(st).sync()
    assert TS.status(st)["indexees"] == 1


def test_relecture_effacement_et_index_refait(lu):
    from server import paths
    from server.services import ocr_queue as Q
    from server.services import textsearch as TS
    st, (a, b) = lu
    Q.cache_put(st, a["cache_key"], [{"page": 1, "text": "Texte relu : ophtalmologie"}])
    assert TS.get(st).sync() == 1 and TS.get(st).sync() == 0
    assert _ids(st, "ophtalmo") and not _ids(st, "hopital")
    TS.stop(st)                                                       # relue juste avant l'arrêt : rattrapé au retour
    Q.cache_put(st, a["cache_key"], [{"page": 1, "text": "cardiologie"}])
    assert TS.get(st).sync() == 1 and _ids(st, "cardiologie")
    TS.get(st).forget([b["cache_key"]])
    assert not TS.get(st).rows("SELECT 1 FROM vocab WHERE term='royaume'")
    f = paths.sub("data", "recherche.db")
    with open(f, "rb") as fh:
        assert not fh.read(16).startswith(b"SQLite format")           # chiffré
    TS.stop(st)
    for s in ("-wal", "-shm"):
        if os.path.exists(f + s):
            os.remove(f + s)
    with open(f, "wb") as fh:
        fh.write(b"abime" * 2000)
    assert TS.get(st).sync() == 2 and _ids(st, "royaume")              # refait depuis le cache, sans relecture


def test_api_arriere_plan_et_surlignage(client, tmp_path):
    import time

    from server.services import ocr_queue as Q
    from server.services import textsearch as TS
    from server.services.viewer import _match_lines
    from server.state import get_state
    assert client.post("/api/search", json={"q": "x"}, headers={"X-Requested-With": "cd"}).status_code == 401
    hd = login_client(client)
    st = get_state()
    _setup(st, tmp_path)
    TS.start(st)
    ck = st.db.val("SELECT cache_key FROM document ORDER BY id LIMIT 1")
    Q.cache_put(st, ck, [{"page": 1, "text": TEXTES[0][0]}])
    end = time.time() + 30
    while client.get("/api/search/status").json()["indexees"] < 1 and time.time() < end:
        time.sleep(0.2)
    r = client.post("/api/search", json={"q": "hopital"}, headers=hd).json()
    assert r["exacts"] == 1 and r["rows"][0]["page"] == 1 and not r["en_attente"]
    assert client.post("/api/search", json={"q": ""}, headers=hd).status_code == 400
    assert client.post("/api/search", json={"q": "a" * 300}, headers=hd).status_code == 422
    lines = [{"t": "L'hôpital de Casab1anca", "b": [0, 0, 1, 1]}, {"t": "RIB 007 450", "b": [0, 0, 1, 1]}, {"t": "autre"}]
    assert _match_lines(lines, "recherche", "casablanca") == lines[:1]
    assert _match_lines(lines, "recherche", "007450") == lines[1:2]
    log = "".join(str(tuple(x.values())) for x in st.db.q("SELECT * FROM audit_log"))
    assert "hopital" not in log
