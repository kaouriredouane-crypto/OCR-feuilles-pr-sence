"""Listes des vacataires actifs par période (D-056).

- Import Excel/CSV, colonnes libres ; seule l'identification est requise (N CNIE, matricule, passeport ou
  nom + prénom). Année et semestre lus dans le fichier s'ils existent, sinon choisis à l'import.
- Deux modes : « compléter » (ajoute les personnes à la liste existante de la période) ou « remplacer » (la nouvelle
  liste est exhaustive : elle remplace l'ancienne). Rien n'est supprimé : les lignes retirées restent en historique.
- Les personnes non reconnues dans le SI sont gardées et rattachées dès qu'elles apparaissent (ou à la main).
"""
import hashlib
import re

from ..db import dumps, loads, now_iso
from . import periods as P
from .si_import import ImportErrorFR, encoding_issues, fix_mojibake, name_key, norm_header, norm_id, read_table

ACT_FIELDS = [
    ("nom", "Nom", r"^noms?$|^nom de famille$"),
    ("prenom", "Prénom", r"^prenoms?$"),
    ("cin", "N° CIN / CNIE", r"\bcnie\b|\bcin\b|carte (nationale|d'identite)"),
    ("matricule", "Matricule", r"matricule|^identifiant\b|^id$"),
    ("passeport", "N° passeport", r"passeport"),
    ("annee", "Année universitaire", r"^annees?( universitaire)?$|annee univ|^au$"),
    ("semestre", "Semestre", r"semestre|^sem\.?$|^periode$"),
    ("pole", "Pôle", r"^poles?\b"),
    ("departement", "Département", r"departement"),
    ("matieres", "Matières / modules", r"matiere|module|element"),
    ("heures", "Volume horaire", r"heure|volume|vh\b"),
]
ACT_LABELS = {f: lab for f, lab, _ in ACT_FIELDS}
MODES = ("compléter", "remplacer")


def detect_mapping(headers, previous=None):
    mapping, used = {}, set()
    for h, f in (previous or {}).items():
        if h in headers and f and f not in used:
            mapping[h] = f
            used.add(f)
    for field, _l, pat in ACT_FIELDS:
        if field in used:
            continue
        for h in headers:
            if h not in mapping and re.search(pat, norm_header(h)):
                mapping[h] = field
                used.add(field)
                break
    return mapping


def check_mapping(mapping):
    f = [v for v in mapping.values() if v]
    if not ({"cin", "matricule", "passeport"} & set(f) or {"nom", "prenom"} <= set(f)):
        raise ImportErrorFR("Associez au moins une colonne d'identification : N° CIN, matricule, passeport, "
                            "ou bien Nom ET Prénom.")
    dup = {x for x in f if f.count(x) > 1}
    if dup:
        raise ImportErrorFR("Un même champ est associé à plusieurs colonnes : " +
                            ", ".join(ACT_LABELS.get(x, x) for x in dup) + ".")


# ----------------------------------------------------------------------- brouillon
def create_draft(db, filename, data: bytes):
    try:
        tab = read_table(filename, data)
    except ImportErrorFR:
        raise
    except Exception as e:
        raise ImportErrorFR(f"Fichier illisible ({type(e).__name__}). Enregistrez-le au format .xlsx puis "
                            "réessayez.") from None
    prev = db.get_setting("activity_mapping") or {}
    mapping = detect_mapping(tab["headers"], prev)
    d = {"rows": tab["rows"], "row_numbers": tab["row_numbers"], "mapping": mapping, "mode": "compléter",
         "annee": P.current_year(db), "semestre": "", "repair_encoding": False}
    with db.tx() as c:
        c.execute("INSERT INTO activity_import(imported_at, filename, sha256, state, headers_json, draft_json) "
                  "VALUES (?,?,?, 'brouillon', ?, ?)", (now_iso(), filename, hashlib.sha256(data).hexdigest(),
                                                        dumps(tab["headers"]), dumps(d)))
        return c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]


def _draft(db, iid):
    imp = db.one("SELECT * FROM activity_import WHERE id=?", (iid,))
    if not imp:
        raise ImportErrorFR("Import introuvable.")
    if imp["state"] != "brouillon":
        raise ImportErrorFR("Cet import a déjà été validé ou annulé.")
    return imp, loads(imp["headers_json"]), loads(imp["draft_json"])


def draft_info(db, iid):
    imp = db.one("SELECT * FROM activity_import WHERE id=?", (iid,))
    if not imp:
        raise ImportErrorFR("Import introuvable.")
    headers = loads(imp["headers_json"]) or []
    d = loads(imp["draft_json"]) or {}
    return {"id": iid, "state": imp["state"], "filename": imp["filename"], "headers": headers,
            "n_rows": len(d.get("rows", [])), "mapping": d.get("mapping", {}), "mode": d.get("mode"),
            "annee": d.get("annee"), "semestre": d.get("semestre", ""),
            "sample": [dict(zip(headers, r, strict=False)) for r in d.get("rows", [])[:3]],
            "fields": [{"field": f, "label": lab} for f, lab, _ in ACT_FIELDS],
            "encoding_issues": encoding_issues(d.get("rows", [])), "repair_encoding": d.get("repair_encoding", False),
            "has_period_columns": bool({"annee", "semestre"} & set(d.get("mapping", {}).values()))}


def set_options(db, iid, mapping, mode, annee, semestre, repair_encoding=False):
    imp, headers, d = _draft(db, iid)
    mapping = {h: f for h, f in (mapping or {}).items() if h in headers and f}
    check_mapping(mapping)
    if mode not in MODES:
        raise ImportErrorFR("Mode inconnu : choisissez « compléter » ou « remplacer ».")
    y = P.norm_year(annee) if annee else None
    if annee and not y:
        raise ImportErrorFR("Année universitaire invalide : écrivez-la sous la forme 2026-2027.")
    sem = P.norm_semester(semestre)
    if sem is None:
        raise ImportErrorFR("Semestre invalide : S1, S2 ou toute l'année.")
    d.update({"mapping": mapping, "mode": mode, "annee": y, "semestre": sem, "repair_encoding": bool(repair_encoding)})
    with db.tx() as c:
        c.execute("UPDATE activity_import SET draft_json=? WHERE id=?", (dumps(d), iid))


# ----------------------------------------------------------------------- rapprochement avec le SI
class _Index:
    def __init__(self, db):
        self.by = {"matricule": {}, "cin": {}, "passeport": {}}
        self.by_name = {}
        for t in db.q("SELECT id, matricule, cin_si, passeport, name_key FROM teacher "
                      "WHERE status NOT IN ('fusionné','exclu','supprimé')"):
            for k, col in (("matricule", "matricule"), ("cin", "cin_si"), ("passeport", "passeport")):
                if t[col]:
                    self.by[k][t[col]] = t["id"]
            self.by_name.setdefault(t["name_key"], []).append(t)

    def match(self, ids):
        for k in ("matricule", "cin", "passeport"):
            if ids[k] and ids[k] in self.by[k]:
                return self.by[k][ids[k]]
        cands = [t for t in self.by_name.get(ids["name_key"], [])
                 if not (ids["cin"] and t["cin_si"] and t["cin_si"] != ids["cin"])]
        return cands[0]["id"] if len(cands) == 1 and ids["name_key"] else None


def _ids(m):
    return {"matricule": norm_id(m.get("matricule")), "cin": norm_id(m.get("cin")),
            "passeport": norm_id(m.get("passeport")), "name_key": name_key(m.get("nom", ""), m.get("prenom", ""))}


def _plan(db, headers, d):
    rows = d["rows"]
    if d.get("repair_encoding"):
        rows = [[fix_mojibake(v) for v in r] for r in rows]
    idx = _Index(db)
    entries, errors = [], []
    for vals, rn in zip(rows, d["row_numbers"], strict=True):
        raw = dict(zip(headers, vals, strict=True))
        m = {f: raw.get(h, "") for h, f in d["mapping"].items()}
        ids = _ids(m)
        if not (ids["cin"] or ids["matricule"] or ids["passeport"] or ids["name_key"]):
            errors.append({"row": rn, "reason": "aucune identification (nom, prénom, CIN…)"})
            continue
        y = P.norm_year(m["annee"]) if m.get("annee") else d.get("annee")
        sem = P.norm_semester(m["semestre"]) if m.get("semestre") else d.get("semestre", "")
        if not y:
            errors.append({"row": rn, "reason": f"année universitaire illisible (« {m.get('annee', '')} »)"})
            continue
        if sem is None:
            errors.append({"row": rn, "reason": f"semestre illisible (« {m.get('semestre', '')} »)"})
            continue
        entries.append({"row": rn, "raw": raw, "m": m, "ids": ids, "annee": y, "semestre": sem,
                        "teacher": idx.match(ids)})
    return entries, errors


def _key(e):
    return ("t", e["teacher"]) if e["teacher"] else ("n", e["ids"]["cin"] or e["ids"]["name_key"])


def _existing(db, annee, semestre):
    rows = db.q("SELECT a.* FROM activity a JOIN period p ON p.id=a.period_id WHERE a.active=1 AND p.annee=? "
                "AND p.semestre=?", (annee, semestre))
    out = {}
    for a in rows:
        k = ("t", a["teacher_id"]) if a["teacher_id"] else ("n", a["cin"] or name_key(a["nom"] or "", a["prenom"] or ""))
        out[k] = a
    return out


def preview(db, iid):
    imp, headers, d = _draft(db, iid)
    check_mapping(d["mapping"])
    entries, errors = _plan(db, headers, d)
    per = {}
    for e in entries:
        per.setdefault((e["annee"], e["semestre"]), []).append(e)
    out = []
    for (y, s), es in sorted(per.items()):
        ex = _existing(db, y, s)
        keys = {_key(e) for e in es}
        added = [e for e in es if _key(e) not in ex]
        already = [e for e in es if _key(e) in ex]
        removed = [a for k, a in ex.items() if k not in keys] if d["mode"] == "remplacer" else []
        out.append({"annee": y, "semestre": s, "label": P.period_label(y, s), "lignes": len(es),
                    "ajoutes": len(added), "deja": len(already), "retires": len(removed),
                    "non_reconnus": sum(1 for e in es if not e["teacher"]),
                    "liste_retires": [f"{a['nom'] or ''} {a['prenom'] or ''}".strip() for a in removed][:300],
                    "liste_non_reconnus": [f"{e['m'].get('nom', '')} {e['m'].get('prenom', '')}".strip() or
                                           e["ids"]["cin"] for e in es if not e["teacher"]][:300]})
    return {"mode": d["mode"], "periodes": out, "erreurs": errors[:300], "n_erreurs": len(errors)}


def commit(db, iid):
    imp, headers, d = _draft(db, iid)
    check_mapping(d["mapping"])
    entries, errors = _plan(db, headers, d)
    if not entries:
        raise ImportErrorFR("Aucune ligne utilisable dans ce fichier.")
    ts = now_iso()
    per = {}
    for e in entries:
        per.setdefault((e["annee"], e["semestre"]), []).append(e)
    summary = []
    pids = {k: P.get_or_create(db, *k) for k in per}
    with db.tx() as c:
        for (y, s), es in per.items():
            pid = pids[(y, s)]
            ex = _existing(db, y, s)
            n_removed = 0
            if d["mode"] == "remplacer":
                for a in ex.values():
                    c.execute("UPDATE activity SET active=0, removed_by_import=? WHERE id=?", (iid, a["id"]))
                    n_removed += 1
                ex = {}
            seen, n_added = set(ex), 0
            for e in es:
                k = _key(e)
                if k in seen:
                    continue
                seen.add(k)
                m = e["m"]
                c.execute("INSERT INTO activity(period_id, teacher_id, import_id, row_number, nom, prenom, cin, pole, "
                          "departement, raw_json, mapped_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                          (pid, e["teacher"], iid, e["row"], m.get("nom", ""), m.get("prenom", ""),
                           e["ids"]["cin"] or None, m.get("pole") or None, m.get("departement") or None,
                           dumps(e["raw"]), dumps(m), ts))
                n_added += 1
            summary.append({"periode": P.period_label(y, s), "ajoutes": n_added, "retires": n_removed})
        c.execute("UPDATE activity_import SET state='validé', committed_at=?, mode=?, summary_json=?, draft_json=NULL "
                  "WHERE id=?", (ts, d["mode"], dumps({"periodes": summary, "erreurs": len(errors)}), iid))
    db.set_setting("activity_mapping", d["mapping"])
    flag_conflicts(db, iid, list(per))                            # 3.5 : choix manuels contredits → signalés
    return summary


def cancel(db, iid):
    imp = db.one("SELECT * FROM activity_import WHERE id=?", (iid,))
    if not imp:
        raise ImportErrorFR("Import introuvable.")
    if imp["state"] == "brouillon":
        with db.tx() as c:
            c.execute("UPDATE activity_import SET state='annulé', cancelled_at=?, draft_json=NULL WHERE id=?",
                      (now_iso(), iid))
        return
    last = db.one("SELECT id FROM activity_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    if imp["state"] != "validé" or not last or last["id"] != iid:
        raise ImportErrorFR("Seule la dernière liste validée peut être annulée.")
    with db.tx() as c:
        c.execute("DELETE FROM activity WHERE import_id=?", (iid,))
        c.execute("UPDATE activity SET active=1, removed_by_import=NULL WHERE removed_by_import=?", (iid,))
        c.execute("UPDATE activity_import SET state='annulé', cancelled_at=? WHERE id=?", (now_iso(), iid))


def history(db):
    rows = db.q("SELECT id, imported_at, committed_at, filename, mode, state, summary_json FROM activity_import "
                "WHERE state<>'brouillon' ORDER BY id DESC")
    for r in rows:
        r["summary"] = loads(r.pop("summary_json"), {})
    return rows


# ----------------------------------------------------------------------- non reconnus
def rematch(db):
    """Rattache les personnes des listes qui n'étaient pas dans le SI (après un nouvel import SI)."""
    idx = _Index(db)
    n = 0
    with db.tx() as c:
        for a in c.execute("SELECT * FROM activity WHERE teacher_id IS NULL").fetchall():
            tid = idx.match(_ids(loads(a["mapped_json"], {})))
            if tid:
                c.execute("UPDATE activity SET teacher_id=? WHERE id=?", (tid, a["id"]))
                n += 1
    return n


def unmatched(db):
    return db.q("SELECT a.id, a.nom, a.prenom, a.cin, a.departement, p.annee, p.semestre FROM activity a "
                "JOIN period p ON p.id=a.period_id WHERE a.teacher_id IS NULL AND a.active=1 ORDER BY a.nom, a.prenom")


def assign(db, activity_id, teacher_id):
    with db.tx() as c:
        c.execute("UPDATE activity SET teacher_id=? WHERE id=?", (teacher_id, activity_id))


# ----------------------------------------------------------------------- requêtes
def years(db):
    ys = {r["annee"] for r in db.q("SELECT DISTINCT p.annee FROM period p JOIN activity a ON a.period_id=p.id "
                                   "WHERE a.active=1")}
    ys |= {r["annee"] for r in db.q("SELECT DISTINCT annee FROM authorization_doc WHERE annee IS NOT NULL")}
    ys |= {r["annee"] for r in db.q("SELECT DISTINCT p.annee FROM period p JOIN activity_override o ON o.period_id=p.id "
                                    "WHERE o.enabled=1")}
    ys.add(P.current_year(db))
    return sorted(ys, reverse=True)


def has_lists(db, annee):
    return bool(db.val("SELECT count(*) FROM activity a JOIN period p ON p.id=a.period_id WHERE a.active=1 "
                       "AND p.annee=?", (annee,)))


def _list_sets(db, annee):
    """Périodes où chaque enseignant figure dans une liste d'activité de l'année : {teacher_id: {'' | 'S1' | 'S2'}}."""
    out = {}
    for r in db.q("SELECT a.teacher_id, p.semestre FROM activity a JOIN period p ON p.id=a.period_id "
                  "WHERE a.active=1 AND a.teacher_id IS NOT NULL AND p.annee=?", (annee,)):
        out.setdefault(r["teacher_id"], set()).add(r["semestre"] or "")
    return out


def _overrides(db, annee):
    """Statuts imposés à la main (3.5) : {(teacher_id, semestre): 0/1}."""
    return {(r["teacher_id"], r["semestre"] or ""): r["is_active"] for r in db.q(
        "SELECT o.teacher_id, p.semestre, o.is_active FROM activity_override o JOIN period p ON p.id=o.period_id "
        "WHERE o.enabled=1 AND p.annee=?", (annee,))}


def _resolver(lists, ov):
    def on(tid, sem):                      # semestre S1 / S2
        if (tid, sem) in ov:
            return bool(ov[(tid, sem)])
        if (tid, "") in ov:
            return bool(ov[(tid, "")])
        s = lists.get(tid, set())
        return "" in s or sem in s

    def year(tid):
        if (tid, "") in ov:
            return bool(ov[(tid, "")])
        s = lists.get(tid, set())
        return bool(s - {"S1", "S2"}) or on(tid, "S1") or on(tid, "S2")
    return on, year


def list_status(db, annee, semestre, tid):
    """Statut selon les seules listes importées (sans les choix manuels)."""
    on, year = _resolver(_list_sets(db, annee), {})
    return on(tid, semestre) if semestre else year(tid)


def active_ids(db, annee, semestre=None, current=False):
    """Enseignants actifs : sur l'année (semestre None), sur un semestre (ce semestre ou toute l'année), ou sur la
    période EN COURS (current=True : semestre en cours selon les bornes du département de chacun). Les statuts imposés
    à la main (3.5) l'emportent sur les listes pour leur période."""
    lists, ov = _list_sets(db, annee), _overrides(db, annee)
    on, year = _resolver(lists, ov)
    cands = set(lists) | {t for t, _s in ov}
    if not current:
        return {t for t in cands if (on(t, semestre) if semestre else year(t))}
    if not cands:
        return set()
    b = P.bounds(db)
    deps = {}
    q = ",".join("?" * len(cands))
    for r in db.q(f"SELECT id, departement FROM teacher WHERE id IN ({q})", list(cands)):
        deps[r["id"]] = r["departement"] or ""
    cache, out = {}, set()
    for t in cands:
        dep = deps.get(t, "")
        if dep not in cache:
            cache[dep] = P.current_semester(db, dep, _bounds=b)
        cur = cache[dep]
        if (on(t, cur) if cur else year(t)):
            out.add(t)
    return out


# ---- statut imposé à la main par période (3.5, D-097)
def teacher_periods(db, tid):
    """Années connues × (année, S1, S2) : statut des listes, choix manuel, statut retenu, conflit à trancher."""
    rows = []
    t = db.one("SELECT departement FROM teacher WHERE id=?", (tid,))
    cy = P.current_year(db)
    prev = f"{int(cy[:4]) - 1}-{cy[:4]}"
    for annee in sorted(set(years(db)) | {prev}, reverse=True):     # l'année précédente est toujours proposée
        lists, ov = _list_sets(db, annee), _overrides(db, annee)
        on_l, year_l = _resolver(lists, {})
        on, year = _resolver(lists, ov)
        cur_sem = P.current_semester(db, (t or {}).get("departement") or "") if annee == P.current_year(db) else None
        ovs = {(r["semestre"] or ""): r for r in db.q(
            "SELECT o.*, p.semestre FROM activity_override o JOIN period p ON p.id=o.period_id "
            "WHERE o.teacher_id=? AND o.enabled=1 AND p.annee=?", (tid, annee))}
        for sem in ("", "S1", "S2"):
            o = ovs.get(sem)
            rows.append({"annee": annee, "semestre": sem, "label": P.period_label(annee, sem),
                         "liste": on_l(tid, sem) if sem else year_l(tid), "retenu": on(tid, sem) if sem else year(tid),
                         "manuel": None if o is None else bool(o["is_active"]), "motif": o["motif"] if o else None,
                         "override_id": o["id"] if o else None, "conflit": bool(o and o["conflict_import_id"]),
                         "en_cours": annee == P.current_year(db) and (sem == cur_sem or (sem == "" and not cur_sem))})
    return rows


def set_override(db, tid, annee, semestre, is_active, motif=""):
    """is_active True / False : statut imposé ; None : revenir aux listes."""
    if semestre not in ("", "S1", "S2"):
        raise ValueError("Période inconnue.")
    if not re.match(r"^\d{4}-\d{4}$", annee or ""):
        raise ValueError("Année universitaire au format 2026-2027.")
    pid = P.get_or_create(db, annee, semestre)
    ts = now_iso()
    with db.tx() as c:
        row = c.execute("SELECT id FROM activity_override WHERE teacher_id=? AND period_id=?", (tid, pid)).fetchone()
        if is_active is None:
            if row:
                c.execute("UPDATE activity_override SET enabled=0, conflict_import_id=NULL WHERE id=?", (row["id"],))
            return
        vals = (1 if is_active else 0, (motif or "").strip()[:300] or None, ts)
        if row:
            c.execute("UPDATE activity_override SET is_active=?, motif=?, created_at=?, enabled=1, conflict_import_id=NULL "
                      "WHERE id=?", vals + (row["id"],))
        else:
            c.execute("INSERT INTO activity_override(teacher_id, period_id, is_active, motif, created_at) "
                      "VALUES (?,?,?,?,?)", (tid, pid) + vals)


def flag_conflicts(db, import_id, periods):
    """Après l'import d'une liste : statuts manuels que la liste contredit → signalés (le choix manuel reste appliqué
    jusqu'à votre décision). periods : [(annee, semestre)] importées. Renvoie le nombre de conflits."""
    n = 0
    for annee, sem_imp in set(periods):
        lists = _list_sets(db, annee)
        on_l, year_l = _resolver(lists, {})
        for o in db.q("SELECT o.id, o.teacher_id, o.is_active, p.semestre FROM activity_override o JOIN period p "
                      "ON p.id=o.period_id WHERE o.enabled=1 AND p.annee=?", (annee,)):
            sem = o["semestre"] or ""
            if not (sem == (sem_imp or "") or "" in (sem, sem_imp or "")):
                continue
            listed = on_l(o["teacher_id"], sem) if sem else year_l(o["teacher_id"])
            if listed != bool(o["is_active"]):
                with db.tx() as c:
                    c.execute("UPDATE activity_override SET conflict_import_id=? WHERE id=?", (import_id, o["id"]))
                n += 1
    return n


def conflicts(db):
    return db.q("SELECT o.id, o.teacher_id, o.is_active, o.motif, o.created_at, p.annee, p.semestre, t.nom, t.prenom, "
                "t.departement, i.filename, i.committed_at FROM activity_override o JOIN period p ON p.id=o.period_id "
                "JOIN teacher t ON t.id=o.teacher_id LEFT JOIN activity_import i ON i.id=o.conflict_import_id "
                "WHERE o.enabled=1 AND o.conflict_import_id IS NOT NULL ORDER BY t.nom, t.prenom")


def resolve_conflict(db, oid, keep):
    o = db.one("SELECT * FROM activity_override WHERE id=? AND enabled=1 AND conflict_import_id IS NOT NULL", (oid,))
    if not o:
        raise ValueError("Ce conflit n'est plus d'actualité : rechargez la page.")
    with db.tx() as c:
        if keep:
            c.execute("UPDATE activity_override SET conflict_import_id=NULL WHERE id=?", (oid,))
        else:
            c.execute("UPDATE activity_override SET enabled=0, conflict_import_id=NULL WHERE id=?", (oid,))
    return o


def teacher_history(db, tid):
    return db.q("SELECT p.annee, p.semestre, a.pole, a.departement, a.active, i.filename, i.committed_at "
                "FROM activity a JOIN period p ON p.id=a.period_id JOIN activity_import i ON i.id=a.import_id "
                "WHERE a.teacher_id=? ORDER BY p.annee DESC, p.semestre DESC", (tid,))


def _previous(annee, semestre):
    a = int(annee[:4])
    if semestre == "S2":
        return annee, "S1"
    if semestre == "S1":
        return f"{a - 1}-{a}", "S2"
    return f"{a - 1}-{a}", None


def kpis(db, annee, semestre=None):
    """Indicateurs d'une période : actifs, par pôle, nouveaux / sortants par rapport à la période précédente,
    autorisation de l'année présente, personnes non reconnues dans le SI."""
    ids = active_ids(db, annee, semestre or None)
    pa, ps = _previous(annee, semestre or "")
    prev = active_ids(db, pa, ps)
    poles = {}
    pole_of = {}
    for r in db.q("SELECT a.teacher_id, a.pole, t.pole AS tpole FROM activity a JOIN period p ON p.id=a.period_id "
                  "JOIN teacher t ON t.id=a.teacher_id WHERE a.active=1 AND p.annee=?", (annee,)):
        if r["teacher_id"] in ids:
            pole_of[r["teacher_id"]] = r["pole"] or pole_of.get(r["teacher_id"]) or r["tpole"] or "(non renseigné)"
    for p in pole_of.values():
        poles[p] = poles.get(p, 0) + 1
    with_aut = {r["teacher_id"] for r in db.q("SELECT DISTINCT teacher_id FROM authorization_doc WHERE annee=?",
                                               (annee,))}
    nonrec = db.val("SELECT count(*) FROM activity a JOIN period p ON p.id=a.period_id WHERE a.active=1 AND "
                    "a.teacher_id IS NULL AND p.annee=?" + (" AND p.semestre IN ('', ?)" if semestre else ""),
                    (annee, semestre) if semestre else (annee,))
    return {"annee": annee, "semestre": semestre or "", "label": P.period_label(annee, semestre or ""),
            "actifs": len(ids), "par_pole": dict(sorted(poles.items())),
            "nouveaux": len(ids - prev), "sortants": len(prev - ids) if prev else 0,
            "periode_precedente": P.period_label(pa, ps or "") if prev else None,
            "avec_autorisation": len(ids & with_aut), "sans_autorisation": len(ids - with_aut),
            "non_reconnus": nonrec, "has_lists": bool(ids) or bool(nonrec)}
