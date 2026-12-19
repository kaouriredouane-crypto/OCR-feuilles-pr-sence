"""3.20 (D-129) : propositions tirées des corrections — jamais appliquées sans accord, effet montré avant.
Données entièrement fictives (textes de pages écrits dans le cache de lecture)."""
import pytest

from .conftest import make_si_xlsx, si_row

NOMS = [("FICTIF", "Un", "ZZ700001"), ("FICTIF", "Deux", "ZZ700002"), ("FICTIF", "Trois", "ZZ700003"),
        ("FICTIF", "Quatre", "ZZ700004"), ("EXEMPLE", "Cinq", "ZZ700005")]
DOMICIL = ("{b}\nAttestation de domiciliation bancaire\n{v} {n}, titulaire d'un compte {o}.\n{a}")
VARIANTES = [dict(b="BANQUE FICTIVE DU SUD", v="Nous certifions que", o="ouvert dans nos livres", a="Agence Atlas"),
             dict(b="CREDIT IMAGINAIRE", v="Il est attesté que", o="tenu à l'agence", a="Siège social fictif"),
             dict(b="BANQUE MODELE", v="Nous attestons que", o="actif", a="Direction régionale"),
             dict(b="CAISSE EXEMPLE", v="Certifions que", o="en nos écritures", a="Bureau principal")]
CV = ("Curriculum vitae\nParcours professionnel\n2001 Licence\n2004 Master\n2008 Doctorat\n2012 Professeur")


def _setup(st, tmp_path):
    from server.db import dumps, now_iso
    from server.services import bundles
    from server.services import si_import as S
    from server.services.ocr_queue import cache_put
    db = st.db
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row(n, p, c) for n, p, c in NOMS]), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    tids = {r["prenom"]: r["id"] for r in db.q("SELECT id, prenom FROM teacher")}
    with db.tx() as c:
        bid = c.execute("INSERT INTO source_bundle(imported_at, filename, state) VALUES (?, 'f.zip', 'terminé')",
                        (now_iso(),)).lastrowid
    docs = {}

    def doc(prenom, name, pages):
        with db.tx() as c:
            did = c.execute("INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, created_at) "
                            "VALUES (?,?,?,?,1000,'.pdf',?)", (bid, f"FICTIF {prenom}/{name}", f"ck-{prenom}-{name}",
                                                              f"sha-{prenom}-{name}", now_iso())).lastrowid
        bundles.assign(db, did, tids[prenom])
        cache_put(st, f"ck-{prenom}-{name}", [{"page": i + 1, "text": t, "method": "texte", "conf": 95.0}
                                              for i, t in enumerate(pages)])
        docs[(prenom, name)] = did
        return did
    for p, var in zip(("Un", "Deux", "Trois", "Quatre"), VARIANTES, strict=True):
        d = doc(p, "attestation_domiciliation.pdf", [DOMICIL.format(n=f"FICTIF {p}", **var)])
        with db.tx() as c:                          # reclassée à la main en RIB
            c.execute("INSERT INTO page_type_override(document_id, page_no, typ, created_at) VALUES (?, 1, 'RIB', ?)",
                      (d, now_iso()))
        doc(p, "cv.pdf", [CV])
    doc("Cinq", "cv.pdf", [CV])
    # banque corrigée à la main pour un même code RIB (999, absent de la table) ; RIB fictifs de 24 chiffres
    for i, p in enumerate(("Un", "Deux", "Trois")):
        rib = f"999{i:03d}" + "0" * 16 + f"{i:02d}"
        with db.tx() as c:
            c.execute("INSERT INTO result(teacher_id, computed_at, values_json, is_current) VALUES (?,?,?,1)",
                      (tids[p], now_iso(), dumps({"rib": rib, "banque": "Banque inconnue"})))
            c.execute("INSERT INTO override(teacher_id, field, new_value, ocr_value, created_at, active) "
                      "VALUES (?, 'banque', ?, ?, ?, 1)", (tids[p], dumps("Banque Fictive du Sud"),
                                                           dumps("Banque inconnue"), now_iso()))
            c.execute("INSERT INTO override(teacher_id, field, new_value, ocr_value, created_at, active) "
                      "VALUES (?, 'cin', ?, ?, ?, 1)", (tids[p], dumps(f"ZZ70000{i}"), dumps(f"ZZ7OOOO{i}"), now_iso()))
    return tids, docs


def test_propositions_avec_effet(unlocked, tmp_path):
    from ocr_dossiers import extract as E
    from server.services import learning as L
    st = unlocked
    _setup(st, tmp_path)
    assert E.classify(DOMICIL.format(n="X", **VARIANTES[0]), "FICTIF X/attestation_domiciliation.pdf")[0] != "RIB"
    d = L.analyse(st)
    assert d["reclassees"] == 4
    kw = [p for p in d["proposals"] if p["kind"] == "keywords"]
    assert kw and all(p["type"] == "RIB" for p in kw)
    best = kw[0]
    assert "domiciliation" in best["text"], best["text"]           # expression commune aux 4 attestations
    assert best["fixed"] == 4 and best["broken"] == 0 and best["dossiers"] == 4
    assert len(kw) == 1                                           # mêmes pages corrigées : une seule proposition
    fh = [p for p in d["proposals"] if p["kind"] == "filename_hints"]
    assert [p["text"] for p in fh] == ["domiciliation"]          # « fictif », les prénoms, « pdf » : écartés
    bk = [p for p in d["proposals"] if p["kind"] == "banks"]
    assert len(bk) == 1 and bk[0]["code"] == "999" and bk[0]["name"] == "Banque Fictive du Sud" and bk[0]["dossiers"] == 3
    err = {e["field"]: e for e in d["errors"]}
    assert err["cin"]["n"] == 3 and {"what": "O→0", "n": 12} in err["cin"]["subst"]
    assert "ZZ70000" not in str(err["cin"])                      # jamais de n° de CIN dans la liste
    assert err["banque"]["pairs"][0] == {"read": "Banque inconnue", "fixed": "Banque Fictive du Sud", "n": 3}


def test_accepter_annuler_ecarter(unlocked, tmp_path):
    from ocr_dossiers import config as C
    from ocr_dossiers import extract as E
    from server.services import learning as L
    from server.services import operations as OPS
    from server.services import referentials as RF
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    p = next(x for x in L.analyse(st)["proposals"] if x["kind"] == "keywords")
    r = L.accept(st, p["id"])
    assert r["version"] == 1 and [p["pattern"], p["weight"]] in RF.current(db, "keywords")["RIB"]
    assert E.classify(DOMICIL.format(n="X", **VARIANTES[0]), "x.pdf")[0] == "RIB"              # appliquée au moteur
    assert all(x["id"] != p["id"] for x in L.analyse(st)["proposals"])        # plus proposée
    with pytest.raises(ValueError, match="plus valable"):
        L.accept(st, p["id"])
    oid = db.val("SELECT id FROM operation WHERE kind='referentiel' ORDER BY id DESC LIMIT 1")
    OPS.undo(db, oid)                                                          # annulable au journal
    RF.apply(db)
    assert all(k[0] != p["pattern"] for k in C.KEYWORDS["RIB"])
    bank = next(x for x in L.analyse(st)["proposals"] if x["kind"] == "banks")
    L.dismiss(db, bank["id"])
    d = L.analyse(st)
    assert all(x["id"] != bank["id"] for x in d["proposals"]) and d["dismissed"] >= 1


def test_seuil_trois_dossiers(unlocked, tmp_path):
    from server.services import learning as L
    st = unlocked
    _setup(st, tmp_path)
    db = st.db
    with db.tx() as c:                             # plus que 2 pages reclassées : rien n'est proposé
        c.execute("UPDATE page_type_override SET active=0 WHERE id IN (SELECT id FROM page_type_override LIMIT 2)")
        c.execute("UPDATE override SET active=0 WHERE field='banque' AND id IN "
                  "(SELECT id FROM override WHERE field='banque' LIMIT 1)")
    d = L.analyse(st)
    assert d["proposals"] == []


def test_api(client, data_dir, tmp_path):
    from .conftest import login_client
    h = login_client(client)
    from server.state import get_state
    _setup(get_state(), tmp_path)
    d = client.get("/api/learning").json()
    p = next(x for x in d["proposals"] if x["kind"] == "filename_hints")
    r = client.post("/api/learning/accept", headers=h, json={"id": p["id"]})
    assert r.status_code == 200 and r.json()["kind"] == "filename_hints"
    assert "domiciliation" in client.get("/api/referentials/filename_hints").json()["content"]["RIB"]
    assert client.post("/api/learning/accept", headers=h, json={"id": p["id"]}).status_code == 400
    assert client.post("/api/learning/dismiss", headers=h, json={"id": "bk|999|Banque Fictive du Sud"}).status_code == 200
    assert all(x["kind"] != "banks" for x in client.get("/api/learning").json()["proposals"])
