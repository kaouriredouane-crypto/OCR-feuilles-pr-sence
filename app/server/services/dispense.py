"""Dispense d'autorisation (règle A7 bis, D-124, validée le 18/12/2026) appliquée aux valeurs AFFICHÉES.

La règle est celle du moteur (`extract.autorisation_exigee`) ; ici elle s'applique au secteur et à la colonne
« Engagement/Ordre/Autorisation » affichés, corrections manuelles comprises, pour que la dispense suive une
correction du secteur. Une dispense « à confirmer » (engagement sur l'honneur ou attestation de l'Ordre seuls)
devient certaine quand l'utilisateur la confirme sur la fiche (correction « _aut_dispense », jamais écrasée par une
relance OCR).
"""
import re

from ocr_dossiers import extract as E

FIELD = "_aut_dispense"
CONFIRMED = "confirmée"
_MISS = re.compile(r"^Pièces manquantes : (.*)$")


def pieces_of(vals):
    return [x.strip() for x in str(vals.get("piece_i") or "").split(";") if x.strip() and x.strip() != "Non"]


def status(vals):
    """{"code": requise / non_requise / a_confirmer, "motif", "label", "etat"} pour les valeurs affichées."""
    code, motif = E.autorisation_exigee(vals.get("secteur"), pieces_of(vals))
    if code == "a_confirmer" and vals.get(FIELD) == CONFIRMED:
        return {"code": "non_requise", "motif": motif, "label": f"Non requise ({motif}, confirmé)", "etat": "ok",
                "confirmee": True}
    if code == "non_requise":
        return {"code": code, "motif": motif, "label": f"Non requise ({motif})", "etat": "ok", "confirmee": False}
    if code == "a_confirmer":
        return {"code": code, "motif": motif, "label": f"Non requise ? ({motif}) – à confirmer", "etat": "av",
                "confirmee": False}
    return {"code": code, "motif": "", "label": "", "etat": None, "confirmee": False}


def has_authorization(vals):
    return "Autorisation" in pieces_of(vals)


def adjust_notes(notes, vals, ocr_vals=None):
    """« Pièces manquantes » selon les valeurs affichées : « Autorisation » retirée si elle n'est pas exigée ; ajoutée
    seulement si une correction a fait perdre une dispense que le moteur avait appliquée (ex. secteur corrigé de Privé
    en Public) et que l'autorisation manque. ocr_vals : valeurs du moteur (sans corrections)."""
    d = status(vals)
    lost = ocr_vals is not None and status(ocr_vals)["code"] != "requise"
    need = d["code"] == "requise" and lost and not has_authorization(vals)
    out, done = [], False
    for n in notes or []:
        m = _MISS.match(n)
        if m and not done:
            items = [x.strip() for x in m.group(1).split(",") if x.strip()]
            if d["code"] != "requise":
                items = [x for x in items if x != "Autorisation"]
            elif need and "Autorisation" not in items:
                items.append("Autorisation")
            done = True
            if items:
                out.append("Pièces manquantes : " + ", ".join(items))
            continue
        if n.startswith("Autorisation non requise ?") and d["code"] != "a_confirmer":
            continue
        out.append(n)
    if need and not done and not any(n.startswith("AUCUN FICHIER") for n in out):
        out.insert(0, "Pièces manquantes : Autorisation")
    return out


def by_teacher(db):
    """Dispense de chaque enseignant traité (valeurs affichées)."""
    from .results import displayed
    ovs = {}
    for o in db.q("SELECT * FROM override WHERE active=1 ORDER BY id"):
        ovs.setdefault(o["teacher_id"], []).append(o)
    out = {}
    for r in db.q("SELECT teacher_id, values_json FROM result WHERE is_current=1"):
        vals, _c = displayed(r, ovs.get(r["teacher_id"]))
        out[r["teacher_id"]] = status(vals)
    return out
