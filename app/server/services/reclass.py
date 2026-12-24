"""Type de page imposé à la main (version 3.3, D-087) : reclasser une page mal reconnue (ex. un CV lu comme diplôme)
ou ajouter une pièce directement sur un champ de la fiche.

Les règles du moteur ne changent pas : pendant l'analyse d'un dossier, la fonction de classement du moteur est
interceptée et renvoie le type imposé pour les pages concernées (les autres pages sont classées normalement, et les
règles de continuité — page suivante d'un CV ou d'un contrat — s'appliquent comme d'habitude).
"""
import os
import threading
from contextlib import contextmanager

from ..db import now_iso
from .pages import REMOVED

_LOCK = threading.Lock()
AUTO = "auto"
# champ de la fiche → type(s) de pièce proposés pour un ajout manuel (le premier est proposé par défaut)
FIELD_TYPES = {
    "cv": ["CV"], "diplome_ok": ["DIPLOME"], "cin": ["CIN"], "rib": ["RIB"], "contrat": ["CONTRAT"],
    "attest_m": ["ATT_TRAVAIL", "ATT_ORDRE"], "piece_i": ["AUTORISATION", "ENGAGEMENT", "ATT_ORDRE", "ATT_RETRAITE"],
    "aut_verdict": ["AUTORISATION"],
}


def doc_types():
    from ocr_dossiers import config as C
    return [{"typ": t, "label": C.DOC_LABEL[t]} for t in C.DOC_TYPES]


def check_type(typ):
    from ocr_dossiers import config as C
    if typ != AUTO and typ not in C.DOC_TYPES:
        raise ValueError("Type de pièce inconnu.")
    return typ


def set_page_type(db, doc_id, page_no, typ):
    """page_no None = toute la pièce ; typ « auto » = retour au classement automatique."""
    check_type(typ)
    if not db.one("SELECT 1 FROM document WHERE id=?", (doc_id,)):
        raise ValueError("Pièce introuvable.")
    with db.tx() as c:
        if page_no is None:
            c.execute("UPDATE page_type_override SET active=0 WHERE document_id=? AND active=1 AND typ<>?",
                      (doc_id, REMOVED))
        else:
            c.execute("UPDATE page_type_override SET active=0 WHERE document_id=? AND page_no=? AND active=1 AND typ<>?",
                      (doc_id, page_no, REMOVED))
        if typ != AUTO:
            c.execute("INSERT INTO page_type_override(document_id, page_no, typ, created_at) VALUES (?,?,?,?)",
                      (doc_id, page_no, typ, now_iso()))


def overrides_for(db, doc_ids):
    """{(document_id, page_no ou None): type} ; les pages retirées (3.33) sont à part, voir pages.py."""
    if not doc_ids:
        return {}
    q = ",".join("?" * len(doc_ids))
    return {(r["document_id"], r["page_no"]): r["typ"]
            for r in db.q("SELECT document_id, page_no, typ FROM page_type_override WHERE active=1 "
                          f"AND typ<>'{REMOVED}' AND document_id IN ({q}) ORDER BY id", list(doc_ids))}


@contextmanager
def forced_classification(db, docs, pages_by_doc):
    """Pendant l'analyse d'un dossier : le classement du moteur renvoie le type imposé pour les pages concernées."""
    ov = overrides_for(db, [d["id"] for d in docs])
    if not ov:
        yield
        return
    forced = {}
    for d in docs:
        pg = pages_by_doc.get(d["id"])
        if not isinstance(pg, list):
            continue
        for p in pg:
            typ = ov.get((d["id"], p.get("page"))) or ov.get((d["id"], None))
            if typ:
                forced[(d["rel_path"], p.get("text") or "")] = typ
    from ocr_dossiers import extract as E
    with _LOCK:
        original = E.classify

        def classify(text, filename=""):
            typ = forced.get((filename, text or ""))
            if typ:
                _best, scores = original(text, filename)
                return typ, scores
            return original(text, filename)
        E.classify = classify
        try:
            yield
        finally:
            E.classify = original


def reanalyse_now(state, teacher_id, fresh=False):
    """Recalcule le dossier tout de suite si toutes ses pièces sont déjà lues (cache) ; sinon False (lecture OCR).
    fresh=True : False aussi si une pièce a été lue selon une règle de lecture dépassée (à relire, D-121)."""
    from . import bundles, referentials
    from .ocr_queue import analyse_and_store, cache_get, fresh_pages
    db = state.db
    docs = bundles.teacher_documents(db, teacher_id)
    pages = {}
    for d in docs:
        pg = fresh_pages(state, d) if fresh else cache_get(state, d["cache_key"])
        if pg is None:
            return False
        pages[d["id"]] = pg
    analyse_and_store(state, teacher_id, docs, pages, None, referentials.grade_table(db))
    return True


def refresh(state, teacher_id):
    """3.13 (D-121) : après une correction manuelle (type de page, changement d'enseignant), le dossier est recalculé
    tout de suite si ses pièces sont lues selon les règles actuelles ; sinon sa lecture OCR est lancée (pièces jamais
    lues ou à relire), et le dossier est recalculé à la fin. Renvoie « recalculé », « lecture » ou « occupé » (un
    traitement tourne déjà : recalcul avec les lectures disponibles, relecture au prochain traitement)."""
    if reanalyse_now(state, teacher_id, fresh=True):
        return "recalculé"
    from . import ocr_queue as Q
    try:
        Q.create_job(state, "sélection", [teacher_id])
        return "lecture"
    except ValueError:
        reanalyse_now(state, teacher_id)
        return "occupé"


def add_document(state, teacher_id, filename, data, typ):
    """Pièce ajoutée à la main sur un champ : chiffrée et rangée comme les autres, rattachée au dossier, type imposé."""
    import hashlib

    from ocr_dossiers import engine

    from . import bundles, verification
    db = state.db
    check_type(typ)
    name = os.path.basename(filename or "piece").strip() or "piece"
    ext = os.path.splitext(name)[1].lower()
    if ext not in engine.SUPPORTED:
        raise ValueError("Format non pris en charge : PDF, image (JPG, PNG, TIFF…) ou Word (.docx).")
    if not data:
        raise ValueError("Le fichier est vide.")
    if not db.one("SELECT 1 FROM teacher WHERE id=?", (teacher_id,)):
        raise ValueError("Enseignant introuvable.")
    sha = hashlib.sha256(data).hexdigest()
    pp = bundles.piece_path(sha)
    verification.store_piece(state, sha, data)
    rel = f"Ajouts manuels/{teacher_id}/{name}"
    with db.tx() as c:
        bid = c.execute("INSERT INTO source_bundle(imported_at, filename, state, n_files, n_new_files, total, progress) "
                        "VALUES (?,?, 'terminé', 1, 1, 1, 1)", (now_iso(), f"Ajout manuel : {name}")).lastrowid
        did = c.execute("INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, piece_path, created_at) "
                        "VALUES (?,?,?,?,?,?,?,?)", (bid, rel, engine._cache_key(data), sha, len(data), ext, pp,
                                                     now_iso())).lastrowid
    bundles.assign(db, did, teacher_id)
    if typ != AUTO:
        set_page_type(db, did, None, typ)
    return did


DSH_DONE = "regle_declaration_honneur"


def fix_declarations(state):
    """Une seule fois (D-143) : dossiers déjà lus où une déclaration sur l'honneur avait été classée « Autorisation » ou
    « Autre » : recalculés depuis le cache, sans relecture OCR. Les types imposés à la main ne changent pas."""
    from ocr_dossiers import extract as E

    from ..logs import audit
    from .bundles import EFFECTIVE_LINKS
    from .ocr_queue import cache_get
    db = state.db
    if db.get_setting(DSH_DONE):
        return 0
    rows = db.q("SELECT d.id, d.rel_path, d.cache_key, p.page_no FROM page p JOIN document d ON d.id=p.document_id "
                "WHERE d.replaced_by IS NULL AND p.typ IN ('AUTORISATION','AUTRE') ORDER BY d.id, p.page_no")
    by_doc = {}
    for r in rows:
        by_doc.setdefault((r["id"], r["rel_path"], r["cache_key"]), set()).add(r["page_no"])
    ov = {k for i in range(0, len(by_doc), 500) for k in overrides_for(db, [d[0] for d in list(by_doc)[i:i + 500]])}
    hit = set()
    for (did, rel, ck), nos in by_doc.items():
        if any((did, n) in ov or (did, None) in ov for n in nos):
            continue
        if any(isinstance(p, dict) and p.get("page") in nos and E.classify(p.get("text") or "", rel)[0] == "ENGAGEMENT"
               for p in cache_get(state, ck) or []):
            hit.add(did)
    tids = sorted({r["teacher_id"] for r in db.q(f"SELECT DISTINCT document_id, teacher_id FROM ({EFFECTIVE_LINKS})")
                   if r["document_id"] in hit})
    n = sum(1 for t in tids if db.one("SELECT 1 FROM result WHERE teacher_id=? AND is_current=1", (t,))
            and reanalyse_now(state, t))
    db.set_setting(DSH_DONE, {"dossiers": n})
    if n:
        audit(db, "déclarations sur l'honneur reclassées (ne comptent plus comme autorisations)", details={"dossiers": n})
    return n
