"""Mesures de charge détaillées (données fictives) : python -m load.mesurer  (depuis tests/)."""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "app"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "moteur"))
sys.path.insert(0, os.path.join(HERE, ".."))


def chrono(label, fn, *a, **k):
    t = time.perf_counter()
    r = fn(*a, **k)
    print(f"{label:<45} {time.perf_counter() - t:7.2f} s", flush=True)
    return r


def main():
    os.environ.setdefault("CD_DATA_DIR", tempfile.mkdtemp(prefix="charge-"))
    os.environ["CD_FAST_KDF"] = "1"
    from app.conftest import make_si_xlsx
    from server.services import anomalies, dashboard, export_custom, export_ocr, results, shares
    from server.services import si_import as S
    from server.state import get_state

    from load.generer import peupler, si_rows
    st = get_state()
    st.setup("mot de passe fictif 123")
    db = st.db
    rows = si_rows()
    p = make_si_xlsx(os.path.join(os.environ["CD_DATA_DIR"], "si.xlsx"), rows)
    data = open(p, "rb").read()
    iid = chrono("import SI 4 000 lignes : lecture + écarts", S.create_draft, db, "si.xlsx", data)
    chrono("import SI : validation", S.commit, db, iid)
    chrono("pièces/pages/résultats (60 000 pages)", peupler, db)
    print("pages :", db.val("SELECT count(*) FROM page"))
    chrono("anomalies (tous)", anomalies.compute, db) if hasattr(anomalies, "compute") else None
    r = chrono("grille : grid_rows (sans SI)", results.grid_rows, db, {"with_si": False})
    r = chrono("grille : grid_rows (avec SI)", results.grid_rows, db, {})
    print("lignes :", len(r))
    chrono("grille filtrée (département)", results.grid_rows, db, {"departement": "Pharmacie"})
    chrono("tableau de bord", dashboard.compute, db, {})
    chrono("tableau de bord filtré", dashboard.compute, db, {"departement": "Médecine"})
    spec = {"fields": ["nom", "prenom", "departement", "sif:cin", "rib", "contrat", "score", "badges", "obs"]}
    chrono("export personnalisé Excel", export_custom.render, db, dict(spec, format="xlsx"))
    chrono("export personnalisé CSV", export_custom.render, db, dict(spec, format="csv"))
    chrono("export personnalisé PDF", export_custom.render, db, dict(spec, format="pdf"))
    out = os.path.join(os.environ["CD_DATA_DIR"], "ocr.xlsx")
    ids = [x["id"] for x in r]
    chrono("export « Format modèle OCR »", export_ocr.export, db, out, ids, [])
    chrono("partage : liste", shares.list_data, db, {}, False, False)
    chrono("instantané protégé", shares.snapshot_html, db, "t", ["tableau", "liste"], {}, False, False, "0123456789ab",
           "2099-12-31")
    rows2 = rows[:3900] + si_rows(150, seed=99)[:150]
    for x in rows2[:100]:
        x["Specialite"] = "Spécialité modifiée"
    p2 = make_si_xlsx(os.path.join(os.environ["CD_DATA_DIR"], "si2.xlsx"), rows2)
    iid2 = chrono("2ᵉ import SI (100 modifiés, 150 nouveaux)", S.create_draft, db, "si2.xlsx", open(p2, "rb").read())
    chrono("2ᵉ import : validation", S.commit, db, iid2)
    from server.services import backups
    chrono("sauvegarde automatique", backups.make_auto, st, "test") if hasattr(backups, "make_auto") else None


if __name__ == "__main__":
    main()
