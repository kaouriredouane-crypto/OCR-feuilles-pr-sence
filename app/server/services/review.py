"""Revue rapide par lot (3.17, D-126) : un champ à la fois, pour tous les dossiers où sa valeur est « à vérifier ».

Une valeur acceptée telle quelle est enregistrée comme une correction manuelle de même valeur (historisée, annulable
au journal des opérations, jamais écrasée par une relance OCR) : c'est la règle de toutes les corrections.
Les dossiers déjà validés sont exclus (une correction les ferait passer « Validé puis modifié »).
"""
from . import overrides as OV
from .results import OCR_LABELS, grid_rows

# champs proposés à la revue, dans l'ordre de l'écran (ceux qui servent au paiement d'abord)
FIELDS = ["rib", "banque", "cin", "contrat", "grade_check", "annee", "date", "total_h", "h_sem", "semaines", "etab",
          "specialite", "diplomes", "diplome_ok", "secteur", "piece_i", "attest_m", "cv"]
EMPTY = ("", "Non", None)


def _rows(db, filters):
    f = dict(filters or {}, with_si=False)
    return [r for r in grid_rows(db, f) if r["traite_le"] and not r["valide_le"]]


def _pending(row, field):
    return row["_st"].get(field) == "av" and row.get(field) not in EMPTY


def summary(db, filters=None):
    """[{field, label, count}] : nombre de valeurs à vérifier par champ (champs sans rien à vérifier omis)."""
    rows = _rows(db, filters)
    out = []
    for k in FIELDS:
        n = sum(1 for r in rows if _pending(r, k))
        if n:
            out.append({"field": k, "label": OCR_LABELS.get(k, k), "count": n})
    return out


def queue(db, field, filters=None):
    """Dossiers dont la valeur du champ est à vérifier, les plus proches d'être complets d'abord (score décroissant)."""
    if field not in FIELDS:
        raise ValueError("Ce champ ne se revoit pas en lot.")
    rows = [r for r in _rows(db, filters) if _pending(r, field)]
    rows.sort(key=lambda r: (-(r.get("score") or 0), r["nom"] or "", r["prenom"] or ""))
    return [{"teacher_id": r["id"], "nom": r["nom"], "prenom": r["prenom"], "departement": r["departement"],
             "grade_si": r["grade_si"], "value": r.get(field), "score": r.get("score")} for r in rows]


def editor(db, field):
    """Liste de choix du champ (None = saisie libre)."""
    if field == "grade_check":
        return OV.grade_choices()
    return OV.CHOICES.get(field)


def hint(db, tid, field, value):
    """Texte à repérer sur la pièce : pour le contrôle du grade, le grade (le verdict lui-même n'est pas écrit)."""
    if field == "grade_check":
        return db.val("SELECT grade_si FROM teacher WHERE id=?", (tid,)) or ""
    return value or ""
