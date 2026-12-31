"""Exports personnalisables (MASTER_PROMPT § 7.7) : champs cochés et ordonnés, filtres, Excel en couleurs / CSV / PDF,
modèles enregistrés, masquage optionnel CIN / RIB (4 derniers caractères visibles).

Champs : ceux de la grille (identité, valeurs OCR affichées = corrections comprises, verdicts, scores, badges,
périodes, autorisations) + colonnes de l'extrait SI. Une colonne SI peut être désignée par son titre (« si.<titre> »)
ou par le champ reconnu (« sif:<champ> », ex. « sif:rib ») : les modèles restent valables si le SI renomme ses colonnes.
"""
import csv
import io

from ..db import dumps, loads, now_iso
from ..logs import mask_value
from . import results as R

FORMATS = ("xlsx", "csv", "pdf")
FILL = {"ok": "C6EFCE", "ko": "FFC7CE", "av": "FFC000", "corrige": "DDEBF7"}
ROW_FILL = {"jaune": "FFF2CC", "bleu": "DDEBF7"}
OCR_SENSITIVE = {"cin", "rib"}
SEEDS = [
    ("Paie", ["nom", "prenom", "departement", "sif:cin", "rib", "rib_score", "banque", "total_h", "contrat"], {}, "xlsx", 0),
    ("COMEX", ["departement", "nom", "prenom", "grade_si", "grade_check", "contrat", "score", "badges"], {}, "pdf", 1),
    ("Dossiers incomplets", ["nom", "prenom", "departement", "sif:email", "sif:telephone", "obs", "contrat", "score"],
     {"kpi": "incomplets"}, "xlsx", 1),
]
# 3.42.0 (D-168) : tableau des écarts de grade, ajouté une seule fois, aussi aux installations existantes
SEED_ECARTS = ("Écarts de grade", ["nom", "prenom", "departement", "grade_si", "grade_check", "obs"],
               {"kpi": "grade_ecarts"}, "xlsx", 1)
FILTER_KEYS = ("status", "segment", "departement", "pole", "periode", "kpi")


def catalog(db):
    """Champs disponibles, groupés (pour la liste à cocher)."""
    out = []
    for c in R.grid_columns(db):
        f = c["field"]
        if c.get("si"):
            group = "Extrait SI"
        elif c.get("ocr"):
            group = "Contrôle des pièces (OCR)"
        elif f in ("aut_verdict", "aut_annees", "periodes"):
            group = "Périodes et autorisations"
        elif f in ("badges", "traite_le", "valide_le", "n_files"):
            group = "Statuts et suivi"
        else:
            group = "Identité (SI)"
        out.append({"field": f, "title": c["title"], "group": group,
                    "sensitive": bool(c.get("sensitive")) or f in OCR_SENSITIVE})
    return out


def _mapping(db):
    m = db.one("SELECT mapping_json FROM field_mapping WHERE is_current=1 ORDER BY id DESC LIMIT 1")
    return loads(m["mapping_json"], {}) if m else {}


def resolve_fields(db, fields):
    """[(clé de valeur, titre, sensible)] ; les champs inconnus (colonne SI disparue) sont ignorés."""
    cat = {c["field"]: c for c in catalog(db)}
    by_field = {}
    for h, fld in _mapping(db).items():
        by_field.setdefault(fld, h)
    out = []
    for f in fields:
        if f.startswith("sif:"):
            h = by_field.get(f[4:])
            if not h:
                continue
            f = "si." + h
        if f in cat and f not in [o[0] for o in out]:
            out.append((f, cat[f]["title"], cat[f]["sensitive"]))
    return out


def _value(row, key):
    if key.startswith("si."):
        v = (row.get("si") or {}).get(key[3:])
    else:
        v = row.get(key)
    if key == "badges":
        return ", ".join(v or [])
    if key in ("score", "rib_score") and v not in (None, ""):
        return f"{v} %"
    if key in ("traite_le", "valide_le") and v:
        s = str(v)[:10]
        return f"{s[8:10]}/{s[5:7]}/{s[:4]}" if len(s) == 10 and s[4] == "-" else s
    return "" if v is None else str(v)


def build(db, spec):
    """→ (titres, lignes [(valeurs, statuts, couleur de ligne)])."""
    fields = resolve_fields(db, spec.get("fields") or [])
    if not fields:
        raise ValueError("Choisissez au moins un champ à exporter.")
    f = {k: v for k, v in (spec.get("filters") or {}).items() if k in FILTER_KEYS and v}
    f.setdefault("status", "actif")
    f.setdefault("segment", "vacataires")
    rows = R.grid_rows(db, dict(f, with_si=any(k.startswith("si.") for k, _t, _s in fields)))
    if f.get("kpi"):
        from . import dashboard
        rows = dashboard.filter_rows(db, rows, f["kpi"])
    if spec.get("teacher_ids"):
        keep = set(spec["teacher_ids"])
        rows = [r for r in rows if r["id"] in keep]
    mask = bool(spec.get("mask", True))
    out = []
    for r in rows:
        vals, sts = [], []
        for key, _t, sens in fields:
            v = _value(r, key)
            if mask and sens and v:
                v = mask_value(v)
            vals.append(v)
            sts.append((r.get("_st") or {}).get(key))
        out.append((vals, sts, r.get("_row") or ""))
    return [t for _k, t, _s in fields], out


def to_csv(titles, rows):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(titles)
    for vals, _s, _r in rows:
        w.writerow(vals)
    return ("﻿" + buf.getvalue()).encode("utf-8")       # BOM : Excel reconnaît l'UTF-8 (accents, arabe)


def to_xlsx(titles, rows, name):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = (name or "Export")[:31].translate(str.maketrans("[]:*?/\\", "_______"))
    ws.append(titles)
    hdr = PatternFill("solid", fgColor="1F4E79")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = hdr
        c.alignment = Alignment(vertical="center", wrap_text=True)
    widths = [len(t) for t in titles]
    for vals, sts, rowc in rows:
        ws.append(vals)
        rr = ws.max_row
        for j, (v, st) in enumerate(zip(vals, sts, strict=True)):
            cell = ws.cell(rr, j + 1)
            color = FILL.get(st) or ROW_FILL.get(rowc)
            if color:
                cell.fill = PatternFill("solid", fgColor=color)
            if st == "absent":
                cell.font = Font(color="C00000")
            widths[j] = max(widths[j], min(60, len(v)))
    for j, w in enumerate(widths):
        ws.column_dimensions[get_column_letter(j + 1)].width = max(10, w + 2)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    lg = wb.create_sheet("Légende")
    for txt, col in (("Conforme / certain", "C6EFCE"), ("À vérifier", "FFC000"), ("Non conforme / non valide", "FFC7CE"),
                     ("Corrigé à la main", "DDEBF7"), ("Ligne : score < 80 %", "FFF2CC"),
                     ("Ligne : validé puis modifié", "DDEBF7")):
        lg.append([txt])
        lg.cell(lg.max_row, 1).fill = PatternFill("solid", fgColor=col)
    lg.append(["Texte rouge : pièce absente"])
    lg.cell(lg.max_row, 1).font = Font(color="C00000")
    lg.column_dimensions["A"].width = 34
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(titles, rows, name, subtitle=""):
    import datetime as dt

    from .pdf import esc, html_to_pdf
    cls = {"ok": "ok", "ko": "ko", "av": "av", "corrige": "bleu"}
    head = "".join(f"<th>{esc(t)}</th>" for t in titles)
    body = []
    for vals, sts, rowc in rows:
        tds = []
        for v, st in zip(vals, sts, strict=True):
            c = cls.get(st) or rowc
            style = " style='color:#C00000'" if st == "absent" else ""
            tds.append(f"<td{' class=' + repr(c) if c else ''}{style}>{esc(v)}</td>")
        body.append("<tr>" + "".join(tds) + "</tr>")
    html = (f"<h1>{esc(name or 'Export')}</h1><p class='muted'>Édité le {dt.datetime.now().strftime('%d/%m/%Y à %H:%M')}"
            f" – {len(rows)} enseignant(s){(' – ' + esc(subtitle)) if subtitle else ''}</p>"
            f"<table style='font-size:7pt'><tr>{head}</tr>{''.join(body)}</table>")
    return html_to_pdf(html, landscape=True)


def render(db, spec):
    """→ (octets, extension, type MIME, nombre de lignes)."""
    fmt = spec.get("format", "xlsx")
    if fmt not in FORMATS:
        raise ValueError("Format inconnu.")
    titles, rows = build(db, spec)
    name = spec.get("name") or "Export"
    if fmt == "csv":
        return to_csv(titles, rows), "csv", "text/csv; charset=utf-8", len(rows)
    if fmt == "pdf":
        return to_pdf(titles, rows, name, spec.get("filter_label", "")), "pdf", "application/pdf", len(rows)
    return (to_xlsx(titles, rows, name), "xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", len(rows))


# ----------------------------------------------------------------------- modèles enregistrés
def _seed(db):
    todo = []
    if not db.get_setting("export_templates_seeded"):
        todo += [(SEEDS, "export_templates_seeded")]
    if not db.get_setting("export_template_ecarts_grade"):
        todo += [([SEED_ECARTS], "export_template_ecarts_grade")]
    if not todo:
        return
    ts = now_iso()
    with db.tx() as c:
        for seeds, _key in todo:
            for name, fields, filters, fmt, mask in seeds:
                c.execute("INSERT OR IGNORE INTO export_template(name, fields_json, filters_json, format, "
                          "mask_sensitive, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                          (name, dumps(fields), dumps(filters), fmt, mask, ts, ts))
    for _seeds, key in todo:
        db.set_setting(key, True)


def templates(db):
    _seed(db)
    return [{"id": t["id"], "name": t["name"], "fields": display_fields(db, loads(t["fields_json"], [])),
             "filters": loads(t["filters_json"], {}), "format": t["format"], "mask": bool(t["mask_sensitive"]),
             "updated_at": t["updated_at"]}
            for t in db.q("SELECT * FROM export_template ORDER BY name")]


def _check(name, fields, filters, fmt):
    name = (name or "").strip()
    if not name or len(name) > 80:
        raise ValueError("Donnez un nom au modèle (80 caractères au plus).")
    if fmt not in FORMATS:
        raise ValueError("Format inconnu.")
    if not fields:
        raise ValueError("Choisissez au moins un champ à exporter.")
    return name, [str(f) for f in fields][:300], {k: v for k, v in (filters or {}).items() if k in FILTER_KEYS and v}


def save_template(db, name, fields, filters, fmt, mask, tid=None):
    name, fields, filters = _check(name, fields, filters, fmt)
    fields = stable_fields(db, fields)
    clash = db.one("SELECT id FROM export_template WHERE name=? AND id<>?", (name, tid or 0))
    if clash:
        raise ValueError("Un modèle porte déjà ce nom.")
    ts = now_iso()
    with db.tx() as c:
        if tid:
            if not c.execute("SELECT 1 FROM export_template WHERE id=?", (tid,)).fetchone():
                raise ValueError("Modèle introuvable.")
            c.execute("UPDATE export_template SET name=?, fields_json=?, filters_json=?, format=?, mask_sensitive=?, "
                      "updated_at=? WHERE id=?",
                      (name, dumps(fields), dumps(filters), fmt, int(mask), ts, tid))
        else:
            tid = c.execute("INSERT INTO export_template(name, fields_json, filters_json, format, mask_sensitive, "
                            "created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                            (name, dumps(fields), dumps(filters), fmt, int(mask), ts, ts)).lastrowid
    return tid


def delete_template(db, tid):
    t = db.one("SELECT name FROM export_template WHERE id=?", (tid,))
    if not t:
        raise ValueError("Modèle introuvable.")
    with db.tx() as c:
        c.execute("DELETE FROM export_template WHERE id=?", (tid,))
    return t["name"]


def stable_fields(db, fields):
    """« si.<titre> » → « sif:<champ> » quand la colonne est reconnue (le modèle survit à un renommage dans le SI)."""
    mp = _mapping(db)
    return [("sif:" + mp[f[3:]]) if f.startswith("si.") and mp.get(f[3:]) else f for f in fields]


def display_fields(db, fields):
    """« sif:<champ> » → « si.<titre> » de l'extrait actuel (pour cocher les cases)."""
    by_field = {}
    for h, fld in _mapping(db).items():
        by_field.setdefault(fld, h)
    return [("si." + by_field[f[4:]]) if f.startswith("sif:") and f[4:] in by_field else f for f in fields]
