"""Mise à jour du fichier Excel de contrôle (même fichier, sauvegarde avant chaque mise à jour)."""
import datetime as dt
import glob
import os
import shutil

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
import re

from openpyxl.utils import column_index_from_string, get_column_letter

from . import config as C

ORANGE = PatternFill("solid", fgColor="FFC000")      # valeur douteuse / à saisir
JAUNE = PatternFill("solid", fgColor="FFF2CC")       # ligne sous le seuil de fiabilité
BLEU = PatternFill("solid", fgColor="DDEBF7")        # ligne validée (U) mise à jour
VIDE = PatternFill(fill_type=None)
ROUGE = PatternFill("solid", fgColor="FFC7CE")       # grade non conforme
VERT = PatternFill("solid", fgColor="C6EFCE")        # grade conforme
ROUGE_TXT = Font(color="C00000", bold=True)

DETAIL_SHEET = "Détail fichiers"
LEGEND_SHEET = "Légende"


def _ours(fill):
    try:
        return (fill.fgColor.rgb or "")[-6:] in ("FFC000", "FFF2CC", "DDEBF7", "FFC7CE", "C6EFCE")
    except Exception:
        return False


class ExcelLocked(Exception):
    pass


def _norm_header(v):
    import unicodedata
    t = unicodedata.normalize("NFD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", t).strip()


def resolve_columns(ws, create=False):
    """Retrouve chaque colonne par son titre (ligne des titres). Avec create=True, ajoute à la fin les
    colonnes manquantes. La colonne « Département » est repérée mais jamais modifiée."""
    col, used = {}, set()
    headers = [(c.column_letter, _norm_header(c.value)) for c in ws[C.HEADER_ROW] if c.value not in (None, "")]
    for key, pat in C.HEADER_RULES:
        for letter, h in headers:
            if letter not in used and re.search(pat, h):
                col[key] = letter
                used.add(letter)
                break
    missing_req = [k for k in ("nom", "prenom", "grade") if k not in col]
    if missing_req:
        raise ValueError("Colonnes introuvables dans la ligne des titres (ligne %d) : %s. "
                         "Vérifiez les titres « Nom », « Prenom », « Grade »." % (C.HEADER_ROW, ", ".join(missing_req)))
    if create:
        last = max([column_index_from_string(l) for l, _ in headers] + [1])
        for key in ["note", "grade_check"] + [k for k in C.OUTPUT_KEYS if k not in ("rib", "rib_score", "banque")] + \
                ["rib", "rib_score", "banque"]:
            if key not in col:
                last += 1
                letter = get_column_letter(last)
                ws[f"{letter}{C.HEADER_ROW}"] = C.NEW_HEADERS.get(key, C.LABELS.get(key, key).upper())
                ws[f"{letter}{C.HEADER_ROW}"].font = Font(bold=True)
                col[key] = letter
    return col


def read_teachers(path):
    wb = load_workbook(path)
    ws = wb.worksheets[0]
    col = resolve_columns(ws)
    rows = []
    for r in range(C.FIRST_DATA_ROW, ws.max_row + 1):
        nom = ws[f"{col['nom']}{r}"].value
        pre = ws[f"{col['prenom']}{r}"].value
        grade = ws[f"{col['grade']}{r}"].value
        if (nom and str(nom).strip()) or (pre and str(pre).strip()):
            rows.append((r, str(nom or "").strip(), str(pre or "").strip(), str(grade or "").strip()))
    return rows


def backup(path, keep=C.KEEP_BACKUPS):
    folder, base = os.path.split(path)
    stem, ext = os.path.splitext(base)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%Hh%M%S")
    bdir = os.path.join(folder, "Sauvegardes")
    os.makedirs(bdir, exist_ok=True)
    dst = os.path.join(bdir, f"{stem}_sauvegarde_{stamp}{ext}")
    k = 2
    while os.path.exists(dst):                       # deux mises à jour dans la même seconde
        dst = os.path.join(bdir, f"{stem}_sauvegarde_{stamp}_{k}{ext}")
        k += 1
    with open(path, "rb") as src, open(dst, "wb") as out:      # copie simple (compatible partout)
        shutil.copyfileobj(src, out, 1024 * 1024)
    olds = sorted(glob.glob(os.path.join(bdir, f"{stem}_sauvegarde_*{ext}")))
    for o in olds[:-keep]:
        try:
            os.remove(o)
        except OSError:
            pass
    return dst


def _fmt(v):
    if isinstance(v, dt.datetime):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, dt.date):
        return v.strftime("%d/%m/%Y")
    if v is None:
        return ""
    return str(v).strip()


def write_results(path, results, details, unassigned, today=None):
    """results : {ligne: dict(vals, doubtful, notes)}. Renvoie la liste des enseignants validés modifiés."""
    today = today or dt.date.today()
    # vérifie que le fichier n'est pas ouvert dans Excel
    try:
        with open(path, "a+b"):
            pass
    except PermissionError:
        raise ExcelLocked("Le fichier Excel est ouvert. Fermez-le puis relancez.")
    lock = os.path.join(os.path.dirname(path), "~$" + os.path.basename(path))
    if os.path.exists(lock):
        raise ExcelLocked("Le fichier Excel est ouvert dans Excel. Fermez-le puis relancez.")

    bpath = backup(path)
    wb = load_workbook(path)
    ws = wb.worksheets[0]
    COL = resolve_columns(ws, create=True)
    for k, w in (("grade_check", 44), ("rib", 30), ("rib_score", 11), ("banque", 30)):
        cd = ws.column_dimensions[COL[k]]
        if not cd.width or cd.width < 10:
            cd.width = w
    # colonnes coloriées avec la ligne (jamais la note de l'utilisateur ni le département)
    row_cols = [COL[k] for k in ["nom", "prenom", "grade"] + C.OUTPUT_KEYS if k in COL]
    validated_changed = []

    for row, res in results.items():
        vals, doubtful, notes = res["vals"], res["doubtful"], list(res["notes"])
        note_u = ws[f"{COL['note']}{row}"].value
        protected = note_u not in (None, "")
        changes = []
        if protected:
            for k in C.OUTPUT_KEYS:
                if k in ("obs", "score", "rib_score"):
                    continue
                old = _fmt(ws[f"{COL[k]}{row}"].value)
                new = _fmt(vals.get(k))
                if old != new:
                    changes.append(f"{C.LABELS[k]} ({old or 'vide'} → {new or 'vide'})")
            if changes:
                nom = ws[f"{COL['nom']}{row}"].value or ""
                pre = ws[f"{COL['prenom']}{row}"].value or ""
                validated_changed.append(f"{nom} {pre}".strip())
                notes.insert(0, f"MIS À JOUR le {today.strftime('%d/%m/%Y')} : " + " ; ".join(changes))
            else:
                # rien n'a changé : on garde la ligne telle quelle (y compris S et T)
                continue
        vals = dict(vals)
        vals["obs"] = " | ".join(notes)
        for k in C.OUTPUT_KEYS:
            cell = ws[f"{COL[k]}{row}"]
            v = vals.get(k)
            if k == "date" and isinstance(v, dt.date):
                cell.value = v
                cell.number_format = "DD/MM/YYYY"
            elif k in ("score", "rib_score"):
                cell.value = (v or 0) / 100
                cell.number_format = "0%"
            elif k == "rib":
                cell.value = v
                cell.number_format = "@"                  # texte : les 24 chiffres sont gardés tels quels
            else:
                cell.value = v if v not in (None,) else None
            cell.fill = VIDE
            cell.font = Font()
            cell.alignment = Alignment(wrap_text=k in ("diplomes", "obs"), vertical="top")
        # couleurs
        low = (vals.get("score") or 0) < C.SCORE_THRESHOLD
        row_fill = BLEU if (protected and changes) else (JAUNE if low else None)
        for letter in row_cols:
            c = ws[f"{letter}{row}"]
            if row_fill is not None:
                c.fill = row_fill
            elif _ours(c.fill):
                c.fill = VIDE
        for k in doubtful:
            ws[f"{COL[k]}{row}"].fill = ORANGE
        etat = vals.get("_grade_etat")
        if etat:
            gcell, vcell = ws[f"{COL['grade']}{row}"], ws[f"{COL['grade_check']}{row}"]
            vcell.fill = {"OK": VERT, "KO": ROUGE, "NJ": ORANGE}[etat]
            vcell.alignment = Alignment(wrap_text=True, vertical="top")
            if etat == "KO":
                gcell.fill = ROUGE
            elif etat == "NJ":
                gcell.fill = ORANGE
        for k in ("contrat", "cv", "diplome_ok", "piece_i", "attest_m", "cin"):
            if vals.get(k) == "Non":
                ws[f"{COL[k]}{row}"].font = ROUGE_TXT
        if vals.get("_contrat_etat") == "KO":
            ws[f"{COL['contrat']}{row}"].fill = ROUGE
            ws[f"{COL['contrat']}{row}"].font = ROUGE_TXT
        elif vals.get("_contrat_etat") == "OK":
            ws[f"{COL['contrat']}{row}"].fill = VERT
        rs = vals.get("rib_score")
        if rs is not None:
            fill = VERT if rs >= 100 else (ORANGE if rs > 0 else ROUGE)
            for k in ("rib", "rib_score"):
                ws[f"{COL[k]}{row}"].fill = fill
        be = vals.get("_banque_etat")
        if be:
            ws[f"{COL['banque']}{row}"].fill = VERT if be == "OK" else ORANGE

    # largeur de colonnes raisonnable (si non définie)
    for k, w in (("diplomes", 60), ("obs", 70), ("grade", 32), ("etab", 34), ("specialite", 24)):
        cd = ws.column_dimensions[COL[k]]
        if not cd.width or cd.width < 12:
            cd.width = w

    _write_detail(wb, details, unassigned)
    _write_legend(wb, bpath)
    wb.save(path)
    return validated_changed, bpath


def _write_detail(wb, details, unassigned):
    if DETAIL_SHEET in wb.sheetnames:
        del wb[DETAIL_SHEET]
    ws = wb.create_sheet(DETAIL_SHEET)
    ws.append(["Nom", "Prénom", "Fichier", "Page", "Pièce détectée", "Méthode de lecture", "Qualité de lecture (%)"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for (nom, pre), rows in details.items():
        if not rows:
            ws.append([nom, pre, "(aucun fichier trouvé)", "", "", "", ""])
        for r in rows:
            ws.append([nom, pre] + list(r))
    for f in unassigned:
        ws.append(["(non attribué)", "", f, "", "", "", ""])
    for col, w in zip("ABCDEFG", (18, 18, 60, 6, 26, 16, 12)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def _write_legend(wb, bpath):
    if LEGEND_SHEET in wb.sheetnames:
        del wb[LEGEND_SHEET]
    ws = wb.create_sheet(LEGEND_SHEET)
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 95
    lines = [
        ("Couleur / colonne", "Signification"),
        ("Orange", "Valeur douteuse (lecture incertaine) ou à saisir à la main : à vérifier sur la pièce."),
        ("Jaune", f"Score de fiabilité inférieur à {C.SCORE_THRESHOLD} % : ligne à contrôler."),
        ("Bleu", "Ligne marquée dans la colonne NOTE / VALIDATION et dont des données ont changé : voir OBSERVATIONS."),
        ("Rouge (texte)", "Pièce absente (Non)."),
        ("Grade", "Grade issu du SI : jamais modifié. Rouge = non conforme aux pièces ; orange = non justifié."),
        ("Contrôle grade", "Contrôle du grade : Conforme (vert) / Non conforme → grade proposé selon la table (rouge) / "
                      "Non justifié par les pièces (orange). Explication dans OBSERVATIONS. Priorité : rang universitaire, "
                      "puis employeur public de santé, puis diplôme le plus élevé. Si la profession n'est pas écrite, elle "
                      "est déduite de la spécialité (ex. Cardiologie → médecin), sinon de la faculté ; « non-médecin » "
                      "seulement si une discipline hors santé est prouvée."),
        ("Contrat", "Contrat valide = signé par le vacataire ET signature légalisée. « Oui – signé et légalisé » (vert) ; "
                      "« Non signé par le vacataire » ou « Signé – NON légalisé » (rouge : contrat non valide) ; "
                      "« … à vérifier » (orange : signature ou cachet peu lisible) ; « Non » = aucun contrat. "
                      "Détail page par page dans l'onglet « Détail fichiers »."),
        ("N° CIN", "N° CIN seulement s'il est certain (chiffres de contrôle ou même n° sur 2 pages) ; sinon « Oui » "
                      "(la carte est présente) ou « Non »."),
        ("Score de fiabilité", "Score = moyenne des champs : 100 % confirmé (chiffre de contrôle, texte natif ou 2 pièces "
                      "concordantes), 70 % lu une fois, 30 % douteux, 0 % absent."),
        ("RIB / SCORE RIB", "RIB de 24 chiffres relevé sur les pièces. 100 % (vert) = clé RIB exacte ET même RIB lu "
                            "deux fois de façon indépendante (RIB + IBAN, deux lectures OCR, deux pièces, ou PDF "
                            "numérique) ; 70 % (orange) = clé exacte mais une seule lecture ou un chiffre corrigé : "
                            "à vérifier ; 0 % (rouge) = RIB illisible, clé fausse ou RIB absent."),
        ("Banque", "Banque du RIB, déduite du code banque (3 premiers chiffres, liste Bank Al-Maghrib) et recoupée avec "
                   "le nom de banque écrit sur la pièce. Vert = certain ; orange = à vérifier (RIB non certain, code "
                   "inconnu ou nom différent sur la pièce)."),
        ("Département", "Colonne libre pour vos analyses : jamais modifiée. Les colonnes sont retrouvées par leur "
                        "titre : vous pouvez en ajouter ou les déplacer."),
        ("Note / validation", "Vos notes : jamais modifiées. Une ligne marquée est quand même mise à jour, et le changement "
                      "est signalé (bleu + OBSERVATIONS)."),
        ("Détail fichiers", "Liste de toutes les pages lues pour chaque enseignant et la pièce reconnue."),
        ("Dernière sauvegarde", bpath),
        ("Mise à jour", dt.datetime.now().strftime("%d/%m/%Y %H:%M")),
    ]
    for a, b in lines:
        ws.append([a, b])
    ws["A1"].font = Font(bold=True)
    ws["B1"].font = Font(bold=True)
    for cell, fill in (("A2", ORANGE), ("A3", JAUNE), ("A4", BLEU)):
        ws[cell].fill = fill
    ws["A5"].font = ROUGE_TXT
    for r in ws.iter_rows(min_row=2):
        r[1].alignment = Alignment(wrap_text=True, vertical="top")
