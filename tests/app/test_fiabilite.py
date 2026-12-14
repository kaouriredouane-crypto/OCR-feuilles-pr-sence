"""Phase 4 (D-115) : fiabilité réelle de la lecture par champ, mesurée sur les dossiers validés. Données fictives."""
from .conftest import si_row
from .test_fiche import _result, _si


def _rib(prefix22):
    return prefix22 + f"{97 - (int(prefix22) * 100 % 97):02d}"


RIB_OK = _rib("0074500000123456789012")
RIB_AUTRE = _rib("2308100000555666777888")


def _dossiers(db, tmp_path, n=14):
    _si(db, tmp_path, [si_row("FICTIF", f"P{i:02d}", f"ZZ3000{i:02d}") for i in range(n)])
    return [r["id"] for r in db.q("SELECT id FROM teacher ORDER BY prenom")]


def test_taux_par_champ_sur_dossiers_valides(unlocked, tmp_path):
    from server.services import fiabilite as F
    from server.services import overrides as O
    db = unlocked.db
    ids = _dossiers(db, tmp_path)
    for i, tid in enumerate(ids):
        _result(db, tid, rib=RIB_OK if i != 13 else "RIB illisible", cin="ZZ100001" if i < 10 else "Oui",
                date="2025-10-01")
    O.correct(db, ids[0], "rib", RIB_AUTRE)          # lecture fausse, corrigée (la banque déduite ne compte pas)
    O.correct(db, ids[1], "rib", RIB_OK)             # « correction » identique : la lecture était juste
    O.correct(db, ids[13], "rib", RIB_AUTRE)         # rien de lisible : complété à la main
    O.correct(db, ids[10], "cin", "ZZ400010")        # n° non écrit (« Oui ») puis saisi : complété
    O.correct(db, ids[2], "date", "15/09/2025")      # date lue fausse
    O.correct(db, ids[3], "date", "01/10/2025")      # même date, autre écriture : juste
    for tid in ids[:13]:
        O.validate(db, tid)
    O.correct(db, ids[9], "cin", "ZZ999999")         # n° lu faux, corrigé après validation : compté
    r = {x["champ"]: x for x in F.compute(db)["champs"]}
    assert F.compute(db)["dossiers"] == 13           # ids[13] n'est pas validé : ignoré
    assert (r["rib"]["juste"], r["rib"]["corrige"], r["rib"]["complete"]) == (12, 1, 0)
    assert r["rib"]["pct"] == round(100 * 12 / 13)
    assert r["banque"]["corrige"] == 0               # correction automatique (déduite du RIB) : non comptée
    assert (r["cin"]["juste"], r["cin"]["corrige"], r["cin"]["complete"]) == (9, 1, 1)
    assert r["cin"]["n"] == 10 and r["cin"]["pct"] == 90 and r["cin"]["non_lu_pct"] == 9
    assert (r["date"]["juste"], r["date"]["corrige"]) == (12, 1)


def test_trop_peu_de_dossiers_pas_de_taux(unlocked, tmp_path):
    from server.services import fiabilite as F
    from server.services import overrides as O
    db = unlocked.db
    ids = _dossiers(db, tmp_path, n=4)
    for tid in ids:
        _result(db, tid)
        O.validate(db, tid)
    r = {x["champ"]: x for x in F.compute(db)["champs"]}
    assert r["rib"]["n"] == 4 and r["rib"]["pct"] is None


def test_tableau_de_bord_expose_la_fiabilite_filtree(unlocked, tmp_path):
    from server.services import dashboard as D
    from server.services import overrides as O
    db = unlocked.db
    ids = _dossiers(db, tmp_path, n=12)
    for tid in ids:
        _result(db, tid)
        O.validate(db, tid)
    d = D.compute(db, {})
    rib = next(x for x in d["fiabilite"]["champs"] if x["champ"] == "rib")
    assert d["fiabilite"]["dossiers"] == 12 and rib["pct"] == 100
