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

FIELDS = ("nom", "prenom", "cin", "matricule", "passeport", "departement", "pole", "grade_si", "statut_si", "specialite")


def _clean(v, n=120):
    v = re.sub(r"\s+", " ", (v or "").strip())
    if len(v) > n:
        raise ValueError("Valeur trop longue.")
    return v


def check(db, data, tid=0):
    """Contrôle les valeurs saisies (rien n'est écrit). Seuls le nom et le prénom sont obligatoires (3.31, D-144)."""
    d = {k: _clean(data.get(k)) for k in FIELDS}
    if not d["nom"] or not d["prenom"]:
        raise ValueError("Le nom et le prénom sont obligatoires.")
    cin, mat, pas = norm_id(d["cin"]), norm_id(d["matricule"]), norm_id(d["passeport"])
    for col, v, lab in (("cin_si", cin, "ce n° de CIN"), ("matricule", mat, "ce matricule"),
                        ("passeport", pas, "ce passeport")):
        if v:
            t = db.one(f"SELECT nom, prenom FROM teacher WHERE {col}=? "
                       f"AND id<>? AND status NOT IN ('fusionné','exclu','supprimé')", (v, tid))
            if t:
                raise ValueError(f"Un enseignant avec {lab} existe déjà : {t['nom']} {t['prenom']}.")
    if d["grade_si"]:
        from . import referentials
        labels = {r["fr"] for r in referentials.current(db, "grades")}
        if labels and d["grade_si"] not in labels:
            raise ValueError("Choisissez le grade dans la table des grades (libellé exact).")
    return dict(d, cin=cin, matricule=mat, passeport=pas)


def create(db, data, rematch=True):
    d = check(db, data)
    cin, mat, pas = d["cin"], d["matricule"], d["passeport"]
    # sans identifiant : reconnu par ses nom et prénom au prochain extrait SI
    kind = "matricule" if mat else "cin" if cin else "passeport" if pas else "nom"
    ts = now_iso()
    nom, prenom = d["nom"].upper(), d["prenom"]
    with db.tx() as c:
        tid = c.execute(
            "INSERT INTO teacher(identity_kind, matricule, cin_si, passeport, nom, prenom, name_key, departement, pole, "
            "statut_si, grade_si, status, origin, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?, 'actif', "
            "'manuel', ?, ?)",
            (kind, mat or None, cin or None, pas or None, nom, prenom, name_key(nom, prenom), d["departement"],
             d["pole"], d["statut_si"] or "Vacataire", d["grade_si"], ts, ts)).lastrowid
    if d["specialite"]:                    # pas de colonne SI : gardée comme correction manuelle (l'OCR n'y touche pas)
        from . import overrides
        overrides.correct(db, tid, "specialite", d["specialite"], "saisie à la création du profil")
    if rematch:
        bundles.rematch(db)                # fichiers déjà importés à son nom : rattachés
    return tid


def update(db, tid, data):
    """Complète un profil créé à la main (3.31, D-144). Refusé dès que l'extrait SI contient la personne : ses données
    viennent alors du SI et ne se modifient pas ici. La spécialité se corrige sur la fiche."""
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    if not t:
        raise ValueError("Enseignant introuvable.")
    if t["origin"] != "manuel":
        raise ValueError("Ce profil vient de l'extrait SI : ses données se modifient dans le SI.")
    d = check(db, data, tid)
    kind = "matricule" if d["matricule"] else "cin" if d["cin"] else "passeport" if d["passeport"] else "nom"
    with db.tx() as c:
        c.execute("UPDATE teacher SET identity_kind=?, nom=?, prenom=?, name_key=?, cin_si=?, matricule=?, passeport=?, "
                  "departement=?, pole=?, grade_si=?, statut_si=?, updated_at=? WHERE id=?",
                  (kind, d["nom"], d["prenom"], name_key(d["nom"], d["prenom"]), d["cin"] or None, d["matricule"] or None,
                   d["passeport"] or None, d["departement"], d["pole"], d["grade_si"], d["statut_si"] or "Vacataire",
                   now_iso(), tid))
    if (d["nom"], d["prenom"]) != (t["nom"], t["prenom"]):
        bundles.rematch(db)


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
    if did not in {d["id"] for d in bundles.teacher_documents(db, from_tid, copies=True)}:    # 3.41.1 (D-165)
        raise ValueError("Cette pièce n'est plus rattachée à ce dossier : rechargez la fiche.")
    if to_tid is not None and not db.one("SELECT 1 FROM teacher WHERE id=?", (to_tid,)):
        raise ValueError("Enseignant introuvable.")
    bundles.unassign(db, did, from_tid)
    if to_tid is not None:
        bundles.assign(db, did, to_tid)
    from . import ocr_queue as Q
    from .reclass import reanalyse_now
    # recalcul immédiat si les pièces sont lues selon les règles actuelles ; sinon une seule lecture OCR pour les
    # dossiers concernés (pièces jamais lues ou à relire, D-121)
    need = [t for t in (from_tid, to_tid) if t is not None and not reanalyse_now(state, t, fresh=True)]
    if need:
        try:
            Q.create_job(state, "sélection", need)
        except ValueError:                  # traitement déjà en cours : recalcul avec les lectures disponibles
            for t in need:
                reanalyse_now(state, t)
    return {t: t not in need for t in (from_tid, to_tid) if t is not None}


# ---- suppression (3.5.3, D-105) : réversible par le journal des opérations (rien n'est effacé du disque)
DELETED = 0                    # document.replaced_by = 0 : pièce supprimée par l'utilisateur (masquée partout)


def delete_document(state, did):
    db = state.db
    d = db.one("SELECT * FROM document WHERE id=? AND replaced_by IS NULL", (did,))
    if not d:
        raise ValueError("Pièce introuvable (déjà supprimée ?) : rechargez la page.")
    owners = [r["teacher_id"] for r in db.q(f"SELECT DISTINCT teacher_id FROM ({bundles.EFFECTIVE_LINKS}) e "
                                              "WHERE e.document_id=?", (did,))]
    with db.tx() as c:
        c.execute("UPDATE document_link SET active=0 WHERE document_id=? AND active=1", (did,))
        c.execute("UPDATE document_reserve SET active=0 WHERE document_id=? AND active=1", (did,))
        c.execute("UPDATE document SET replaced_by=? WHERE id=?", (DELETED, did))
    from .reclass import reanalyse_now
    for t in owners:
        reanalyse_now(state, t)
    return owners


def delete_teacher(state, tid, pieces="detacher", motif=""):
    """pieces : « detacher » (ses pièces reviennent dans « Fichiers non attribués ») ou « supprimer »."""
    db = state.db
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    if not t or t["status"] in ("supprimé", "exclu", "fusionné"):
        raise ValueError("Profil introuvable ou déjà supprimé.")
    if pieces not in ("detacher", "supprimer"):
        raise ValueError("Choix des pièces inconnu.")
    docs = bundles.teacher_documents(db, tid)
    ts = now_iso()
    motif = (motif or "").strip() or "supprimé par l'utilisateur"
    for d in docs:
        others = {r["teacher_id"] for r in db.q(f"SELECT DISTINCT teacher_id FROM ({bundles.EFFECTIVE_LINKS}) e "
                                                 "WHERE e.document_id=?", (d["id"],))} - {tid}
        if pieces == "supprimer" and not others:
            with db.tx() as c:
                c.execute("UPDATE document_link SET active=0 WHERE document_id=? AND active=1", (d["id"],))
                c.execute("UPDATE document SET replaced_by=? WHERE id=?", (DELETED, d["id"]))
        else:
            bundles.unassign(db, d["id"], tid)
    has_si = db.val("SELECT count(*) FROM si_record WHERE teacher_id=?", (tid,))
    if has_si:                 # présent dans l'extrait SI : écarté aussi des imports suivants (exclusion définitive)
        from . import si_quality
        si_quality.exclude(db, tid, motif)
    else:
        with db.tx() as c:
            c.execute("UPDATE teacher SET status='supprimé', updated_at=? WHERE id=?", (ts, tid))
            c.execute("DELETE FROM anomaly WHERE teacher_id=?", (tid,))
    with db.tx() as c:
        c.execute("UPDATE activity_override SET enabled=0 WHERE teacher_id=?", (tid,))
    return len(docs)
