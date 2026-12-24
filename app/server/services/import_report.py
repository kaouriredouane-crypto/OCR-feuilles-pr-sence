"""Compte rendu d'un import de pièces (3.28.1, D-138) : enseignants concernés, pièces reçues, effet de la lecture.

Tout est retrouvé dans la base (dates des fichiers : 3.28.2, D-139 ; absentes des imports antérieurs).
- pièces de l'import : documents créés par l'import ; « nouvelle », « nouvelle version » (même chemin, contenu
  changé) ou « déplacée ou renommée » (même contenu qu'une pièce connue) ;
- pièces disparues : pièces marquées « absentes » à la fin de cet import ;
- avant / après : le résultat en vigueur avant l'import et le résultat actuel s'il a été calculé depuis (les
  résultats précédents sont conservés, is_current=0). Sans nouveau calcul : « lecture en attente ».
Les numéros (CIN, RIB) ne figurent jamais dans le compte rendu : seulement des pourcentages et des états."""
import datetime as dt

from ocr_dossiers import config as C

from ..db import loads

KIND_NEW, KIND_VERSION, KIND_MOVED, KIND_GONE = "nouvelle", "nouvelle version", "déplacée ou renommée", "disparue"
ETATS = {"OK": "conforme", "KO": "non conforme", "NJ": "non justifié", "AV": "à vérifier"}
GOOD_ETAT = {"OK"}
BAD_ETAT = {"KO"}


def bundles(db, limit=30):
    """Imports de pièces terminés, du plus récent au plus ancien (choix du compte rendu)."""
    return db.q("SELECT id, imported_at, filename, n_files, n_new_files, n_moved, n_absent FROM source_bundle "
                "WHERE state='terminé' ORDER BY id DESC LIMIT ?", (limit,))


def _missing(result):
    """Pièces manquantes selon le moteur (note « Pièces manquantes : … »), ou None sans résultat."""
    if not result:
        return None
    for n in loads(result["notes_json"], []) or []:
        if isinstance(n, str) and n.startswith("Pièces manquantes"):
            return [p.strip() for p in n.split(":", 1)[1].split(",") if p.strip()]
    return []


def _types(db, doc_id):
    rows = db.q("SELECT DISTINCT typ FROM page WHERE document_id=? AND typ IS NOT NULL AND typ<>''", (doc_id,))
    labs = [C.DOC_LABEL.get(r["typ"], r["typ"]) for r in rows]
    useful = [x for x in labs if x != C.DOC_LABEL["AUTRE"]]
    return sorted(set(useful or labs))


def _effects(before, after):
    """Changements visibles entre deux résultats : [(texte, sens)] avec sens = +1 (mieux), -1 (moins bien), 0."""
    out = []
    if after is None:
        return out
    if before is None:
        out.append(("premier traitement du dossier", 0))
    bv = loads(before["values_json"], {}) if before else {}
    av = loads(after["values_json"], {})
    mb, ma = _missing(before) or [], _missing(after) or []
    for p in ma:
        if before is not None and p not in mb:
            out.append((f"pièce devenue manquante : {p}", -1))
    for p in mb:
        if p not in ma:
            out.append((f"pièce reçue : {p}", +1))
    rb, ra = bv.get("rib_score"), av.get("rib_score")
    if before is not None and rb != ra and ra is not None:
        out.append((f"RIB : {rb or 0} % → {ra} %", +1 if (ra or 0) > (rb or 0) else -1))
    for key, lab in (("_contrat_etat", "contrat"), ("_grade_etat", "grade")):
        b, a = bv.get(key), av.get(key)
        if before is not None and b != a and a:
            sens = +1 if a in GOOD_ETAT else (-1 if a in BAD_ETAT or b in GOOD_ETAT else 0)
            out.append((f"{lab} : {ETATS.get(b, 'non lu') if b else 'non lu'} → {ETATS.get(a, a)}", sens))
    tb, ta = bv.get("total_h"), av.get("total_h")
    if before is not None and tb != ta and ta not in (None, ""):
        out.append((f"total des heures : {tb or '—'} → {ta}", +1 if tb in (None, "") else 0))
    yb, ya = bv.get("annee"), av.get("annee")
    if before is not None and yb != ya and ya:
        out.append((f"année de l'autorisation : {yb or '—'} → {ya}", 0))
    return out


def _new_profiles(db, bid):
    from . import newprofiles
    return newprofiles.count_for_bundle(db, bid)


def report(db, bid):
    b = db.one("SELECT id, imported_at, filename, state, n_files, n_new_files, n_moved, n_absent FROM source_bundle "
               "WHERE id=?", (bid,))
    if not b:
        raise ValueError("Import introuvable.")
    start = b["imported_at"] or ""
    nxt = db.one("SELECT min(imported_at) AS m FROM source_bundle WHERE id>?", (bid,))
    end = (nxt and nxt["m"]) or "9999"
    per_teacher: dict = {}
    unassigned, reserved = [], []

    def add(tid, piece):
        per_teacher.setdefault(tid, []).append(piece)

    for d in db.q("SELECT id, rel_path, sha256, replaced_by, file_date, arrived_at FROM document "
                  "WHERE bundle_id=? ORDER BY rel_path", (bid,)):
        prev = db.q("SELECT sha256 FROM document WHERE replaced_by=?", (d["id"],))
        kind = KIND_NEW if not prev else (KIND_MOVED if any(p["sha256"] == d["sha256"] for p in prev) else KIND_VERSION)
        piece = {"document_id": d["id"], "file": d["rel_path"], "kind": kind, "types": _types(db, d["id"]),
                 "replaced_since": d["replaced_by"] is not None,
                 "file_date": d["file_date"], "arrived_at": d["arrived_at"]}
        links = db.q("SELECT DISTINCT teacher_id FROM document_link WHERE document_id=? AND active=1 "
                     "AND kind IN ('auto','manuel')", (d["id"],))
        for ln in links:
            add(ln["teacher_id"], piece)
        if not links and d["replaced_by"] is None:
            res = db.one("SELECT 1 AS x FROM document_reserve WHERE document_id=? AND active=1", (d["id"],))
            (reserved if res else unassigned).append(
                {"document_id": d["id"], "file": d["rel_path"], "file_date": d["file_date"],
                 "arrived_at": d["arrived_at"]})
    gone = db.q("SELECT id, rel_path FROM document WHERE absent_since IS NOT NULL AND absent_since>=? "
                "AND absent_since<? AND bundle_id<>? ORDER BY rel_path", (start, end, bid))
    for d in gone:
        piece = {"document_id": d["id"], "file": d["rel_path"], "kind": KIND_GONE, "types": _types(db, d["id"]),
                 "replaced_since": False, "file_date": None, "arrived_at": None}
        for ln in db.q("SELECT DISTINCT teacher_id FROM document_link WHERE document_id=? AND active=1 "
                       "AND kind IN ('auto','manuel')", (d["id"],)):
            add(ln["teacher_id"], piece)

    rows = []
    for tid, pieces in per_teacher.items():
        t = db.one("SELECT id, nom, prenom, departement, status FROM teacher WHERE id=?", (tid,))
        if not t:
            continue
        before = db.one("SELECT * FROM result WHERE teacher_id=? AND computed_at<? ORDER BY computed_at DESC, id DESC "
                        "LIMIT 1", (tid, start))
        cur = db.one("SELECT * FROM result WHERE teacher_id=? AND is_current=1", (tid,))
        after = cur if cur and (cur["computed_at"] or "") >= start else None
        effects = _effects(before, after)
        missing = _missing(after) if after else _missing(before)
        if after is None:
            etat = "en_attente"
        elif missing:
            etat = "incomplet"
        else:
            etat = "complet" if before is not None and not (_missing(before) or []) else "devenu_complet"
        anom = db.q("SELECT severity FROM anomaly WHERE teacher_id=? AND state='ouverte'", (tid,))
        rows.append({
            "teacher_id": tid, "nom": t["nom"] or "", "prenom": t["prenom"] or "", "departement": t["departement"] or "",
            "pieces": pieces, "etat": etat, "manquantes": missing or [],
            "score_avant": before["score"] if before else None, "score_apres": after["score"] if after else None,
            "effets": [{"texte": x, "sens": s} for x, s in effects],
            "recul": any(s < 0 for _, s in effects),
            "anomalies": len(anom), "bloquantes": sum(1 for a in anom if a["severity"] == "bloquant"),
        })
    rows.sort(key=lambda r: ({"en_attente": 3, "devenu_complet": 1, "complet": 2}.get(r["etat"], 0) if not r["recul"]
                             else -1, r["nom"], r["prenom"]))
    counts = {k: sum(1 for r in rows if r["etat"] == k) for k in ("devenu_complet", "complet", "incomplet", "en_attente")}
    counts["recul"] = sum(1 for r in rows if r["recul"])
    return {"bundle": b, "teachers": rows, "counts": counts, "unassigned": unassigned, "reserved": reserved,
            "n_gone": len(gone), "n_new_profiles": _new_profiles(db, bid) if unassigned or reserved else 0}


ETAT_LABELS = {"devenu_complet": "Devenu complet", "complet": "Complet", "incomplet": "Incomplet",
               "en_attente": "Lecture en attente"}


def _fr(iso):
    """jj/mm/aaaa hh:mm à l'heure de ce PC."""
    try:
        return dt.datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y %H:%M") if iso else ""
    except ValueError:
        return ""


def _dates(p):
    parts = [f"fichier du {_fr(p['file_date'])}" if p["file_date"] else "",
             f"arrivé sur ce PC le {_fr(p['arrived_at'])}" if p["arrived_at"] else ""]
    return ", ".join(x for x in parts if x)


def to_xlsx(rep, out_path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Compte rendu d'import"
    b = rep["bundle"]
    ws.append([f"Compte rendu de l'import « {b['filename']} »"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([f"{len(rep['teachers'])} enseignant(s) concerné(s) ; {len(rep['unassigned'])} fichier(s) non "
               f"attribué(s) ; {len(rep['reserved'])} en réserve ; {rep['n_gone']} pièce(s) disparue(s) du dossier"])
    ws.append([])
    ws.append(["Nom", "Prénom", "Département d'attache", "Pièces reçues", "Effet de la lecture", "État du dossier",
               "Pièces encore manquantes", "Score avant", "Score après", "Anomalies ouvertes"])
    for c in ws[4]:
        c.font = Font(bold=True)
    for r in rep["teachers"]:
        pieces = "\n".join(f"{', '.join(p['types']) or 'à lire'} – {p['kind']} ({p['file']})"
                           + (f" – {_dates(p)}" if _dates(p) else "") for p in r["pieces"])
        ws.append([r["nom"], r["prenom"], r["departement"], pieces, "\n".join(e["texte"] for e in r["effets"]),
                   ETAT_LABELS.get(r["etat"], r["etat"]) + (" – en recul" if r["recul"] else ""),
                   ", ".join(r["manquantes"]), r["score_avant"], r["score_apres"],
                   f"{r['anomalies']} (dont {r['bloquantes']} bloquante(s))" if r["anomalies"] else ""])
    for row in ws.iter_rows(min_row=5):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for col, w in zip("ABCDEFGHIJ", (20, 18, 26, 60, 46, 22, 34, 11, 11, 22), strict=True):
        ws.column_dimensions[col].width = w
    if rep["unassigned"] or rep["reserved"]:
        ws2 = wb.create_sheet("Non attribués")
        ws2.append(["Fichier", "Situation", "Date du fichier", "Arrivé sur ce PC"])
        for c in ws2[1]:
            c.font = Font(bold=True)
        for d in rep["unassigned"]:
            ws2.append([d["file"], "non attribué", _fr(d["file_date"]), _fr(d["arrived_at"])])
        for d in rep["reserved"]:
            ws2.append([d["file"], "en réserve", _fr(d["file_date"]), _fr(d["arrived_at"])])
        ws2.column_dimensions["A"].width = 80
        for col in "BCD":
            ws2.column_dimensions[col].width = 18
    wb.save(out_path)
