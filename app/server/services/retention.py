"""Durées de conservation et effacement contrôlé (3.27, D-136) — loi 09-08 (protection des données personnelles).

Choix de l'utilisateur (21/12/2026) — les durées sont des propositions techniques, à faire valider par le service
juridique de l'université (ou la déclaration à la CNDP) :
- pièces numérisées (fichiers chiffrés + cache OCR) d'un vacataire sans activité : effacées **10 ans** (réglable)
  après la dernière année universitaire d'activité (listes d'activité) ; pour un vacataire jamais présent dans une
  liste d'activité : l'année du dernier extrait SI qui le contenait ;
- données du dossier : **anonymisées** (nom, prénom, CIN, RIB, date de naissance, courriel, téléphone… remplacés par
  un code « ANON-00012 ») ; grade, département, pôle, statut, heures et statuts des contrôles sont gardés
  (statistiques) ;
- archives d'année (clôture) : supprimées **10 ans** (réglable) après la clôture ;
- **proposition + confirmation** : l'application liste ce qui est arrivé à échéance (rappel sur l'Accueil),
  l'utilisateur peut exclure un dossier (avec un motif), puis confirme en tapant « EFFACER » ; un procès-verbal PDF
  sans donnée personnelle est produit ;
- **copie de sécurité gardée 30 jours** : sauvegarde chiffrée de l'état d'avant l'effacement (base + pièces effacées),
  détruite automatiquement au bout de 30 jours ;
- **journal anonymisé** : les anciennes valeurs de ces dossiers sont retirées du journal des opérations (ces opérations
  ne s'annulent plus) ; les noms sont remplacés par le code dans les libellés et dans le journal d'audit ;
- sauvegardes automatiques (6 mois au plus) : laissées expirer (le procès-verbal le mentionne).

L'effacement est volontairement hors du journal des opérations « annulable » : enregistrer l'état d'avant y
recopierait les données que l'on efface. Il y figure comme action sans retour possible.
"""
import datetime as dt
import json
import logging
import os
import re
import unicodedata

from ..db import now_iso
from . import operations as OPS
from . import periods as P

log = logging.getLogger(__name__)

SETTING = "conservation"
EXCLUSIONS = "conservation_exclusions"
RUNS = "effacements"
DEFAULTS = {"pieces_years": 10, "archive_years": 10}
SAFETY_DAYS = 30
CONFIRM_WORD = "EFFACER"
ERASED = "[effacé]"
REASON = "données effacées au terme de leur durée de conservation (loi 09-08)"
AUTO_BACKUP_DAYS = 183               # rétention la plus longue des sauvegardes automatiques (backups.retention_keep)

# champs de l'extrait SI gardés (statistiques) ; tout le reste est vidé — « nom » reçoit le code
KEEP_SI = {"grade", "departement", "pole", "statut", "origine_public", "etab", "diplomes", "specialite", "matieres"}
# clés personnelles dans les valeurs lues, les instantanés de validation, les brouillons d'import…
PERSONAL_KEYS = {"nom", "prenom", "nom_ar", "prenom_ar", "matricule", "cin", "cin_si", "passeport", "rib", "email",
                 "telephone", "date_naissance", "adresse", "n_somme", "n_cnss", "sexe", "handicap", "naissance",
                 "date_recrutement", "name_key", "titulaire"}
NAME_KEYS = {"nom"}
STRONG_FIELDS = ("cin", "passeport", "rib", "email", "telephone", "n_cnss", "n_somme", "matricule")
OTHER_FIELDS = ("date_naissance", "adresse")


# ------------------------------------------------------------------ réglages
def settings(db):
    return {**DEFAULTS, **(db.get_setting(SETTING) or {})}


def save_settings(db, data):
    s = settings(db)
    for k in DEFAULTS:
        if data.get(k) is not None:
            v = int(data[k])
            if not 1 <= v <= 50:
                raise ValueError("Une durée de conservation va de 1 à 50 ans.")
            s[k] = v
    db.set_setting(SETTING, s)
    return s


def code_of(tid):
    return f"ANON-{int(tid):05d}"


def runs(db):
    return list(db.get_setting(RUNS) or [])


def anonymized_ids(db):
    return {t for r in runs(db) for t in r.get("ids", [])}


def exclusions(db):
    return dict(db.get_setting(EXCLUSIONS) or {})


# ------------------------------------------------------------------ échéances
def year_end(annee):
    """Fin de l'année universitaire « 2015-2016 » : 31/08/2016."""
    return dt.date(int(annee.split("-")[0]) + 1, 8, 31)


def add_years(d, n):
    try:
        return d.replace(year=d.year + n)
    except ValueError:                                # 29 février
        return d.replace(year=d.year + n, day=28)


def _fr(d):
    return d.strftime("%d/%m/%Y") if d else ""


def _last_activity(db):
    out = {}
    for r in db.q("SELECT a.teacher_id AS t, max(p.annee) AS y FROM activity a JOIN period p ON p.id=a.period_id "
                  "WHERE a.active=1 AND a.teacher_id IS NOT NULL GROUP BY a.teacher_id"):
        out[r["t"]] = r["y"]
    for r in db.q("SELECT o.teacher_id AS t, max(p.annee) AS y FROM activity_override o JOIN period p ON "
                  "p.id=o.period_id WHERE o.enabled=1 AND o.is_active=1 GROUP BY o.teacher_id"):
        if r["y"] and (r["t"] not in out or r["y"] > out[r["t"]]):
            out[r["t"]] = r["y"]
    return out


def _import_dates(db):
    return {r["id"]: r["at"] for r in db.q("SELECT id, coalesce(committed_at, imported_at) AS at FROM si_import")}


def reference(db, t, acts=None, imports=None):
    """(année de référence, source) d'un enseignant : dernière année d'activité, sinon dernière présence dans le SI."""
    acts = _last_activity(db) if acts is None else acts
    y = P.norm_year(acts.get(t["id"])) if acts.get(t["id"]) else None
    if y:
        return y, "liste d'activité"
    if imports is None:
        imports = _import_dates(db)
    imp = imports.get(t.get("last_seen_import_id"))
    at = imp or t.get("created_at")
    if not at:
        return None, ""
    return P.year_of(dt.date.fromisoformat(at[:10])), "extrait SI" if imp else "création du profil"


def due(db, today=None):
    """Dossiers arrivés au terme de la durée de conservation (exclus compris, signalés) et archives d'année."""
    today = today or dt.date.today()
    s = settings(db)
    done, excl, acts, imps = anonymized_ids(db), exclusions(db), _last_activity(db), _import_dates(db)
    items = []
    last = db.val("SELECT max(id) FROM si_import WHERE state='validé'") or 0
    # encore dans le dernier extrait SI, ou ajouté à la main : jamais proposé. Absent de l'extrait : resté « actif »
    # depuis la 3.34.1 (D-149), sa durée de conservation court comme avant.
    for t in db.q("SELECT id, nom, prenom, departement, grade_si, status, last_seen_import_id, created_at FROM teacher "
                  "WHERE merged_into IS NULL AND (status != 'actif' OR (last_seen_import_id IS NOT NULL AND "
                  "last_seen_import_id <> ? AND COALESCE(origin,'') <> 'manuel')) ORDER BY nom, prenom", (last,)):
        if t["id"] in done:
            continue
        y, src = reference(db, t, acts, imps)
        if not y:
            continue
        ech = add_years(year_end(y), s["pieces_years"])
        if ech > today:
            continue
        n_docs = db.val("SELECT count(DISTINCT document_id) FROM document_link WHERE teacher_id=? AND active=1",
                        (t["id"],)) or 0
        ex = excl.get(str(t["id"]))
        items.append({"teacher_id": t["id"], "nom": t["nom"], "prenom": t["prenom"], "departement": t["departement"],
                      "grade_si": t["grade_si"], "annee_ref": y, "source": src, "echeance": ech.isoformat(),
                      "echeance_fr": _fr(ech), "pieces": n_docs, "exclu": bool(ex),
                      "motif": (ex or {}).get("motif", ""), "exclu_le": (ex or {}).get("at", "")})
    archives = []
    for a in db.q("SELECT id, annee, closed_at FROM year_archive ORDER BY annee"):
        ech = add_years(dt.date.fromisoformat(a["closed_at"][:10]), s["archive_years"])
        if ech <= today:
            archives.append({"id": a["id"], "annee": a["annee"], "closed_at": a["closed_at"],
                             "echeance": ech.isoformat(), "echeance_fr": _fr(ech)})
    n_to_erase = sum(1 for x in items if not x["exclu"])
    return {"settings": s, "items": items, "archives": archives, "a_effacer": n_to_erase,
            "exclus": len(items) - n_to_erase, "total": n_to_erase + len(archives)}


def set_exclusion(db, tid, motif, exclude=True):
    from ..logs import audit
    t = db.one("SELECT id FROM teacher WHERE id=?", (tid,))
    if not t:
        raise ValueError("Enseignant introuvable.")
    ex = exclusions(db)
    name = OPS.tname(db, tid)
    if exclude:
        motif = (motif or "").strip()
        if not motif:
            raise ValueError("Indiquez le motif de l'exclusion (ex. contentieux en cours, demande du service).")
        ex[str(tid)] = {"motif": motif[:300], "at": now_iso()}
        label = f"Conservation prolongée : {name}"
    else:
        ex.pop(str(tid), None)
        label = f"Conservation : exclusion retirée ({name})"
    with OPS.operation(db, "parametre", label, {"teacher_id": tid}):
        db.set_setting(EXCLUSIONS, ex)
    audit(db, "conservation : exclusion" if exclude else "conservation : exclusion retirée", "teacher", tid,
          {"motif": motif} if exclude else None)


# ------------------------------------------------------------------ copie de sécurité (30 jours)
def safety_dir(db):
    from . import backups
    d = os.path.join(backups.backup_dir(db), "effacements")
    os.makedirs(d, exist_ok=True)
    return d


def purge_safety_copies(db, today=None):
    """Détruit les copies de sécurité de plus de 30 jours (appelée au démarrage, par la sauvegarde automatique et à
    chaque affichage). Renvoie les noms détruits."""
    today = today or dt.date.today()
    out = []
    rs = runs(db)
    changed = False
    for r in rs:
        exp = r.get("copie_expire")
        if r.get("copie") and not r.get("copie_detruite") and exp and dt.date.fromisoformat(exp) <= today:
            p = os.path.join(safety_dir(db), r["copie"])
            try:
                if os.path.exists(p):
                    os.remove(p)
                r["copie_detruite"] = now_iso()
                changed = True
                out.append(r["copie"])
            except OSError:
                log.warning("copie de sécurité non détruite (fichier occupé) : nouvel essai plus tard")
    if changed:
        db.set_setting(RUNS, rs)
        from ..logs import audit
        audit(db, "copie de sécurité détruite (30 jours)", details={"fichiers": out})
    return out


# ------------------------------------------------------------------ anonymisation
def _fold(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


class Scrubber:
    """Remplace, dans un texte ou un JSON, les noms (→ code) et les identifiants (→ « [effacé] ») des dossiers effacés."""

    def __init__(self):
        self.words = {}            # mot (minuscules, sans accents) -> remplacement
        self.exact = {}            # texte exact (chemins de fichiers) -> remplacement
        self.strong = set()        # textes qui désignent à coup sûr un dossier effacé (repérage dans tout le journal)

    def add_word(self, w, rep, strong=False, min_len=3):
        w = re.sub(r"\s+", " ", str(w or "")).strip()
        if len(w) < min_len:
            return
        k = _fold(w).lower()
        if k in self.words and self.words[k] != rep:
            rep = ERASED                                 # deux dossiers partagent ce mot : jamais le mauvais code
        self.words[k] = rep
        if strong:
            self.strong.add(k)

    def add_exact(self, s, rep):
        if s and len(s) >= 4:
            self.exact[s] = rep
            self.strong.add(_fold(s).lower())

    def compile(self):
        ws = sorted(self.words, key=len, reverse=True)
        self._re = re.compile(r"(?<![^\W_])(" + "|".join(re.escape(w) for w in ws) + r")(?![^\W_])",
                              re.I) if ws else None
        self._ex = sorted(self.exact, key=len, reverse=True)
        st = sorted(self.strong, key=len, reverse=True)
        self._strong = re.compile("|".join(re.escape(w) for w in st), re.I) if st else None
        return self

    def hits(self, s):
        return bool(s) and self._strong is not None and bool(self._strong.search(_fold(str(s))))

    def text(self, s):
        if not isinstance(s, str) or not s:
            return s
        for e in self._ex:
            if e in s:
                s = s.replace(e, self.exact[e])
        if self._re is None:
            return s
        f = _fold(s)
        if len(f) != len(s):                              # pliage non aligné (rare) : remplacement sur le texte plié
            return self._re.sub(lambda m: self.words[m.group(1).lower()], f)
        out, last = [], 0
        for m in self._re.finditer(f):                    # positions identiques : on garde les accents ailleurs
            out.append(s[last:m.start()])
            out.append(self.words[m.group(1).lower()])
            last = m.end()
        out.append(s[last:])
        return "".join(out)

    def obj(self, o, code=None):
        if isinstance(o, dict):
            return {k: self._key(k, v, code) for k, v in o.items()}
        if isinstance(o, list):
            return [self.obj(v, code) for v in o]
        if isinstance(o, str):
            return self.text(o)
        return o

    def _key(self, k, v, code):
        kl = str(k).lower()
        if kl in PERSONAL_KEYS and not isinstance(v, (dict, list)):
            if v in (None, ""):
                return v
            return (code or ERASED) if kl in NAME_KEYS else ("" if kl in ("prenom", "prenom_ar", "nom_ar") else ERASED)
        return self.obj(v, code)

    def json(self, s, code=None):
        if not s:
            return s
        try:
            o = json.loads(s)
        except ValueError:
            return self.text(s)
        return json.dumps(self.obj(o, code), ensure_ascii=False)


def _unjson(x):
    try:
        v = json.loads(x) if x else ""
    except ValueError:
        return x or ""
    return v if isinstance(v, str) else ""


def _collect(db, tids, codes, docs):
    """Mots à remplacer pour l'ensemble des dossiers effacés."""
    sc = Scrubber()
    for t in tids:
        code = codes[t]
        names = set()
        vals = {}
        tr = db.one("SELECT * FROM teacher WHERE id=?", (t,))
        for k in ("nom", "prenom"):
            names.add(tr[k] or "")
        for k, f in (("cin_si", "cin"), ("passeport", "passeport"), ("matricule", "matricule")):
            vals.setdefault(f, set()).add(tr[k] or "")
        for r in db.q("SELECT mapped_json FROM si_record WHERE teacher_id=?", (t,)):
            m = json.loads(r["mapped_json"] or "{}")
            for k in ("nom", "prenom", "nom_ar", "prenom_ar"):
                names.add(str(m.get(k) or ""))
            for k in STRONG_FIELDS + OTHER_FIELDS:
                vals.setdefault(k, set()).add(str(m.get(k) or ""))
        for r in db.q("SELECT nom, prenom, cin FROM activity WHERE teacher_id=?", (t,)):
            names.update([r["nom"] or "", r["prenom"] or ""])
            vals.setdefault("cin", set()).add(r["cin"] or "")
        for r in db.q("SELECT values_json FROM result WHERE teacher_id=?", (t,)):
            v = json.loads(r["values_json"] or "{}")
            for k in ("cin", "rib"):
                vals.setdefault(k, set()).add(str(v.get(k) or ""))
        for r in db.q("SELECT field, old_value, new_value, ocr_value FROM override WHERE teacher_id=? AND field IN "
                      "('cin','rib','nom','prenom')", (t,)):
            for x in map(_unjson, (r["old_value"], r["new_value"], r["ocr_value"])):
                (names.add if r["field"] in ("nom", "prenom") else vals.setdefault(r["field"], set()).add)(x or "")
        names = {n.strip() for n in names if n and n.strip()}
        full = [f"{a} {b}" for a in names for b in names if a != b]
        for n in full:
            sc.add_word(n, code, strong=True)
        for n in names:
            sc.add_word(n, code)
            for w in re.split(r"[\s\-']+", n):
                sc.add_word(w, code)
        for k, vs in vals.items():
            for v in vs:
                v = str(v or "").strip()
                if len(v) >= 4 and v != ERASED:
                    sc.add_word(v, ERASED, strong=k in STRONG_FIELDS, min_len=4)
                    compact = re.sub(r"[\s.\-]", "", v)
                    if compact != v and len(compact) >= 6:
                        sc.add_word(compact, ERASED, strong=True, min_len=6)
    for d in docs.values():
        sc.add_exact(d["old"], d["new"])
        sc.add_exact(os.path.basename(d["old"]), os.path.basename(d["new"]))
    return sc.compile()


def _docs_of(db, tids, codes):
    """Pièces à effacer : rattachées à ces dossiers et à aucun dossier gardé (+ leurs anciennes versions)."""
    tset = set(tids)
    owner = {}
    for r in db.q("SELECT document_id, teacher_id FROM document_link WHERE active=1"):
        owner.setdefault(r["document_id"], set()).add(r["teacher_id"])
    mine = {}
    for did, ts in owner.items():
        if ts & tset and not (ts - tset):
            mine[did] = sorted(ts & tset)[0]
    for r in db.q(f"SELECT DISTINCT document_id FROM document_link WHERE teacher_id IN ({','.join('?' * len(tset))})",
                  tuple(tset)):
        if r["document_id"] not in owner:                     # lien retiré : la pièce ne sert plus qu'à ce dossier
            mine.setdefault(r["document_id"], sorted(tset)[0])
    changed = True
    while changed:                                        # versions remplacées par une pièce effacée
        changed = False
        for r in db.q("SELECT id, replaced_by FROM document WHERE replaced_by IS NOT NULL"):
            if r["replaced_by"] in mine and r["id"] not in mine and r["id"] not in owner:
                mine[r["id"]] = mine[r["replaced_by"]]
                changed = True
    out = {}
    for did, t in mine.items():
        d = db.one("SELECT id, rel_path, ext, piece_path, cache_key, sha256 FROM document WHERE id=?", (did,))
        if d:
            out[did] = {**d, "teacher_id": t, "old": d["rel_path"],
                        "new": f"{codes[t]}/piece-{did}{d['ext'] or ''}"}
    return out


def _irreversible(c, op_ids):
    for oid in set(op_ids):
        c.execute("UPDATE operation SET reversible=0, reason=? WHERE id=? AND reversible=1", (REASON, oid))


def _anonymize(db, tids, codes, docs, sc, archive_ids):
    tl = tuple(tids)
    qm = ",".join("?" * len(tl))
    doc_ids = tuple(docs)
    dq = ",".join("?" * len(doc_ids)) or "NULL"
    at = now_iso()
    stats = {"lignes": 0}
    touched = set()                                       # archives d'année gardées mais modifiées
    with db.tx() as c:
        c.execute("PRAGMA secure_delete = ON")
        for t in tl:
            code = codes[t]
            c.execute("UPDATE teacher SET nom=?, prenom='', name_key=?, matricule=NULL, cin_si=NULL, passeport=NULL, "
                      "name_manual=1, updated_at=? WHERE id=?", (code, code.lower(), at, t))
            for r in c.execute("SELECT r.id, r.raw_json, r.mapped_json, m.mapping_json FROM si_record r JOIN si_import i "
                               "ON i.id=r.import_id LEFT JOIN field_mapping m ON m.id=i.mapping_id WHERE r.teacher_id=?",
                               (t,)).fetchall():
                mp = json.loads(r["mapping_json"] or "{}")
                mapped = json.loads(r["mapped_json"] or "{}")
                mapped = {k: (code if k == "nom" else v if k in KEEP_SI else "") for k, v in mapped.items()}
                raw = json.loads(r["raw_json"] or "{}")
                raw = {h: (code if mp.get(h) == "nom" else v) for h, v in raw.items() if mp.get(h) in KEEP_SI | {"nom"}}
                c.execute("UPDATE si_record SET raw_json=?, mapped_json=? WHERE id=?",
                          (json.dumps(raw, ensure_ascii=False), json.dumps(mapped, ensure_ascii=False), r["id"]))
            for r in c.execute("SELECT * FROM si_change WHERE teacher_id=?", (t,)).fetchall():
                pers = (r["field"] or "") not in KEEP_SI
                c.execute("UPDATE si_change SET old_value=?, new_value=? WHERE id=?",
                          (ERASED if pers and r["old_value"] else sc.text(r["old_value"]),
                           ERASED if pers and r["new_value"] else sc.text(r["new_value"]), r["id"]))
            for r in c.execute("SELECT id, raw_json, mapped_json FROM activity WHERE teacher_id=?", (t,)).fetchall():
                c.execute("UPDATE activity SET nom=?, prenom='', cin=NULL, raw_json=?, mapped_json=? WHERE id=?",
                          (code, sc.json(r["raw_json"], code), sc.json(r["mapped_json"], code), r["id"]))
            for r in c.execute("SELECT * FROM result WHERE teacher_id=?", (t,)).fetchall():
                v = json.loads(r["values_json"] or "{}")
                for k in ("cin", "rib"):
                    if v.get(k):
                        v[k] = ERASED
                v = sc.obj(v, code)
                c.execute("UPDATE result SET values_json=?, notes_json=?, detail_json=?, extra_json=NULL WHERE id=?",
                          (json.dumps(v, ensure_ascii=False), sc.json(r["notes_json"], code),
                           sc.json(r["detail_json"], code), r["id"]))
            for r in c.execute("SELECT * FROM override WHERE teacher_id=?", (t,)).fetchall():
                pers = r["field"] in PERSONAL_KEYS
                vals = [ERASED if pers and x else sc.text(x) for x in (r["old_value"], r["new_value"], r["ocr_value"])]
                c.execute("UPDATE override SET old_value=?, new_value=?, ocr_value=?, comment=? WHERE id=?",
                          (*vals, sc.text(r["comment"]), r["id"]))
            for r in c.execute("SELECT id, snapshot_json, comment FROM validation WHERE teacher_id=?", (t,)).fetchall():
                c.execute("UPDATE validation SET snapshot_json=?, comment=? WHERE id=?",
                          (sc.json(r["snapshot_json"], code), sc.text(r["comment"]), r["id"]))
            for r in c.execute("SELECT id, items_json, comment FROM relance WHERE teacher_id=?", (t,)).fetchall():
                c.execute("UPDATE relance SET items_json=?, comment=? WHERE id=?",
                          (sc.json(r["items_json"], code), sc.text(r["comment"]), r["id"]))
            for r in c.execute("SELECT id, value, label, reason FROM si_exclusion WHERE teacher_id=?", (t,)).fetchall():
                c.execute("UPDATE si_exclusion SET value=?, label=?, reason=? WHERE id=?",
                          (ERASED, sc.text(r["label"]), sc.text(r["reason"]), r["id"]))
            for r in c.execute("SELECT id, file FROM authorization_doc WHERE teacher_id=?", (t,)).fetchall():
                c.execute("UPDATE authorization_doc SET file=? WHERE id=?", (sc.text(r["file"]), r["id"]))
        c.execute(f"DELETE FROM anomaly WHERE teacher_id IN ({qm})", tl)
        c.execute(f"DELETE FROM reserve_match WHERE teacher_id IN ({qm})", tl)
        c.execute(f"UPDATE document_link SET active=0 WHERE teacher_id IN ({qm})", tl)
        # pièces : métadonnées de lecture supprimées, nom de fichier remplacé, fichier chiffré retiré (après)
        c.execute(f"DELETE FROM page WHERE document_id IN ({dq})", doc_ids)
        c.execute(f"DELETE FROM page_type_override WHERE document_id IN ({dq})", doc_ids)
        c.execute(f"DELETE FROM document_reserve WHERE document_id IN ({dq})", doc_ids)
        c.execute(f"DELETE FROM reserve_read_error WHERE document_id IN ({dq})", doc_ids)
        c.execute(f"DELETE FROM reserve_match WHERE document_id IN ({dq})", doc_ids)
        for did, d in docs.items():
            c.execute("UPDATE document SET rel_path=?, piece_path=NULL WHERE id=?", (d["new"], did))
        # doublons, brouillons d'import, anomalies d'autres dossiers qui les citent
        for r in c.execute(f"SELECT id, details_json FROM duplicate_candidate WHERE teacher_a IN ({qm}) OR teacher_b "
                           f"IN ({qm})", tl + tl).fetchall():
            c.execute("UPDATE duplicate_candidate SET details_json=? WHERE id=?", (sc.json(r["details_json"]), r["id"]))
        for tbl, cols in (("si_import", ("draft_json", "undo_json")), ("activity_import", ("draft_json", "summary_json")),
                          ("duplicate_candidate", ("details_json",))):
            for r in c.execute(f"SELECT id, {', '.join(cols)} FROM {tbl}").fetchall():
                new = {k: sc.json(r[k]) for k in cols if sc.hits(r[k])}
                if new:
                    c.execute(f"UPDATE {tbl} SET {', '.join(f'{k}=?' for k in new)} WHERE id=?", (*new.values(), r["id"]))
        for r in c.execute("SELECT id, message FROM anomaly").fetchall():
            if sc.hits(r["message"]):
                c.execute("UPDATE anomaly SET message=? WHERE id=?", (sc.text(r["message"]), r["id"]))
        # archives d'année gardées : lignes de ces dossiers anonymisées
        from . import year_close as YC
        for a in c.execute("SELECT id, data FROM year_archive").fetchall():
            if a["id"] in archive_ids:
                continue
            data = YC._unpack(a["data"])
            hit = False
            for row in data.get("rows", []):
                if row.get("id") in codes:
                    code = codes[row["id"]]
                    row.update(nom=code, prenom="", cin=ERASED if row.get("cin") else row.get("cin"),
                               rib=ERASED if row.get("rib") else row.get("rib"))
                    for k, v in list(row.items()):
                        if isinstance(v, str):
                            row[k] = sc.text(v)
                    hit = True
            if hit:
                c.execute("UPDATE year_archive SET data=? WHERE id=?", (YC._pack(data), a["id"]))
                touched.add(a["id"])
        # journal des opérations : anciennes valeurs retirées (ces opérations ne s'annulent plus), libellés anonymisés
        tset, dset = set(tl), set(doc_ids)
        ops = {r["op_id"] for r in c.execute(f"SELECT op_id FROM op_teacher WHERE teacher_id IN ({qm})", tl).fetchall()}
        tid_re = re.compile(r'"(?:teacher_id|teacher_a|teacher_b)":\s*(\d+)')
        doc_re = re.compile(r'"document_id":\s*(\d+)')
        drop, dirty = [], set()
        for r in c.execute("SELECT id, op_id, tbl, row_id, before_json, after_json FROM op_change").fetchall():
            txt = (r["before_json"] or "") + (r["after_json"] or "")
            if ((r["tbl"] == "teacher" and r["row_id"] in tset) or (r["tbl"] == "document" and r["row_id"] in dset)
                    or (r["tbl"] == "year_archive" and r["row_id"] in archive_ids | touched)
                    or any(int(x) in tset for x in tid_re.findall(txt))
                    or any(int(x) in dset for x in doc_re.findall(txt)) or sc.hits(txt)):
                drop.append((r["id"],))
                dirty.add(r["op_id"])
        c.executemany("DELETE FROM op_change WHERE id=?", drop)
        _irreversible(c, dirty | ops)
        for r in c.execute("SELECT id, label, details_json FROM operation").fetchall():
            if r["id"] in ops or sc.hits(r["label"]) or sc.hits(r["details_json"]):
                c.execute("UPDATE operation SET label=?, details_json=? WHERE id=?",
                          (sc.text(r["label"]), sc.json(r["details_json"]), r["id"]))
        for r in c.execute("SELECT id, object_type, object_id, details_json FROM audit_log").fetchall():
            linked = r["object_type"] == "teacher" and str(r["object_id"]) in {str(x) for x in tl}
            if linked or sc.hits(r["details_json"]):
                c.execute("UPDATE audit_log SET details_json=? WHERE id=?", (sc.json(r["details_json"]), r["id"]))
        # paramètres qui citent ces dossiers (exclusions retirées, calendrier, relances…)
        for r in c.execute("SELECT key, value_json FROM settings").fetchall():
            if r["key"] != RUNS and sc.hits(r["value_json"]):
                c.execute("UPDATE settings SET value_json=? WHERE key=?", (sc.json(r["value_json"]), r["key"]))
        ex = json.loads((c.execute("SELECT value_json FROM settings WHERE key=?", (EXCLUSIONS,)).fetchone()
                         or {}).get("value_json") or "{}")
        if any(str(t) in ex for t in tl):
            for t in tl:
                ex.pop(str(t), None)
            c.execute("UPDATE settings SET value_json=? WHERE key=?", (json.dumps(ex, ensure_ascii=False), EXCLUSIONS))
        stats["operations"] = len(dirty | ops)
        stats["journal"] = len(drop)
    return stats


def _remove(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
            return 1
    except OSError:
        log.warning("fichier non supprimé (occupé) : %s", os.path.basename(path))
    return 0


def _compact(db):
    """Les pages libérées de la base sont réécrites (VACUUM) : les valeurs effacées ne restent pas dans le fichier."""
    with db._wlock:
        try:
            db.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            db.conn.execute("VACUUM")
            db.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception:
            log.exception("compactage de la base après effacement")


# ------------------------------------------------------------------ effacement
def erase(state, typed, today=None):
    """Efface ce qui est arrivé à échéance (hors exclusions). Renvoie l'enregistrement du procès-verbal."""
    from .. import opctx, paths
    from ..logs import audit
    from . import backups
    from .ocr_queue import cache_path
    from .update import busy_reason
    db = state.db
    today = today or dt.date.today()
    if (typed or "").strip() != CONFIRM_WORD:
        raise ValueError(f"Pour confirmer, tapez exactement {CONFIRM_WORD} (en majuscules).")
    busy = busy_reason(db)
    if busy:
        raise ValueError(busy.replace("installer la mise à jour", "effacer des données"))
    if opctx.current() is not None:
        raise ValueError("Effacement impossible pendant une autre opération.")
    d = due(db, today)
    base = [x["teacher_id"] for x in d["items"] if not x["exclu"]]
    archives = d["archives"]
    if not base and not archives:
        raise ValueError("Rien n'est arrivé au terme de sa durée de conservation.")
    tids = list(base)
    frontier = list(base)
    while frontier:                                   # anciens doublons fusionnés dans ces dossiers
        q = ",".join("?" * len(frontier))
        frontier = [r["id"] for r in db.q(f"SELECT id FROM teacher WHERE merged_into IN ({q})", tuple(frontier))
                    if r["id"] not in tids]
        tids += frontier
    codes = {t: code_of(t) for t in tids}
    docs = _docs_of(db, tids, codes) if tids else {}
    # 1) copie de sécurité chiffrée (base + pièces qui vont être effacées), gardée 30 jours
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%Hh%M")
    copie = f"Copie_avant_effacement_{stamp}.cdsave"
    dest = os.path.join(safety_dir(db), copie)
    pieces = [(os.path.join(paths.data_dir(), x["piece_path"]), x["piece_path"].replace(os.sep, "/"))
              for x in docs.values() if x["piece_path"]]
    pieces = [(f, a) for f, a in pieces if os.path.exists(f)]
    backups.export_full(state, dest + ".partiel", with_pieces=bool(pieces), pieces=pieces)
    os.replace(dest + ".partiel", dest)
    # 2) anonymisation dans la base (hors journal annulable : rien n'y est recopié)
    arch_ids = {a["id"] for a in archives}
    stats = _anonymize(db, tids, codes, docs, _collect(db, tids, codes, docs), arch_ids) if tids else \
        {"operations": 0, "journal": 0}
    with db.tx() as c:
        if arch_ids:
            for r in c.execute("SELECT id, op_id FROM op_change WHERE tbl='year_archive' AND row_id IN "
                               f"({','.join('?' * len(arch_ids))})", tuple(arch_ids)).fetchall():
                c.execute("DELETE FROM op_change WHERE id=?", (r["id"],))
                _irreversible(c, [r["op_id"]])
            c.execute(f"DELETE FROM year_archive WHERE id IN ({','.join('?' * len(arch_ids))})", tuple(arch_ids))
    # 3) fichiers : pièces chiffrées et cache OCR qui ne servent plus à aucun dossier gardé
    n_pieces = n_cache = 0
    oublies = set()
    for did, x in docs.items():
        if x["piece_path"] and not db.one("SELECT 1 FROM document WHERE piece_path=? AND id!=?", (x["piece_path"], did)):
            n_pieces += _remove(os.path.join(paths.data_dir(), x["piece_path"]))
        if x["cache_key"] and not db.one("SELECT 1 FROM document WHERE cache_key=? AND piece_path IS NOT NULL",
                                         (x["cache_key"],)):
            n_cache += _remove(cache_path(x["cache_key"]))
            oublies.add(x["cache_key"])
    if oublies:                                       # 3.30 : leurs mots disparaissent aussi de l'index de recherche
        from . import textsearch
        textsearch.forget(state, oublies)
    from . import year_close as YC
    n_arch_files = sum(_remove(os.path.join(YC.archive_dir(db), f"Archive_annee_{a['annee']}.cdsave"))
                       for a in archives)
    _compact(db)
    rec = {"numero": f"PV-{today.year}-{1 + sum(1 for r in runs(db) if r['at'][:4] == str(today.year)):03d}",
           "at": now_iso(), "ids": tids, "codes": [codes[t] for t in tids], "dossiers": len(tids),
           "pieces": len(docs), "fichiers": n_pieces, "cache": n_cache,
           "archives": [a["annee"] for a in archives], "archives_fichiers": n_arch_files,
           "exclus": d["exclus"], "operations": stats["operations"], "journal": stats["journal"],
           "reglages": d["settings"], "copie": copie,
           "copie_expire": (today + dt.timedelta(days=SAFETY_DAYS)).isoformat(),
           "sauvegardes_auto_expire": (today + dt.timedelta(days=AUTO_BACKUP_DAYS)).isoformat()}
    db.set_setting(RUNS, runs(db) + [rec])
    label = (f"Effacement (durée de conservation) : {len(tids)} dossier(s) anonymisé(s), {len(docs)} pièce(s) "
             f"effacée(s), {len(archives)} archive(s) d'année supprimée(s) — {rec['numero']}")
    OPS.log(db, "effacement", label, {"numero": rec["numero"], "codes": rec["codes"], "archives": rec["archives"]},
            reason="effacement définitif (copie de sécurité gardée 30 jours)")
    audit(db, "effacement (durée de conservation)", details={k: rec[k] for k in (
        "numero", "dossiers", "pieces", "archives", "exclus", "copie", "copie_expire")})
    return rec


# ------------------------------------------------------------------ procès-verbal
def run(db, numero):
    r = next((x for x in runs(db) if x["numero"] == numero), None)
    if not r:
        raise ValueError("Procès-verbal introuvable.")
    return r


def pv_pdf(db, numero):
    """Procès-verbal d'effacement, sans aucune donnée personnelle (codes seulement)."""
    from ..paths import VERSION
    from .pdf import esc, html_to_pdf
    r = run(db, numero)
    s = r["reglages"]
    at = dt.datetime.fromisoformat(r["at"][:19])
    fr = lambda iso: dt.date.fromisoformat(iso).strftime("%d/%m/%Y")   # noqa: E731
    codes = ", ".join(r["codes"]) or "—"
    destroyed = r.get("copie_detruite")
    gone = f" (détruite le {fr(destroyed[:10])})" if destroyed else ""
    body = f"""
<h1>Procès-verbal d'effacement n° {esc(r['numero'])}</h1>
<p class="muted">Contrôle des dossiers vacataires — version {esc(VERSION)} — établi le {at.strftime('%d/%m/%Y à %H:%M')}</p>
<h2>Cadre</h2>
<p>Application des durées de conservation des données personnelles (loi n° 09-08). Durées appliquées : pièces
numérisées et données nominatives {s['pieces_years']} ans après la dernière année universitaire d'activité (à défaut,
la dernière présence dans l'extrait SI) ; archives d'année {s['archive_years']} ans après la clôture. Ces durées sont à
valider par le service juridique de l'établissement.</p>
<h2>Ce qui a été fait</h2>
<table>
<tr><th>Dossiers anonymisés</th><td>{r['dossiers']}</td></tr>
<tr><th>Pièces numérisées effacées</th><td>{r['pieces']} (fichiers chiffrés supprimés : {r['fichiers']} ;
lectures OCR en cache supprimées : {r['cache']})</td></tr>
<tr><th>Archives d'année supprimées</th><td>{esc(', '.join(r['archives']) or 'aucune')}</td></tr>
<tr><th>Dossiers exclus par l'utilisateur (conservation prolongée, motif noté)</th><td>{r['exclus']}</td></tr>
<tr><th>Opérations du journal rendues non annulables</th><td>{r['operations']}</td></tr>
</table>
<p>Nom, prénom, CIN, passeport, RIB, date de naissance, courriel, téléphone, adresse et autres données nominatives ont
été remplacés par un code ; grade, département, pôle, statut, heures et statuts des contrôles sont gardés pour les
statistiques. Le journal des opérations et le journal d'audit ont été anonymisés de la même façon.</p>
<h2>Codes des dossiers anonymisés</h2>
<p>{esc(codes)}</p>
<h2>Copies existantes</h2>
<p>Copie de sécurité chiffrée de l'état d'avant l'effacement : « {esc(r['copie'])} », gardée {SAFETY_DAYS} jours
puis détruite automatiquement le {fr(r['copie_expire'])}{gone}.</p>
<p>Les sauvegardes automatiques antérieures (chiffrées) expirent d'elles-mêmes au plus tard le
{fr(r['sauvegardes_auto_expire'])}. Les sauvegardes complètes ou fichiers exportés hors de l'application (clé USB,
disque externe, exports Excel ou PDF) ne sont pas atteints : ils sont à détruire par leur détenteur.</p>
<p class="muted">Ce procès-verbal ne contient aucune donnée personnelle.</p>
"""
    return html_to_pdf(body, landscape=False)
