"""Contrôle des autorisations par année universitaire (règle A13, D-057).

Pour chaque enseignant, toutes les pages classées « Autorisation » par le moteur sont relues avec la fonction du
moteur `extract.autorisation_fields` (année, date, heures) : on obtient l'historique de ses autorisations.
Verdict (information indicative, sans effet sur les « Pièces manquantes ») par rapport à l'année en cours :
  vert   « Autorisation AAAA-AAAA présente »        (année écrite sur l'autorisation)
  orange « … année déduite de la date – à vérifier » (année absente : déduite de la date par la règle du moteur)
  rouge  « Autorisation d'une année antérieure seulement (AAAA-AAAA) »
  orange « Autorisation présente – année illisible » / « Autorisation pour une année future seulement »
  rouge  « Aucune autorisation »
Encadrants de stage : même contrôle, sans exigence sur le volume horaire.
"""
import datetime as dt
import logging
import threading

from ocr_dossiers import extract as E

from ..db import loads, now_iso
from . import periods as P

log = logging.getLogger(__name__)
AUT_LABEL = "Autorisation"


REMATCH_DONE = "rattachements_mot_distinct"


def _val(res, k):
    v = res.get(k)
    return v[0] if v else None


def extract_history(docs, pages_by_doc, detail):
    """Autorisations lues dans les pages classées « Autorisation » (classement fait par analyse_teacher)."""
    aut_pages = {(d[0], d[1]) for d in detail or [] if str(d[2]).split(" – ")[0] == AUT_LABEL}
    out = []
    for doc in docs:
        pages = pages_by_doc.get(doc["id"])
        if not isinstance(pages, list):
            continue
        for p in pages:
            if (doc["rel_path"], p.get("page")) not in aut_pages:
                continue
            res = E.autorisation_fields(p)
            an = res.get("annee")
            d = _val(res, "date")
            out.append({"file": doc["rel_path"], "page": p.get("page"),
                        "annee": an[0] if an else None,
                        "annee_source": None if not an else ("à vérifier" if an[1] == E.DOUTE else "lue"),
                        "date": d.isoformat() if isinstance(d, dt.date) else None,
                        "total_h": _val(res, "total_h"), "h_sem": _val(res, "h_sem"),
                        "semaines": _val(res, "semaines"), "encadrement": bool(res.get("encadrement"))})
    return out


def store(db, teacher_id, result_id, entries):
    ts = now_iso()
    with db.tx() as c:
        c.execute("DELETE FROM authorization_doc WHERE teacher_id=?", (teacher_id,))
        for e in entries:
            c.execute("INSERT INTO authorization_doc(teacher_id, result_id, file, page, annee, annee_source, date, "
                      "total_h, h_sem, semaines, encadrement, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      (teacher_id, result_id, e["file"], e["page"], e["annee"], e["annee_source"], e["date"],
                       None if e["total_h"] is None else str(e["total_h"]),
                       None if e["h_sem"] is None else str(e["h_sem"]),
                       None if e["semaines"] is None else str(e["semaines"]), int(e["encadrement"]), ts))
        if result_id:
            c.execute("UPDATE result SET aut_scanned=1 WHERE id=?", (result_id,))


def verdict(entries, current, dispense=None):
    """(texte, état) — état : ok / av / ko ; None si le dossier n'a jamais été traité.
    dispense : `services.dispense.status(valeurs affichées)` (D-124) — sans autorisation de l'année, un profil
    dispensé est « Autorisation non requise (…) » (vert, ou orange si la dispense est à confirmer)."""
    txt, etat = _verdict(entries, current)
    if etat and etat != "ok" and dispense and dispense["code"] != "requise":
        return "Autorisation " + dispense["label"][0].lower() + dispense["label"][1:], dispense["etat"]
    return txt, etat


def _verdict(entries, current):
    if entries is None:
        return None, None
    if not entries:
        return "Aucune autorisation", "ko"
    cur = [e for e in entries if e["annee"] == current]
    if any(e["annee_source"] == "lue" for e in cur):
        return f"Autorisation {current} présente", "ok"
    if cur:
        return f"Autorisation {current} (année déduite de la date – à vérifier)", "av"
    years = sorted({e["annee"] for e in entries if e["annee"]})
    if not years:
        return "Autorisation présente – année illisible", "av"
    older = [y for y in years if y < current]
    if older and len(older) == len(years):
        return f"Autorisation d'une année antérieure seulement ({older[-1]})", "ko"
    return f"Autorisation pour une autre année seulement ({', '.join(years)})", "av"


def all_by_teacher(db):
    out = {}
    for r in db.q("SELECT * FROM authorization_doc ORDER BY annee DESC, date DESC"):
        out.setdefault(r["teacher_id"], []).append(r)
    scanned = {r["teacher_id"] for r in db.q("SELECT teacher_id FROM result WHERE is_current=1 AND aut_scanned=1")}
    for t in scanned:
        out.setdefault(t, [])
    return out


def by_teacher(db, tid):
    if not db.one("SELECT id FROM result WHERE teacher_id=? AND is_current=1 AND aut_scanned=1", (tid,)):
        rows = db.q("SELECT * FROM authorization_doc WHERE teacher_id=? ORDER BY annee DESC, date DESC", (tid,))
        return rows or None
    return db.q("SELECT * FROM authorization_doc WHERE teacher_id=? ORDER BY annee DESC, date DESC", (tid,))


def years_summary(entries):
    return ", ".join(sorted({e["annee"] for e in entries if e["annee"]}, reverse=True))


def year_report(db, annee, teacher_ids=None):
    """Par année universitaire : indicateurs et liste (enseignants concernés : teacher_ids, sinon actifs du SI)."""
    hist = all_by_teacher(db)
    if teacher_ids is None:
        from .ocr_queue import eligible_teachers
        teacher_ids = {t["id"] for t in eligible_teachers(db)}
    teachers = {t["id"]: t for t in db.q("SELECT id, nom, prenom, departement, pole FROM teacher")}
    from .dispense import by_teacher as dispenses
    disp = dispenses(db)
    counts = {"ok": 0, "av": 0, "ko": 0, "non_traite": 0}
    rows = []
    for tid in teacher_ids:
        t = teachers.get(tid)
        if not t:
            continue
        txt, etat = verdict(hist.get(tid), annee, disp.get(tid))
        counts[etat or "non_traite"] += 1
        docs = [e for e in hist.get(tid, []) if e["annee"] == annee]
        rows.append({"id": tid, "nom": t["nom"], "prenom": t["prenom"], "departement": t["departement"],
                     "pole": t["pole"], "verdict": txt or "Pas encore traité", "etat": etat,
                     "annees": years_summary(hist.get(tid, [])),
                     "fichiers": [f"{e['file']} p.{e['page']}" for e in docs]})
    rows.sort(key=lambda r: ({"ko": 0, "av": 1, "ok": 2, None: 3}[r["etat"]], r["nom"] or ""))
    return {"annee": annee, "counts": counts, "total": len(rows), "rows": rows}


# ----------------------------------------------------------------------- rattrapage depuis le cache
def backfill(state):
    """Dossiers traités avant la v2.1 : historique reconstitué depuis le cache (aucune relecture OCR)."""
    from . import bundles
    from .ocr_queue import cached_pages
    db = state.db
    todo = db.q("SELECT id, teacher_id, detail_json FROM result WHERE is_current=1 AND aut_scanned=0")
    n = 0
    for r in todo:
        try:
            docs = bundles.teacher_documents(db, r["teacher_id"])
            pages = {d["id"]: cached_pages(state, d["cache_key"]) for d in docs}
            pages = {k: v for k, v in pages.items() if v is not None}
            detail = loads(r["detail_json"], [])
            store(db, r["teacher_id"], r["id"], extract_history(docs, pages, detail))
            from . import anomalies
            anomalies.store_extra(db, r["id"], anomalies.page_info(docs, pages, detail))
            n += 1
        except Exception:
            log.exception("historique des autorisations (enseignant %s)", r["teacher_id"])
    if n:
        log.info("historique des autorisations reconstitué pour %s dossier(s)", n)
    try:                                   # 3.30 (D-143) : déclarations sur l'honneur prises pour des autorisations
        from . import reclass
        reclass.fix_declarations(state)
    except Exception:
        log.exception("déclarations sur l'honneur")
    try:                                   # 3.41.1 (D-165) : rattachements recalculés une fois (même mot en nom et prénom)
        if not db.get_setting(REMATCH_DONE):
            bundles.rematch(db)
            db.set_setting(REMATCH_DONE, True)
    except Exception:
        log.exception("rattachements automatiques")
    try:                                   # 3.29 (D-140) : dates des attestations des dossiers déjà traités
        from . import carryover
        carryover.backfill(state)
    except Exception:
        log.exception("dates des attestations")
    try:                                   # anomalies de tous les dossiers (nouveaux contrôles de la phase 2)
        from . import anomalies
        anomalies.compute(db)
    except Exception:
        log.exception("calcul des anomalies")
    return n


_BG: list = []                     # fils de rattrapage en cours (attendus avant de fermer la base : voir state.lock)


def start_backfill(state):
    t = threading.Thread(target=backfill, args=(state,), name="autorisations", daemon=True)
    _BG.append(t)
    t.start()
    return t


def wait_background(timeout=60):
    """Attend la fin des fils de rattrapage avant de fermer la base (évite une lecture sur une base fermée)."""
    for t in list(_BG):
        if t.is_alive() and t is not threading.current_thread():
            t.join(timeout)
        if not t.is_alive():
            _BG.remove(t)


def current_year(db):
    return P.current_year(db)
