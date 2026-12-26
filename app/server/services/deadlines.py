"""Échéances et rappels de l'Accueil (3.26, D-135).

Trois sources (choix de l'utilisateur) :
- le **calendrier de campagne** : dates saisies à la main (dépôt des dossiers, état de paiement, commission…). Une
  échéance dépassée et non faite reste en rouge jusqu'à « Fait » ou « Reporter » (nouvelle date, tracée au journal) ;
- les **échéances des relances** (cycle en cours, D-134) qui arrivent dans le délai de prévenance, ou sont dépassées ;
- la **sauvegarde externe** : sauvegarde complète (.cdsave) exportée, ou copie hors du PC confirmée, tous les N jours.

Rien n'est envoyé : la carte de l'Accueil et la pastille de l'onglet Accueil sont les seuls rappels. Les données sont
des réglages (table `settings`, suivie par le journal des opérations : chaque changement s'annule).
"""
import datetime as dt
import uuid

from ..db import now_iso

DEFAULTS = {"lead": 7, "backup_days": 30}
TITLE_MAX = 120


def settings(db):
    s = dict(DEFAULTS, **(db.get_setting("rappels") or {}))
    return {k: int(s[k]) for k in DEFAULTS}


def save_settings(db, body):
    s = settings(db)
    for k, (lo, hi, what) in {"lead": (0, 90, "Prévenir … jours avant"),
                              "backup_days": (1, 365, "Sauvegarde externe tous les … jours")}.items():
        if k in body and body[k] is not None:
            try:
                v = int(body[k])
            except (TypeError, ValueError):
                raise ValueError(f"{what} : un nombre de jours est attendu.") from None
            if not lo <= v <= hi:
                raise ValueError(f"{what} : entre {lo} et {hi} jours.")
            s[k] = v
    db.set_setting("rappels", s)
    return s


# ------------------------------------------------------------------ calendrier de campagne
def calendar(db):
    return sorted(db.get_setting("echeances") or [], key=lambda x: (x["date"], x["title"]))


def _date(v):
    try:
        return dt.date.fromisoformat(str(v or "")[:10]).isoformat()
    except ValueError:
        raise ValueError("Date attendue au format jj/mm/aaaa.") from None


def _clean(body, cur=None):
    out = dict(cur or {})
    if "title" in body or cur is None:
        t = " ".join(str(body.get("title") or "").split())[:TITLE_MAX]
        if not t:
            raise ValueError("Donnez un intitulé à l'échéance (ex. « Transmission de l'état de paiement S1 »).")
        out["title"] = t
    if "date" in body or cur is None:
        out["date"] = _date(body.get("date"))
    if "lead" in body:
        lead = body.get("lead")
        if lead in (None, ""):
            out["lead"] = None
        else:
            try:
                lead = int(lead)
            except (TypeError, ValueError):
                raise ValueError("Prévenir … jours avant : un nombre de jours est attendu.") from None
            if not 0 <= lead <= 365:
                raise ValueError("Prévenir … jours avant : entre 0 et 365 jours.")
            out["lead"] = lead
    if "note" in body:
        out["note"] = str(body.get("note") or "").strip()[:500]
    return out


def add(db, body):
    e = _clean(body)
    e.update(id=uuid.uuid4().hex[:10], done_at=None, created_at=now_iso(), lead=e.get("lead"), note=e.get("note", ""))
    db.set_setting("echeances", calendar(db) + [e])
    return e


def _find(items, eid):
    for e in items:
        if e["id"] == eid:
            return e
    raise ValueError("Échéance introuvable (déjà supprimée ?).")


def update(db, eid, body):
    items = calendar(db)
    e = _find(items, eid)
    before = e["date"]
    e.update(_clean(body, e))
    if e["date"] != before:          # reportée : de nouveau à faire
        e["done_at"] = None
    db.set_setting("echeances", items)
    return e, before


def set_done(db, eid, done):
    items = calendar(db)
    e = _find(items, eid)
    e["done_at"] = now_iso() if done else None
    db.set_setting("echeances", items)
    return e


def delete(db, eid):
    items = calendar(db)
    e = _find(items, eid)
    db.set_setting("echeances", [x for x in items if x["id"] != eid])
    return e


# ------------------------------------------------------------------ sauvegarde externe
def note_export(db):
    """Sauvegarde complète exportée par l'utilisateur (pas les archives faites par la clôture d'année)."""
    db.set_setting("last_full_export", {"at": now_iso()})


def confirm_copy(db):
    db.set_setting("external_copy", {"at": now_iso()})


def backup_state(db, today=None):
    today = today or dt.date.today()
    s = settings(db)
    marks = [(db.get_setting(k) or {}).get("at") for k in ("last_full_export", "external_copy")]
    last = max([m for m in marks if m] or [""])
    if not last:
        return {"last": None, "due": None, "days": None}
    due = dt.date.fromisoformat(last[:10]) + dt.timedelta(days=s["backup_days"])
    return {"last": last, "due": due.isoformat(), "days": (due - today).days}


# ------------------------------------------------------------------ rappels de l'Accueil
def _fr(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso else ""


def when(days):
    if days < 0:
        return f"dépassée depuis {-days} jour{'s' if days < -1 else ''}"
    if days == 0:
        return "aujourd'hui"
    if days == 1:
        return "demain"
    return f"dans {days} jours"


def reminders(db, relance_items=None, today=None, has_data=True):
    """Liste triée (dépassées d'abord) : {kind, level ('ko' dépassée, 'av' proche), date, days, title, detail, href,
    id?}. relance_items = sortie de relances.to_do (déjà calculée par l'Accueil)."""
    today = today or dt.date.today()
    s = settings(db)
    out = []
    for e in calendar(db):
        if e.get("done_at"):
            continue
        days = (dt.date.fromisoformat(e["date"]) - today).days
        lead = s["lead"] if e.get("lead") is None else int(e["lead"])
        if days < 0 or days <= lead:
            out.append({"kind": "calendrier", "id": e["id"], "level": "ko" if days < 0 else "av", "date": e["date"],
                        "days": days, "title": e["title"], "detail": e.get("note") or "",
                        "href": "#/parametres?onglet=echeances"})
    groups = {}
    for x in relance_items or []:
        if x.get("stage") in ("attente", "retard") and x.get("due_iso"):
            groups.setdefault((x["due_iso"], x.get("canal") == "scolarite"), []).append(x)
    for (due, scol), lst in sorted(groups.items()):
        days = (dt.date.fromisoformat(due) - today).days
        if days > s["lead"]:
            continue
        n = len(lst)
        names = ", ".join(f"{x['nom']} {x['prenom']}" for x in lst[:3]) + (f" et {n - 3} autre(s)" if n > 3 else "")
        out.append({"kind": "relance", "level": "ko" if days < 0 else "av", "date": due, "days": days,
                    "title": (f"Réponse de la scolarité attendue pour {n} enseignant(s)" if scol
                              else f"Échéance de {n} relance(s)"), "detail": names,
                    "href": ("#/relances?dest=scolarite" + ("&vue=suivante" if days < 0 else "")) if scol
                    else ("#/relances?vue=suivante" if days < 0 else "#/relances")})
    if has_data:
        b = backup_state(db, today)
        if b["last"] is None:
            out.append({"kind": "sauvegarde", "level": "ko", "date": today.isoformat(), "days": 0,
                        "title": "Aucune sauvegarde complète hors du PC",
                        "detail": "Exportez une sauvegarde complète et copiez-la sur une clé USB ou un disque externe.",
                        "href": "#/parametres?onglet=sauvegardes"})
        elif b["days"] <= s["lead"]:
            out.append({"kind": "sauvegarde", "level": "ko" if b["days"] < 0 else "av", "date": b["due"],
                        "days": b["days"], "title": "Sauvegarde externe à refaire",
                        "detail": f"Dernière le {_fr(b['last'][:10])} ; à refaire tous les {s['backup_days']} jours.",
                        "href": "#/parametres?onglet=sauvegardes"})
    if has_data:                                   # 3.27 (D-136) : durées de conservation atteintes
        try:
            from .retention import due
            dd = due(db, today)
        except Exception:
            dd = {"total": 0}
        if dd["total"]:
            parts = []
            if dd["a_effacer"]:
                parts.append(f"{dd['a_effacer']} dossier(s) à anonymiser")
            if dd["archives"]:
                parts.append(f"{len(dd['archives'])} archive(s) d'année à supprimer")
            out.append({"kind": "conservation", "level": "av", "date": today.isoformat(), "days": 0,
                        "title": "Durée de conservation atteinte",
                        "detail": " ; ".join(parts) + " — à examiner puis confirmer (rien n'est effacé sans vous).",
                        "href": "#/parametres?onglet=conservation"})
    for x in out:
        x["when"] = "à faire" if (x["kind"] == "sauvegarde" and x["days"] == 0 and x["title"].startswith("Aucune")) \
            or x["kind"] == "conservation" else when(x["days"])
        x["date_fr"] = _fr(x["date"])
    out.sort(key=lambda x: (x["level"] != "ko", x["date"], x["title"]))
    return out
