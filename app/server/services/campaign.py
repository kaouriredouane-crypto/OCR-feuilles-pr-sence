"""Parcours de campagne de l'Accueil (3.37, D-155) : où en est la campagne, étape par étape.

Six étapes : importer, régler les questions d'import, lire, vérifier, relancer, exporter. Aucune n'est bloquante et rien
n'est enregistré : tout est compté à l'instant, dans le périmètre du filtre global (la liste ouverte par chaque bouton
contient donc exactement les dossiers comptés). L'étape 2 est comptée par l'Accueil (elle ne dépend pas du périmètre).
"""
from . import dashboard as D
from . import relances as RL
from .results import grid_rows


def steps(db, filters=None):
    f = {k: v for k, v in (filters or {}).items() if k in ("departement", "pole", "periode") and v}
    rows = grid_rows(db, dict(f, status="actif", segment="vacataires", with_si=False))
    arr = RL._arrivals(db)
    c = D.context(db)
    si = db.one("SELECT committed_at FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    piece = db.val("SELECT max(created_at) FROM document WHERE replaced_by IS NULL")
    rl = [x for x in RL.to_do(db, rows=rows)]
    verif = [r for r in rows if D.a_verifier(r)]
    a_relancer = [x for x in rl if x["items"] and not x["non_lu"] and x["stage"] in (None, "partielle", "retard")]
    from . import payment
    pay = payment.build(db, f)["totals"]["n"] if any(r["valide_le"] for r in rows) else 0
    return {
        "total": len(rows),
        "importer": {"extrait": si["committed_at"] if si else None, "pieces": piece},
        "lire": {"n": sum(1 for r in rows if not r["traite_le"] or RL.unread(r, arr)),
                 "jamais": sum(1 for r in rows if not r["traite_le"])},
        "verifier": {"n": len(verif), "bloquants": sum(1 for r in verif if r["id"] in c["bloquant"])},
        "relancer": {"n": len(a_relancer), "jamais": sum(1 for x in a_relancer if not x["stage"]),
                     "attente": sum(1 for x in rl if x["stage"] == "attente"),
                     "sans_reponse": sum(1 for x in rl if x["stage"] == "sans_reponse")},
        "exporter": {"n": pay, "valides": sum(1 for r in rows if any(b.startswith("Validé") for b in r["badges"]))},
    }
