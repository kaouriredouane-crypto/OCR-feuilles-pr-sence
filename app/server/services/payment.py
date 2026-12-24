"""Export « prêt pour paiement » (3.22, D-131) : fichier Excel pour le service financier + état PDF à signer.

Choix de l'utilisateur (20/12/2026) : format standard proposé (colonnes ajustables plus tard), seulement les dossiers
VALIDÉS et PRÊTS POUR PAIEMENT (définition A17, inchangée), montant = heures × taux horaire du grade (taux saisis dans
Paramètres › Paiement), Excel + état PDF (totaux, montant en lettres, cadres de signature, empreinte commune).

Un dossier écarté n'est jamais « arrangé » : il figure dans la feuille « À compléter » avec la raison (non validé,
modifié après validation, contrat, RIB, autorisation, heures absentes, taux du grade non renseigné). Le RIB et le CIN
sont complets dans l'Excel (nécessaires au virement) ; l'état PDF, qui circule sur papier, les masque (4 derniers).
"""
import datetime as dt
import hashlib
import io
import json
import re

from ..db import now_iso
from . import dashboard as D
from . import results as R

KEY = "paiement"
HISTORY = "etats_paiement"
DEFAULTS = {"taux": {}, "devise": "MAD",
            "signatures": ["Établi par", "Vérifié par", "Visa de l'ordonnateur"],
            "titre": "État de paiement des enseignants vacataires"}
COLUMNS = ["N°", "Nom", "Prénom", "Matricule", "N° CIN", "Grade (SI)", "Contrôle du grade", "Département d'attache",
           "Établissement", "Année", "Heures / semaine", "Semaines", "Total des heures", "Taux horaire", "Montant brut",
           "Banque", "RIB"]


# ------------------------------------------------------------------ réglages (taux par grade)
def norm_grade(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def settings(db):
    s = {**DEFAULTS, **(db.get_setting(KEY) or {})}
    s["taux"] = dict(s.get("taux") or {})
    return s


def grades_for_rates(db):
    """Grades à tarifer : ceux de la table des grades (libellé exact) + grades SI des vacataires absents de la table."""
    from . import referentials as RF
    table = [g["fr"] for g in RF.current(db, "grades")]
    known = {norm_grade(g) for g in table}
    extra = sorted({t["grade_si"].strip() for t in db.q("SELECT DISTINCT grade_si FROM teacher WHERE status='actif'")
                    if (t["grade_si"] or "").strip() and norm_grade(t["grade_si"]) not in known})
    return [{"grade": g, "in_table": True} for g in table] + [{"grade": g, "in_table": False} for g in extra]


def parse_amount(v):
    if v in (None, ""):
        return None
    s = str(v).replace("\u202f", "").replace("\xa0", "").replace(" ", "").replace(",", ".")
    try:
        x = float(s)
    except ValueError as e:
        raise ValueError(f"Montant invalide : « {v} ».") from e
    if x < 0 or x > 100000:
        raise ValueError(f"Taux horaire hors limites : « {v} ».")
    return round(x, 2)


def save_settings(db, body):
    from . import operations as OPS
    s = settings(db)
    if "taux" in body:
        rates = {}
        for g, v in (body.get("taux") or {}).items():
            x = parse_amount(v)
            if x is not None and str(g).strip():
                rates[str(g).strip()] = x
        s["taux"] = rates
    if "signatures" in body:
        sig = [str(x).strip()[:60] for x in (body.get("signatures") or []) if str(x).strip()][:4]
        s["signatures"] = sig or DEFAULTS["signatures"]
    if "titre" in body:
        s["titre"] = (str(body.get("titre") or "").strip() or DEFAULTS["titre"])[:120]
    with OPS.operation(db, "parametre", "Réglages du paiement (taux horaires, état)"):
        db.set_setting(KEY, s)
    return s


def rate_for(s, grade):
    g = norm_grade(grade)
    for k, v in s["taux"].items():
        if norm_grade(k) == g:
            return v
    return None


# ------------------------------------------------------------------ sélection
def hours(v):
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or ""))
    return float(m.group().replace(",", ".")) if m else None


def _si_value(db, row, field):
    from .export_custom import _mapping
    for h, f in _mapping(db).items():
        if f == field:
            v = (row.get("si") or {}).get(h)
            if v not in (None, ""):
                return str(v)
    return ""


def reasons(row, s):
    """Raisons pour lesquelles un dossier n'est pas (encore) payable ; liste vide = payable."""
    out = []
    b = row.get("badges") or []
    from .year_close import BADGE
    if BADGE in b:
        out.append("heures de la nouvelle autorisation à confirmer")
    elif "Validé puis modifié" in b:
        out.append("modifié après validation : à valider de nouveau")
    elif "Validé" not in b:
        out.append("dossier non validé")
    if not D._contrat_valide(row):
        out.append("contrat non signé et légalisé")
    if D._num(row.get("rib_score")) != 100:
        out.append("RIB non certain")
    if (row.get("_st") or {}).get("aut_verdict") != "ok":
        out.append("autorisation de l'année absente ou non valable")
    if hours(row.get("total_h")) is None:
        out.append("total des heures absent")
    if not (row.get("grade_si") or "").strip():       # profil créé sans grade (3.31) : rien à chercher dans les taux
        out.append("grade non renseigné")
    elif rate_for(s, row.get("grade_si")) is None:
        out.append(f"taux horaire du grade « {row['grade_si']} » non renseigné")
    return out


def build(db, filters=None):
    """→ {lines, excluded, totals, fingerprint, filters} pour les vacataires actifs du filtre global."""
    s = settings(db)
    f = {k: v for k, v in (filters or {}).items() if k in ("departement", "pole", "periode") and v}
    f.update(status="actif", segment="vacataires", with_si=True)
    rows = R.grid_rows(db, f)
    from . import coherence  # 3.24 (D-133) : contrôles entre TOUS les vacataires actifs
    every = (R.grid_rows(db, {"status": "actif", "segment": "vacataires", "with_si": True})
             if any(f.get(k) for k in ("departement", "pole", "periode")) else rows)
    for r in every:
        r["_cin_si"] = _si_value(db, r, "cin")
    blocked = coherence.blocking(db, every)
    lines, excluded = [], []
    for r in sorted(rows, key=lambda x: (str(x["departement"] or ""), str(x["nom"]), str(x["prenom"]))):
        why = reasons(r, s) + [f"anomalie à traiter : {x.lower()}" for x in blocked.get(r["id"], [])]
        if why:
            excluded.append({"id": r["id"], "nom": r["nom"], "prenom": r["prenom"], "departement": r["departement"],
                             "raisons": why})
            continue
        h, rate = hours(r["total_h"]), rate_for(s, r["grade_si"])
        lines.append({
            "id": r["id"], "nom": r["nom"], "prenom": r["prenom"], "matricule": _si_value(db, r, "matricule"),
            "cin": _si_value(db, r, "cin") or str(r.get("cin") or ""), "grade": r["grade_si"] or "",
            "grade_check": r.get("grade_check") or "", "departement": r["departement"] or "",
            "etab": r.get("etab") or "", "annee": r.get("annee") or "", "h_sem": r.get("h_sem") or "",
            "semaines": r.get("semaines") or "", "heures": h, "taux": rate, "montant": round(h * rate, 2),
            "banque": r.get("banque") or "", "rib": re.sub(r"\s+", "", str(r.get("rib") or ""))})
    for i, ln in enumerate(lines, 1):
        ln["n"] = i
    totals = {"n": len(lines), "heures": round(sum(x["heures"] for x in lines), 2),
              "montant": round(sum(x["montant"] for x in lines), 2), "exclus": len(excluded)}
    canon = json.dumps([[x["nom"], x["prenom"], x["cin"], x["rib"], x["heures"], x["taux"], x["montant"]] for x in lines]
                       + [[totals["n"], totals["heures"], totals["montant"]]], ensure_ascii=False, sort_keys=True)
    fp = hashlib.sha256(canon.encode("utf-8")).hexdigest().upper()
    return {"lines": lines, "excluded": excluded, "totals": totals, "devise": s["devise"],
            "fingerprint": "-".join(fp[i:i + 4] for i in range(0, 16, 4)), "filters": f, "settings": s}


def preview(db, filters=None):
    b = build(db, filters)
    why = {}
    for e in b["excluded"]:
        for r in e["raisons"]:
            key = "taux horaire non renseigné" if r.startswith("taux horaire") else r
            why[key] = why.get(key, 0) + 1
    missing = sorted({r.split("« ")[1].split(" »")[0] for e in b["excluded"] for r in e["raisons"]
                      if r.startswith("taux horaire")})
    return {"totals": b["totals"], "devise": b["devise"], "fingerprint": b["fingerprint"],
            "raisons": sorted(({"raison": k, "n": v} for k, v in why.items()), key=lambda x: -x["n"]),
            "grades_sans_taux": missing, "lines": [{k: x[k] for k in ("n", "nom", "prenom", "departement", "grade",
                                                                       "heures", "taux", "montant")}
                                                    for x in b["lines"][:200]],
            "excluded": b["excluded"][:500]}


# ------------------------------------------------------------------ formats
def money(x):
    """12345.5 → « 12 345,50 » (espace fine insécable des milliers, virgule décimale)."""
    s = f"{x:,.2f}"
    return s.replace(",", "\u202f").replace(".", ",")


def num(x):
    return (f"{x:.2f}".rstrip("0").rstrip(".")).replace(".", ",")


_U = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze", "treize",
      "quatorze", "quinze", "seize"]
_T = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _below100(n):
    if n <= 16:
        return _U[n]
    if n < 20:
        return "dix-" + _U[n - 10]
    t, u = divmod(n, 10)
    if t in (7, 9):                                     # soixante-dix…, quatre-vingt-dix…
        base = "soixante" if t == 7 else "quatre-vingt"
        rest = n - (60 if t == 7 else 80)
        if t == 7 and rest == 11:
            return "soixante et onze"
        return f"{base}-{_below100(rest)}"
    if t == 8:
        return "quatre-vingts" if u == 0 else "quatre-vingt-" + _U[u]
    if u == 0:
        return _T[t]
    if u == 1:
        return f"{_T[t]} et un"
    return f"{_T[t]}-{_U[u]}"


def _below1000(n, final=True):
    c, r = divmod(n, 100)
    parts = []
    if c:
        parts.append("cent" if c == 1 else _U[c] + (" cents" if r == 0 and final else " cent"))
    if r:
        w = _below100(r)
        if not final and w == "quatre-vingts":
            w = "quatre-vingt"
        parts.append(w)
    return " ".join(parts)


def in_words(n):
    """Entier en toutes lettres (orthographe traditionnelle) : 1980 → « mille neuf cent quatre-vingts »."""
    n = int(n)
    if n == 0:
        return "zéro"
    out = []
    for value, sing, plur in ((10 ** 9, "milliard", "milliards"), (10 ** 6, "million", "millions")):
        q, n = divmod(n, value)
        if q:
            out.append(f"{in_words(q)} {sing if q == 1 else plur}")
    q, n = divmod(n, 1000)
    if q:
        out.append("mille" if q == 1 else _below1000(q, final=False) + " mille")
    if n:
        out.append(_below1000(n))
    return " ".join(out)


def amount_in_words(x, devise="MAD"):
    unit = {"MAD": ("dirham", "dirhams", "centime", "centimes")}.get(devise, (devise, devise, "centime", "centimes"))
    ent = int(x)
    cts = int(round((x - ent) * 100))
    if cts == 100:
        ent, cts = ent + 1, 0
    s = f"{in_words(ent)} {unit[0] if ent <= 1 else unit[1]}"
    if cts:
        s += f" et {in_words(cts)} {unit[2] if cts == 1 else unit[3]}"
    return s[0].upper() + s[1:]


def short_mask(v):
    """Masquage pour l'état papier : « •••• 1234 » (4 derniers caractères, longueur non révélée)."""
    v = str(v or "")
    return v if len(v) <= 4 else "•••• " + v[-4:]


def to_xlsx(b, meta):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "État de paiement"
    hdr = PatternFill("solid", fgColor="1F4E79")
    ws.append(COLUMNS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = hdr
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for x in b["lines"]:
        ws.append([x["n"], x["nom"], x["prenom"], x["matricule"], x["cin"], x["grade"], x["grade_check"],
                   x["departement"], x["etab"], x["annee"], x["h_sem"], x["semaines"], x["heures"], x["taux"],
                   x["montant"], x["banque"], x["rib"]])
        for col in (5, 17):                              # CIN et RIB en texte : pas de notation scientifique
            ws.cell(ws.max_row, col).number_format = "@"
        for col in (14, 15):
            ws.cell(ws.max_row, col).number_format = "#,##0.00"
    t = b["totals"]
    ws.append([])
    ws.append(["", "TOTAL", f"{t['n']} enseignant(s)", "", "", "", "", "", "", "", "", "", t["heures"], "", t["montant"]])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    ws.cell(ws.max_row, 15).number_format = "#,##0.00"
    widths = [5, 18, 16, 12, 12, 26, 22, 26, 22, 10, 9, 9, 10, 10, 13, 18, 28]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{len(b['lines']) + 1}"

    ex = wb.create_sheet("À compléter")
    ex.append(["Nom", "Prénom", "Département d'attache", "Ce qui manque"])
    for c in ex[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = hdr
    for e in b["excluded"]:
        ex.append([e["nom"], e["prenom"], e["departement"], " ; ".join(e["raisons"])])
    for col, w in zip("ABCD", (20, 18, 28, 90), strict=True):
        ex.column_dimensions[col].width = w

    ctl = wb.create_sheet("Contrôle")
    for k, v in (("État n°", meta["numero"]), ("Édité le", meta["edite"]), ("Périmètre", meta["perimetre"]),
                 ("Enseignants", t["n"]), ("Total des heures", t["heures"]),
                 (f"Montant total ({b['devise']})", t["montant"]),
                 ("Montant en lettres", amount_in_words(t["montant"], b["devise"])),
                 ("Dossiers à compléter (non inclus)", t["exclus"]),
                 ("Empreinte (identique sur l'état PDF)", b["fingerprint"])):
        ctl.append([k, v])
        ctl.cell(ctl.max_row, 1).font = Font(bold=True)
    ctl.column_dimensions["A"].width = 38
    ctl.column_dimensions["B"].width = 80
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(db, b, meta):
    from . import relances as RL
    from .pdf import esc, html_to_pdf
    s, t, cur = b["settings"], b["totals"], b["devise"]
    head = "".join(f"<p>{esc(x)}</p>" for x in (RL.settings(db).get("entete") or "").splitlines() if x.strip())
    rows = "".join(
        f"<tr><td>{x['n']}</td><td>{esc(x['nom'])} {esc(x['prenom'])}</td><td>{esc(short_mask(x['cin']))}</td>"
        f"<td>{esc(x['grade'])}</td><td>{esc(x['departement'])}</td><td style='text-align:right'>{num(x['heures'])}</td>"
        f"<td style='text-align:right'>{money(x['taux'])}</td><td style='text-align:right'>{money(x['montant'])}</td>"
        f"<td>{esc(x['banque'])}</td><td>{esc(short_mask(x['rib']))}</td></tr>" for x in b["lines"])
    blank = "&nbsp;" * 70
    sig = "".join(f"<td style='vertical-align:top'><b>{esc(x)}</b><br/><span class='muted'>Nom, date et signature</span>"
                  f"<br/><br/><br/><br/><br/>{blank}</td>" for x in s["signatures"])
    note_exclus = (f" ; {t['exclus']} dossier(s) à compléter sont listés dans le fichier Excel (feuille « À compléter »)"
                   if t["exclus"] else "")
    html = (f"<div class='muted'>{head}</div><h1>{esc(s['titre'])}</h1>"
            f"<p>État n° <b>{esc(meta['numero'])}</b> – édité le {esc(meta['edite'])} – {esc(meta['perimetre'])}</p>"
            "<table style='font-size:7.5pt'><tr><th>N°</th><th>Nom et prénom</th><th>CIN</th><th>Grade</th>"
            f"<th>Département</th><th>Heures</th><th>Taux ({esc(cur)})</th><th>Montant ({esc(cur)})</th><th>Banque</th>"
            f"<th>RIB</th></tr>{rows}<tr><td></td><td><b>TOTAL – {t['n']} enseignant(s)</b></td><td></td><td></td><td></td>"
            f"<td style='text-align:right'><b>{num(t['heures'])}</b></td><td></td>"
            f"<td style='text-align:right'><b>{money(t['montant'])}</b></td><td></td><td></td></tr></table>"
            f"<p style='margin-top:8pt'>Arrêté le présent état à la somme de : <b>{esc(amount_in_words(t['montant'], cur))}"
            f"</b> ({money(t['montant'])} {esc(cur)}).</p>"
            f"<p class='muted'>Seuls les dossiers validés et prêts pour paiement figurent sur cet état"
            f"{note_exclus}. "
            "CIN et RIB masqués (complets dans le fichier Excel). "
            f"Empreinte commune à l'état et au fichier Excel : <b>{esc(b['fingerprint'])}</b>.</p>"
            f"<table style='margin-top:10pt'><tr>{sig}</tr></table>")
    return html_to_pdf(html, landscape=True)


def _perimetre(db, filters):
    parts = [f"{k} : {v}" for k, v in (("Département", filters.get("departement")), ("Pôle", filters.get("pole")),
                                       ("Période", filters.get("periode"))) if v]
    return "Vacataires actifs" + (" – " + ", ".join(parts) if parts else " – tous les départements")


def export(db, filters=None, fmt="xlsx"):
    """Produit le fichier, l'enregistre dans l'historique des états (n°, empreinte, totaux) et le journal d'audit."""
    from ..logs import audit
    if fmt not in ("xlsx", "pdf"):
        raise ValueError("Format inconnu.")
    b = build(db, filters)
    if not b["lines"]:
        raise ValueError("Aucun dossier validé et prêt pour paiement dans ce périmètre : voir la liste « À compléter ».")
    hist = db.get_setting(HISTORY) or []
    same = next((h for h in hist if h["empreinte"] == b["fingerprint"]), None)
    year = dt.date.today().year
    if same:                                        # même contenu : même numéro (Excel et PDF du même état)
        numero = same["numero"]
    else:
        k = 1 + sum(1 for h in hist if h["numero"].startswith(f"EP-{year}-"))
        numero = f"EP-{year}-{k:03d}"
        hist.append({"numero": numero, "at": now_iso(), "empreinte": b["fingerprint"], "n": b["totals"]["n"],
                     "heures": b["totals"]["heures"], "montant": b["totals"]["montant"],
                     "perimetre": _perimetre(db, b["filters"])})
        db.set_setting(HISTORY, hist[-200:])
    meta = {"numero": numero, "edite": dt.datetime.now().strftime("%d/%m/%Y à %H:%M"),
            "perimetre": _perimetre(db, b["filters"])}
    data = to_xlsx(b, meta) if fmt == "xlsx" else to_pdf(db, b, meta)
    audit(db, "export paiement", details={"etat": numero, "format": fmt, "enseignants": b["totals"]["n"],
                                          "montant": b["totals"]["montant"], "empreinte": b["fingerprint"]})
    return data, numero


def history(db):
    return list(reversed(db.get_setting(HISTORY) or []))
