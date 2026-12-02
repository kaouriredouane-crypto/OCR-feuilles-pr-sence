"""Profils enseignants gérés à la main (3.5, D-095, D-096) : ajout d'un profil, nom / prénom saisis à la main,
changement d'enseignant d'une pièce. Toutes les écritures se font dans une opération du journal (annulables).

- Profil ajouté à la main (`origin='manuel'`) : jamais marqué « sorti » par un import SI qui l'ignore ; dès qu'un
  extrait SI contient la même personne (même CIN, matricule ou passeport, ou mêmes nom et prénom), il devient le profil
  du SI : pièces, corrections et validations conservées, données SI à jour.
- Nom / prénom saisis à la main (`name_manual=1`) : les imports SI suivants ne les remplacent plus (l'identité de
  rapprochement avec le SI ne change pas). Les fichiers sont de nouveau rapprochés avec le nouveau nom.
- Changer l'enseignant d'une pièce : le lien est retiré (« retiré » : le rattachement automatique ne le refait plus)
  puis la pièce est rattachée à l'autre enseignant ; les deux dossiers sont recalculés si leurs pièces sont lues.
"""
import re

from ..db import now_iso
from . import bundles
from .si_import import name_key, norm_id

FIELDS = ("nom", "prenom", "cin", "matricule", "passeport", "departement", "pole", "grade_si", "statut_si")


def _clean(v, n=120):
    v = re.sub(r"\s+", " ", (v or "").strip())
    if len(v) > n:
        raise ValueError("Valeur trop longue.")
    return v


def create(db, data):
    d = {k: _clean(data.get(k)) for k in FIELDS}
    if not d["nom"] or not d["prenom"]:
        raise ValueError("Le nom et le prénom sont obligatoires.")
    cin, mat, pas = norm_id(d["cin"]), norm_id(d["matricule"]), norm_id(d["passeport"])
    if not (cin or mat or pas):
        raise ValueError("Indiquez au moins un identifiant : n° de CIN, matricule ou passeport.")
    for col, v, lab in (("cin_si", cin, "ce n° de CIN"), ("matricule", mat, "ce matricule"), ("passeport", pas, "ce passeport")):
        if v:
            t = db.one(f"SELECT nom, prenom FROM teacher WHERE {col}=? AND status NOT IN ('fusionné','exclu')", (v,))
            if t:
                raise ValueError(f"Un enseignant avec {lab} existe déjà : {t['nom']} {t['prenom']}.")
    if d["grade_si"]:
        from . import referentials
        labels = {r["fr"] for r in referentials.current(db, "grades")}
        if labels and d["grade_si"] not in labels:
            raise ValueError("Choisissez le grade dans la table des grades (libellé exact).")
    kind = "matricule" if mat else "cin" if cin else "passeport"
    ts = now_iso()
    nom, prenom = d["nom"].upper(), d["prenom"]
    with db.tx() as c:
        tid = c.execute(
            "INSERT INTO teacher(identity_kind, matricule, cin_si, passeport, nom, prenom, name_key, departement, pole, "
            "statut_si, grade_si, status, origin, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?, 'actif', "
            "'manuel', ?, ?)",
            (kind, mat or None, cin or None, pas or None, nom, prenom, name_key(nom, prenom), d["departement"],
             d["pole"], d["statut_si"] or "Vacataire", d["grade_si"], ts, ts)).lastrowid
    bundles.rematch(db)                    # fichiers déjà importés à son nom : rattachés
    return tid


def rename(db, tid, nom, prenom):
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    if not t:
        raise ValueError("Enseignant introuvable.")
    nom, prenom = _clean(nom), _clean(prenom)
    if not nom or not prenom:
        raise ValueError("Le nom et le prénom sont obligatoires.")
    with db.tx() as c:
        sets = "nom=?, prenom=?, name_manual=1, updated_at=?"
        args = [nom, prenom, now_iso()]
        if t["origin"] == "manuel":            # profil hors SI : sa clé de rapprochement suit le nom saisi
            sets += ", name_key=?"
            args.append(name_key(nom, prenom))
        c.execute(f"UPDATE teacher SET {sets} WHERE id=?", args + [tid])
    bundles.rematch(db)
    return dict(t)


def move_document(state, did, from_tid, to_tid):
    """Retire la pièce du dossier `from_tid` et la rattache à `to_tid` (None = la remettre dans les non attribués)."""
    db = state.db
    if to_tid == from_tid:
        raise ValueError("Choisissez un autre enseignant.")
    if did not in {d["id"] for d in bundles.teacher_documents(db, from_tid)}:
        raise ValueError("Cette pièce n'est plus rattachée à ce dossier : rechargez la fiche.")
    if to_tid is not None and not db.one("SELECT 1 FROM teacher WHERE id=?", (to_tid,)):
        raise ValueError("Enseignant introuvable.")
    bundles.unassign(db, did, from_tid)
    if to_tid is not None:
        bundles.assign(db, did, to_tid)
    from .reclass import reanalyse_now
    done = {}
    for t in (from_tid, to_tid):
        if t is not None:
            done[t] = reanalyse_now(state, t)
    return done
