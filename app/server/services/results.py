"""Valeurs affichées (correction manuelle si elle existe, sinon valeur OCR), statuts couleur et badges."""
import datetime as dt

from ocr_dossiers import config as C

from ..db import loads
from .si_import import FIELD_LABELS, SENSITIVE, is_permanent

# colonnes OCR (ordre du modèle Excel) — libellés du moteur
OCR_FIELDS = ["grade_check", "etab", "diplomes", "specialite", "cin", "secteur", "piece_i", "contrat", "diplome_ok",
              "cv", "attest_m", "date", "total_h", "h_sem", "semaines", "annee", "score", "rib", "rib_score",
              "banque", "obs"]
OCR_LABELS = dict(C.LABELS, score="Score de fiabilité", obs="Observations", piece_i="Engagement/Ordre/Autorisation")


LATEST_RECORDS = ("SELECT r.teacher_id, r.raw_json, r.mapped_json FROM si_record r JOIN (SELECT teacher_id, "
                  "max(import_id) AS m FROM si_record GROUP BY teacher_id) x ON x.teacher_id=r.teacher_id "
                  "AND x.m=r.import_id")


def fmt(v):
    if isinstance(v, dt.datetime):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, dt.date):
        return v.strftime("%d/%m/%Y")
    if v is None:
        return ""
    return v


def displayed(result, overrides):
    """valeurs affichées = correction manuelle active si elle existe, sinon valeur OCR."""
    vals = dict(loads(result["values_json"], {})) if result else {}
    corrected = set()
    for o in overrides or []:
        vals[o["field"]] = loads(o["new_value"]) if o["new_value"] is not None else None
        corrected.add(o["field"])
    return vals, corrected


def cell_status(vals, doubtful):
    """Statut de chaque cellule : ok (vert), ko (rouge), av (orange = à vérifier), absent (texte rouge)."""
    st = {}
    for k in doubtful or []:
        st[k] = "av"
    ge = vals.get("_grade_etat")
    if ge:
        st["grade_check"] = {"OK": "ok", "KO": "ko", "NJ": "av"}[ge]
    ce = vals.get("_contrat_etat")
    if ce == "OK":
        st["contrat"] = "ok"
    elif ce == "KO":
        st["contrat"] = "ko"
    elif ce == "AV":
        st["contrat"] = "av"
    rs = vals.get("rib_score")
    if rs is not None:
        s = "ok" if rs >= 100 else ("av" if rs > 0 else "ko")
        st["rib"] = st["rib_score"] = s
    be = vals.get("_banque_etat")
    if be:
        st["banque"] = "ok" if be == "OK" else "av"
    for k in ("contrat", "cv", "diplome_ok", "piece_i", "attest_m", "cin"):
        if vals.get(k) == "Non" and k not in st:
            st[k] = "absent"
    return st


def grid_rows(db, filters=None):
    """Une ligne par enseignant pour l'onglet Enseignants (JSON compact)."""
    f = filters or {}
    where, params = [], []
    status = f.get("status", "actif")
    where.append("t.status NOT IN ('fusionné','exclu','supprimé')")
    if status in ("actif", "sorti"):
        where.append("t.status=?")
        params.append(status)
    if f.get("departement"):
        where.append("t.departement=?")
        params.append(f["departement"])
    if f.get("pole"):
        where.append("t.pole=?")
        params.append(f["pole"])
    sql = "SELECT t.* FROM teacher t" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY t.nom, t.prenom"
    teachers = db.q(sql, params)
    last_imp = db.one("SELECT id FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    last_id = last_imp["id"] if last_imp else None
    since = f.get("since")                   # « Nouveaux depuis… » (date ISO)
    results = {r["teacher_id"]: r for r in db.q("SELECT * FROM result WHERE is_current=1")}
    ovs = {}
    for o in db.q("SELECT * FROM override WHERE active=1 ORDER BY id"):
        ovs.setdefault(o["teacher_id"], []).append(o)
    validated = {v["teacher_id"]: v for v in db.q("SELECT * FROM validation WHERE active=1")}
    modified = {r["teacher_id"] for r in db.q("SELECT DISTINCT teacher_id FROM si_change WHERE import_id=? AND "
                                              "kind IN ('modifié','réintégré')", (last_id,))} if last_id else set()
    new_ids = set()
    if since:
        new_ids = {r["id"] for r in db.q("SELECT t.id FROM teacher t JOIN si_import i ON i.id=t.first_import_id "
                                         "WHERE i.committed_at >= ?", (since,))}
    elif last_id:
        new_ids = {r["id"] for r in db.q("SELECT id FROM teacher WHERE first_import_id=?", (last_id,))}
    records = {}
    if f.get("with_si", True):
        for r in db.q(LATEST_RECORDS):
            records[r["teacher_id"]] = loads(r["raw_json"], {})
    seg = f.get("segment", "vacataires")
    # période d'activité (listes) : "courante", "A:2026-2027" (année) ou "S:2026-2027:S1" (semestre)
    from . import activity, authorizations
    from . import dispense as DSP
    from . import periods as P
    from .formatting import display_si
    cur_year = P.current_year(db)
    per_filter = None
    pf = f.get("periode") or ""
    if pf == "courante":
        per_filter = activity.active_ids(db, cur_year, current=True)
    elif pf.startswith("A:"):
        per_filter = activity.active_ids(db, pf[2:])
    elif pf.startswith("S:"):
        _s, y, sem = pf.split(":", 2)
        per_filter = activity.active_ids(db, y, sem)
    act_cur = activity.active_ids(db, cur_year, current=True)
    act_hist = {}
    for a in db.q("SELECT a.teacher_id, p.annee, p.semestre FROM activity a JOIN period p ON p.id=a.period_id "
                  "WHERE a.active=1 AND a.teacher_id IS NOT NULL ORDER BY p.annee DESC, p.semestre"):
        act_hist.setdefault(a["teacher_id"], []).append(P.period_label(a["annee"], a["semestre"]))
    aut = authorizations.all_by_teacher(db)
    from . import relances as RL
    last_rel = RL.last_by_teacher(db)
    from . import year_close as YC
    closure = YC.current_closure(db)
    mapping = {}
    if f.get("with_si", True):
        m = db.one("SELECT mapping_json FROM field_mapping WHERE is_current=1 ORDER BY id DESC LIMIT 1")
        mapping = loads(m["mapping_json"], {}) if m else {}
    out = []
    for t in teachers:
        perm = is_permanent(t["statut_si"])
        if seg == "vacataires" and perm:
            continue
        if seg == "permanents" and not perm:
            continue
        if f.get("new_only") and t["id"] not in new_ids:
            continue
        if per_filter is not None and t["id"] not in per_filter:
            continue
        r = results.get(t["id"])
        vals, corrected = displayed(r, ovs.get(t["id"]))
        doubtful = loads(r["doubtful_json"], []) if r else []
        notes = loads(r["notes_json"], []) if r else []
        badges = []
        if t["id"] in new_ids:
            badges.append("Nouveau")
        if t["id"] in modified:
            badges.append("Modifié SI")
        if t["status"] == "sorti":
            badges.append("Sorti")
        elif last_id and t["last_seen_import_id"] and t["last_seen_import_id"] != last_id and t.get("origin") != "manuel":
            badges.append("Absent du SI")            # resté actif (D-149)
        if t.get("origin") == "manuel":
            badges.append("Ajouté à la main")
        val_changed = False
        if t["id"] in validated:
            snap = loads(validated[t["id"]]["snapshot_json"], {})
            diff = [k for k in snap if str(snap.get(k, "")) != str(fmt(vals.get(k)) or "")]
            val_changed = bool(diff)
            if YC.hours_only(diff, validated[t["id"]]["validated_at"], closure):   # 3.23 : nouvelle autorisation
                badges.append(YC.BADGE)
                val_changed = False
            else:
                badges.append("Validé puis modifié" if val_changed else "Validé")
        if corrected:
            badges.append("Corrigé")
        if t["id"] in act_cur:
            badges.append("Actif période en cours")
        row = {"id": t["id"], "nom": t["nom"], "prenom": t["prenom"], "departement": t["departement"],
               "pole": t["pole"], "grade_si": t["grade_si"], "statut_si": t["statut_si"], "status": t["status"],
               "badges": badges, "traite_le": r["computed_at"] if r else None, "n_files": r["n_files"] if r else None}
        disp = DSP.status(vals) if r else None
        if r:
            notes = DSP.adjust_notes(notes, vals, loads(r["values_json"], {}))
        for k in OCR_FIELDS:
            row[k] = fmt(vals.get(k)) if k != "obs" else " | ".join(notes)
        st = cell_status(vals, doubtful)
        for k in corrected:
            st[k] = "corrige"
        txt, etat = authorizations.verdict(aut.get(t["id"]), cur_year, disp) if t["id"] in aut else (None, None)
        row["aut_verdict"] = txt or ("Pas encore traité" if not r else "")
        row["aut_annees"] = authorizations.years_summary(aut.get(t["id"], []))
        if etat:
            st["aut_verdict"] = etat
        row["periodes"] = ", ".join(act_hist.get(t["id"], []))
        row["_st"] = st
        row["_row"] = "bleu" if val_changed else ("jaune" if r and (vals.get("score") or 0) < C.SCORE_THRESHOLD else "")
        row["valide_le"] = validated[t["id"]]["validated_at"] if t["id"] in validated else None
        rel = last_rel.get(t["id"])                    # 3.18 : dernière relance et son état
        row["relance"] = RL.summary_text(rel, RL.items_of_row(row)) if rel else ""
        if f.get("with_si", True):
            row["si"] = display_si(records.get(t["id"], {}), mapping)
        out.append(row)
    return out


def grid_columns(db):
    cols = [{"field": "nom", "title": "Nom"}, {"field": "prenom", "title": "Prénom"},
            {"field": "departement", "title": "Département d'attache"}, {"field": "pole", "title": "Pôle"},
            {"field": "grade_si", "title": "Grade (SI)"}, {"field": "statut_si", "title": "Statut SI"},
            {"field": "badges", "title": "Badges"}]
    cols += [{"field": k, "title": OCR_LABELS.get(k, k), "ocr": True} for k in OCR_FIELDS]
    from .periods import current_year
    cols += [{"field": "aut_verdict", "title": f"Autorisation {current_year(db)}"},
             {"field": "aut_annees", "title": "Années d'autorisation (pièces)"},
             {"field": "periodes", "title": "Périodes d'activité (listes)"},
             {"field": "relance", "title": "Relance"},
             {"field": "traite_le", "title": "Traité le"}, {"field": "valide_le", "title": "Validé le"},
             {"field": "n_files", "title": "Fichiers"}]
    m = db.one("SELECT mapping_json FROM field_mapping WHERE is_current=1 ORDER BY id DESC LIMIT 1")
    mapping = loads(m["mapping_json"], {}) if m else {}
    imp = db.one("SELECT headers_json FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    for h in (loads(imp["headers_json"], []) if imp else []):
        fld = mapping.get(h)
        cols.append({"field": "si." + h, "title": "SI – " + h, "si": True, "sensitive": fld in SENSITIVE,
                     "si_field": FIELD_LABELS.get(fld)})
    return cols


def departments(db):
    return [r["departement"] for r in db.q("SELECT DISTINCT departement FROM teacher WHERE departement IS NOT NULL "
                                           "AND departement<>'' ORDER BY departement")]


def poles(db):
    return [r["pole"] for r in db.q("SELECT DISTINCT pole FROM teacher WHERE pole IS NOT NULL AND pole<>'' ORDER BY pole")]
