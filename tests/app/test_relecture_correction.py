"""3.13 (D-121) : une correction manuelle (type de page, changement d'enseignant) recalcule le dossier tout de suite si
ses pièces sont lues selon les règles actuelles ; sinon la lecture OCR des pièces à relire est lancée (ex. scan d'un
copieur lu avant la règle de la couche texte invisible)."""
import os
import sys

from .conftest import make_si_xlsx, si_row

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from test_couche_invisible import MAUVAISE_LECTURE, _pdf_scanne  # noqa: E402


def _dossier(st, tmp_path, pdf):
    from server.services import bundles as B
    from server.services import si_import as S
    from server.services.ocr_queue import cache_put
    with open(make_si_xlsx(tmp_path / "si.xlsx", [si_row("FICTIF", "Youssef", "ZZ100001")]), "rb") as fh:
        S.commit(st.db, S.create_draft(st.db, "si.xlsx", fh.read()))
    d = tmp_path / "src"
    d.mkdir()
    (d / "FICTIF_Youssef_scan.pdf").write_bytes(pdf)
    _bid, th = B.start_import(st, str(d))
    th.join(60)
    tid = st.db.val("SELECT id FROM teacher WHERE nom='FICTIF'")
    doc = B.teacher_documents(st.db, tid)[0]
    # lecture faite avec une version précédente (avant la règle de la couche invisible)
    cache_put(st, doc["cache_key"], [{"text": MAUVAISE_LECTURE, "method": "texte", "conf": 100, "page": 1, "zones": {}}])
    return tid, doc


def test_correction_sur_scan_de_copieur_relance_la_lecture(unlocked, tmp_path):
    from server.services import reclass as RC
    st = unlocked
    tid, doc = _dossier(st, tmp_path, _pdf_scanne(texte_invisible=MAUVAISE_LECTURE))
    RC.set_page_type(st.db, doc["id"], 1, "CIN")
    assert RC.refresh(st, tid) == "lecture"
    job = st.db.one("SELECT * FROM ocr_job ORDER BY id DESC LIMIT 1")
    assert job["scope"] == "sélection"
    assert [r["teacher_id"] for r in st.db.q("SELECT teacher_id FROM ocr_task WHERE job_id=?", (job["id"],))] == [tid]


def test_correction_sur_vrai_pdf_texte_recalcule_tout_de_suite(unlocked, tmp_path):
    from ocr_dossiers.reader import TEXT_VERSION
    from server.services import reclass as RC
    from server.services.ocr_queue import cache_get
    st = unlocked
    tid, doc = _dossier(st, tmp_path, _pdf_scanne(texte_visible=MAUVAISE_LECTURE))
    RC.set_page_type(st.db, doc["id"], 1, "CIN")
    assert RC.refresh(st, tid) == "recalculé"
    assert not st.db.q("SELECT id FROM ocr_job")
    assert cache_get(st, doc["cache_key"])[0]["txtv"] == TEXT_VERSION        # vérifiée une fois pour toutes


def test_photo_a_l_ombre_lue_avant_la_3_36_est_relue(unlocked, tmp_path):
    """3.36 (D-154) : une photo à l'ombre déjà lue (à moitié, mais avec 95 % de confiance) est relue au prochain
    traitement ; un scan normal est seulement marqué à jour."""
    import io

    from ocr_dossiers.reader import LIGHT_VERSION
    from PIL import Image
    from server.services.ocr_queue import cache_get, cache_put, fresh_pages
    from test_eclairage import _jpeg, _pdf
    tid, doc = _dossier(unlocked, tmp_path, _pdf(_jpeg("photo_ombre")))
    lu = [{"text": "RIB", "method": "ocr", "conf": 95, "page": 1, "zones": {}, "ribv": 2, "sigv": 3}]
    cache_put(unlocked, doc["cache_key"], lu)
    assert fresh_pages(unlocked, doc) is None
    b = io.BytesIO()
    Image.new("RGB", (900, 1200), "white").save(b, "JPEG")
    (tmp_path / "b").mkdir()
    from server.services import bundles as B
    (tmp_path / "b" / "FICTIF_Youssef_scan2.pdf").write_bytes(_pdf(b.getvalue()))
    _bid, th = B.start_import(unlocked, str(tmp_path / "b"))
    th.join(60)
    doc2 = next(d for d in B.teacher_documents(unlocked.db, tid) if d["rel_path"].endswith("scan2.pdf"))
    cache_put(unlocked, doc2["cache_key"], lu)
    assert fresh_pages(unlocked, doc2)[0]["text"] == "RIB"
    assert cache_get(unlocked, doc2["cache_key"])[0]["lightv"] == LIGHT_VERSION


def test_lecture_faible_d_avant_la_3_40_est_relue(unlocked, tmp_path):
    """3.40 (D-158) : une page déjà lue avec une confiance faible est relue (nettoyée) au prochain traitement ; une
    page bien lue est seulement marquée à jour, sans rouvrir la pièce."""
    from ocr_dossiers.reader import LIGHT_VERSION, QUAL_VERSION
    from server.services.ocr_queue import cache_get, cache_put, fresh_pages
    from test_eclairage import _jpeg, _pdf
    tid, doc = _dossier(unlocked, tmp_path, _pdf(_jpeg("scan")))
    lu = {"text": "RIB", "method": "ocr", "page": 1, "zones": {}, "ribv": 2, "sigv": 3, "lightv": LIGHT_VERSION}
    cache_put(unlocked, doc["cache_key"], [{**lu, "conf": 52}])
    assert fresh_pages(unlocked, doc) is None
    cache_put(unlocked, doc["cache_key"], [{**lu, "conf": 92}])
    assert fresh_pages(unlocked, doc)[0]["text"] == "RIB"
    assert cache_get(unlocked, doc["cache_key"])[0]["qualv"] == QUAL_VERSION
    # déjà relue par la 3.40 : gardée telle quelle, même faible
    cache_put(unlocked, doc["cache_key"], [{**lu, "conf": 52, "qualv": QUAL_VERSION}])
    assert fresh_pages(unlocked, doc)[0]["conf"] == 52


def test_lecture_faible_gardee_si_la_piece_manque_sur_ce_pc(unlocked, tmp_path):
    """3.40.1 : une page faible à relire dont la pièce est absente de ce PC garde sa lecture (en 3.40.0, le fichier
    passait « non lu » et ses valeurs disparaissaient) ; elle sera relue quand la pièce reviendra."""
    from ocr_dossiers.reader import LIGHT_VERSION
    from server import paths
    from server.services.ocr_queue import cache_put, fresh_pages
    from test_eclairage import _jpeg, _pdf
    tid, doc = _dossier(unlocked, tmp_path, _pdf(_jpeg("scan")))
    lu = [{"text": "RIB", "method": "ocr", "page": 1, "zones": {}, "ribv": 2, "sigv": 3, "lightv": LIGHT_VERSION,
           "conf": 52}]
    cache_put(unlocked, doc["cache_key"], lu)
    os.remove(os.path.join(paths.data_dir(), doc["piece_path"]))
    pages = fresh_pages(unlocked, doc)
    assert pages is not None and pages[0]["text"] == "RIB" and "qualv" not in pages[0]


def test_journal_un_nom_par_fichier_non_lu_avec_la_raison():
    from server.services.ocr_queue import unread_summary
    docs = [{"id": 1, "rel_path": "a/FICTIF Youssef.pdf"}, {"id": 2, "rel_path": "b/FICTIF Youssef.pdf"},
            {"id": 3, "rel_path": "a/CIN.jpg"}, {"id": 4, "rel_path": "a/RIB.jpg"}]
    pages = {1: {"erreur": "pièce introuvable"}, 2: {"erreur": "pièce introuvable"}, 3: [{"text": ""}], 4: {}}
    assert unread_summary(docs, pages) == "FICTIF Youssef.pdf (× 2) : pièce introuvable ; RIB.jpg : raison inconnue"
    assert unread_summary(docs[2:3], pages) == ""
