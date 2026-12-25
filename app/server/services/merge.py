"""Fusion de deux fiches confirmées « même personne » (décision D-041).

La fiche conservée est celle présente dans le dernier extrait SI (sinon la plus ancienne). L'autre est marquée
« fusionnée » (jamais supprimée) : ses pièces, périodes, corrections et validation passent sur la fiche conservée
quand celle-ci n'en a pas déjà.
"""
from ..db import now_iso


def rank(t, last):
    """Ordre de préférence de la fiche à garder : présente dans le dernier extrait SI (une fiche absente reste active,
    D-149), puis active, puis la plus ancienne."""
    return (t["last_seen_import_id"] != last, t["status"] != "actif", t["id"])


def merge(db, a, b):
    ta = db.one("SELECT * FROM teacher WHERE id=?", (a,))
    tb = db.one("SELECT * FROM teacher WHERE id=?", (b,))
    if not ta or not tb:
        raise ValueError("Fiche introuvable.")
    last = db.val("SELECT max(id) FROM si_import WHERE state='validé'") or 0
    keep, drop = sorted((ta, tb), key=lambda t: rank(t, last))
    if "fusionné" in (ta["status"], tb["status"]):
        raise ValueError("Une de ces fiches a déjà été fusionnée.")
    k, d = keep["id"], drop["id"]
    with db.tx() as c:
        for ln in c.execute("SELECT * FROM document_link WHERE teacher_id=?", (d,)).fetchall():
            c.execute("INSERT OR IGNORE INTO document_link(document_id, teacher_id, kind, active, created_at) "
                      "VALUES (?,?,?,?,?)", (ln["document_id"], k, ln["kind"], ln["active"], now_iso()))
        c.execute("UPDATE activity SET teacher_id=? WHERE teacher_id=?", (k, d))
        c.execute("UPDATE relance SET teacher_id=? WHERE teacher_id=?", (k, d))          # 3.18 : suivi conservé
        have = {r["field"] for r in c.execute("SELECT field FROM override WHERE teacher_id=? AND active=1", (k,))}
        for o in c.execute("SELECT * FROM override WHERE teacher_id=? AND active=1", (d,)).fetchall():
            if o["field"] not in have:
                c.execute("UPDATE override SET teacher_id=? WHERE id=?", (k, o["id"]))
        if not c.execute("SELECT id FROM validation WHERE teacher_id=? AND active=1", (k,)).fetchone():
            c.execute("UPDATE validation SET teacher_id=? WHERE teacher_id=? AND active=1", (k, d))
        if not c.execute("SELECT id FROM result WHERE teacher_id=? AND is_current=1", (k,)).fetchone():
            c.execute("UPDATE result SET teacher_id=? WHERE teacher_id=? AND is_current=1", (k, d))
        for col in ("cin_si", "passeport", "matricule"):
            if not keep[col] and drop[col]:
                c.execute(f"UPDATE teacher SET {col}=? WHERE id=?", (drop[col], k))
        c.execute("DELETE FROM anomaly WHERE teacher_id=?", (d,))
        c.execute("UPDATE teacher SET status='fusionné', merged_into=?, updated_at=? WHERE id=?", (k, now_iso(), d))
    return k, d
