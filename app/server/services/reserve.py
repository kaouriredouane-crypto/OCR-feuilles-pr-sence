"""Réserve des fichiers non attribués (3.4, D-090).

Un fichier dont l'enseignant n'existe pas dans l'extrait SI peut être « mis en réserve » : il quitte la liste des
fichiers non attribués (vu, traité) mais reste surveillé.
- Il est lu une fois par l'OCR en arrière-plan, quand aucun traitement n'est en cours (cache chiffré habituel).
- Après chaque import SI validé, et dès qu'un fichier en réserve a été lu, il est comparé aux enseignants actifs :
  * correspondance **certaine** → rattaché directement : nom ET prénom dans le nom du fichier (règle du rattachement
    automatique, lien « auto ») ou un seul n° de CIN de l'extrait SI trouvé dans le contenu lu (lien « contenu ») ;
  * correspondance **probable** → proposée (« Confirmer » / « Rejeter ») : nom proche dans le nom du fichier, nom et
    prénom trouvés dans le contenu, ou plusieurs CIN dans le même fichier.
Toutes les écritures passent par le journal des opérations (annulables). Les règles du moteur ne changent pas.
"""
import os
import re

from ocr_dossiers import engine

from ..db import now_iso
from . import bundles

R_FILE = "nom ET prénom dans le nom du fichier"
R_CIN = "n° de CIN trouvé dans le contenu lu"
R_CIN_MULTI = "plusieurs n° de CIN dans le contenu lu"
R_NAME = "nom et prénom trouvés dans le contenu lu"
R_POSSIBLE = "nom proche dans le nom du fichier"

_CIN_RE = re.compile(r"(?<![A-Z0-9])([A-Z]{1,2})[ \-]?(\d{4,7})(?![0-9])")


# ----------------------------------------------------------------------- mise en réserve / retour
def put(db, doc_ids, motif=""):
    """Met en réserve des fichiers non attribués. Renvoie le nombre de fichiers mis en réserve."""
    n = 0
    ts = now_iso()
    linked = _linked_docs(db)
    with db.tx() as c:
        for did in doc_ids:
            if not c.execute("SELECT 1 FROM document WHERE id=? AND replaced_by IS NULL", (did,)).fetchone():
                continue
            if did in linked:
                continue
            row = c.execute("SELECT id, active FROM document_reserve WHERE document_id=?", (did,)).fetchone()
            if row is None:
                c.execute("INSERT INTO document_reserve(document_id, motif, created_at, active) VALUES (?,?,?,1)",
                          (did, (motif or "").strip() or None, ts))
            elif not row["active"]:
                c.execute("UPDATE document_reserve SET active=1, motif=?, created_at=? WHERE id=?",
                          ((motif or "").strip() or None, ts, row["id"]))
            else:
                continue
            n += 1
    return n


def release(db, doc_ids):
    """Remet des fichiers de la réserve dans la liste « Fichiers non attribués »."""
    n = 0
    with db.tx() as c:
        for did in doc_ids:
            n += c.execute("UPDATE document_reserve SET active=0 WHERE document_id=? AND active=1", (did,)).rowcount
    return n


def _linked_docs(db):
    return {r["document_id"] for r in db.q(f"SELECT document_id FROM ({bundles.EFFECTIVE_LINKS})")}


def reserved_docs(db, include_linked=False):
    rows = db.q("SELECT d.*, r.motif, r.created_at AS reserved_at FROM document_reserve r JOIN document d "
                "ON d.id=r.document_id WHERE r.active=1 AND d.replaced_by IS NULL ORDER BY d.rel_path")
    if include_linked:
        return rows
    linked = _linked_docs(db)
    return [r for r in rows if r["id"] not in linked]


# ----------------------------------------------------------------------- lecture OCR de fond
def backlog(state, limit=4, known_read=None):
    """Fichiers en réserve pas encore lus (ni en erreur de lecture). Peu coûteux quand tout est déjà lu."""
    from .ocr_queue import cache_path
    db = state.db
    known = known_read if known_read is not None else set()
    ids = [r["document_id"] for r in db.q("SELECT document_id FROM document_reserve WHERE active=1")]
    ids = [i for i in ids if i not in known]
    if not ids:
        return []
    err = {r["document_id"] for r in db.q("SELECT document_id FROM reserve_read_error")}
    out = []
    for i in ids:
        if i in err:
            known.add(i)
            continue
        d = db.one("SELECT * FROM document WHERE id=? AND replaced_by IS NULL", (i,))
        if d is None or os.path.exists(cache_path(d["cache_key"])):
            known.add(i)
            continue
        out.append(d)
        if len(out) >= limit:
            break
    return out


def mark_read_error(db, doc_id, error):
    with db.tx() as c:
        c.execute("INSERT INTO reserve_read_error(document_id, error, at) VALUES (?,?,?) ON CONFLICT(document_id) "
                  "DO UPDATE SET error=excluded.error, at=excluded.at", (doc_id, error, now_iso()))


def _doc_text(state, doc):
    from .ocr_queue import cache_get
    from .pages import kept, removed
    pages = kept(cache_get(state, doc["cache_key"]), removed(state.db, [doc["id"]]).get(doc["id"]))
    if not pages or isinstance(pages, dict):
        return None
    return "\n".join(p.get("text", "") or "" for p in pages)


# ----------------------------------------------------------------------- détection
def _norm_cin(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def cins_in(text):
    """N° de CIN possibles (1 ou 2 lettres + 4 à 7 chiffres) présents dans un texte lu."""
    t = engine.E.strip_accents(text or "").upper()
    return {a + b for a, b in _CIN_RE.findall(t)}


def find_matches(state, docs=None):
    """Compare les fichiers en réserve aux enseignants actifs. Ne modifie rien.
    Renvoie {doc_id: {"certain": (teacher_id, raison) | None, "probable": [(teacher_id, raison)]}}."""
    db = state.db
    docs = reserved_docs(db) if docs is None else docs
    if not docs:
        return {}
    teachers = db.q("SELECT id, nom, prenom, cin_si FROM teacher WHERE status='actif'")
    by_cin = {}
    for t in teachers:
        k = _norm_cin(t["cin_si"])
        if len(k) >= 5:
            by_cin.setdefault(k, set()).add(t["id"])
    by_first = {}                       # premier mot du nom → enseignants (recherche du nom dans le contenu)
    for t in teachers:
        nt, pt = engine.tokens(t["nom"] or ""), engine.tokens(t["prenom"] or "")
        if nt and pt and len(set(nt) | set(pt)) >= 2:      # 3.33 : « FR FR » serait trouvé dans presque tous les textes
            by_first.setdefault(nt[0], []).append((t["id"], set(nt) | set(pt)))
    ids = [d["id"] for d in docs]
    q = ",".join("?" * len(ids))
    possible = {}
    for r in db.q(f"SELECT l.document_id, l.teacher_id FROM document_link l JOIN teacher t ON t.id=l.teacher_id "
                  f"WHERE l.kind='possible' AND l.active=1 AND t.status='actif' AND l.document_id IN ({q})", ids):
        possible.setdefault(r["document_id"], set()).add(r["teacher_id"])
    removed = {(r["document_id"], r["teacher_id"]) for r in db.q(
        f"SELECT document_id, teacher_id FROM document_link WHERE kind='retiré' AND active=1 AND document_id IN ({q})",
        ids)}
    out = {}
    for d in docs:
        res = {"certain": None, "probable": []}
        seen = set()

        def prob(tid, why, d=d, seen=seen, res=res):
            if tid not in seen and (d["id"], tid) not in removed:
                seen.add(tid)
                res["probable"].append((tid, why))
        text = _doc_text(state, d)
        if text:
            found = set()
            for c in cins_in(text):
                found |= by_cin.get(c, set())
            found = {t for t in found if (d["id"], t) not in removed}
            if len(found) == 1:
                res["certain"] = (next(iter(found)), R_CIN)
                seen |= found
            else:
                for tid in sorted(found):
                    prob(tid, R_CIN_MULTI)
            toks = set(engine.tokens(text))
            for first in toks & by_first.keys():
                for tid, need in by_first[first]:
                    if need <= toks:
                        prob(tid, R_NAME)
        for tid in sorted(possible.get(d["id"], ())):
            prob(tid, R_POSSIBLE)
        if res["certain"] or res["probable"]:
            out[d["id"]] = res
    return out


def apply_matches(db, matches):
    """Écrit les résultats de find_matches : liens « contenu » (certains) et propositions (probables).
    Une proposition rejetée ou confirmée n'est jamais reproposée. Renvoie {"auto": n, "proposals": n}."""
    ts = now_iso()
    n_auto = n_prop = 0
    with db.tx() as c:
        for did, res in matches.items():
            if res["certain"]:
                tid, why = res["certain"]
                c.execute("INSERT INTO document_link(document_id, teacher_id, kind, created_at) VALUES (?,?, 'contenu', ?) "
                          "ON CONFLICT(document_id, teacher_id, kind) DO UPDATE SET active=1", (did, tid, ts))
                _upsert_match(c, did, tid, why, "auto", ts)
                c.execute("UPDATE reserve_match SET state='sans objet', decided_at=? WHERE document_id=? AND "
                          "teacher_id<>? AND state='proposé'", (ts, did, tid))
                n_auto += 1
                continue
            for tid, why in res["probable"]:
                prev = c.execute("SELECT state FROM reserve_match WHERE document_id=? AND teacher_id=?",
                                 (did, tid)).fetchone()
                if prev is None:
                    c.execute("INSERT INTO reserve_match(document_id, teacher_id, reason, state, created_at) "
                              "VALUES (?,?,?, 'proposé', ?)", (did, tid, why, ts))
                    n_prop += 1
    return {"auto": n_auto, "proposals": n_prop}


def _upsert_match(c, did, tid, why, state, ts):
    prev = c.execute("SELECT id FROM reserve_match WHERE document_id=? AND teacher_id=?", (did, tid)).fetchone()
    if prev is None:
        c.execute("INSERT INTO reserve_match(document_id, teacher_id, reason, state, created_at, decided_at) "
                  "VALUES (?,?,?,?,?,?)", (did, tid, why, state, ts, ts))
    else:
        c.execute("UPDATE reserve_match SET reason=?, state=?, decided_at=? WHERE id=?", (why, state, ts, prev["id"]))


def record_filename_links(db, before_unlinked):
    """Fichiers de la réserve rattachés par la règle du nom de fichier (nom ET prénom) lors du dernier rapprochement :
    mémorisés comme « rattachés automatiquement » pour vous être signalés."""
    if not before_unlinked:
        return 0
    ts = now_iso()
    n = 0
    q = ",".join("?" * len(before_unlinked))
    rows = db.q(f"SELECT DISTINCT e.document_id, e.teacher_id FROM ({bundles.EFFECTIVE_LINKS}) e "
                f"WHERE e.document_id IN ({q})", list(before_unlinked))
    with db.tx() as c:
        for r in rows:
            k = c.execute("SELECT kind FROM document_link WHERE document_id=? AND teacher_id=? AND active=1 "
                          "AND kind IN ('auto','contenu','manuel') ORDER BY kind='auto' DESC LIMIT 1",
                          (r["document_id"], r["teacher_id"])).fetchone()
            if k and k["kind"] == "auto":
                _upsert_match(c, r["document_id"], r["teacher_id"], R_FILE, "auto", ts)
                n += 1
    return n


def _drop_single_word(db):
    """3.33 : propositions déjà faites sur un nom réduit à un seul mot (nom = prénom) : sans objet."""
    rows = db.q("SELECT m.id, t.nom, t.prenom FROM reserve_match m JOIN teacher t ON t.id=m.teacher_id "
                "WHERE m.state='proposé' AND m.reason=?", (R_NAME,))
    ids = [r["id"] for r in rows if len(set(engine.tokens(r["nom"] or "")) | set(engine.tokens(r["prenom"] or ""))) < 2]
    if ids:
        with db.tx() as c:
            for i in ids:
                c.execute("UPDATE reserve_match SET state='sans objet', decided_at=? WHERE id=?", (now_iso(), i))


def detect(state, docs=None):
    """Rapprochement complet de la réserve (à appeler dans une opération du journal). Renvoie les compteurs."""
    _drop_single_word(state.db)
    res = apply_matches(state.db, find_matches(state, docs))
    return res


def after_si_import(state, before_unlinked):
    """Après un import SI validé (dans la même opération) : rattachements par le nom de fichier mémorisés, puis
    recherche dans le contenu lu."""
    n_file = record_filename_links(state.db, before_unlinked)
    res = detect(state)
    return {"auto": res["auto"] + n_file, "proposals": res["proposals"]}


# ----------------------------------------------------------------------- décisions
def decide(db, match_id, accept):
    m = db.one("SELECT * FROM reserve_match WHERE id=?", (match_id,))
    if not m or m["state"] != "proposé":
        raise ValueError("Cette proposition n'est plus d'actualité : rechargez la page.")
    ts = now_iso()
    if accept:
        bundles.assign(db, m["document_id"], m["teacher_id"])
    with db.tx() as c:
        c.execute("UPDATE reserve_match SET state=?, decided_at=? WHERE id=?",
                  ("confirmé" if accept else "rejeté", ts, match_id))
        if accept:                          # les autres propositions pour ce fichier deviennent sans objet
            c.execute("UPDATE reserve_match SET state='sans objet', decided_at=? WHERE document_id=? AND id<>? "
                      "AND state='proposé'", (ts, m["document_id"], match_id))
    return m


# ----------------------------------------------------------------------- affichage
def listing(state):
    from .ocr_queue import cache_path
    db = state.db
    docs = reserved_docs(db)
    err = {r["document_id"]: r["error"] for r in db.q("SELECT document_id, error FROM reserve_read_error")}
    props = {}
    for r in db.q("SELECT m.id, m.document_id, m.reason, t.id AS teacher_id, t.nom, t.prenom, t.departement "
                  "FROM reserve_match m JOIN teacher t ON t.id=m.teacher_id WHERE m.state='proposé' "
                  "AND t.status='actif' ORDER BY m.id"):
        props.setdefault(r["document_id"], []).append(r)
    rows, n_read = [], 0
    for d in docs:
        read = "illisible" if d["id"] in err else ("lu" if os.path.exists(cache_path(d["cache_key"])) else "à lire")
        n_read += read != "à lire"
        rows.append({"id": d["id"], "rel_path": d["rel_path"], "size": d["size"], "ext": d["ext"],
                     "motif": d["motif"], "reserved_at": d["reserved_at"], "read": read, "error": err.get(d["id"]),
                     "proposals": props.get(d["id"], [])})
    auto = db.q("SELECT m.decided_at, m.reason, d.rel_path, t.id AS teacher_id, t.nom, t.prenom FROM reserve_match m "
                "JOIN document d ON d.id=m.document_id JOIN teacher t ON t.id=m.teacher_id "
                "WHERE m.state IN ('auto','confirmé') ORDER BY m.decided_at DESC, m.id DESC LIMIT 50")
    return {"rows": rows, "total": len(rows), "read": n_read, "to_read": len(rows) - n_read,
            "proposals": sum(len(v) for k, v in props.items() if k in {r["id"] for r in rows}),
            "recent": auto}
