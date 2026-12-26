"""Relance à la scolarité (3.37, D-155) : état numéroté des enseignants à qui il manque des pièces.

La scolarité relance elle-même les enseignants. L'application lui prépare un **état** (Excel ou PDF) : nom, département,
pièces à fournir, n° de relance ; jamais de CIN, de RIB ni de coordonnées. Chaque état est enregistré comme une relance
de chaque enseignant cité (table `relance`, canal « scolarite », n° de l'état et périmètre dans `comment`) : le suivi
existant (D-134) s'applique donc tel quel. Un nouvel état reprend tout ce qui manque encore, avec le rang de la demande.
Un état déjà transmis est reproduit à l'identique depuis ces lignes. Rien n'est envoyé par l'application.
"""
import datetime as dt
import io
import re
import zipfile

from ..db import loads
from . import relances as RL

COUNTER = "etats_scolarite_compteur"
NO_DEPT = "Département non précisé"
FORMATS = ("xlsx", "pdf")
PROJET = "PROJET"

# libellés à la troisième personne (l'état s'adresse à la scolarité, pas à l'enseignant) : (complet, court)
ITEMS = {
    "cin": ("CIN (recto et verso)", "CIN"),
    "cin_expiree": ("Nouvelle CIN (la carte reçue a expiré)", "CIN expirée"),
    "cv": ("CV à jour", "CV"),
    "diplome": ("Copie du diplôme", "Diplôme"),
    "contrat": ("Contrat de vacation signé et légalisé", "Contrat"),
    "contrat_legal": ("Contrat à refaire signer ou légaliser (reçu non conforme)", "Contrat non conforme"),
    "autorisation": ("Autorisation de l'administration d'origine, année {annee}", "Autorisation"),
    "attestation": ("Attestation de travail ou d'inscription à l'Ordre", "Attestation"),
    "rib": ("RIB", "RIB"),
    "rib_valide": ("RIB lisible et complet (reçu illisible ou invalide)", "RIB non conforme"),
}


def scope_label(db, filters):
    """Périmètre en clair : toute la base, ou les actifs de la période choisie."""
    from . import periods as P
    f = filters or {}
    pf = f.get("periode") or ""
    if pf == "courante":
        y = P.current_year(db)
        s = P.current_semester(db)
        out = f"Enseignants actifs sur la période en cours ({y}{' ' + s if s else ''})"
    elif pf.startswith("A:"):
        out = f"Enseignants actifs sur l'année {pf[2:]}"
    elif pf.startswith("S:"):
        _s, y, sem = pf.split(":", 2)
        out = f"Enseignants actifs sur la période {y} {sem}"
    else:
        out = "Tous les enseignants vacataires de la base"
    for k, lab in (("departement", "département"), ("pole", "pôle")):
        if f.get(k):
            out += f" – {lab} {f[k]}"
    return out


def select(db, filters, teacher_ids=None):
    """Ce que contiendra l'état : {rows: [à citer], non_lus, jamais_lus}. Un dossier qui a reçu des pièces pas encore
    lues n'est pas cité (elles sont peut-être celles qui manquent) ; il est compté à part, comme ceux jamais lus."""
    from .results import grid_rows
    f = {k: v for k, v in (filters or {}).items() if k in ("departement", "pole", "periode") and v}
    grid = grid_rows(db, dict(f, status="actif", segment="vacataires", with_si=False))
    want = set(teacher_ids) if teacher_ids else None
    todo = [x for x in RL.to_do(db, rows=grid) if x["items"] and (want is None or x["teacher_id"] in want)]
    return {"rows": [x for x in todo if not x["non_lu"]], "non_lus": sum(1 for x in todo if x["non_lu"]),
            "jamais_lus": 0 if want else sum(1 for r in grid if not r["traite_le"]), "filters": f}


def summary(db, filters, teacher_ids=None):
    s = select(db, filters, teacher_ids)
    return {"n": len(s["rows"]), "pieces": sum(len(x["items"]) for x in s["rows"]),
            "nouveaux": sum(1 for x in s["rows"] if not x["rang_scolarite"]),
            "deja": sum(1 for x in s["rows"] if x["rang_scolarite"]),
            "non_lus": s["non_lus"], "jamais_lus": s["jamais_lus"],
            "perimetre": _perimetre(db, s, teacher_ids)}


def _perimetre(db, s, teacher_ids):
    return scope_label(db, s["filters"]) + (f" (sélection de {len(s['rows'])})" if teacher_ids else "")


def _next_number(db, year):
    """« ES-2026-003 ». Le compteur avance hors du journal des opérations : le n° d'un état annulé n'est jamais repris
    (il a pu circuler)."""
    cnt = dict(db.get_setting(COUNTER) or {})
    pre = f"ES-{year}-"
    used = [int(m.group(1)) for r in db.q("SELECT DISTINCT comment FROM relance WHERE channel=?", (RL.SCOLARITE,))
            if (m := re.match(re.escape(pre) + r"(\d+)", r["comment"] or ""))]
    n = max([int(cnt.get(str(year), 0)), *used]) + 1
    cnt[str(year)] = n
    db.set_setting(COUNTER, cnt)
    return f"{pre}{n:03d}"


def create(db, filters, teacher_ids=None, today=None):
    """Enregistre un nouvel état (une relance « scolarité » par enseignant cité, annulable en une fois) → n°."""
    from . import operations as OPS
    from .periods import current_year
    today = today or dt.date.today()
    s = select(db, filters, teacher_ids)
    rows = s["rows"]
    if not rows:
        raise ValueError("Aucune pièce manquante à signaler dans ce périmètre.")
    num = _next_number(db, today.year)
    with OPS.operation(db, "relance", f"État {num} pour la scolarité : {len(rows)} enseignant(s)",
                       {"etat": num, "enseignants": len(rows)}):
        RL.record(db, [x["teacher_id"] for x in rows], {x["teacher_id"]: x["items"] for x in rows}, ["fr"],
                  RL.SCOLARITE, today, f"{num} | {current_year(db)} | {_perimetre(db, s, teacher_ids)}")
    return num


# ----------------------------------------------------------------------- lecture d'un état
def _ranks(db):
    """{relance scolarité: (rang dans le cycle, date de la première demande)}."""
    c0, vals = RL._bounds(db)
    rels = {}
    for r in db.q("SELECT * FROM relance WHERE channel=? ORDER BY created_at, id", (RL.SCOLARITE,)):
        rels.setdefault(r["teacher_id"], []).append(r)
    out = {}
    for tid, lst in rels.items():
        ranks, first = RL._cycles(lst, c0, vals.get(tid, []))[0], ""
        for r in lst:
            if ranks[r["id"]] == 1:
                first = RL._fr(r["created_at"])
            out[r["id"]] = (ranks[r["id"]], first)
    return out


def _line(t, items, rang, premiere):
    return {"nom": t["nom"] or "", "prenom": t["prenom"] or "", "departement": t["departement"] or NO_DEPT,
            "items": [c for c in RL.ITEM_ORDER if c in items], "rang": rang, "premiere": premiere}


def _sort(lines):
    return sorted(lines, key=lambda x: (x["departement"] == NO_DEPT, x["departement"].casefold(), x["nom"].casefold(),
                                        x["prenom"].casefold()))


def _meta(numero, annee, le, due, perimetre):
    return {"numero": numero, "annee": annee, "le": RL._fr(le), "due": RL._fr(due), "perimetre": perimetre}


def load(db, numero):
    """(entête, lignes) d'un état déjà enregistré."""
    rels = [r for r in db.q("SELECT * FROM relance WHERE channel=? ORDER BY id", (RL.SCOLARITE,))
            if RL.etat_ref(r)[0] == numero]
    if not rels:
        raise ValueError("État introuvable : il a peut-être été annulé dans le journal des opérations.")
    ranks = _ranks(db)
    by = {}
    for r in rels:                              # deux fiches réunies depuis : une seule ligne
        by.setdefault(r["teacher_id"], []).append(r)
    names = {t["id"]: t for t in db.q("SELECT id, nom, prenom, departement FROM teacher")}
    lines = []
    for tid, lst in by.items():
        items = {c for r in lst for c in loads(r["items_json"], [])}
        rang, premiere = min(ranks[r["id"]] for r in lst)
        lines.append(_line(names[tid], items, rang, premiere))
    _num, annee, per = RL.etat_ref(rels[0])
    return _meta(numero, annee, rels[0]["created_at"], rels[0]["due_date"], per), _sort(lines)


def draft(db, filters, teacher_ids=None, today=None):
    """(entête, lignes) d'un aperçu : même contenu, marqué « PROJET », rien n'est enregistré."""
    from .periods import current_year
    today = today or dt.date.today()
    s = select(db, filters, teacher_ids)
    if not s["rows"]:
        raise ValueError("Aucune pièce manquante à signaler dans ce périmètre.")
    fol = {x["teacher_id"]: x for x in s["rows"]}
    ranks, last = _ranks(db), {}
    for r in db.q("SELECT id, teacher_id FROM relance WHERE channel=? ORDER BY created_at, id", (RL.SCOLARITE,)):
        last[r["teacher_id"]] = ranks[r["id"]][1]
    t0 = today.strftime("%d/%m/%Y")
    lines = [_line(x, x["items"], x["rang_scolarite"] + 1, last.get(tid) if x["rang_scolarite"] else t0)
             for tid, x in fol.items()]
    due = today + dt.timedelta(days=int(RL.settings(db)["delai_scolarite"]))
    return (_meta(PROJET, current_year(db), today.isoformat(), due.isoformat(), _perimetre(db, s, teacher_ids)),
            _sort(lines))


def history(db):
    """États transmis, du plus récent au plus ancien, avec où en sont les réponses."""
    from .results import grid_rows
    rels = db.q("SELECT * FROM relance WHERE channel=? ORDER BY id", (RL.SCOLARITE,))
    if not rels:
        return []
    rows = {r["id"]: r for r in grid_rows(db, {"status": "tous", "segment": "tous", "with_si": False})}
    today = dt.date.today().isoformat()
    out = {}
    for r in rels:
        num, _annee, per = RL.etat_ref(r)
        e = out.setdefault(num, {"numero": num, "perimetre": per, "le": RL._fr(r["created_at"]),
                                 "due": RL._fr(r["due_date"]), "retard": today > r["due_date"], "n": 0, "pieces": 0,
                                 "complets": 0, "partiels": 0, "attente": 0, "restantes": 0})
        asked = loads(r["items_json"], [])
        row = rows.get(r["teacher_id"])
        valid = row and row["valide_le"] and RL._t(row["valide_le"]) > RL._t(r["created_at"])
        left = [] if row is None or valid else [c for c in asked if c in RL.items_of_row(row)]
        e["n"] += 1
        e["pieces"] += len(asked)
        e["restantes"] += len(left)
        e["complets" if not left else "partiels" if len(left) < len(asked) else "attente"] += 1
    return sorted(out.values(), key=lambda e: e["numero"], reverse=True)


# ----------------------------------------------------------------------- documents
def _label(code, annee):
    return ITEMS[code][0].format(annee=annee)


def labels(db):
    """Libellés à la troisième personne, pour la liste affichée quand la scolarité est le destinataire."""
    from .periods import current_year
    return {c: _label(c, current_year(db)) for c in ITEMS}


def _rank_text(x):
    return "1re demande" if x["rang"] < 2 else f"n° {x['rang']} (1re demande le {x['premiere']})"


def _synthese(lines):
    n = {}
    for x in lines:
        for c in x["items"]:
            n[c] = n.get(c, 0) + 1
    return [(c, n[c]) for c in RL.ITEM_ORDER if c in n]


def to_xlsx(db, meta, lines, org):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    s = RL.settings(db)
    wb = Workbook()
    ws = wb.active
    ws.title = "État"
    hdr, bold = PatternFill("solid", fgColor="1F4E79"), Font(bold=True)
    wrap = Alignment(vertical="top", wrap_text=True)
    side = Side(style="thin", color="B9C2CD")
    border = Border(left=side, right=side, top=side, bottom=side)

    def put(ws, r, c, v):
        cell = ws.cell(r, c, v)
        if isinstance(v, str):
            cell.data_type = "s"                 # un texte commençant par « = » n'est pas une formule
        return cell
    top = [x.strip() for x in (s["entete"] or "").splitlines() if x.strip()]
    top += [f"État des pièces manquantes n° {meta['numero']}", f"À l'attention de : {s['scolarite_nom']}",
            f"Établi le {meta['le']} – réponse attendue au plus tard le {meta['due']}",
            f"Périmètre : {meta['perimetre']} – {len(lines)} enseignant(s)"]
    for i, x in enumerate(top, 1):
        put(ws, i, 1, x).font = Font(bold=x.startswith("État des pièces"), size=14 if x.startswith("État des") else 11)
    r = len(top) + 2
    cols = ["N°", "Nom", "Prénom", "Département", "Pièces à fournir", "Nombre", "Relance", "Observations de la scolarité"]
    if org != "alpha":
        cols = ["N°", "Département", "Nom", "Prénom", *cols[4:]]
    for j, c in enumerate(cols, 1):
        cell = put(ws, r, j, c)
        cell.font, cell.fill, cell.border = Font(bold=True, color="FFFFFF"), hdr, border
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    start = r
    for i, x in enumerate(lines, 1):
        r += 1
        who = [x["nom"], x["prenom"], x["departement"]] if org == "alpha" else [x["departement"], x["nom"], x["prenom"]]
        vals = [i, *who, "\n".join("• " + _label(c, meta["annee"]) for c in x["items"]), len(x["items"]), _rank_text(x), ""]
        for j, v in enumerate(vals, 1):
            cell = put(ws, r, j, v)
            cell.alignment, cell.border = wrap, border
        ws.row_dimensions[r].height = 15 * max(1, len(x["items"]), 2 if x["rang"] > 1 else 1)
    widths = [6, 20, 18, 28, 62, 9, 26, 34] if org == "alpha" else [6, 28, 20, 18, 62, 9, 26, 34]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = ws.cell(start + 1, 1)
    ws.auto_filter.ref = f"A{start}:{get_column_letter(len(cols))}{r}"
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToHeight = "landscape", 9, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{start}:{start}"
    sy = wb.create_sheet("Synthèse")
    pieces = _synthese(lines)
    deps = list(dict.fromkeys(x["departement"] for x in _sort(lines)))
    head = ["Département", "Enseignants", *(ITEMS[c][1] for c, _n in pieces)]
    body = [[d, sum(1 for x in lines if x["departement"] == d),
             *(sum(1 for x in lines if x["departement"] == d and c in x["items"]) for c, _n in pieces)] for d in deps]
    for i, row in enumerate([head, *body, ["TOTAL", len(lines), *(n for _c, n in pieces)]], 1):
        for j, v in enumerate(row, 1):
            cell = put(sy, i, j, v)
            cell.border = border
            if i == 1:
                cell.font, cell.fill, cell.alignment = Font(bold=True, color="FFFFFF"), hdr, wrap
            elif row[0] == "TOTAL":
                cell.font = bold
    for j in range(1, len(head) + 1):
        sy.column_dimensions[get_column_letter(j)].width = 32 if j == 1 else 14
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(db, meta, lines, org):
    from .pdf import esc, html_to_pdf
    s = RL.settings(db)
    head = "".join(f"<p><b>{esc(x)}</b></p>" for x in (s["entete"] or "").splitlines() if x.strip())
    place = f"{s['ville']}, le {meta['le']}" if s["ville"] else meta["le"]

    def table(rows, dept):
        th = "<th>N°</th><th>Nom et prénom</th>" + ("<th>Département</th>" if dept else "") + \
            "<th>Pièces à fournir</th><th>Relance</th>"
        trs = "".join(
            f"<tr><td>{i}</td><td><b>{esc(x['nom'])}</b> {esc(x['prenom'])}</td>"
            + (f"<td>{esc(x['departement'])}</td>" if dept else "")
            + "<td>" + "<br/>".join("• " + esc(_label(c, meta["annee"])) for c in x["items"])
            + f"</td><td>{esc(_rank_text(x))}</td></tr>" for i, x in rows)
        return f"<table><tr>{th}</tr>{trs}</table>"
    num = list(enumerate(lines, 1))
    if org == "alpha":
        body = table(num, True)
    else:
        body = ""
        for d in dict.fromkeys(x["departement"] for x in lines):
            part = [(i, x) for i, x in num if x["departement"] == d]
            body += f"<h2>{esc(d)} ({len(part)})</h2>" + table(part, False)
    syn = " ; ".join(f"{esc(ITEMS[c][1])} : <b>{n}</b>" for c, n in _synthese(lines))
    html = (f"<div class='muted'>{head}</div><p style='text-align:right'>{esc(place)}</p>"
            f"<h1>État des pièces manquantes n° {esc(meta['numero'])}</h1>"
            f"<p>À l'attention de : <b>{esc(s['scolarite_nom'])}</b></p>"
            f"<p class='muted'>Périmètre : {esc(meta['perimetre'])} – {len(lines)} enseignant(s).</p>"
            "<p style='margin-top:6pt'>Dans le cadre du contrôle des dossiers des professeurs vacataires pour l'année "
            f"universitaire {esc(meta['annee'])}, les pièces ci-dessous manquent encore ou ne sont pas conformes. Nous vous "
            "prions de bien vouloir relancer les enseignants concernés et de nous transmettre les pièces au plus tard le "
            f"<b>{esc(meta['due'])}</b>.</p><p style='margin-bottom:6pt'>{syn}</p>{body}"
            f"<p style='margin-top:14pt'>Nous vous remercions de votre collaboration.</p>"
            f"<p style='margin-top:14pt'><b>{esc(s['signataire'])}</b></p>")
    return html_to_pdf(html, landscape=False)


def _safe(name):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", name).strip(" .")[:80] or "Departement"


def build_file(db, meta, lines, fmt="xlsx", org=None):
    """(données, nom du fichier). « fichiers » : un fichier par département, dans un ZIP."""
    if fmt not in FORMATS:
        raise ValueError("Format attendu : Excel ou PDF.")
    org = org or RL.settings(db)["organisation"]
    if org not in RL.ORGANISATIONS:
        raise ValueError("Organisation de l'état inconnue.")
    make = to_xlsx if fmt == "xlsx" else to_pdf
    base = f"Etat_pieces_manquantes_{meta['numero']}"
    if org == "alpha":
        lines = sorted(lines, key=lambda x: (x["nom"].casefold(), x["prenom"].casefold()))
    deps = list(dict.fromkeys(x["departement"] for x in lines))
    if org != "fichiers":
        return make(db, meta, lines, org), f"{base}.{fmt}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i, d in enumerate(deps, 1):
            part = [x for x in lines if x["departement"] == d]
            z.writestr(f"{base}/{i:02d} - {_safe(d)}.{fmt}", make(db, meta, part, org))
    return buf.getvalue(), f"{base}_par_departement_{fmt}.zip"


def mail(db, numero):
    """Courriel d'accompagnement : aucune donnée personnelle dans le texte, l'état est à joindre."""
    meta, lines = load(db, numero)
    s = RL.settings(db)
    body = (f"Bonjour,\n\nVeuillez trouver ci-joint l'état n° {numero} des pièces manquantes dans les dossiers des "
            f"professeurs vacataires pour l'année universitaire {meta['annee']}.\n\n"
            f"Il concerne {len(lines)} enseignant(s) et {sum(len(x['items']) for x in lines)} pièce(s) à fournir.\n\n"
            "Nous vous prions de bien vouloir relancer les enseignants concernés et de nous transmettre les pièces au plus "
            f"tard le {meta['due']}.\n\nEn vous remerciant de votre collaboration,\n{s['signataire']}")
    return {"to": s["scolarite_email"], "subject": f"État n° {numero} – pièces manquantes des dossiers de vacation",
            "body": body}
