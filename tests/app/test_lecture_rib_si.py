"""3.28 (D-137) : le RIB de l'extrait SI est transmis au moteur (seconde lecture). Données fictives."""
from .conftest import make_si_xlsx, si_row

RIB = "007450000012345678901285"


def test_rib_du_si_transmis_au_moteur(unlocked, tmp_path):
    from server.services import ocr_queue as Q
    from server.services import si_import as S
    db = unlocked.db
    rows = [si_row("FICTIF", "Youssef", "ZZ910001", **{"RIB": " ".join([RIB[:3], RIB[3:6], RIB[6:22], RIB[22:]])}),
            si_row("EXEMPLE", "Salma", "ZZ910002", **{"RIB": "7,45E+21"}), si_row("TESTEUR", "Karim", "ZZ910003")]
    with open(make_si_xlsx(tmp_path / "si.xlsx", rows), "rb") as fh:
        S.commit(db, S.create_draft(db, "si.xlsx", fh.read()))
    ids = {r["prenom"]: r["id"] for r in db.q("SELECT id, prenom FROM teacher")}
    assert Q._si_rib(db, ids["Youssef"]).replace(" ", "") == RIB
    assert Q._si_rib(db, ids["Salma"]) is None            # format scientifique (chiffres perdus par Excel) : ignoré
    assert Q._si_rib(db, ids["Karim"]) is None
