"""Test de charge (MASTER_PROMPT § 10 et § 13) : 4 000 enseignants et 60 000 pages FICTIFS.

Seuils : tableau de bord < 2 s (exigence), grille < 2 s, import SI < 10 s, exports < 30 s (Linux ; sous Wine les
temps sont ~2× plus longs, les seuils restent tenus sauf l'export « Format modèle OCR », vérifié à part).
"""
import os
import time

import pytest

from .conftest import make_si_xlsx


def _t(fn, *a, **k):
    t = time.perf_counter()
    r = fn(*a, **k)
    return r, time.perf_counter() - t


@pytest.fixture(scope="module")
def charge(tmp_path_factory, request):
    """Base de 4 000 enseignants (une fois pour tout le module)."""
    from load.generer import peupler, si_rows
    from server.services import si_import as S
    from server.state import get_state, reset_state
    d = tmp_path_factory.mktemp("charge")
    mp = pytest.MonkeyPatch()
    mp.setenv("CD_DATA_DIR", str(d))
    mp.setenv("CD_FAST_KDF", "1")
    reset_state()
    st = get_state()
    st.setup("mot de passe fictif 123")
    rows = si_rows()
    with open(make_si_xlsx(d / "si.xlsx", rows), "rb") as fh:
        data = fh.read()
    iid, t1 = _t(S.create_draft, st.db, "si.xlsx", data)
    _r, t2 = _t(S.commit, st.db, iid)
    peupler(st.db)
    yield st, rows, t1 + t2
    reset_state()
    mp.undo()


def test_volume_et_import(charge):
    st, _rows, t_import = charge
    db = st.db
    assert db.val("SELECT count(*) FROM teacher") == 4000 and db.val("SELECT count(*) FROM page") == 60000
    assert t_import < 10, t_import


def test_grille_tableau_de_bord_anomalies(charge):
    from server.services import anomalies, dashboard, results
    db = charge[0].db
    rows, t = _t(results.grid_rows, db, {})
    assert len(rows) == 4000 and t < 2, t
    d, t = _t(dashboard.compute, db, {})
    assert d["total"] == 4000 and d["kpis"]["non_traites"]["value"] == 400 and t < 2, t
    _d, t = _t(dashboard.compute, db, {"departement": "Pharmacie"})
    assert t < 2, t
    _a, t = _t(anomalies.compute, db)
    assert t < 10, t
    s, t = _t(anomalies.summary, db) if hasattr(anomalies, "summary") else ({}, 0)
    assert t < 2, t


def test_exports_partages(charge):
    from server.services import export_custom, shares
    db = charge[0].db
    spec = {"fields": ["nom", "prenom", "departement", "sif:cin", "rib", "contrat", "score", "badges", "obs"]}
    for fmt in ("xlsx", "csv", "pdf"):
        (_data, _e, _m, n), t = _t(export_custom.render, db, dict(spec, format=fmt))
        assert n == 4000 and t < 30, (fmt, t)
    d, t = _t(shares.list_data, db, {}, False, False)
    assert len(d["rows"]) == 4000 and t < 3, t
    _h, t = _t(shares.snapshot_html, db, "Charge", ["tableau", "liste"], {}, False, False, "0123456789ab", "2099-12-31")
    assert t < 10, t


def test_export_format_modele_ocr(charge, tmp_path):
    from server.services import export_ocr, results
    db = charge[0].db
    ids = [r["id"] for r in results.grid_rows(db, {"with_si": False})]
    _r, t = _t(export_ocr.export, db, str(tmp_path / "ocr.xlsx"), ids, [])
    assert os.path.getsize(tmp_path / "ocr.xlsx") > 100_000 and t < 60, t


def test_second_import_ecarts(charge, tmp_path):
    from load.generer import si_rows
    from server.services import si_import as S
    st, rows, _t0 = charge
    rows2 = [dict(r) for r in rows[:3900]]
    for r in rows2[:100]:
        r["Specialite"] = "Spécialité modifiée (fictive)"
    rows2 += [dict(r, **{"N CNIE": f"ZZ9{i:05d}"}) for i, r in enumerate(si_rows(150, seed=99))]
    with open(make_si_xlsx(tmp_path / "si2.xlsx", rows2), "rb") as fh:
        data = fh.read()
    iid, t1 = _t(S.create_draft, st.db, "si2.xlsx", data)
    imp, t2 = _t(S.commit, st.db, iid)
    assert t1 + t2 < 10, (t1, t2)
    assert imp["n_new"] == 150 and imp["n_exited"] == 100 and imp["n_modified"] >= 100


def test_sauvegarde_automatique_rapide(charge):
    """v3.4.1 : sauvegarde toutes les 3 minutes → une copie de la base de 4 000 enseignants doit rester brève
    (copie en arrière-plan, sans bloquer l'interface ni les traitements)."""
    from server.services import backups as BK
    st, _rows, _t0 = charge
    st.db.set_setting("essai_charge", 1)
    p, t = _t(BK.make_auto, st)
    mo = os.path.getsize(p) / 1e6
    print(f"sauvegarde automatique : {mo:.1f} Mo en {t:.2f} s")
    assert t < 10 and st.db.changes == 0


def test_parcours_et_etat_pour_la_scolarite(charge):
    """3.37 (D-155) : parcours de l'Accueil et état de toute la base, au volume de production."""
    from server.services import campaign, relance_scolarite
    db = charge[0].db
    c, t = _t(campaign.steps, db, {})
    print("parcours", round(t, 2))
    assert c["total"] >= 4000 and t < 5, t
    num, t = _t(relance_scolarite.create, db, {})
    print("état créé", round(t, 2))
    assert t < 5, t
    doc = relance_scolarite.load(db, num)
    for fmt in ("xlsx", "pdf"):
        d, t = _t(relance_scolarite.build_file, db, *doc, fmt, "departement")
        print(fmt, len(doc[1]), "lignes", round(t, 2))
        assert t < 60, t
    import fitz
    pdf = fitz.open(stream=d[0], filetype="pdf")
    text = " ".join(" ".join(p.get_text() for p in pdf).split())
    print("pages", pdf.page_count)
    assert all(x["nom"] in text for x in doc[1])                    # aucun enseignant perdu entre deux pages
    _h, t = _t(relance_scolarite.history, db)
    print("historique", round(t, 2))
    assert t < 5, t
