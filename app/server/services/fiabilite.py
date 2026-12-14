"""Fiabilité réelle de la lecture, champ par champ (phase 4, D-115).

Mesurée sur les dossiers VALIDÉS : l'utilisateur les a vérifiés, la valeur affichée y est donc la bonne. Pour chaque
champ, on compare la valeur trouvée par la lecture (résultat OCR courant) à cette valeur finale :
  - juste    : la lecture avait trouvé la bonne valeur (pas de correction, ou correction identique) ;
  - corrigé  : la lecture avait trouvé une AUTRE valeur, corrigée à la main → erreur de lecture ;
  - complété : la lecture n'avait rien trouvé (ou « à vérifier »), la valeur a été saisie à la main ;
  - absent   : rien de lu, rien de saisi (pièce absente du dossier) → non compté.
Taux affiché : « lu correctement » = juste / (juste + corrigé), avec le nombre de dossiers ; « non lu » =
complété / (juste + corrigé + complété). Les corrections déduites d'une autre (« auto : … ») ne comptent pas.
Rien n'est enregistré : calcul à la demande, sur les seules données de la base.
"""
import re

from ..db import loads
from .overrides import AUTO

CHAMPS = [("rib", "RIB"), ("banque", "Banque"), ("cin", "N° CIN"), ("date", "Date d'autorisation"),
          ("h_sem", "Heures par semaine"), ("semaines", "Semaines"), ("annee", "Année"),
          ("specialite", "Spécialité"), ("etab", "Établissement"), ("grade_check", "Contrôle du grade"),
          ("contrat", "Contrat")]
MIN_DOSSIERS = 10           # en dessous, le taux n'est pas affiché (trop peu de dossiers pour être parlant)


def _vide(champ, v):
    if v is None or str(v).strip() == "":
        return True
    s = str(v).lower()
    if champ == "cin" and s in ("oui", "non"):
        return True                                   # pièce vue mais n° non écrit : la lecture n'a pas conclu
    if champ == "rib" and ("illisible" in s or "invalide" in s or s == "non"):
        return True
    return "à vérifier" in s or "non vérifi" in s


def _norm(champ, v):
    s = str(v).strip()
    if champ == "rib":
        return re.sub(r"\D", "", s)
    if champ == "cin":
        return re.sub(r"\s", "", s).upper()
    if champ == "date":
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
        if m:
            return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
        return s[:10]
    return s.casefold()


def compute(db, teacher_ids=None):
    """{"champs": [{champ, label, juste, corrige, complete, n, pct, non_lu_pct}], "dossiers": n validés}."""
    rows = db.q("SELECT r.teacher_id, r.values_json FROM result r JOIN validation v ON v.teacher_id=r.teacher_id "
                "AND v.active=1 WHERE r.is_current=1")
    if teacher_ids is not None:
        keep = set(teacher_ids)
        rows = [r for r in rows if r["teacher_id"] in keep]
    ovs = {}
    for o in db.q("SELECT teacher_id, field, new_value, comment FROM override WHERE active=1"):
        if not (o["comment"] or "").startswith(AUTO):
            ovs[(o["teacher_id"], o["field"])] = loads(o["new_value"]) if o["new_value"] is not None else None
    out = []
    for champ, label in CHAMPS:
        c = {"juste": 0, "corrige": 0, "complete": 0}
        for r in rows:
            lu = loads(r["values_json"], {}).get(champ)
            corrige = (r["teacher_id"], champ) in ovs
            final = ovs[(r["teacher_id"], champ)] if corrige else lu
            if _vide(champ, lu):
                if corrige and not _vide(champ, final):
                    c["complete"] += 1
            elif not corrige or (final is not None and _norm(champ, lu) == _norm(champ, final)):
                c["juste"] += 1
            else:
                c["corrige"] += 1
        lus = c["juste"] + c["corrige"]
        tot = lus + c["complete"]
        out.append({"champ": champ, "label": label, **c, "n": lus,
                    "pct": round(100 * c["juste"] / lus) if lus >= MIN_DOSSIERS else None,
                    "non_lu_pct": round(100 * c["complete"] / tot) if tot >= MIN_DOSSIERS else None})
    return {"champs": out, "dossiers": len(rows), "min": MIN_DOSSIERS}
