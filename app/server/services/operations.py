"""Journal des opérations (version 3.1, D-081 à D-084) : chaque action de l'utilisateur est une opération que l'on
peut annuler, rétablir (annuler l'annulation) et, pour certaines, modifier.

Mécanisme : des déclencheurs SQL enregistrent, pendant une opération, l'état avant / après de chaque ligne modifiée
(table `op_change`). Annuler = remettre l'état « avant » de ces lignes, dans une nouvelle opération (« annulation »)
elle-même enregistrée de la même façon : rien n'est jamais effacé du journal, et une annulation s'annule (« Rétablir »).
Dépendances : une opération plus récente dépend d'une plus ancienne si elle a modifié les mêmes lignes, si elle porte
sur un enseignant créé par l'ancienne, si elle référence une ligne créée par l'ancienne (pièce, import, période), ou
si c'est une validation postérieure à un changement de valeurs du même dossier. L'utilisateur voit la liste et
confirme : tout est annulé ensemble.
"""
import json
from contextlib import contextmanager

from .. import opctx
from ..db import dumps, loads, now_iso

TRACKED = ["teacher", "si_record", "si_change", "si_import", "field_mapping", "duplicate_candidate", "si_exclusion",
           "override", "validation", "anomaly", "source_bundle", "document", "document_link", "result", "activity",
           "activity_import", "period", "authorization_doc", "export_template", "share", "referential_version",
           "settings", "page_type_override", "document_reserve", "reserve_match", "activity_override", "relance",
           "year_archive"]
FK_COLS = {"document_id": "document", "import_id": None, "period_id": "period", "result_id": "result",
           "bundle_id": "source_bundle", "teacher_a": "teacher", "teacher_b": "teacher"}
CHILDREN = {"document": [("page", "document_id")]}      # lignes dérivées non suivies (métadonnées OCR, en cache)
VALUE_TABLES = ("override", "result")
KIND_LABELS = {
    "correction": "Correction", "correction_annulee": "Correction annulée", "validation": "Validation",
    "devalidation": "Validation retirée", "anomalie": "Anomalie", "import_si": "Import SI",
    "import_si_annule": "Import SI annulé", "reactivation": "Profils remis actifs",
    "import_pieces": "Import des pièces", "rattachement": "Rattachement de fichier", "fusion": "Fusion de doublons",
    "doublon": "Doublon", "exclusion": "Qualité de l'extrait SI", "liste_activite": "Liste d'activité",
    "periodes": "Périodes", "traitement": "Traitement OCR", "referentiel": "Référentiel", "parametre": "Paramètre",
    "modele_export": "Modèle d'export", "partage": "Partage", "reprise_v18": "Reprise v1.8", "annulation": "Annulation",
    "modification": "Modification", "export": "Export", "instantane": "Instantané protégé", "compte": "Compte",
    "sauvegarde": "Sauvegarde", "reclassement": "Reclassement de pièce", "ajout_piece": "Pièce ajoutée à la main",
    "pages_piece": "Pages d'une pièce",
    "reserve": "Mise en réserve", "reserve_retour": "Retour de la réserve", "reserve_decision": "Réserve : correspondance",
    "reserve_auto": "Réserve : rattachement automatique",
    "profil": "Profil enseignant", "statut_periode": "Statut par période", "deplacement_piece": "Pièce changée d'enseignant",
    "suppression": "Suppression", "relance": "Relance", "cloture": "Clôture d'année",
    "effacement": "Effacement (conservation)",
}


# ----------------------------------------------------------------------- déclencheurs
def install_triggers(db):
    """(Ré)installe les déclencheurs d'enregistrement : appelée à chaque ouverture, après les migrations."""
    with db.tx() as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='op_change'").fetchone():
            return
        for t in TRACKED:
            cols = [r["name"] for r in c.execute(f"PRAGMA table_info({t})").fetchall()]
            if not cols:
                continue

            def obj(prefix, cols=cols):
                return "json_object(" + ", ".join(f"'{col}', {prefix}.\"{col}\"" for col in cols) + ")"
            for kind in ("ins", "upd", "del"):
                c.execute(f"DROP TRIGGER IF EXISTS cdop_{t}_{kind}")
            c.execute(f"CREATE TRIGGER cdop_{t}_ins AFTER INSERT ON {t} WHEN cd_op() IS NOT NULL BEGIN "
                      f"INSERT INTO op_change(op_id, tbl, row_id, before_json, after_json) "
                      f"VALUES (cd_op(), '{t}', NEW.rowid, NULL, {obj('NEW')}); END")
            c.execute(f"CREATE TRIGGER cdop_{t}_upd AFTER UPDATE ON {t} WHEN cd_op() IS NOT NULL BEGIN "
                      f"INSERT INTO op_change(op_id, tbl, row_id, before_json, after_json) "
                      f"VALUES (cd_op(), '{t}', NEW.rowid, {obj('OLD')}, {obj('NEW')}); END")
            c.execute(f"CREATE TRIGGER cdop_{t}_del AFTER DELETE ON {t} WHEN cd_op() IS NOT NULL BEGIN "
                      f"INSERT INTO op_change(op_id, tbl, row_id, before_json, after_json) "
                      f"VALUES (cd_op(), '{t}', OLD.rowid, {obj('OLD')}, NULL); END")


# ----------------------------------------------------------------------- enregistrement
@contextmanager
def operation(db, kind, label, details=None, reversible=True, reason=None, keep_empty=False):
    """Tout ce qui est écrit dans ce bloc (par ce fil) appartient à l'opération. Imbrication : on rejoint l'opération
    en cours. Une opération réversible sans aucune modification n'est pas conservée (sauf keep_empty)."""
    if opctx.current() is not None:
        yield {"id": opctx.current(), "label": label, "details": details or {}, "nested": True}
        return
    with db.tx() as c:
        oid = c.execute("INSERT INTO operation(at, kind, label, details_json, reversible, reason, user_id) "
                        "VALUES (?,?,?,?,?,?,1)", (now_iso(), kind, label, dumps(details or {}), int(reversible),
                                                   reason)).lastrowid
    op = {"id": oid, "label": label, "details": dict(details or {}), "nested": False}
    opctx.set_current(oid)
    failed = False
    try:
        yield op
    except BaseException:
        failed = True
        raise
    finally:
        opctx.set_current(None)
        _finalize(db, op, keep_empty, failed)


def _finalize(db, op, keep_empty, failed):
    oid = op["id"]
    n = db.val("SELECT count(*) FROM op_change WHERE op_id=?", (oid,)) or 0
    with db.tx() as c:
        if n == 0 and not keep_empty:
            c.execute("DELETE FROM operation WHERE id=?", (oid,))
            return
        label = op["label"] + (" (interrompue)" if failed else "")
        c.execute("UPDATE operation SET label=?, details_json=?, n_changes=? WHERE id=?",
                  (label, dumps(op["details"]), n, oid))
        for tid in _teachers_of(c, oid):
            c.execute("INSERT OR IGNORE INTO op_teacher(op_id, teacher_id) VALUES (?,?)", (oid, tid))


def log(db, kind, label, details=None, reason="action sans retour possible"):
    """Action qui ne peut pas être annulée (fichier sorti de l'application, mot de passe…) : visible, sans bouton."""
    with operation(db, kind, label, details, reversible=False, reason=reason, keep_empty=True):
        pass


def _teachers_of(c, oid):
    out = set()
    for r in c.execute("SELECT tbl, row_id, before_json, after_json FROM op_change WHERE op_id=?", (oid,)).fetchall():
        if r["tbl"] == "teacher":
            out.add(r["row_id"])
            continue
        for j in (r["before_json"], r["after_json"]):
            if j:
                d = json.loads(j)
                for k in ("teacher_id", "teacher_a", "teacher_b"):
                    if isinstance(d.get(k), int):
                        out.add(d[k])
    return out


# ----------------------------------------------------------------------- dépendances
def _facts(db, oid):
    rows, created, value_t, valid_t, refs = set(), set(), set(), set(), set()
    for r in db.q("SELECT tbl, row_id, before_json, after_json FROM op_change WHERE op_id=?", (oid,)):
        rows.add((r["tbl"], r["row_id"]))
        if r["before_json"] is None:
            created.add((r["tbl"], r["row_id"]))
        d = json.loads(r["after_json"] or r["before_json"] or "{}")
        tid = d.get("teacher_id") if r["tbl"] != "teacher" else r["row_id"]
        if r["tbl"] in VALUE_TABLES and tid:
            value_t.add(tid)
        if r["tbl"] == "validation" and tid:
            valid_t.add(tid)
        for col, tbl in FK_COLS.items():
            v = d.get(col)
            if isinstance(v, int):
                if tbl is None:                          # import_id : selon la table
                    tbl = "activity_import" if r["tbl"] == "activity" else "si_import"
                refs.add((tbl, v))
        if r["tbl"] != "teacher" and isinstance(tid, int):
            refs.add(("teacher", tid))
    return {"rows": rows, "created": created, "value_t": value_t, "valid_t": valid_t, "refs": refs}


def dependents(db, oid):
    """Opérations actives plus récentes qui dépendent (directement ou non) de l'opération oid."""
    base = _facts(db, oid)
    later = [r["id"] for r in db.q("SELECT id FROM operation WHERE id>? AND state='active' AND reversible=1 "
                                   "ORDER BY id", (oid,))]
    chosen, frontier, facts = [], [base], {}
    for lid in later:
        facts[lid] = _facts(db, lid)
    changed = True
    while changed:
        changed = False
        for lid in later:
            if lid in chosen:
                continue
            f = facts[lid]
            for b in frontier:
                if (f["rows"] & b["rows"]) or (f["refs"] & b["created"]) or (f["valid_t"] & b["value_t"]):
                    chosen.append(lid)
                    frontier.append(f)
                    changed = True
                    break
    return sorted(chosen)


# ----------------------------------------------------------------------- annuler / rétablir
def get(db, oid):
    op = db.one("SELECT * FROM operation WHERE id=?", (oid,))
    if not op:
        raise ValueError("Opération introuvable.")
    return op


def plan(db, oid):
    op = get(db, oid)
    if not op["reversible"]:
        raise ValueError(f"Cette action ne peut pas être annulée : {op['reason'] or 'action sans retour possible'}.")
    if op["state"] != "active":
        raise ValueError("Cette opération est déjà annulée.")
    if op["kind"] == "cloture":                          # 3.23 (D-132) : seulement tant que rien n'a été fait depuis
        from . import year_close
        year_close.check_undo(db, op)
    deps = dependents(db, oid)
    ops = [op] + [get(db, d) for d in deps]
    return {"target": _public(db, op), "dependents": [_public(db, o) for o in ops[1:]],
            "ids": [o["id"] for o in ops]}


def undo(db, oid, confirmed_ids=None):
    """Annule l'opération et ses dépendantes (liste confirmée par l'utilisateur) en une seule opération."""
    p = plan(db, oid)
    if confirmed_ids is not None and sorted(confirmed_ids) != sorted(p["ids"]):
        raise ValueError("Le journal a changé depuis l'affichage : relisez la liste des opérations à annuler.")
    target = get(db, oid)
    is_redo = target["kind"] == "annulation"
    label = (f"Rétablissement : {_strip(target['label'])}" if is_redo else f"Annulation : {target['label']}")
    if len(p["ids"]) > 1:
        label += f" (et {len(p['ids']) - 1} opération(s) dépendante(s))"
    import sqlite3

    from sqlcipher3 import dbapi2 as sqlcipher
    try:
        with db.tx() as c0:                               # tout ou rien : une seule transaction
            with operation(db, "annulation", label, {"ops": p["ids"]}) as new:
                for i in sorted(p["ids"], reverse=True):
                    _revert(db, i)
                    if get(db, i)["kind"] == "annulation":   # rétablir : les opérations annulées redeviennent actives
                        for j in loads(get(db, i)["details_json"], {}).get("ops", []):
                            c0.execute("UPDATE operation SET state='active', undone_by=NULL, undone_at=NULL WHERE id=?",
                                       (j,))
                _reanalyse_reclassed(db, p["ids"])        # dans l'opération : « Rétablir » le défait proprement
                nid = new["id"]
            c0.executemany("UPDATE operation SET state='annulée', undone_by=?, undone_at=? WHERE id=?",
                           [(nid, now_iso(), i) for i in p["ids"]])
    except (sqlcipher.IntegrityError, sqlite3.IntegrityError):
        raise ValueError("Annulation impossible : des données plus récentes en dépendent sans figurer dans le journal "
                         "(données créées avant la version 3.1). Rien n'a été modifié.") from None
    _after_undo(db, p["ids"])
    return nid


def _strip(label):
    return label.split("Annulation : ", 1)[-1]


def _revert(db, oid):
    changes = db.q("SELECT * FROM op_change WHERE op_id=? ORDER BY id DESC", (oid,))
    with db.tx() as c:
        for ch in changes:
            t, rid = ch["tbl"], ch["row_id"]
            before = json.loads(ch["before_json"]) if ch["before_json"] else None
            if before is None:                                         # ligne créée → supprimée
                for child, col in CHILDREN.get(t, []):
                    c.execute(f"DELETE FROM {child} WHERE {col}=?", (rid,))
                c.execute(f"DELETE FROM {t} WHERE rowid=?", (rid,))
            elif ch["after_json"] is None or not c.execute(f"SELECT 1 FROM {t} WHERE rowid=?", (rid,)).fetchone():
                cols = list(before)                                    # ligne supprimée → recréée
                if t == "settings":
                    c.execute("DELETE FROM settings WHERE key=?", (before["key"],))
                c.execute(f"INSERT INTO {t}(rowid, {', '.join(cols)}) VALUES (?, {', '.join('?' * len(cols))})",
                          [rid] + [before[k] for k in cols])
            else:                                                      # ligne modifiée → valeurs d'avant
                cols = list(before)
                c.execute(f"UPDATE {t} SET {', '.join(f'{k}=?' for k in cols)} WHERE rowid=?",
                          [before[k] for k in cols] + [rid])


def _after_undo(db, op_ids=()):
    """Effets de bord des données restaurées : référentiels du moteur, serveur de partage, imports de pièces."""
    from . import referentials
    referentials.apply(db)
    import threading  # import de pièces annulé : n'est plus « en cours » (aucun fil actif)
    running = {t.name for t in threading.enumerate()}
    with db.tx() as c:
        for b in c.execute("SELECT id FROM source_bundle WHERE state='en cours'").fetchall():
            if f"bundle-{b['id']}" not in running:
                c.execute("UPDATE source_bundle SET state='annulé' WHERE id=?", (b["id"],))
    try:
        from ..state import get_state
        st = get_state()
        if st.db is db:
            from . import shares
            shares.apply_setting(st)
    except Exception:                                                  # le partage ne doit pas bloquer l'annulation
        import logging
        logging.getLogger("cd").exception("partage après annulation")


RECLASSED = ("reclassement", "ajout_piece", "pages_piece")


def _detail_teachers(op):
    det = loads(op["details_json"], {})
    return {t for t in [det.get("teacher_id"), *(det.get("teacher_ids") or [])] if t}


def _reanalyse_reclassed(db, op_ids):
    """Dossiers dont un type de page imposé est annulé ou rétabli : recalculés depuis le cache (libellés des pages et
    résultats cohérents). Appelé à l'intérieur de l'opération d'annulation."""
    teachers = set()
    for oid in op_ids:
        op = db.one("SELECT kind, details_json FROM operation WHERE id=?", (oid,))
        if op and op["kind"] in RECLASSED:
            teachers |= _detail_teachers(op)
        elif op and op["kind"] == "annulation":              # rétablir une annulation qui contenait un reclassement
            for j in loads(op["details_json"], {}).get("ops", []):
                o2 = db.one("SELECT kind, details_json FROM operation WHERE id=?", (j,))
                if o2 and o2["kind"] in RECLASSED:
                    teachers |= _detail_teachers(o2)
    if teachers:                                    # une erreur annule toute l'annulation (tout ou rien)
        from ..state import get_state
        from .reclass import reanalyse_now
        st = get_state()
        if st.db is db:
            for tid in teachers:
                if db.one("SELECT 1 FROM teacher WHERE id=?", (tid,)):
                    reanalyse_now(st, tid)


# ----------------------------------------------------------------------- consultation
def _public(db, op):
    teachers = [r["teacher_id"] for r in db.q("SELECT teacher_id FROM op_teacher WHERE op_id=? LIMIT 50", (op["id"],))]
    undone = db.one("SELECT at, label FROM operation WHERE id=?", (op["undone_by"],)) if op["undone_by"] else None
    return {"id": op["id"], "at": op["at"], "kind": op["kind"], "kind_label": KIND_LABELS.get(op["kind"], op["kind"]),
            "label": op["label"], "details": loads(op["details_json"], {}), "reversible": bool(op["reversible"]),
            "reason": op["reason"], "state": op["state"], "undone_by": op["undone_by"],
            "undone_at": op["undone_at"], "undone_label": undone["label"] if undone else None,
            "n_changes": op["n_changes"], "teachers": teachers, "modifiable": False}


def listing(db, kind=None, q=None, teacher_id=None, du=None, au=None, state=None, limit=300, offset=0):
    sql, params = "SELECT o.* FROM operation o", []
    where = []
    if teacher_id:
        sql += " JOIN op_teacher t ON t.op_id=o.id"
        where.append("t.teacher_id=?")
        params.append(teacher_id)
    if kind:
        where.append("o.kind=?")
        params.append(kind)
    if state:
        where.append("o.state=?")
        params.append(state)
    if du:
        where.append("o.at>=?")
        params.append(du)
    if au:
        where.append("o.at<=?")
        params.append(au + "T23:59:59")
    if q:
        where.append("o.label LIKE ?")
        params.append(f"%{q}%")
    if where:
        sql += " WHERE " + " AND ".join(where)
    total = db.val("SELECT count(*) FROM (" + sql + ")", params)
    rows = db.q(sql + " ORDER BY o.id DESC LIMIT ? OFFSET ?", params + [limit, offset])
    out = [_public(db, r) for r in rows]
    from . import operation_edit
    for o in out:
        o["modifiable"] = operation_edit.modifiable(db, o)
    return {"total": total, "rows": out, "kinds": KIND_LABELS}


def tname(db, tid):
    t = db.one("SELECT nom, prenom FROM teacher WHERE id=?", (tid,))
    return f"{t['nom'] or ''} {t['prenom'] or ''}".strip() if t else f"enseignant n° {tid}"
