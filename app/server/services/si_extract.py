"""Extrait SI repéré dans « Téléchargements », noms proches à trancher, compte rendu de l'import SI (3.34, D-148).

- Repérage : le fichier Excel/CSV le plus récent, téléchargé depuis le dernier import SI validé, dont les colonnes sont
  celles de cet import (le nom du fichier ne compte pas). Rien n'est importé sans un clic.
- Noms proches : une personne « nouvelle » dans l'extrait qui ressemble à un profil existant absent de l'extrait (profil
  créé à la main, nom corrigé dans le SI…) est soumise à l'utilisateur avant l'import. Jamais rapprochée d'office.
- Compte rendu : nouveaux, profils reliés, modifiés, absents, fichiers déjà reçus et rattachés par l'import.
"""
import hashlib
import io
import logging
import os
import re
import time

from ..db import loads
from . import si_import as S

log = logging.getLogger(__name__)
MAX_SIZE = 60 * 1024 * 1024
MAX_FILES = 15                    # fichiers récents examinés à chaque vérification (les plus récents d'abord)
EXT = (".xlsx", ".xlsm", ".csv")
_seen: dict = {}                  # (chemin, taille, date, import de référence) → empreinte si extrait SI, sinon None


# ----------------------------------------------------------------------- repérage
def _head(path):
    """Titres de colonnes du fichier, sans le lire en entier."""
    if path.lower().endswith(".csv"):
        with open(path, "rb") as fh:
            raw = S._read_csv(fh.read(65536))
    else:
        from openpyxl import load_workbook
        with open(path, "rb") as fh:
            wb = load_workbook(io.BytesIO(fh.read()), read_only=True, data_only=True)
        raw = [list(r) for r in wb.worksheets[0].iter_rows(max_row=15, values_only=True)]
        wb.close()
    return [S.canon(h) for h in raw[S._header_row(raw)] if S.canon(h)] if raw else []


def same_columns(headers, reference):
    """Mêmes colonnes que l'extrait de référence, à quelques colonnes ajoutées ou retirées près."""
    a, b = {S.norm_header(h) for h in headers}, {S.norm_header(h) for h in reference if not h.startswith("Colonne ")}
    mapped = S.detect_mapping(list(headers))
    if not a or not b or not {"nom", "prenom"} <= set(mapped.values()):
        return False
    return len(a & b) >= 0.7 * len(b) and len(a & b) >= 0.6 * len(a)


def _sha(path):
    d = hashlib.sha256()
    with open(path, "rb") as fh:
        for part in iter(lambda: fh.read(1 << 20), b""):
            d.update(part)
    return d.hexdigest()


def last_import(db):
    return db.one("SELECT id, filename, sha256, committed_at, headers_json FROM si_import WHERE state='validé' "
                  "ORDER BY id DESC LIMIT 1")


def find(db, folder, ignored=()):
    """Dernier extrait SI téléchargé et pas encore importé : {path, name, size, mtime} ou None."""
    from .watch import _iso
    ref = last_import(db)
    if not ref or not folder:                      # le premier extrait se choisit à la main (colonnes à vérifier)
        return None
    items = []
    for f in os.listdir(folder):
        if not f.lower().endswith(EXT) or f.startswith(("~$", ".")):
            continue
        p = os.path.join(folder, f)
        try:
            st = os.stat(p)
        except OSError:
            continue
        # 20 s : téléchargement probablement en cours
        if not 0 < st.st_size <= MAX_SIZE or time.time() - st.st_mtime < 20 or _iso(st.st_mtime) <= ref["committed_at"]:
            continue
        items.append((st.st_mtime, p, f, st.st_size))
    headers = loads(ref["headers_json"]) or []
    for mtime, p, f, size in sorted(items, reverse=True)[:MAX_FILES]:
        key = (p, size, mtime, ref["id"])
        if key not in _seen:
            try:
                _seen[key] = _sha(p) if same_columns(_head(p), headers) else None
            except Exception as e:                 # fichier illisible ou verrouillé : ce n'est pas (encore) un extrait
                log.info("fichier de « Téléchargements » non examiné (%s)", type(e).__name__)
                continue
        sha = _seen[key]
        if not sha:
            continue
        if sha == ref["sha256"] or f"{f}|{size}" in ignored:       # le plus récent est déjà importé ou écarté
            return None
        return {"path": p, "name": f, "size": size, "mtime": _iso(mtime)}
    return None


def prepare(db, extract):
    """Brouillon d'import de l'extrait repéré, accents traités comme au dernier import."""
    with open(extract["path"], "rb") as fh:
        data = fh.read()
    sha = hashlib.sha256(data).hexdigest()
    with db.tx() as c:                             # aperçu rouvert : le brouillon précédent n'est plus utile
        c.execute("DELETE FROM si_import WHERE state='brouillon' AND sha256=?", (sha,))
    iid = S.create_draft(db, extract["name"], data)
    info = S.draft_info(db, iid)
    if info["encoding_issues"]["count"] and _repaired_last_time(db):
        S.set_mapping(db, iid, info["mapping"], True)
        info = S.draft_info(db, iid)
    ref = last_import(db)
    before = {S.norm_header(h) for h in (loads(ref["headers_json"]) if ref else []) or []}
    now = {S.norm_header(h) for h in info["headers"]}
    fields = set(info["mapping"].values())
    info["ready"] = before == now and set(S.REQUIRED) <= fields    # colonnes inchangées : pas de correspondance à revoir
    info["downloaded_at"] = extract["mtime"]
    return info


def _repaired_last_time(db):
    r = db.one("SELECT details_json FROM audit_log WHERE action='import SI validé' ORDER BY id DESC LIMIT 1")
    return bool(r) and (loads(r["details_json"], {}) or {}).get("accents corrigés") == "oui"


# ----------------------------------------------------------------------- noms proches
def _joined(nom, prenom):
    return "".join(S.E.ascii_tokens(f"{nom} {prenom}"))


class Near:
    """Profils dont le nom ressemble à un nom donné : faute de frappe, espaces, ordre, prénom composé incomplet."""

    def __init__(self, teachers):
        self.t = {t["id"]: t for t in teachers if t["name_key"]}
        self.keys = {i: t["name_key"] for i, t in self.t.items()}
        self.joined = {i: _joined(t["nom"], t["prenom"]) for i, t in self.t.items()}
        self.by_token = {}
        for i, k in self.keys.items():
            for w in set(k.split()):
                self.by_token.setdefault(w, set()).add(i)

    def of(self, nom, prenom, limit=3):
        from rapidfuzz import fuzz, process
        key, words = S.name_key(nom, prenom), set(S.name_key(nom, prenom).split())
        score = {}
        for q, choices in ((key, self.keys), (_joined(nom, prenom), self.joined)):
            for _k, s, i in process.extract(q, choices, scorer=fuzz.ratio, score_cutoff=88, limit=limit):
                score[i] = max(s, score.get(i, 0))
        for i in set().union(*(self.by_token.get(w, set()) for w in words)) if words else ():
            other = set(self.keys[i].split())
            if min(len(words), len(other)) >= 2 and (words <= other or other <= words):    # prénom composé incomplet
                score[i] = max(90, score.get(i, 0))
        return [self.t[i] for i in sorted(score, key=lambda i: -score[i])[:limit]]


ID_COLS = (("matricule", "matricule", "matricule"), ("cin", "cin_si", "CIN"), ("passeport", "passeport", "passeport"))


def conflict(ids, t):
    """Identifiants renseignés des deux côtés et différents : ce ne sont pas les mêmes papiers."""
    return any(ids[k] and t[col] and t[col] != ids[k] and not S.is_filler(t[col]) for k, col, _lab in ID_COLS)


def differs(ids, t):
    """Ce qui distingue deux fiches au même nom, en clair et sans numéro complet (3.34.2, D-150)."""
    from rapidfuzz.distance import Levenshtein
    out = []
    for k, col, lab in ID_COLS:
        if ids[k] and t[col] and t[col] != ids[k]:
            near = Levenshtein.distance(ids[k], t[col]) <= 2 and len(ids[k]) >= 5
            out.append(f"{lab} différent{'e' if k == 'cin' else ''} ({tail(t[col])} → {tail(ids[k])})"
                       + (", à 1 ou 2 caractères près" if near else ""))
    return out


def questions(rows, teachers, decisions):
    """[(ligne nouvelle, [profils ressemblants absents de l'extrait])], sans les lignes déjà tranchées."""
    matched = {e["teacher"]["id"] for e in rows if e["teacher"]}
    left = [t for t in teachers if t["id"] not in matched and t["status"] in ("actif", "sorti")]
    if not left:
        return []
    near, out = Near(left), []
    for e in rows:
        if e["kind"] != "nouveau" or str(e["row"]) in decisions:
            continue
        # même nom, et le profil manque dans l'extrait : numéro sans doute corrigé dans le SI, l'utilisateur tranche (D-150)
        cands = [t for t in near.of(e["nom"], e["prenom"]) if not conflict(e["ids"], t)
                 or t["name_key"] == e["ids"]["name_key"]]
        if cands:
            out.append((e, cands))
    return out


def tail(v):
    v = S.norm_id(v)
    return "•••" + v[-4:] if len(v) > 4 else ("•••" if v else "")


def ask(db, pairs):
    """Questions affichées avant l'import (CIN masquée)."""
    from .bundles import EFFECTIVE_LINKS
    sql = f"SELECT teacher_id, count(DISTINCT document_id) AS n FROM ({EFFECTIVE_LINKS}) GROUP BY teacher_id"
    n = {r["teacher_id"]: r["n"] for r in db.q(sql)} if pairs else {}
    return [{"row": e["row"], "nom": e["nom"], "prenom": e["prenom"], "departement": e["mapped"].get("departement", ""),
             "cin": tail(e["ids"]["cin"]),
             "candidates": [{"id": t["id"], "nom": t["nom"], "prenom": t["prenom"], "departement": t["departement"] or "",
                             "cin": tail(t["cin_si"]), "manuel": t.get("origin") == "manuel",
                             "sorti": t["status"] == "sorti",
                             "differs": differs(e["ids"], t),
                             "pieces": n.get(t["id"], 0)} for t in cands]} for e, cands in pairs]


def manual_twins(db, rows):
    """Profils créés à la main, absents de l'extrait, qui ressemblent à un enseignant de l'extrait déjà connu :
    [(profil à la main, enseignant)] pas encore soumis dans « Doublons probables »."""
    matched = {e["teacher"]["id"]: e["teacher"] for e in rows if e["teacher"]}
    manual = [t for t in db.q("SELECT * FROM teacher WHERE origin='manuel' AND status='actif'")
              if t["id"] not in matched]
    if not manual:
        return []
    done = {frozenset((r["teacher_a"], r["teacher_b"]))
            for r in db.q("SELECT teacher_a, teacher_b FROM duplicate_candidate")}
    near, out = Near(matched.values()), []
    for t in manual:
        ids = {"matricule": t["matricule"], "cin": t["cin_si"], "passeport": t["passeport"]}
        out += [(t, k) for k in near.of(t["nom"], t["prenom"]) if not conflict(ids, k)
                and frozenset((t["id"], k["id"])) not in done]
    return out


# ----------------------------------------------------------------------- après l'import : fichiers et lecture
def links(db):
    from .bundles import EFFECTIVE_LINKS
    return {(r["document_id"], r["teacher_id"]) for r in db.q(EFFECTIVE_LINKS)}


def read_touched(state, tids):
    """Lecture OCR des seuls dossiers touchés par l'import (hors permanents). {job_id, teachers, message}."""
    from . import ocr_queue as Q
    ok = {t["id"] for t in Q.eligible_teachers(state.db)}
    ids = sorted(set(tids) & ok)
    if not ids:
        return {"job_id": None, "teachers": 0, "message": None}
    try:
        return {"job_id": Q.create_job(state, "sélection", ids), "teachers": len(ids), "message": None}
    except ValueError as e:                        # un traitement est déjà en cours
        return {"job_id": None, "teachers": len(ids), "message": str(e)}


# ----------------------------------------------------------------------- compte rendu
KINDS = {"nouveau": "Nouveau", "relié": "Profil relié au SI", "réintégré": "Réintégré", "modifié": "Modifié",
         "absent": "Absent de l'extrait (reste actif)", "sorti": "Sorti (ancienne règle)", "fichiers": "Fichiers rattachés"}


def twins(db, iid):
    """Même personne probable, à la fois « nouvelle » et « absente » dans cet import (même nom, autre numéro) :
    {enseignant: {duplicate_id, other, differs}} pour les doublons encore à confirmer (3.34.2, D-150)."""
    kinds = {r["teacher_id"]: r["kind"] for r in db.q("SELECT teacher_id, kind FROM si_change WHERE import_id=? AND "
                                                      "kind IN ('nouveau','absent','sorti')", (iid,))}
    out = {}
    for d in db.q("SELECT id, teacher_a, teacher_b FROM duplicate_candidate WHERE import_id=? AND state='à confirmer' "
                  "AND teacher_a IS NOT NULL AND teacher_b IS NOT NULL ORDER BY id", (iid,)):
        a, b = d["teacher_a"], d["teacher_b"]
        if a in out or b in out or kinds.get(b) != "nouveau" or kinds.get(a) not in ("absent", "sorti"):
            continue
        ta, tb = (db.one("SELECT * FROM teacher WHERE id=?", (x,)) for x in (a, b))
        if not ta or not tb or ta["name_key"] != tb["name_key"] or {ta["status"], tb["status"]} - {"actif", "sorti"}:
            continue
        diff = differs({"matricule": tb["matricule"], "cin": tb["cin_si"], "passeport": tb["passeport"]}, ta)
        out[a] = {"duplicate_id": d["id"], "other": b, "differs": diff}
        out[b] = {"duplicate_id": d["id"], "other": a, "differs": diff}
    return out


def imports(db):
    return db.q("SELECT id, committed_at, filename, n_rows, n_new, n_modified, n_exited, n_unchanged FROM si_import "
                "WHERE state='validé' ORDER BY id DESC")


def _change(field, old, new):
    from .textsearch import mask
    hidden = {S.FIELD_LABELS[f] for f in S.SENSITIVE}
    if field in hidden or re.search(r"\b(cin|cnie|rib|iban|passeport)\b", S.norm_header(field)):
        return {"field": field, "old": None, "new": None}          # donnée sensible : le changement, pas la valeur
    return {"field": field, "old": mask(old or ""), "new": mask(new or "")}


def report(db, iid):
    imp = db.one("SELECT id, committed_at, filename, n_rows, n_new, n_modified, n_exited, n_unchanged FROM si_import "
                 "WHERE id=? AND state='validé'", (iid,))
    if not imp:
        raise ValueError("Import introuvable ou annulé.")
    op = db.one("SELECT details_json FROM operation WHERE kind='import_si' AND json_extract(details_json,'$.import_id')=? "
                "ORDER BY id DESC LIMIT 1", (iid,))
    det = (loads(op["details_json"], {}) if op else {}).get("report") or {}
    linked = {x["teacher_id"]: x for x in det.get("linked", [])}
    files = {int(k): v for k, v in (det.get("files") or {}).items()}
    by = {}
    for r in db.q("SELECT teacher_id, kind, field, old_value, new_value FROM si_change WHERE import_id=? ORDER BY id",
                  (iid,)):
        x = by.setdefault(r["teacher_id"], {"kind": r["kind"], "changes": []})
        if r["kind"] != "modifié":
            x["kind"] = r["kind"]
        if r["field"]:
            x["changes"].append(_change(r["field"], r["old_value"], r["new_value"]))
    for tid in linked:
        by.setdefault(tid, {"kind": "", "changes": []})["kind"] = "relié"
    for tid in files:
        by.setdefault(tid, {"kind": "fichiers", "changes": []})
    # fiche fusionnée depuis : la ligne « absent » n'a plus lieu d'être, sa fiche gardée est « reliée »
    merged = {r["id"]: r["merged_into"]
              for r in db.q("SELECT id, merged_into FROM teacher WHERE merged_into IS NOT NULL")}
    ts = {t["id"]: t for t in db.q("SELECT id, nom, prenom, departement FROM teacher")}
    for tid in [t for t in by if t in merged]:
        x, keep = by.pop(tid), merged[tid]
        if keep in by and {x["kind"], by[keep]["kind"]} in ({"nouveau", "absent"}, {"nouveau", "sorti"}):
            by[keep]["kind"] = "relié"
            linked[keep] = {"ancien": f"{ts[tid]['nom']} {ts[tid]['prenom']}"}
    pairs = twins(db, iid)
    score = {r["teacher_id"]: r["score"] for r in db.q("SELECT teacher_id, score FROM result WHERE is_current=1")}
    pieces = {}
    for _d, t in links(db):
        pieces[t] = pieces.get(t, 0) + 1
    order = {k: i for i, k in enumerate(KINDS)}
    rows = [{"teacher_id": tid, "nom": ts[tid]["nom"] or "", "prenom": ts[tid]["prenom"] or "",
             "departement": ts[tid]["departement"] or "", "kind": x["kind"], "changes": x["changes"],
             "profil": linked.get(tid, {}).get("ancien", ""), "files": files.get(tid, 0), "pieces": pieces.get(tid, 0),
             "score": score.get(tid), "twin": pairs.get(tid)} for tid, x in by.items() if tid in ts]
    rows.sort(key=lambda r: (order.get(r["kind"], 9), r["nom"], r["prenom"]))
    counts = {k: sum(r["kind"] == k for r in rows) for k in KINDS}
    dups = db.val("SELECT count(*) FROM duplicate_candidate WHERE import_id=? AND state='à confirmer' "
                  "AND teacher_b IS NOT NULL AND teacher_a<>teacher_b", (iid,)) or 0
    return {"import": imp, "rows": rows, "n_twins": len(pairs) // 2, "counts": counts,
            "with_files": sum(1 for r in rows if r["files"]),
            "n_files": sum(files.values()), "detailed": bool(det), "reading": det.get("reading"),
            "no_files": sum(1 for r in rows if r["kind"] in ("nouveau", "relié") and not r["pieces"]),
            "duplicates": dups, "skipped": det.get("skipped", []), "shared": det.get("shared", []),
            "near_files": _near_files(db, {
                r["teacher_id"] for r in rows if r["kind"] in ("nouveau", "relié", "réintégré")})}


def _near_files(db, tids):
    """Lignes de « Profils à créer » qui ressemblent à un enseignant arrivé avec cet import."""
    if not tids:
        return 0
    from . import newprofiles
    return sum(1 for g in newprofiles.groups(db)[0] if any(t["id"] in tids for t in g["existing"] + g["near"]))


def to_xlsx(rep, out_path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Import de l'extrait SI"
    ws.append([f"Compte rendu de l'import SI « {rep['import']['filename']} »"])
    ws["A1"].font = Font(bold=True, size=13)
    c = rep["counts"]
    ws.append([f"{c['nouveau']} nouveau(x) ; {c['relié']} profil(s) relié(s) ; {c['réintégré']} réintégré(s) ; "
               f"{c['modifié']} modifié(s) ; {c['absent'] + c['sorti']} absent(s) de l'extrait ; "
               f"{rep['n_files']} fichier(s) déjà reçu(s) rattaché(s)"])
    ws.append([])
    ws.append(["Nom", "Prénom", "Département d'attache", "Situation", "Fichiers rattachés par l'import", "Pièces au dossier",
               "Score", "Changements"])
    for x in ws[4]:
        x.font = Font(bold=True)
    for r in rep["rows"]:
        ch = [x["field"] + (" : modifié" if x["old"] is None else f" : {x['old'] or '(vide)'} → {x['new'] or '(vide)'}")
              for x in r["changes"]]
        ws.append([_safe(v) for v in (r["nom"], r["prenom"], r["departement"], KINDS.get(r["kind"], r["kind"]) + (
            f" (profil « {r['profil']} »)" if r["profil"] else ""), r["files"], r["pieces"], r["score"], "\n".join(ch))])
    for row in ws.iter_rows(min_row=5):
        for x in row:
            x.alignment = Alignment(wrap_text=True, vertical="top")
    for col, w in zip("ABCDEFGH", (22, 20, 28, 30, 18, 12, 9, 70), strict=True):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A5"
    if rep["skipped"]:
        ws2 = wb.create_sheet("Lignes ignorées")
        ws2.append(["Ligne", "Raison"])
        for s in rep["skipped"]:
            ws2.append([s["row"], _safe(s["reason"])])
        ws2.column_dimensions["B"].width = 80
    if rep["shared"]:
        ws3 = wb.create_sheet("Numéros à corriger dans le SI")
        ws3.append(["Ligne", "Nom", "Prénom", "Champ", "Valeur"])
        for g in rep["shared"]:
            for p in g["personnes"]:
                ws3.append([p["row"], _safe(p["nom"]), _safe(p["prenom"]), g["champ"], _safe(g["valeur"])])
        for col, w in zip("ABCDE", (8, 24, 24, 18, 16), strict=True):
            ws3.column_dimensions[col].width = w
    wb.save(out_path)


def _safe(v):
    """Texte commençant par = + - @ : jamais interprété comme une formule par Excel."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v
