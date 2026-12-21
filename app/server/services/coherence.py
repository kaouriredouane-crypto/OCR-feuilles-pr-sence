"""Contrôles de cohérence entre dossiers (3.24, D-133) : même RIB ou même CIN pour deux enseignants, même fichier
rattaché à deux dossiers, heures incohérentes ou au-dessus du plafond annuel.

Choix de l'utilisateur (21/12/2026) : les quatre contrôles ; anomalies **bloquantes** : un dossier concerné ne figure
pas sur l'état de paiement tant que l'anomalie est ouverte (traitée ou ignorée avec un motif : il y revient) ; plafond
d'heures réglable (Paramètres › Référentiels › Seuils), 200 h par défaut. La règle « prêt pour paiement » (A17) ne
change pas : c'est une condition de plus de l'état de paiement (D-131).

Les contrôles portent sur les valeurs AFFICHÉES (corrections comprises) des vacataires actifs. L'empreinte d'une
anomalie contient la valeur concernée et les autres enseignants : si le groupe change, elle est de nouveau ouverte.
"""
import hashlib
import re

TYPES = {
    "rib_partage": ("Même RIB qu'un autre enseignant", "bloquant"),
    "cin_partagee": ("Même n° de CIN qu'un autre enseignant", "bloquant"),
    "fichier_partage": ("Même fichier rattaché à un autre dossier", "bloquant"),
    "heures_incoherentes": ("Heures incohérentes", "bloquant"),
}
DEFAULT_CEILING = 200
TOLERANCE = 1.0


def ceiling(db):
    from .referentials import current
    try:
        return int(current(db, "thresholds").get("plafond_heures") or DEFAULT_CEILING)
    except (TypeError, ValueError):
        return DEFAULT_CEILING


def _rib(v):
    d = re.sub(r"\D", "", str(v or ""))
    return d if len(d) == 24 else None


def _cin(v):
    s = re.sub(r"[^A-Z0-9]", "", str(v or "").upper())
    return s if re.fullmatch(r"[A-Z]{1,2}\d{3,7}", s) else None


def num(v):
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or ""))
    return float(m.group().replace(",", ".")) if m and not str(v).startswith("N/A") else None


def _key(*parts):
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:12]


def _mask(v):
    return "•••• " + v[-4:]


def _fmt_h(x):
    return f"{x:g}".replace(".", ",")


def find(db, items, plafond=None):
    """items : [{id, nom, prenom, departement, rib, cin, cin_si, total_h, h_sem, semaines}] (valeurs affichées).
    → {empreinte: (teacher_id, type, champ, message)}"""
    plafond = ceiling(db) if plafond is None else plafond
    who = {x["id"]: f"{x['nom']} {x['prenom']}" + (f" ({x['departement']})" if x.get("departement") else "")
           for x in items}
    out = {}

    def shared(typ, field, values, label):
        groups = {}
        for tid, v in values:
            groups.setdefault(v, set()).add(tid)
        for v, tids in groups.items():
            if len(tids) < 2:
                continue
            for tid in tids:
                others = sorted(tids - {tid})
                names = ", ".join(who[o] for o in others)
                out[f"{tid}|{typ}|{_key(v, *others)}"] = (
                    tid, typ, field, f"{label} {_mask(v)} figure aussi dans le dossier de : {names}. Vérifiez les "
                    "pièces (erreur de rattachement, doublon à fusionner, pièce d'une autre personne) ; si c'est "
                    "voulu, « Ignorer… » avec le motif.")
    shared("rib_partage", "rib", [(x["id"], _rib(x.get("rib"))) for x in items if _rib(x.get("rib"))], "Le RIB")
    cins = set()
    for x in items:                                     # CIN lue sur les pièces et CIN du SI (un même dossier : une fois)
        for c in {_cin(x.get("cin")), _cin(x.get("cin_si"))} - {None}:
            cins.add((x["id"], c))
    shared("cin_partagee", "cin", sorted(cins), "Le n° de CIN")
    # même fichier (même contenu) rattaché à deux dossiers
    from .bundles import EFFECTIVE_LINKS
    ids = set(who)
    links = {}
    for r in db.q(f"SELECT DISTINCT e.document_id, e.teacher_id, d.rel_path FROM ({EFFECTIVE_LINKS}) e "
                  "JOIN document d ON d.id = e.document_id"):
        if r["teacher_id"] in ids:
            links.setdefault(r["document_id"], [set(), r["rel_path"]])[0].add(r["teacher_id"])
    import os
    for did, (tids, rel) in links.items():
        if len(tids) < 2:
            continue
        for tid in tids:
            others = sorted(tids - {tid})
            out[f"{tid}|fichier_partage|{did}:{_key(*others)}"] = (
                tid, "fichier_partage", str(did),
                f"« {os.path.basename(rel or '')} » est aussi rattaché au dossier de : "
                f"{', '.join(who[o] for o in others)}. Dans la fiche, « Changer d'enseignant » s'il n'est pas à cette "
                "personne ; s'il s'agit d'une pièce commune voulue, « Ignorer… » avec le motif.")
    # heures : heures/semaine × semaines = total (à 1 h près), total ≤ plafond annuel
    for x in items:
        t, hs, s = num(x.get("total_h")), num(x.get("h_sem")), num(x.get("semaines"))
        if t is not None and hs is not None and s is not None and abs(hs * s - t) > TOLERANCE:
            out[f"{x['id']}|heures_incoherentes|calcul:{_key(t, hs, s)}"] = (
                x["id"], "heures_incoherentes", "total_h",
                f"{_fmt_h(hs)} h/semaine × {_fmt_h(s)} semaines = {_fmt_h(hs * s)} h, mais le total lu est "
                f"{_fmt_h(t)} h : vérifiez l'autorisation et corrigez la valeur fausse.")
        if t is not None and t > plafond:
            out[f"{x['id']}|heures_incoherentes|plafond:{_key(t, plafond)}"] = (
                x["id"], "heures_incoherentes", "total_h",
                f"Total de {_fmt_h(t)} h au-dessus du plafond annuel de {plafond} h (Paramètres › Référentiels › "
                "Seuils) : vérifiez l'autorisation.")
    return out


def items_from_rows(rows):
    """Lignes de la grille (results.grid_rows, avec l'extrait SI) → éléments de find()."""
    return [{"id": r["id"], "nom": r["nom"], "prenom": r["prenom"], "departement": r["departement"],
             "rib": r.get("rib"), "cin": r.get("cin"), "cin_si": r.get("_cin_si"), "total_h": r.get("total_h"),
             "h_sem": r.get("h_sem"), "semaines": r.get("semaines")} for r in rows]


def blocking(db, rows):
    """{teacher_id: [libellés]} des anomalies de cohérence non traitées ni ignorées (pour l'état de paiement)."""
    found = find(db, items_from_rows(rows))
    marks = ",".join("?" * len(TYPES))
    closed = {a["fingerprint"] for a in db.q("SELECT fingerprint FROM anomaly WHERE state IN ('traitée','ignorée') "
                                             f"AND type IN ({marks})", tuple(TYPES))}
    out = {}
    for fp, (tid, typ, _f, _m) in found.items():
        if fp not in closed:
            lab = TYPES[typ][0]
            if lab not in out.setdefault(tid, []):
                out[tid].append(lab)
    return out
