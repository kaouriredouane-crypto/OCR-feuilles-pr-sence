"""Tableau de bord (MASTER_PROMPT § 7.1) : indicateurs cliquables, graphiques, évolution, priorités.

Tous les calculs partent des lignes de la grille (valeurs affichées, corrections comprises) avec le filtre global ;
chaque indicateur a un prédicat réutilisé par la grille (paramètre « kpi ») : cliquer un indicateur ouvre la liste
exacte des enseignants comptés.
"""
import re
from collections import Counter

from ..db import now_iso
from . import results as R

# indicateur : (libellé, groupe, prédicat(ligne, contexte))
KPIS = {
    "actifs": ("Enseignants", "Population", lambda r, c: True),
    "nouveaux": ("Nouveaux (dernier import)", "Population", lambda r, c: "Nouveau" in r["badges"]),
    "modifies": ("Modifiés SI (dernier import)", "Population", lambda r, c: "Modifié SI" in r["badges"]),
    "periode": ("Actifs période en cours", "Population", lambda r, c: "Actif période en cours" in r["badges"]),
    "non_traites": ("Pas encore traités", "Dossiers", lambda r, c: not r["traite_le"]),
    "complets": ("Dossiers complets", "Dossiers", lambda r, c: bool(r["traite_le"]) and not _missing(r)),
    "incomplets": ("Dossiers incomplets", "Dossiers", lambda r, c: bool(r["traite_le"]) and bool(_missing(r))),
    "valides": ("Dossiers validés", "Dossiers", lambda r, c: any(b.startswith("Validé") for b in r["badges"])),
    "valide_modifie": ("Validés puis modifiés", "Dossiers", lambda r, c: "Validé puis modifié" in r["badges"]),
    "contrat_ok": ("Contrats valides", "Contrats", lambda r, c: r["_st"].get("contrat") == "ok"),
    "contrat_non_signe": ("Non signés", "Contrats", lambda r, c: str(r["contrat"]).startswith("Non signé")),
    "contrat_non_legalise": ("Non légalisés", "Contrats", lambda r, c: "NON légalisé" in str(r["contrat"])),
    "contrat_av": ("Contrats à vérifier", "Contrats", lambda r, c: r["_st"].get("contrat") == "av"),
    "contrat_absent": ("Sans contrat", "Contrats", lambda r, c: bool(r["traite_le"]) and r["contrat"] == "Non"),
    "grade_ok": ("Grades conformes", "Grades", lambda r, c: r["_st"].get("grade_check") in ("ok", "corrige")
                 and "Non" not in str(r["grade_check"])),
    "grade_ko": ("Grades non conformes", "Grades", lambda r, c: str(r["grade_check"]).startswith("Non conforme")),
    "grade_nj": ("Grades non justifiés", "Grades", lambda r, c: str(r["grade_check"]).startswith("Non justifié")),
    "rib_100": ("RIB certains (100 %)", "RIB", lambda r, c: _num(r["rib_score"]) == 100),
    "rib_70": ("RIB à vérifier (70 %)", "RIB", lambda r, c: 0 < _num(r["rib_score"]) < 100),
    "rib_0": ("RIB absents ou illisibles", "RIB", lambda r, c: bool(r["traite_le"]) and _num(r["rib_score"]) == 0),
    "ecart_si": ("Écarts SI ↔ pièces", "Contrôles", lambda r, c: r["id"] in c["ecart"]),
    "aut_ok": ("Autorisation de l'année présente", "Contrôles", lambda r, c: r["_st"].get("aut_verdict") == "ok"),
    "aut_ko": ("Sans autorisation de l'année", "Contrôles", lambda r, c: r["_st"].get("aut_verdict") in ("ko", "av")),
    "bloquants": ("Avec anomalie bloquante", "Contrôles", lambda r, c: r["id"] in c["bloquant"]),
}
PRIORITY_CHOICES = ["non_traites", "incomplets", "valide_modifie", "contrat_non_signe", "contrat_non_legalise", "contrat_av",
                    "contrat_absent", "grade_ko", "grade_nj", "rib_70", "rib_0", "ecart_si", "aut_ko", "bloquants"]
PRIORITY_DEFAULT = ["contrat_non_signe", "contrat_non_legalise", "grade_ko", "rib_0", "non_traites", "aut_ko", "ecart_si"]


def _num(v):
    try:
        return int(str(v).split()[0])
    except (ValueError, IndexError):
        return -1


def _missing(r):
    m = re.search(r"Pièces manquantes : ([^|]+)", r.get("obs") or "")
    if m:
        return [x.strip() for x in m.group(1).split(",") if x.strip()]
    return ["Aucun fichier"] if "AUCUN FICHIER" in (r.get("obs") or "") else []


def context(db):
    ecart, bloq = set(), set()
    for a in db.q("SELECT teacher_id, type, severity FROM anomaly WHERE state='ouverte'"):
        if a["type"] == "ecart_si":
            ecart.add(a["teacher_id"])
        if a["severity"] == "bloquant":
            bloq.add(a["teacher_id"])
    return {"ecart": ecart, "bloquant": bloq}


def filter_rows(db, rows, kpi):
    if kpi not in KPIS:
        raise ValueError("Indicateur inconnu.")
    c = context(db)
    return [r for r in rows if KPIS[kpi][2](r, c)]


def compute(db, filters):
    rows = R.grid_rows(db, dict(filters, with_si=False))
    c = context(db)
    kpis = {}
    for k, (label, group, pred) in KPIS.items():
        kpis[k] = {"label": label, "group": group, "value": sum(1 for r in rows if pred(r, c))}
    traites = [r for r in rows if r["traite_le"]]
    n = len(rows)
    kpis["complets"]["pct"] = round(100 * kpis["complets"]["value"] / len(traites)) if traites else 0
    kpis["valides"]["pct"] = round(100 * kpis["valides"]["value"] / n) if n else 0
    last = db.one("SELECT n_exited FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    kpis["sortis"] = {"label": "Sortis (dernier import)", "group": "Population", "value": last["n_exited"] if last else 0}
    # graphiques
    miss = Counter(p for r in traites for p in _missing(r))
    sect = Counter((r["secteur"] or "Non déterminé") for r in traites)
    dep = {}
    for r in traites:
        dep.setdefault(r["departement"] or "(sans département)", []).append(_num(r["score"]))
    dep_avg = sorted(((d, round(sum(v) / len(v))) for d, v in dep.items() if v), key=lambda x: -x[1])[:20]
    val = {"Validés": kpis["valides"]["value"], "Traités à valider": len(traites) - kpis["valides"]["value"],
           "Pas encore traités": kpis["non_traites"]["value"]}
    snaps = db.q("SELECT * FROM dashboard_snapshot ORDER BY id DESC LIMIT 24")[::-1]
    # priorités
    crit = db.get_setting("priority_criteria") or PRIORITY_DEFAULT
    prio = []
    for r in rows:
        hits = [KPIS[k][0] for k in crit if k in KPIS and KPIS[k][2](r, c)]
        if hits:
            prio.append({"id": r["id"], "nom": r["nom"], "prenom": r["prenom"], "departement": r["departement"],
                         "raisons": hits, "n": len(hits)})
    prio.sort(key=lambda x: (-x["n"], x["nom"] or ""))
    return {
        "kpis": kpis, "total": n,
        "charts": {
            "pieces_manquantes": miss.most_common(10),
            "secteur": sorted(sect.items(), key=lambda x: -x[1]),
            "score_departement": dep_avg,
            "validation": list(val.items()),
            "evolution": [{"at": s["at"], "event": s["event"], "actifs": s["actifs"], "nouveaux": s["nouveaux"],
                           "sortis": s["sortis"], "valides": s["valides"],
                           "complets_pct": round(100 * s["complets"] / s["traites"]) if s["traites"] else 0} for s in snaps],
        },
        "priorites": prio[:50], "n_priorites": len(prio),
        "criteres": [{"key": k, "label": KPIS[k][0], "on": k in crit} for k in PRIORITY_CHOICES],
    }


def snapshot(db, event):
    """Instantané pour la courbe « évolution import après import » (périmètre : vacataires actifs, sans filtre)."""
    d = compute(db, {"status": "actif", "segment": "vacataires"})
    k = d["kpis"]
    traites = d["total"] - k["non_traites"]["value"]
    with db.tx() as c:
        c.execute("INSERT INTO dashboard_snapshot(at, event, actifs, nouveaux, sortis, traites, complets, valides) "
                  "VALUES (?,?,?,?,?,?,?,?)", (now_iso(), event, d["total"], k["nouveaux"]["value"], k["sortis"]["value"],
                                               traites, k["complets"]["value"], k["valides"]["value"]))


def pdf(db, filters, charts, filter_label=""):
    """PDF du tableau de bord : indicateurs, graphiques (images envoyées par le navigateur), priorités."""
    import base64
    import datetime as dt

    from .pdf import esc, html_to_pdf
    d = compute(db, filters)
    groups = {}
    for v in d["kpis"].values():
        groups.setdefault(v["group"], []).append(v)
    parts = [f"<h1>Tableau de bord – contrôle des dossiers vacataires</h1><p class='muted'>Édité le "
             f"{dt.datetime.now().strftime('%d/%m/%Y à %H:%M')} – {esc(filter_label or 'tous les vacataires actifs')}</p>"]
    for g, items in groups.items():
        cells = "".join(f"<td><b>{i['value']}</b>{' (' + str(i['pct']) + ' %)' if 'pct' in i else ''}</td>" for i in items)
        parts.append(f"<h2>{esc(g)}</h2><table><tr>" + "".join(f"<th>{esc(i['label'])}</th>" for i in items) +
                     f"</tr><tr>{cells}</tr></table>")
    images = {}
    if charts:
        parts.append("<h2>Graphiques</h2><table>")
        row = []
        for i, ch in enumerate(charts[:8]):
            name = f"g{i}.png"
            images[name] = base64.b64decode(ch["png"].split(",", 1)[-1])
            row.append(f"<td><b>{esc(ch.get('title', ''))}</b><br/><img src='{name}' width='360'/></td>")
            if len(row) == 2:
                parts.append("<tr>" + "".join(row) + "</tr>")
                row = []
        if row:
            parts.append("<tr>" + "".join(row) + "</tr>")
        parts.append("</table>")
    parts.append(f"<h2>Priorités ({d['n_priorites']})</h2><table>"
                 "<tr><th>Enseignant</th><th>Département</th><th>Raisons</th></tr>" +
                 "".join(f"<tr><td>{esc(p['nom'])} {esc(p['prenom'])}</td><td>{esc(p['departement'])}</td>"
                         f"<td>{esc(' ; '.join(p['raisons']))}</td></tr>" for p in d["priorites"][:40]) + "</table>")
    return html_to_pdf("".join(parts), images)
