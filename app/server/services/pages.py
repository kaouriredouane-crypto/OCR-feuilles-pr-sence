"""Pages retirées d'une pièce, ou envoyées dans le dossier d'un autre enseignant (3.33, D-147).

Même principe que la suppression d'un fichier (D-105) : rien n'est effacé du disque. Une page retirée est une ligne
« RETIREE » de `page_type_override` ; elle ne compte plus nulle part (contrôles, recherche, partages, visionneuse) et la
pièce extraite est reconstruite sans elle. Elle se remet à tout moment. PDF seulement : une image n'a qu'une page.
"""
import io
import os

from ..db import now_iso
from . import bundles

REMOVED = "RETIREE"


def removed(db, doc_ids=None):
    """{document_id: {n° de page}} des pages retirées (de toutes les pièces si doc_ids est None)."""
    sql, args = "SELECT document_id, page_no FROM page_type_override WHERE active=1 AND typ=?", [REMOVED]
    if doc_ids is not None:
        if not doc_ids:
            return {}
        sql += f" AND document_id IN ({','.join('?' * len(doc_ids))})"
        args += list(doc_ids)
    out = {}
    for r in db.q(sql, args):
        out.setdefault(r["document_id"], set()).add(r["page_no"])
    return out


def kept(pages, gone):
    """Pages lues (cache OCR) sans les pages retirées ; toute autre valeur (None, erreur) est rendue telle quelle."""
    if not gone or not isinstance(pages, list):
        return pages
    return [p for p in pages if p.get("page") not in gone]


def carry_over(c, old_id, new_id):
    """Même contenu retrouvé sous un autre nom (fichier renommé ou déplacé sur le Drive) : pages retirées conservées."""
    c.execute("INSERT INTO page_type_override(document_id, page_no, typ, created_at) SELECT ?, page_no, typ, created_at "
              "FROM page_type_override WHERE document_id=? AND active=1 AND typ=?", (new_id, old_id, REMOVED))


# ----------------------------------------------------------------------- fichier sans les pages retirées
def _open(data):
    import fitz
    try:
        pdf = fitz.open(stream=data, filetype="pdf")
    except Exception:
        raise ValueError("Ce PDF est illisible : ses pages ne peuvent pas être modifiées.") from None
    if pdf.needs_pass:
        raise ValueError("Ce PDF est protégé par un mot de passe : ses pages ne peuvent pas être modifiées.")
    return pdf


def _subset(data, keep):
    """PDF réduit aux pages `keep` (numérotées à partir de 1) ; le contenu des autres n'y figure plus du tout."""
    with _open(data) as pdf:
        pdf.select([n - 1 for n in keep])
        out = io.BytesIO()
        pdf.save(out, garbage=4, deflate=True)
        return out.getvalue()


def read_modified(state, doc):
    """La pièce telle qu'elle est dans l'application : sans ses pages retirées. Sinon le fichier d'origine, intact."""
    data = bundles.read_piece(state, doc)
    gone = removed(state.db, [doc["id"]]).get(doc["id"])
    if not gone:
        return data
    with _open(data) as pdf:
        keep = [n for n in range(1, len(pdf) + 1) if n not in gone]
    return _subset(data, keep)


def thumb(state, doc, n):
    """Vignette d'une page (rendu léger, dans le sens de lecture trouvé par l'OCR)."""
    from ocr_dossiers import reader
    from PIL import Image

    from .ocr_queue import cache_get
    with _open(bundles.read_piece(state, doc)) as pdf:
        if not 1 <= n <= len(pdf):
            raise ValueError("Page introuvable.")
        page = pdf[n - 1]
        zoom = 300 / max(1, page.rect.width, page.rect.height)
        import fitz
        img = Image.open(io.BytesIO(page.get_pixmap(matrix=fitz.Matrix(zoom, zoom)).tobytes("png"))).convert("RGB")
    p = next((x for x in cache_get(state, doc["cache_key"]) or [] if isinstance(x, dict) and x.get("page") == n), {})
    if p.get("rot") and p.get("method") == "ocr":
        img = reader._rotate(img, p["rot"]).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# ----------------------------------------------------------------------- retirer, remettre, envoyer ailleurs
def _owners(db, did):
    return sorted(r["teacher_id"] for r in db.q(f"SELECT DISTINCT teacher_id FROM ({bundles.EFFECTIVE_LINKS}) e "
                                                "WHERE e.document_id=?", (did,)))


def _doc(db, did):
    d = db.one("SELECT * FROM document WHERE id=? AND replaced_by IS NULL", (did,))
    if not d:
        raise ValueError("Pièce introuvable (supprimée ou remplacée ?) : rechargez la page.")
    if (d["ext"] or "").lower() != ".pdf":
        raise ValueError("Seules les pages d'un PDF peuvent être retirées ou déplacées une à une.")
    return d


def _copies(db, doc, owners):
    """La pièce et ses exemplaires identiques rangés dans le(s) même(s) dossier(s) : sinon la page y resterait."""
    rows = db.q("SELECT id FROM document WHERE sha256=? AND replaced_by IS NULL ORDER BY id", (doc["sha256"],))
    return [r["id"] for r in rows if r["id"] == doc["id"] or _owners(db, r["id"]) == owners]


def _checked(state, doc, pages):
    pages = sorted(set(pages))
    if not pages:
        raise ValueError("Cochez au moins une page.")
    data = bundles.read_piece(state, doc)
    with _open(data) as pdf:
        total = len(pdf)
    if pages[0] < 1 or pages[-1] > total:
        raise ValueError("Page introuvable.")
    gone = removed(state.db, [doc["id"]]).get(doc["id"], set())
    if set(pages) & gone:
        raise ValueError("Une de ces pages est déjà retirée : rechargez la page.")
    if len(gone | set(pages)) >= total:
        raise ValueError("Il ne resterait aucune page : supprimez ou déplacez plutôt le fichier entier.")
    return data, pages


def _mark(db, ids, pages):
    with db.tx() as c:
        for i in ids:
            for n in pages:
                c.execute("UPDATE page_type_override SET active=0 WHERE document_id=? AND page_no=? AND active=1 AND typ=?",
                          (i, n, REMOVED))
                c.execute("INSERT INTO page_type_override(document_id, page_no, typ, created_at) VALUES (?,?,?,?)",
                          (i, n, REMOVED, now_iso()))


def recompute(state, tids):
    """Dossiers recalculés aussitôt si leurs pièces sont lues ; sinon une seule lecture OCR est lancée (D-121)."""
    from . import ocr_queue as Q
    from .reclass import reanalyse_now
    need = [t for t in tids if not reanalyse_now(state, t, fresh=True)]
    if need:
        try:
            Q.create_job(state, "sélection", need)
        except ValueError:                      # traitement déjà en cours : recalcul avec les lectures disponibles
            for t in need:
                reanalyse_now(state, t)
    return need


def remove(state, did, pages):
    db = state.db
    d = _doc(db, did)
    _data, pages = _checked(state, d, pages)
    owners = _owners(db, did)
    _mark(db, _copies(db, d, owners), pages)
    return owners, recompute(state, owners)


def restore(state, did, pages):
    db = state.db
    d = _doc(db, did)
    pages = sorted(set(pages) & removed(db, [did]).get(did, set()))
    if not pages:
        raise ValueError("Ces pages sont déjà dans la pièce : rechargez la page.")
    owners = _owners(db, did)
    with db.tx() as c:
        for i in _copies(db, d, owners):
            c.executemany("UPDATE page_type_override SET active=0 WHERE document_id=? AND page_no=? AND active=1 AND typ=?",
                          [(i, n, REMOVED) for n in pages])
    return owners, recompute(state, owners)


def label(pages):
    """[2, 3, 4, 7] → « 2-4, 7 »."""
    out, pages = [], sorted(pages)
    for n in pages:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def move(state, did, pages, to_tid):
    """Les pages forment une nouvelle pièce dans l'autre dossier (déjà lue si l'original l'était), et sont retirées ici."""
    from . import reclass as RC
    from .ocr_queue import cache_get, cache_put
    db = state.db
    d = _doc(db, did)
    data, pages = _checked(state, d, pages)
    owners = _owners(db, did)
    if to_tid in owners:
        raise ValueError("Ces pages sont déjà dans le dossier de cet enseignant : choisissez-en un autre.")
    if not db.one("SELECT 1 FROM teacher WHERE id=? AND status NOT IN ('fusionné','exclu','supprimé')", (to_tid,)):
        raise ValueError("Enseignant introuvable.")
    stem = os.path.splitext(os.path.basename(d["rel_path"]))[0]
    new = RC.add_document(state, to_tid, f"{stem} (p. {label(pages)}).pdf", _subset(data, pages), RC.AUTO)
    n_of = {old: i for i, old in enumerate(pages, 1)}
    # date du fichier d'origine et types imposés à la main : repris
    ov = RC.overrides_for(db, [did])
    with db.tx() as c:
        c.execute("UPDATE document SET file_date=? WHERE id=?", (d["file_date"], new))
    if ov.get((did, None)):
        RC.set_page_type(db, new, None, ov[(did, None)])
    for old, i in n_of.items():
        if ov.get((did, old)):
            RC.set_page_type(db, new, i, ov[(did, old)])
    read = {p.get("page"): p for p in cache_get(state, d["cache_key"]) or [] if isinstance(p, dict)}
    if all(n in read for n in pages):           # mêmes pages, même lecture : pas de nouvelle lecture OCR
        cache_put(state, db.val("SELECT cache_key FROM document WHERE id=?", (new,)),
                  [{**read[n], "page": i} for n, i in n_of.items()])
    _mark(db, _copies(db, d, owners), pages)
    tids = [*owners, to_tid]
    return new, tids, recompute(state, tids)
