"""Pièces reprises d'une année sur l'autre (3.29, D-140) : ce qui reste valable, et l'ancienneté des attestations.

Choix de l'utilisateur (23/12/2026), qui confirment ceux de la clôture d'année (D-132) :
- tout ce qui a été fourni reste valable l'année suivante, contrat compris ; seule l'autorisation est redemandée ;
- l'expiration de la CIN reste celle constatée à la lecture (rien de changé) ;
- une attestation de travail ou de l'Ordre de plus de 2 ans est signalée « ancienne, à vérifier » (orange) : elle
  n'est pas redemandée et le dossier reste complet ;
- la fiche montre chaque pièce, l'année de sa réception et son état.
"""
import datetime as dt
import logging

from ocr_dossiers import config as C
from ocr_dossiers import extract as E

from ..db import dumps, loads
from . import periods as P

log = logging.getLogger(__name__)

ATT_MAX_YEARS = 2
ATT_TYPES = ("ATT_TRAVAIL", "ATT_ORDRE")
_ATT_LABELS = {C.DOC_LABEL[t]: t for t in ATT_TYPES}
ORDER = {t: i for i, t in enumerate(C.DOC_TYPES)}


# ------------------------------------------------------------------ attestations : date
def attestation_dates(docs, pages_by_doc, detail, today=None):
    """[{file, typ, date}] — une ligne par fichier et par type ; date = la plus récente date passée écrite sur ses pages
    d'attestation (une attestation cite aussi des dates plus anciennes : naissance, recrutement), None si aucune."""
    att = {(d[0], d[1]): _ATT_LABELS[lab] for d in detail or [] if (lab := str(d[2]).split(" – ")[0]) in _ATT_LABELS}
    out: dict = {}
    for doc in docs:
        pages = pages_by_doc.get(doc["id"])
        for p in pages if isinstance(pages, list) else []:
            typ = att.get((doc["rel_path"], p.get("page")))
            if not typ:
                continue
            ds = [d for d in E.find_dates(p.get("text") or "") if E.valid_recent(d, today)]
            k = (doc["rel_path"], typ)
            out[k] = max([x for x in (out.get(k), *ds) if x], default=None)
    return [{"file": f, "typ": t, "date": d.isoformat() if d else None} for (f, t), d in out.items()]


def is_old(iso, today=None):
    """Vrai si la date a plus de ATT_MAX_YEARS ans (jour anniversaire : pas encore)."""
    if not iso:
        return False
    t = today or dt.date.today()
    d = dt.date.fromisoformat(iso)
    return (t.year - ATT_MAX_YEARS, t.month, t.day) > (d.year, d.month, d.day)


def old_attestation(extra, today=None):
    """L'attestation la plus récente du dossier si elle est ancienne, sinon None. Une attestation dont la date n'est
    pas lue peut être récente : rien n'est alors signalé."""
    atts = (extra or {}).get("attestations") or []
    if not atts or any(not a["date"] for a in atts):
        return None
    last = max(atts, key=lambda a: a["date"])
    return last if is_old(last["date"], today) else None


def fr(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso else ""


def anomaly_text(a):
    return (f"{C.DOC_LABEL[a['typ']]} datée du {fr(a['date'])} : plus de {ATT_MAX_YEARS} ans, à vérifier "
            "(la situation a pu changer). Elle reste acceptée et n'est pas redemandée.")


def backfill(state):
    """Dossiers traités avant la 3.29 : dates des attestations lues dans le cache (aucune relecture OCR)."""
    from . import bundles
    from .ocr_queue import cached_pages
    db = state.db
    n = 0
    for r in db.q("SELECT id, teacher_id, detail_json, extra_json FROM result WHERE is_current=1 AND "
                  "(extra_json IS NULL OR extra_json NOT LIKE '%\"attestations\"%')"):
        try:
            detail = loads(r["detail_json"], []) or []
            files = {d[0] for d in detail if str(d[2]).split(" – ")[0] in _ATT_LABELS}
            docs = [d for d in bundles.teacher_documents(db, r["teacher_id"]) if d["rel_path"] in files] if files else []
            pages = {d["id"]: cached_pages(state, d["cache_key"]) for d in docs}
            extra = {**(loads(r["extra_json"], {}) or {}), "attestations": attestation_dates(docs, pages, detail)}
            with db.tx() as c:
                c.execute("UPDATE result SET extra_json=? WHERE id=?", (dumps(extra), r["id"]))
            n += 1
        except Exception:
            log.exception("dates des attestations (enseignant %s)", r["teacher_id"])
    return n


# ------------------------------------------------------------------ année de réception
def year_received(day_iso, closures):
    """Année universitaire où une pièce a été reçue : celle de la date, corrigée par les clôtures (une pièce reçue en
    juillet après la clôture de 2026-2027 appartient à 2027-2028)."""
    y = P.year_of(dt.datetime.fromisoformat(day_iso).astimezone().date())
    for c in closures:
        y = max(y, c["nouvelle"]) if day_iso >= c["at"] else min(y, c["annee"])
    return y


def _first_seen(db, doc):
    """Première réception : une pièce déplacée ou renommée (même contenu) garde la date de l'original."""
    best = min(x for x in (doc["created_at"], doc.get("arrived_at")) if x)
    todo, seen = [doc["id"]], {doc["id"]}
    while todo:
        for p in db.q("SELECT id, created_at, arrived_at FROM document WHERE replaced_by=? AND sha256=?",
                      (todo.pop(), doc["sha256"])):
            if p["id"] not in seen:
                seen.add(p["id"])
                todo.append(p["id"])
                best = min(x for x in (best, p["created_at"], p["arrived_at"]) if x)
    return best


# ------------------------------------------------------------------ carte de la fiche
def _state(typ, doc, vals, notes, aut, aut_etat, atts, cur):
    """(texte, couleur) d'une pièce, d'après ce qui est déjà établi sur le dossier (aucun nouveau contrôle).
    aut_etat : verdict de l'année (A13) ; « à renouveler » seulement s'il est rouge (ni autorisation de l'année, ni
    dispense)."""
    if typ == "AUTORISATION":
        years = {a["annee"] for a in aut if a["file"] == doc["rel_path"]}
        if cur in years:
            return f"Pour {cur}", "ok"
        known = sorted(y for y in years if y)
        if not known:
            return "Année illisible", "av"
        txt = "Pour " + ", ".join(known)
        return (txt + " : à renouveler", "ko") if aut_etat == "ko" else (txt, None)
    if typ in ATT_TYPES:
        a = next((x for x in atts if x["file"] == doc["rel_path"] and x["typ"] == typ), None)
        if a and a["date"]:
            return (f"Ancienne, à vérifier ({fr(a['date'])})", "av") if is_old(a["date"]) else \
                (f"Datée du {fr(a['date'])}", "ok")
        return "Date non lue", None
    if typ == "CIN":
        n = next((n for n in notes if str(n).startswith("CIN expirée")), None)
        return (n, "ko") if n else ("Reste valable", "ok")
    if typ == "CONTRAT" and vals.get("_contrat_etat") in ("KO", "AV"):
        return ("Non signé ou non légalisé", "ko") if vals["_contrat_etat"] == "KO" else ("À vérifier", "av")
    if typ == "RIB" and (vals.get("rib_score") or 0) < 100:
        return ("À vérifier", "av") if vals.get("rib_score") else ("Illisible ou invalide", "ko")
    return "Reste valable", "ok"


def card(db, docs, vals, notes, aut, aut_etat, extra):
    """Pièces du dossier par type : année de réception, reprise ou non, état."""
    from . import year_close as YC
    cur = P.current_year(db)
    closures = YC.closures(db)
    atts = (extra or {}).get("attestations") or []
    rows = []
    for d in docs:
        types = db.q("SELECT typ, min(page_no) AS page FROM page WHERE document_id=? AND typ IS NOT NULL AND typ<>'' "
                     "AND typ<>'AUTRE' GROUP BY typ", (d["id"],))
        if not types:
            continue
        got = _first_seen(db, d)
        y = year_received(got, closures)
        for t in types:
            txt, etat = _state(t["typ"], d, vals, notes, aut or [], aut_etat, atts, cur)
            rows.append({"document_id": d["id"], "page": t["page"], "typ": t["typ"],
                         "label": C.DOC_LABEL.get(t["typ"], t["typ"]), "recue_le": got, "annee": y,
                         "reprise": y < cur, "etat": etat, "texte": txt})
    rows.sort(key=lambda r: (ORDER.get(r["typ"], 99), r["recue_le"]))
    return {"annee_courante": cur, "n_reprises": sum(1 for r in rows if r["reprise"]), "rows": rows}
