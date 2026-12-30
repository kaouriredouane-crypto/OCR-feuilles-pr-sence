"""Import des ZIP OneDrive (ou dossiers) et rattachement des fichiers aux enseignants.

Le rattachement applique la règle du moteur (Annexe A1) via `engine.match_files`, sans la modifier : un index
des mots des noms de fichiers sert seulement à présélectionner les fichiers candidats (même critère : mot exact
ou similarité ≥ 88 % pour les mots de 5 lettres et plus), puis `match_files` décide.
Liens : `auto` (moteur), `possible` (nom sans prénom), `manuel` (ajout par l'utilisateur),
`retiré` (l'utilisateur a retiré un rattachement automatique ; il n'est jamais remis automatiquement).
"""
import datetime as dt
import hashlib
import logging
import os
import threading

from ocr_dossiers import engine

from .. import crypto, paths
from ..db import now_iso

log = logging.getLogger(__name__)


def piece_path(sha):
    return os.path.join("pieces", sha[:2], sha + ".bin")


def piece_aad(sha):
    return b"piece|" + sha.encode()


def read_piece(state, doc):
    if not doc["piece_path"]:                     # 3.27 (D-136) : pièce effacée au terme de sa durée de conservation
        raise ValueError("Cette pièce a été effacée au terme de sa durée de conservation (procès-verbal d'effacement).")
    return crypto.read_encrypted(os.path.join(paths.data_dir(), doc["piece_path"]), state.keys["pieces"],
                                 piece_aad(doc["sha256"]))


def suggestion():
    try:
        z = engine.latest_zip_in_downloads()
    except Exception:
        z = None
    if not z:
        return None
    st = os.stat(z)
    return {"path": z, "name": os.path.basename(z), "size": st.st_size, "mtime": st.st_mtime}


# ----------------------------------------------------------------------- import
def start_import(state, path, display_name=None, delete_after=False, prefix="", then=None, only=None,
                 dates=None):
    """prefix : préfixe ajouté aux chemins relatifs (dossier surveillé dont les imports précédents venaient d'un ZIP
    contenant le dossier parent, 3.19) ; then(bid) : appelé après un import réussi (lecture automatique) ;
    only : chemins (préfixés) à lire — les autres fichiers du dossier sont connus et inchangés : ils ne sont pas relus
    (dossier Drive « à la demande » : pas de téléchargement), mais comptent comme présents ;
    dates : {chemin préfixé : (date du fichier, arrivée sur ce PC)} relevées par la surveillance (3.28.2, D-139)."""
    if not os.path.exists(path):
        raise ValueError("Fichier ou dossier introuvable : " + path)
    db = state.db
    name = display_name or os.path.basename(path.rstrip("/\\"))
    with db.tx() as c:
        c.execute("INSERT INTO source_bundle(imported_at, filename, original_path, state) VALUES (?,?,?, 'en cours')",
                  (now_iso(), name, path))
        bid = c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
    t = threading.Thread(target=_run_import, args=(state, bid, path, delete_after, prefix, then, only, dates), daemon=True,
                         name=f"bundle-{bid}")
    t.start()
    return bid, t


def _run_import(state, bid, path, delete_after, prefix="", then=None, only=None, dates=None):
    db = state.db
    from . import operations as OPS  # journal des opérations : import annulable (fil d'arrière-plan)
    name = db.val("SELECT filename FROM source_bundle WHERE id=?", (bid,)) or "pièces"
    try:
        with OPS.operation(db, "import_pieces", f"Import des pièces « {name} »", {"bundle_id": bid}) as op:
            with db.tx() as c:
                c.execute("UPDATE source_bundle SET state='en cours' WHERE id=?", (bid,))
            # dossier envoyé par le navigateur : copie temporaire, ses dates sont celles de l'envoi → non gardées
            import_into(state, bid, path, prefix, only, dates, keep_dates=not (delete_after and os.path.isdir(path)))
            rematch(db)
            from . import anomalies  # 3.5.1 : rattachements automatiques douteux signalés
            anomalies.compute(db)
            with db.tx() as c:
                c.execute("UPDATE source_bundle SET state='terminé' WHERE id=?", (bid,))
            b = db.one("SELECT n_files, n_new_files, n_moved, n_absent FROM source_bundle WHERE id=?", (bid,))
            if b:
                op["label"] += f" : {b['n_files']} fichier(s), dont {b['n_new_files']} nouveau(x)"
                if b["n_moved"]:
                    op["label"] += f", {b['n_moved']} déplacé(s) ou renommé(s)"
                if b["n_absent"]:
                    op["label"] += f", {b['n_absent']} absent(s) du dossier"
        if then is not None:
            try:
                then(bid)
            except Exception:
                log.exception("suite de l'import")
        elif state.watch is not None:              # ZIP ou dossier importé à la main : liste du dossier surveillé à refaire
            state.watch.check_soon()
    except Exception as e:                                    # message lisible pour l'utilisateur
        if isinstance(e, ValueError):                         # fichier refusé (ZIP endommagé…) : pas un bug (D-113)
            log.warning("import ZIP refusé : %s", type(e).__name__)
        else:
            log.exception("import ZIP")
        msg = "ZIP illisible ou endommagé" if "zip" in type(e).__name__.lower() else str(e)
        with db.tx() as c:
            c.execute("UPDATE source_bundle SET state='erreur', error=? WHERE id=?", (msg, bid))
    finally:
        if delete_after:                       # copie envoyée par le navigateur : supprimée après import
            try:
                if os.path.isdir(path):
                    import shutil
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    os.remove(path)
            except OSError:
                pass


def _file_date(src, k):
    """Date du fichier (dernière modification) en ISO UTC : sur le disque, ou celle inscrite dans le ZIP."""
    try:
        if src.is_zip:
            y = src.zf.getinfo(k).date_time
            if y[0] <= 1980:                       # date absente du ZIP
                return None
            ts = dt.datetime(*y).timestamp()       # heure locale dans un ZIP
        else:
            ts = os.stat(k).st_mtime
        return dt.datetime.fromtimestamp(ts, dt.UTC).isoformat(timespec="seconds")
    except (OSError, ValueError, KeyError, OverflowError):
        return None


def import_into(state, bid, path, prefix="", only=None, dates=None, keep_dates=True):
    from . import verification
    db = state.db
    if path.lower().endswith(".zip"):
        from ..fileio import check_zip_file  # pièces surdimensionnées / archive piégée : refus
        check_zip_file(path)
    src = engine.Source(path)
    files = [(prefix + n, k) for n, k in src.files] if prefix else src.files
    sha_file = hashlib.sha256()
    if os.path.isfile(path):
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                sha_file.update(chunk)
    with db.tx() as c:
        c.execute("UPDATE source_bundle SET total=?, n_ignored=?, ignored_json=?, sha256=?, size=? WHERE id=?",
                  (len(files), len(src.ignored), _json(src.ignored), sha_file.hexdigest(),
                   os.path.getsize(path) if os.path.isfile(path) else None, bid))
    new = 0
    gone = _covered_missing(db, bid, {n for n, _ in files})
    moved_by_sha = {}
    for d in gone.values():
        moved_by_sha.setdefault(d["sha256"], []).append(d)
    n_moved = 0
    for i, (name, k) in enumerate(files, 1):
        if only is not None and name not in only:
            continue
        data = src.read(k)
        sha = hashlib.sha256(data).hexdigest()
        same = db.one("SELECT id, piece_path FROM document WHERE rel_path=? AND sha256=? AND replaced_by IS NULL",
                      (name, sha))
        if same:
            if same["piece_path"]:                  # 3.32 (D-145) : exemplaire absent ou abîmé sur ce PC, remis en état
                verification.store_piece(state, sha, data)
            with db.tx() as c:                      # de retour dans le dossier : plus « absente »
                c.execute("UPDATE document SET absent_since=NULL WHERE id=? AND absent_since IS NOT NULL", (same["id"],))
        # 3.12 : même contenu qu'une pièce connue qui n'est plus à son ancien emplacement : déplacée ou renommée
        prev = None
        if not same and moved_by_sha.get(sha):
            olds = moved_by_sha[sha]
            prev = next((d for d in olds if os.path.basename(d["rel_path"]) == os.path.basename(name)), olds[0])
            olds.remove(prev)
            gone.pop(prev["id"], None)
            n_moved += 1
        if not same:
            fdate, arrived = (dates or {}).get(name) or (_file_date(src, k) if keep_dates else None, None)
            pp = piece_path(sha)
            verification.store_piece(state, sha, data)
            with db.tx() as c:
                c.execute("INSERT INTO document(bundle_id, rel_path, cache_key, sha256, size, ext, piece_path, "
                          "created_at, file_date, arrived_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (bid, name, engine._cache_key(data), sha, len(data),
                           os.path.splitext(name)[1].lower(), pp, now_iso(), fdate, arrived))
                did = c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
                # nouvelle version d'un fichier déjà connu (même chemin) : remplace l'ancienne,
                # en gardant les rattachements faits à la main
                olds = c.execute("SELECT id FROM document WHERE rel_path=? AND id<>? AND replaced_by IS NULL",
                                 (name, did)).fetchall()
                if prev is not None:
                    olds = list(olds) + [{"id": prev["id"]}]
                    from . import pages
                    pages.carry_over(c, prev["id"], did)      # 3.33 : même contenu, pages retirées conservées
                for old in olds:
                    c.execute("UPDATE document SET replaced_by=? WHERE id=?", (did, old["id"]))
                    for ln in c.execute("SELECT teacher_id, kind FROM document_link WHERE document_id=? AND active=1 "
                                        "AND kind IN ('manuel','retiré')", (old["id"],)).fetchall():
                        c.execute("INSERT OR IGNORE INTO document_link(document_id, teacher_id, kind, created_at) "
                                  "VALUES (?,?,?,?)", (did, ln["teacher_id"], ln["kind"], now_iso()))
            if prev is None:
                new += 1
        if i % 25 == 0 or i == len(files):
            with db.tx() as c:
                c.execute("UPDATE source_bundle SET progress=?, n_files=?, n_new_files=?, n_moved=? WHERE id=?",
                          (i, i, new, n_moved, bid))
    with db.tx() as c:                              # fichiers non relus (only) compris
        c.execute("UPDATE source_bundle SET progress=?, n_files=?, n_new_files=?, n_moved=? WHERE id=?",
                  (len(files), len(files), new, n_moved, bid))
    _mark_absent(db, bid, gone)


def _covered_missing(db, bid, names):
    """3.12 : pièces d'un import précédent du MÊME dossier qui n'y sont plus. Un import précédent est « le même
    dossier » si au moins la moitié de ses pièces encore en vigueur sont retrouvées, au même chemin, dans le nouvel
    import (un ZIP de quelques fichiers ajoutés ne fait donc rien signaler). {document_id: ligne}."""
    rows = db.q("SELECT id, bundle_id, rel_path, sha256 FROM document WHERE replaced_by IS NULL AND bundle_id<>?",
                (bid,))
    by_bundle = {}
    for r in rows:
        by_bundle.setdefault(r["bundle_id"], []).append(r)
    out = {}
    for docs in by_bundle.values():
        found = sum(1 for d in docs if d["rel_path"] in names)
        if found * 2 >= len(docs) and found:
            out.update({d["id"]: d for d in docs if d["rel_path"] not in names})
    return out


def _mark_absent(db, bid, gone):
    ts = now_iso()
    with db.tx() as c:
        for did in gone:
            c.execute("UPDATE document SET absent_since=? WHERE id=? AND absent_since IS NULL", (ts, did))
        c.execute("UPDATE source_bundle SET n_absent=? WHERE id=?", (len(gone), bid))


def _json(o):
    from ..db import dumps
    return dumps(o)


# ----------------------------------------------------------------------- rattachement
class _Index:
    """Index des mots des noms de fichiers → fichiers (présélection, même critère que le moteur)."""

    def __init__(self, files):
        self.by_tok = {}
        for idx, (name, _k) in enumerate(files):
            for t in set(engine.tokens(name)):
                self.by_tok.setdefault(t, set()).add(idx)
        self.long = [t for t in self.by_tok if len(t) >= 5]
        self.cache = {}

    def files_for(self, tok):
        if tok in self.cache:
            return self.cache[tok]
        res = set(self.by_tok.get(tok, ()))
        if len(tok) >= 5:
            from rapidfuzz import fuzz, process
            for cand, _s, _i in process.extract(tok, self.long, scorer=fuzz.ratio, score_cutoff=88, limit=None):
                res |= self.by_tok[cand]
        self.cache[tok] = res
        return res


def compute_matches(teachers, files):
    """teachers : [(id, nom, prénom)], files : [(nom_fichier, clé)].
    Renvoie (auto {clé: {teacher_id}}, possible {clé: {teacher_id}}) — décisions de engine.match_files."""
    idx = _Index(files)
    auto, possible = {}, {}
    for tid, nom, prenom in teachers:
        nt = engine.tokens(nom)
        if not nt:
            continue
        cands = None
        for t in nt:
            s = idx.files_for(t)
            cands = s if cands is None else cands & s
            if not cands:
                break
        if not cands:
            continue
        sub = [files[i] for i in sorted(cands)]
        by_t, poss, _un = engine.match_files([(nom, prenom)], sub)
        for _name, k in by_t[0]:
            auto.setdefault(k, set()).add(tid)
        names = set(poss[0])
        for name, k in sub:
            if name in names:
                possible.setdefault(k, set()).add(tid)
    return auto, possible


def rematch(db):
    """Recalcule les rattachements automatiques des fichiers courants avec les enseignants actifs."""
    teachers = [(t["id"], t["nom"] or "", t["prenom"] or "")
                for t in db.q("SELECT id, nom, prenom FROM teacher WHERE status='actif'")]
    active_ids = {t[0] for t in teachers}
    docs = db.q("SELECT id, rel_path FROM document WHERE replaced_by IS NULL")
    files = [(d["rel_path"], d["id"]) for d in docs]
    auto, possible = compute_matches(teachers, files)
    links = db.q("SELECT id, document_id, teacher_id, kind, active FROM document_link "
                 "WHERE kind IN ('auto','possible')")
    existing = {(ln["document_id"], ln["teacher_id"], ln["kind"]): ln for ln in links}
    ts = now_iso()
    with db.tx() as c:
        for kind, want in (("auto", auto), ("possible", possible)):
            desired = {(d, t) for d, ts_ in want.items() for t in ts_}
            for d, t in desired:
                ln = existing.get((d, t, kind))
                if ln is None:
                    c.execute("INSERT INTO document_link(document_id, teacher_id, kind, created_at) VALUES (?,?,?,?)",
                              (d, t, kind, ts))
                elif not ln["active"]:
                    c.execute("UPDATE document_link SET active=1 WHERE id=?", (ln["id"],))
            for (d, t, k), ln in existing.items():
                if k == kind and ln["active"] and t in active_ids and (d, t) not in desired:
                    c.execute("UPDATE document_link SET active=0 WHERE id=?", (ln["id"],))
    return len(auto)


EFFECTIVE_LINKS = """
SELECT l.document_id, l.teacher_id FROM document_link l JOIN document d ON d.id = l.document_id
WHERE d.replaced_by IS NULL AND l.active = 1 AND (
  l.kind = 'manuel' OR (l.kind IN ('auto','contenu') AND NOT EXISTS (
    SELECT 1 FROM document_link r WHERE r.document_id = l.document_id AND r.teacher_id = l.teacher_id
    AND r.kind = 'retiré' AND r.active = 1)))
"""


def teacher_documents(db, tid, copies=False):
    """Pièces du dossier. 3.40.1 (D-159, accord de l'utilisateur du 29/12/2026) : un même contenu (même empreinte)
    rattaché plusieurs fois (deux imports, deux dossiers) ne compte qu'une fois ; l'exemplaire gardé est celui rattaché à
    la main, sinon le premier importé. Une pièce retirée du dossier l'est avec tous ses exemplaires rattachés
    automatiquement. Rien n'est effacé : copies=True rend aussi les exemplaires écartés."""
    docs = db.q(f"SELECT DISTINCT d.* FROM ({EFFECTIVE_LINKS}) e JOIN document d ON d.id = e.document_id "
                "WHERE e.teacher_id = ? ORDER BY d.rel_path", (tid,))
    if copies:
        return docs
    manual = {r["document_id"] for r in db.q("SELECT document_id FROM document_link WHERE teacher_id=? AND active=1 "
                                             "AND kind='manuel'", (tid,))}
    retired = {r["sha256"] for r in db.q("SELECT d.sha256 FROM document_link l JOIN document d ON d.id=l.document_id "
                                         "WHERE l.teacher_id=? AND l.active=1 AND l.kind='retiré'", (tid,))}
    keep = {}
    for d in sorted(docs, key=lambda d: (d["id"] not in manual, d["id"])):
        if d["sha256"] in retired and d["id"] not in manual:
            continue
        keep.setdefault(d["sha256"], d)
    kept = {d["id"] for d in keep.values()}
    return [d for d in docs if d["id"] in kept]


def same_name_versions(docs):
    """3.40.1 (D-159) : noms de fichier portés par plusieurs pièces de contenus différents dans un même dossier
    {nom: nombre de versions} ; l'utilisateur choisit la bonne pièce."""
    by = {}
    for d in docs:
        by.setdefault(os.path.basename(d["rel_path"]).lower(), (os.path.basename(d["rel_path"]), set()))[1].add(d["sha256"])
    return {name: len(shas) for name, shas in by.values() if len(shas) > 1}


def teacher_possible(db, tid):
    return [r["rel_path"] for r in db.q(
        "SELECT d.rel_path FROM document_link l JOIN document d ON d.id=l.document_id "
        "WHERE l.teacher_id=? AND l.kind='possible' AND l.active=1 AND d.replaced_by IS NULL", (tid,))]


def unassigned(db):
    """Fichiers sans enseignant, hors réserve (3.4) ; avec la suggestion « nom proche » du rattachement automatique."""
    rows = db.q(f"SELECT d.id, d.rel_path, d.size, d.bundle_id, d.ext FROM document d WHERE d.replaced_by IS NULL "
                f"AND d.id NOT IN (SELECT document_id FROM ({EFFECTIVE_LINKS})) "
                f"AND d.id NOT IN (SELECT document_id FROM document_reserve WHERE active=1) ORDER BY d.rel_path")
    sug = {}
    for r in db.q("SELECT l.document_id, t.id, t.nom, t.prenom, t.departement FROM document_link l "
                  "JOIN teacher t ON t.id=l.teacher_id WHERE l.kind='possible' AND l.active=1 AND t.status='actif'"):
        sug.setdefault(r["document_id"], []).append({"id": r["id"], "nom": r["nom"], "prenom": r["prenom"],
                                                     "departement": r["departement"]})
    for r in rows:
        r["suggestions"] = sug.get(r["id"], [])[:3]
    return rows


def assign(db, doc_id, teacher_id):
    with db.tx() as c:
        c.execute("UPDATE document_link SET active=0 WHERE document_id=? AND teacher_id=? AND kind='retiré'",
                  (doc_id, teacher_id))
        c.execute("INSERT INTO document_link(document_id, teacher_id, kind, created_at) VALUES (?,?, 'manuel', ?) "
                  "ON CONFLICT(document_id, teacher_id, kind) DO UPDATE SET active=1", (doc_id, teacher_id, now_iso()))


def unassign(db, doc_id, teacher_id):
    with db.tx() as c:
        c.execute("UPDATE document_link SET active=0 WHERE document_id=? AND teacher_id=? AND kind='manuel'",
                  (doc_id, teacher_id))
        c.execute("INSERT INTO document_link(document_id, teacher_id, kind, created_at) VALUES (?,?, 'retiré', ?) "
                  "ON CONFLICT(document_id, teacher_id, kind) DO UPDATE SET active=1", (doc_id, teacher_id, now_iso()))


# ---- rattachements automatiques à vérifier (3.5.1, D-101) : la règle (nom ET prénom présents, dans n'importe quel ordre)
# ne change pas ; les cas douteux sont signalés pour décision (anomalie « Rattachement automatique à vérifier »).
R_ORDER = ("prénom avant nom dans le nom du fichier (ex. prénom composé d'une autre personne : « NOM Mohamed Amine » "
           "pour AMINE Mohamed)")
R_MULTI = "le même fichier est aussi rattaché automatiquement à"


def _reversed(rel_path, nom, prenom):
    """Vrai si aucune occurrence du nom n'est suivie d'une occurrence du prénom dans le chemin du fichier."""
    toks = engine.tokens(rel_path)
    nt, pt = engine.tokens(nom or ""), engine.tokens(prenom or "")
    if not nt or not pt:
        return False
    ni = [i for i, t in enumerate(toks) if any(engine._tok_match(n, t) for n in nt)]
    pi = [i for i, t in enumerate(toks) if any(engine._tok_match(q, t) for q in pt)]
    if not ni or not pi:
        return False
    return not any(p > n for n in ni for p in pi)


def doubtful_links(db, teacher_ids=None):
    """{teacher_id: [(document_id, rel_path, raison)]} pour les liens seulement automatiques (ni confirmés à la main,
    ni retirés) dont le nom de fichier est ambigu."""
    rows = db.q("""SELECT l.document_id, l.teacher_id, d.rel_path, t.nom, t.prenom FROM document_link l
        JOIN document d ON d.id=l.document_id JOIN teacher t ON t.id=l.teacher_id
        WHERE l.kind='auto' AND l.active=1 AND d.replaced_by IS NULL AND t.status='actif'
        AND NOT EXISTS (SELECT 1 FROM document_link m WHERE m.document_id=l.document_id AND m.teacher_id=l.teacher_id
                        AND m.kind IN ('manuel','retiré') AND m.active=1)""")
    by_doc = {}
    for r in rows:
        by_doc.setdefault(r["document_id"], []).append(r)
    out = {}
    for r in rows:
        if teacher_ids is not None and r["teacher_id"] not in teacher_ids:
            continue
        others = [f"{o['nom']} {o['prenom']}" for o in by_doc[r["document_id"]] if o["teacher_id"] != r["teacher_id"]]
        why = None
        if others:
            why = f"{R_MULTI} {', '.join(others[:3])}"
        elif _reversed(r["rel_path"], r["nom"], r["prenom"]):
            why = R_ORDER
        if why:
            out.setdefault(r["teacher_id"], []).append((r["document_id"], r["rel_path"], why))
    return out


def confirm_link(db, doc_id, teacher_id):
    """« C'est bien lui » : le lien automatique devient un rattachement confirmé (plus signalé)."""
    # 3.41.1 (D-165) : copies=True ; un exemplaire en double écarté de l'affichage (3.40.1) reste rattaché au dossier
    if doc_id not in {d["id"] for d in teacher_documents(db, teacher_id, copies=True)}:
        raise ValueError("Cette pièce n'est plus rattachée à ce dossier : rechargez la fiche.")
    assign(db, doc_id, teacher_id)
