"""« Modifier » une opération du journal (D-083) : rouvrir l'action avec ses valeurs et l'enregistrer autrement.

La modification est une nouvelle opération (annulable) appliquée à l'état actuel ; elle n'est proposée que si
l'opération est toujours « en vigueur » (aucune opération plus récente n'a modifié les mêmes lignes).
"""
from . import operations as OPS

MODIFIABLE = {"correction", "validation", "anomalie", "exclusion", "rattachement"}
OPEN_TAB = {"referentiel": "parametres", "parametre": "parametres", "modele_export": "exports", "partage": "partages",
            "periodes": "periodes", "liste_activite": "periodes", "import_si": "imports", "import_pieces": "imports",
            "traitement": "traitement", "reprise_v18": "imports", "export": "exports", "instantane": "partages"}


def _still_current(db, oid):
    return not db.one("SELECT 1 FROM op_change a JOIN op_change b ON b.tbl=a.tbl AND b.row_id=a.row_id AND b.op_id>a.op_id "
                      "JOIN operation o ON o.id=b.op_id AND o.state='active' WHERE a.op_id=? LIMIT 1", (oid,))


def modifiable(db, op):
    d = op["details"]
    if op["state"] != "active" or not op["reversible"] or op["kind"] not in MODIFIABLE:
        return False
    if op["kind"] == "correction" and not (d.get("teacher_id") and d.get("field")):
        return False
    if op["kind"] in ("validation", "exclusion") and not d.get("teacher_id"):
        return False                                  # opérations groupées : annuler, pas modifier
    if op["kind"] == "exclusion" and "reason" not in d:
        return False
    if op["kind"] == "rattachement" and "rattaché" not in op["label"]:
        return False
    return _still_current(db, op["id"])


def form(db, oid):
    """Champs à proposer pour modifier l'opération (valeurs actuelles)."""
    op = OPS._public(db, OPS.get(db, oid))
    if not modifiable(db, op):
        raise ValueError("Cette opération ne peut plus être modifiée (elle a été annulée ou remplacée par une opération "
                         "plus récente).")
    d, k = op["details"], op["kind"]
    if k == "correction":
        from . import results as R
        res = db.one("SELECT * FROM result WHERE teacher_id=? AND is_current=1", (d["teacher_id"],))
        ovs = db.q("SELECT * FROM override WHERE teacher_id=? AND active=1", (d["teacher_id"],))
        vals, _c = R.displayed(res, ovs)
        from . import overrides as OV
        f = d["field"]
        return {"op": op, "fields": [{"name": "value", "label": R.OCR_LABELS.get(f, f), "value": R.fmt(vals.get(f)) or "",
                                      "choices": OV.grade_choices() if f == "grade_check" else OV.CHOICES.get(f)},
                                     {"name": "comment", "label": "Commentaire", "value": d.get("comment") or ""}]}
    if k == "validation":
        v = db.one("SELECT comment FROM validation WHERE teacher_id=? AND active=1", (d["teacher_id"],))
        return {"op": op, "fields": [{"name": "comment", "label": "Commentaire de validation",
                                      "value": (v or {}).get("comment") or ""}]}
    if k == "anomalie":
        a = db.one("SELECT state, reason FROM anomaly WHERE id=?", (d["anomaly_id"],))
        return {"op": op, "fields": [{"name": "reason", "label": f"Motif (anomalie {a['state']})",
                                      "value": a["reason"] or ""}]}
    if k == "exclusion":
        return {"op": op, "fields": [{"name": "reason", "label": "Motif de l'exclusion", "value": d.get("reason") or ""}]}
    if k == "rattachement":
        return {"op": op, "fields": [{"name": "teacher_id", "label": "Rattacher plutôt à", "value": d["teacher_id"],
                                      "lookup": True}]}
    raise ValueError("Cette opération ne peut pas être modifiée.")


def modify(db, oid, values):
    f = form(db, oid)
    op, d, k = f["op"], f["op"]["details"], f["op"]["kind"]
    label = f"Modification : {op['label']}"
    if k == "correction":
        from . import anomalies as AN
        from . import overrides as OV
        with OPS.operation(db, "modification", label, {"of": oid, "teacher_id": d["teacher_id"], "field": d["field"],
                                                        "comment": values.get("comment", "")}) as new:
            OV.correct(db, d["teacher_id"], d["field"], values.get("value"), values.get("comment", ""))
            AN.compute(db, [d["teacher_id"]])
    elif k == "validation":
        from . import overrides as OV
        with OPS.operation(db, "modification", label, {"of": oid, "teacher_id": d["teacher_id"]}) as new:
            OV.validate(db, d["teacher_id"], values.get("comment", ""))
    elif k == "anomalie":
        from . import anomalies as AN
        a = db.one("SELECT state FROM anomaly WHERE id=?", (d["anomaly_id"],))
        with OPS.operation(db, "modification", label, {"of": oid, "anomaly_id": d["anomaly_id"]}) as new:
            AN.set_state(db, d["anomaly_id"], a["state"], values.get("reason", ""))
    elif k == "exclusion":
        reason = (values.get("reason") or "").strip()
        if not reason:
            raise ValueError("Le motif est obligatoire.")
        with OPS.operation(db, "modification", label, {"of": oid, "teacher_id": d["teacher_id"], "reason": reason}) as new:
            with db.tx() as c:
                c.execute("UPDATE si_exclusion SET reason=? WHERE teacher_id=? AND active=1", (reason, d["teacher_id"]))
    elif k == "rattachement":
        from . import bundles as B
        tid = int(values.get("teacher_id") or 0)
        if not db.one("SELECT 1 FROM teacher WHERE id=?", (tid,)):
            raise ValueError("Choisissez l'enseignant.")
        if tid == d["teacher_id"]:
            raise ValueError("Le fichier est déjà rattaché à cet enseignant.")
        with OPS.operation(db, "modification", f"{label} → {OPS.tname(db, tid)}",
                           {"of": oid, "document_id": d["document_id"], "teacher_id": tid}) as new:
            B.unassign(db, d["document_id"], d["teacher_id"])
            B.assign(db, d["document_id"], tid)
    else:
        raise ValueError("Cette opération ne peut pas être modifiée.")
    return new["id"]


def open_target(op):
    """Écran à ouvrir pour une opération (« Ouvrir »)."""
    if len(op["teachers"]) == 1:
        return f"#/fiche?id={op['teachers'][0]}"
    tab = OPEN_TAB.get(op["kind"])
    return f"#/{tab}" if tab else None

