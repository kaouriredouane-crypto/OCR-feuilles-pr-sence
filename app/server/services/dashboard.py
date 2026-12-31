"""Tableau de bord (MASTER_PROMPT § 7.1) : indicateurs cliquables, graphiques, évolution, priorités.

Tous les calculs partent des lignes de la grille (valeurs affichées, corrections comprises) avec le filtre global ;
chaque indicateur a un prédicat réutilisé par la grille (paramètre « kpi ») : cliquer un indicateur ouvre la liste
exacte des enseignants comptés.
"""
import re
from collections import Counter

from ..db import dumps, loads, now_iso
from . import fiabilite
from . import results as R


# indicateur : (libellé, groupe, prédicat(ligne, contexte))
def _contrat_valide(r):
    st = r["_st"].get("contrat")
    return st == "ok" or (st == "corrige" and str(r["contrat"]).startswith("Oui – signé et légalisé"))


def pret_paiement(r):
    """Dossier prêt pour paiement (A17) : contrat signé et légalisé, RIB certain (100 %), autorisation de l'année."""
    return _contrat_valide(r) and _num(r["rib_score"]) == 100 and r["_st"].get("aut_verdict") == "ok"


def a_verifier(r):
    """Dossier lu à qui il ne manque rien et pas encore validé, ou à revalider (modifié, heures de la nouvelle année)."""
    b = r["badges"]
    if "Validé puis modifié" in b or "Validé – heures à confirmer" in b:
        return True
    from .relances import items_of_row
    return bool(r["traite_le"]) and "Validé" not in b and not items_of_row(r)


KPIS = {
    "prets_paiement": ("Prêts pour paiement", "Synthèse", lambda r, c: pret_paiement(r)),
    "actifs": ("Enseignants", "Population", lambda r, c: True),
    "nouveaux": ("Nouveaux (dernier import)", "Population", lambda r, c: "Nouveau" in r["badges"]),
    "modifies": ("Modifiés SI (dernier import)", "Population", lambda r, c: "Modifié SI" in r["badges"]),
    "periode": ("Actifs période en cours", "Population", lambda r, c: "Actif période en cours" in r["badges"]),
    "non_traites": ("Pas encore traités", "Dossiers", lambda r, c: not r["traite_le"]),
    "complets": ("Dossiers complets", "Dossiers", lambda r, c: bool(r["traite_le"]) and not _missing(r)),
    "incomplets": ("Dossiers incomplets", "Dossiers", lambda r, c: bool(r["traite_le"]) and bool(_missing(r))),
    "a_verifier": ("À vérifier puis valider", "Dossiers", lambda r, c: a_verifier(r)),        # 3.37 (D-155)
    "valides": ("Dossiers validés", "Dossiers", lambda r, c: any(b.startswith("Validé") for b in r["badges"])),
    "heures_a_confirmer": ("Heures à confirmer (nouvelle année)", "Dossiers",
                           lambda r, c: "Validé – heures à confirmer" in r["badges"]),
    "valide_modifie": ("Validés puis modifiés", "Dossiers", lambda r, c: "Validé puis modifié" in r["badges"]),
    "corriges": ("Corrigés à la main", "Dossiers", lambda r, c: "Corrigé" in r["badges"]),
    "score_faible": ("Score de fiabilité sous le seuil", "Dossiers", lambda r, c: r.get("_row") == "jaune"),
    "sans_piece": ("Sans aucune pièce", "Dossiers", lambda r, c: "AUCUN FICHIER" in (r.get("obs") or "")),
    "contrat_ok": ("Contrats valides", "Contrats", lambda r, c: _contrat_valide(r)),
    "contrat_non_signe": ("Non signés", "Contrats", lambda r, c: str(r["contrat"]).startswith("Non signé")),
    "contrat_non_legalise": ("Non légalisés", "Contrats", lambda r, c: "NON légalisé" in str(r["contrat"])),
    "contrat_av": ("Contrats à vérifier", "Contrats", lambda r, c: r["_st"].get("contrat") == "av"),
    "contrat_absent": ("Sans contrat", "Contrats", lambda r, c: bool(r["traite_le"]) and r["contrat"] == "Non"),
    "grade_ok": ("Grades conformes", "Grades", lambda r, c: r["_st"].get("grade_check") in ("ok", "corrige")
                 and "Non" not in str(r["grade_check"])),
    "grade_ko": ("Grades non conformes", "Grades", lambda r, c: str(r["grade_check"]).startswith("Non conforme")),
    "grade_nj": ("Grades non justifiés", "Grades", lambda r, c: str(r["grade_check"]).startswith("Non justifié")),
    # 3.42.0 (D-168) : écarts entre le grade SI et le grade justifié, pour tout le lot (non conformes + à vérifier)
    "grade_ecarts": ("Écarts de grade (SI ↔ pièces)", "Grades",
                     lambda r, c: str(r["grade_check"]).startswith(("Non conforme", "Non justifié"))),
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


def _pct(a, b):
    return round(100 * a / b) if b else 0


def _scope(filters):
    """Périmètre comparable aux instantanés : « tous » (vacataires présents) ou « periode » (période en cours)."""
    f = filters or {}
    if f.get("departement") or f.get("pole") or f.get("since") or f.get("new_only") or f.get("kpi"):
        return None
    if (f.get("status") or "actif") != "actif" or (f.get("segment") or "vacataires") != "vacataires":
        return None
    per = f.get("periode") or ""
    return "tous" if not per else ("periode" if per == "courante" else None)


def _metrics(rows, c):
    """Comptes de synthèse (mémorisés dans les instantanés pour les tendances)."""
    k = lambda key: sum(1 for r in rows if KPIS[key][2](r, c))   # noqa: E731
    traites = sum(1 for r in rows if r["traite_le"])
    return {"actifs": len(rows), "traites": traites, "complets": k("complets"), "valides": k("valides"),
            "prets": k("prets_paiement"), "bloquants": k("bloquants"), "contrats_ok": k("contrat_ok"),
            "rib_ok": k("rib_100"), "aut_ok": k("aut_ok"), "grade_ok": k("grade_ok")}


def _rates(m):
    """Taux affichés (dénominateur explicite pour chaque taux)."""
    return {"prets": _pct(m["prets"], m["actifs"]), "complets": _pct(m["complets"], m["traites"]),
            "valides": _pct(m["valides"], m["actifs"]), "couverture": _pct(m["traites"], m["actifs"]),
            "bloquants": m["bloquants"]}


def _history(db, scope):
    """Instantanés du périmètre (du plus ancien au plus récent) : [(date, événement, comptes)]."""
    out = []
    for snap in db.q("SELECT * FROM dashboard_snapshot ORDER BY id DESC LIMIT 24")[::-1]:
        kj = loads(snap.get("kpis_json"), {}) if snap.get("kpis_json") else {}
        m = kj.get(scope)
        if m is None and scope == "tous":                # instantané antérieur à la 3.3 : comptes de base
            m = {"actifs": snap["actifs"], "traites": snap["traites"], "complets": snap["complets"],
                 "valides": snap["valides"], "prets": None, "bloquants": None}
        if m:
            out.append((snap["at"], snap["event"], m))
    return out


def _fr_date(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso and len(iso) >= 10 else ""


def _hero(metrics, history):
    """Indicateurs phares : valeur, dénominateur, écart avec l'instantané précédent, tendance."""
    rates = _rates(metrics)
    prev = None
    for at, _ev, m in reversed(history):
        if any(m.get(x) != metrics.get(x) for x in ("actifs", "traites", "complets", "valides", "prets")):
            prev = (at, m)
            break
    defs = [("prets_paiement", "prets", "Prêts pour paiement", "%", "prets", "actifs", "up",
             "contrat valide, RIB certain et autorisation de l'année"),
            ("complets", "complets", "Dossiers complets", "%", "complets", "traites", "up",
             "sans pièce manquante, parmi les traités"),
            ("valides", "valides", "Dossiers validés", "%", "valides", "actifs", "up", "validés par vous"),
            ("non_traites", "couverture", "Couverture OCR", "%", "traites", "actifs", "up", "dossiers lus par l'OCR"),
            ("bloquants", "bloquants", "Anomalies bloquantes", "", "bloquants", None, "down", "dossiers concernés")]
    out = []
    for kpi, rate, label, unit, num, den, good, hint in defs:
        val = rates[rate]
        trend = []
        for _at, _ev, m in history:
            if m.get(num) is None or (den and not m.get(den) and den != "traites"):
                continue
            trend.append(m[num] if not den else _pct(m[num], m.get(den) or 0))
        delta = None
        if prev and prev[1].get(num) is not None:
            pv = prev[1][num] if not den else _pct(prev[1][num], prev[1].get(den) or 0)
            delta = val - pv
        out.append({"kpi": kpi, "label": label, "value": val, "unit": unit, "hint": hint, "good": good,
                    "num": metrics[num], "den": metrics[den] if den else None, "delta": delta,
                    "delta_ref": _fr_date(prev[0]) if prev else None, "trend": trend[-12:]})
    return out


def _departments(rows, c):
    out = {}
    for r in rows:
        d = out.setdefault(r["departement"] or "(sans département)", [])
        d.append(r)
    mat = []
    for dep, rs in out.items():
        t = [r for r in rs if r["traite_le"]]
        mat.append({"departement": dep, "effectif": len(rs), "traites": _pct(len(t), len(rs)),
                    "complets": _pct(sum(1 for r in t if not _missing(r)), len(t)),
                    "contrats": _pct(sum(1 for r in t if _contrat_valide(r)), len(t)),
                    "rib": _pct(sum(1 for r in t if _num(r["rib_score"]) == 100), len(t)),
                    "valides": _pct(sum(1 for r in rs if any(b.startswith("Validé") for b in r["badges"])), len(rs)),
                    "prets": _pct(sum(1 for r in rs if pret_paiement(r)), len(rs)),
                    "bloquants": sum(1 for r in rs if r["id"] in c["bloquant"])})
    mat.sort(key=lambda x: (-x["effectif"], x["departement"]))
    return mat


def _insights(metrics, hero, rows, c, pareto, mat):
    """Messages clés (règle IBCS « SAY ») : phrases calculées, du plus important au moins important."""
    out = []
    n = metrics["actifs"]
    if not n:
        return [{"tone": "info", "text": "Aucun enseignant pour ce filtre."}]
    h = {x["kpi"]: x for x in hero}
    pr = h["prets_paiement"]
    txt = f"{pr['value']} % des vacataires ({metrics['prets']} sur {n}) sont prêts pour paiement"
    if pr["delta"] is not None and pr["delta"] != 0:
        txt += f" ({'+' if pr['delta'] > 0 else '−'}{abs(pr['delta'])} pts depuis le {pr['delta_ref']})"
    out.append({"tone": "ok" if pr["value"] >= 80 else ("warn" if pr["value"] >= 50 else "ko"), "text": txt + "."})
    # principal frein au paiement
    not_ready = [r for r in rows if r["traite_le"] and not pret_paiement(r)]
    if not_ready:
        freins = Counter()
        for r in not_ready:
            if not _contrat_valide(r):
                freins["le contrat (non signé, non légalisé ou à vérifier)"] += 1
            if _num(r["rib_score"]) != 100:
                freins["le RIB (absent ou non certain)"] += 1
            if r["_st"].get("aut_verdict") != "ok":
                freins["l'autorisation de l'année"] += 1
        (f1, n1), *rest = freins.most_common()
        t = f"Principal frein au paiement : {f1}, pour {n1} dossier(s) traité(s)"
        if rest:
            t += f", devant {rest[0][0]} ({rest[0][1]})"
        out.append({"tone": "warn", "text": t + "."})
    if pareto:
        total = sum(x[1] for x in pareto)
        top = pareto[:3]
        share = _pct(sum(x[1] for x in top), total)
        out.append({"tone": "info", "text": f"{len(top)} type(s) de pièce représentent {share} % des pièces manquantes : "
                                              f"{', '.join(x[0] for x in top)}."})
    big = [d for d in mat if d["effectif"] >= 3 and d["departement"] != "(sans département)"]
    if len(big) >= 2:
        worst = min(big, key=lambda d: (d["prets"], -d["effectif"]))
        avg = _pct(metrics["prets"], n)
        if worst["prets"] < avg:
            out.append({"tone": "warn", "text": f"Le département « {worst['departement']} » est le plus en retard : "
                                                  f"{worst['prets']} % de dossiers prêts pour paiement contre {avg} % "
                                                  "en moyenne."})
    if metrics["bloquants"]:
        out.append({"tone": "ko", "text": f"{metrics['bloquants']} dossier(s) présentent au moins une anomalie bloquante "
                                            "(onglet À traiter)."})
    attente = sum(1 for r in rows if r["traite_le"] and not any(b.startswith("Validé") for b in r["badges"]))
    if attente:
        out.append({"tone": "info", "text": f"{attente} dossier(s) traité(s) attendent votre validation."})
    nt = metrics["actifs"] - metrics["traites"]
    if nt:
        out.append({"tone": "info", "text": f"{nt} dossier(s) n'ont pas encore été lus par l'OCR."})
    return out[:6]


def compute(db, filters):
    rows = R.grid_rows(db, dict(filters, with_si=False))
    c = context(db)
    kpis = {}
    for k, (label, group, pred) in KPIS.items():
        kpis[k] = {"label": label, "group": group, "value": sum(1 for r in rows if pred(r, c))}
    traites = [r for r in rows if r["traite_le"]]
    n = len(rows)
    kpis["complets"]["pct"] = _pct(kpis["complets"]["value"], len(traites))
    kpis["valides"]["pct"] = _pct(kpis["valides"]["value"], n)
    kpis["prets_paiement"]["pct"] = _pct(kpis["prets_paiement"]["value"], n)
    last = db.one("SELECT n_exited, committed_at FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    kpis["sortis"] = {"label": "Absents du dernier extrait SI", "group": "Population",
                      "value": last["n_exited"] if last else 0}
    # graphiques
    miss = Counter(p for r in traites for p in _missing(r))
    total_miss = sum(miss.values())
    cum, pareto = 0, []
    for piece, v in miss.most_common(10):
        cum += v
        pareto.append((piece, v, _pct(cum, total_miss)))
    sect = Counter((r["secteur"] or "Non déterminé") for r in traites)
    dep = {}
    for r in traites:
        dep.setdefault(r["departement"] or "(sans département)", []).append(_num(r["score"]))
    dep_avg = sorted(((d, round(sum(v) / len(v))) for d, v in dep.items() if v), key=lambda x: -x[1])[:20]
    val = {"Validés": kpis["valides"]["value"], "Traités à valider": len(traites) - kpis["valides"]["value"],
           "Pas encore traités": kpis["non_traites"]["value"]}
    buckets = [("Moins de 50 %", 0), ("50 à 79 %", 0), ("80 à 99 %", 0), ("100 %", 0)]
    bc = Counter()
    for r in traites:
        sc = _num(r["score"])
        bc[0 if sc < 50 else 1 if sc < 80 else 2 if sc < 100 else 3] += 1
    buckets = [(lab, bc[i]) for i, (lab, _z) in enumerate(buckets)]
    metrics = _metrics(rows, c)
    scope = _scope(filters)
    history = _history(db, scope) if scope else []
    hero = _hero(metrics, history)
    funnel = [("Enseignants (SI)", n), ("Avec au moins une pièce", sum(1 for r in rows if (r.get("n_files") or 0) > 0)),
              ("Lus par l'OCR", len(traites)), ("Complets", kpis["complets"]["value"]),
              ("Prêts pour paiement", kpis["prets_paiement"]["value"]), ("Validés", kpis["valides"]["value"])]
    conformite = [(lab, _pct(v, len(traites)), v, len(traites)) for lab, v in (
        ("Pièces complètes", kpis["complets"]["value"]), ("Contrat valide", kpis["contrat_ok"]["value"]),
        ("Grade conforme", kpis["grade_ok"]["value"]), ("RIB certain", kpis["rib_100"]["value"]),
        ("Autorisation de l'année", kpis["aut_ok"]["value"]))]
    mat = _departments(rows, c)
    snaps = db.q("SELECT * FROM dashboard_snapshot ORDER BY id DESC LIMIT 24")[::-1]
    evolution = []
    for snap in snaps:
        kj = loads(snap.get("kpis_json"), {}) if snap.get("kpis_json") else {}
        m = kj.get("tous") or {}
        evolution.append({"at": snap["at"], "event": snap["event"], "actifs": snap["actifs"], "nouveaux": snap["nouveaux"],
                          "sortis": snap["sortis"], "valides": snap["valides"],
                          "complets_pct": _pct(snap["complets"], snap["traites"]),
                          "prets_pct": _pct(m["prets"], m["actifs"]) if m.get("prets") is not None else None,
                          "valides_pct": _pct(snap["valides"], snap["actifs"])})
    # priorités
    crit = db.get_setting("priority_criteria") or PRIORITY_DEFAULT
    prio = []
    for r in rows:
        hits = [KPIS[k][0] for k in crit if k in KPIS and KPIS[k][2](r, c)]
        if hits:
            prio.append({"id": r["id"], "nom": r["nom"], "prenom": r["prenom"], "departement": r["departement"],
                         "raisons": hits, "n": len(hits)})
    prio.sort(key=lambda x: (-x["n"], x["nom"] or ""))
    job = db.one("SELECT finished_at FROM ocr_job WHERE state='terminé' ORDER BY id DESC LIMIT 1")
    return {
        "kpis": kpis, "total": n, "hero": hero, "insights": _insights(metrics, hero, rows, c, pareto, mat),
        "departements": mat, "scope": scope,
        "fraicheur": {"import_si": last["committed_at"] if last else None, "ocr": job["finished_at"] if job else None,
                      "calcul": now_iso()},
        "charts": {
            "pieces_manquantes": miss.most_common(10), "pareto": pareto,
            "secteur": sorted(sect.items(), key=lambda x: -x[1]),
            "score_departement": dep_avg, "scores": buckets,
            "validation": list(val.items()), "funnel": funnel, "conformite": conformite,
            "evolution": evolution,
        },
        "fiabilite": fiabilite.compute(db, [r["id"] for r in rows]),
        "priorites": prio[:50], "n_priorites": len(prio),
        "criteres": [{"key": k, "label": KPIS[k][0], "on": k in crit} for k in PRIORITY_CHOICES],
    }


def snapshot(db, event):
    """Instantané pour l'évolution import après import : comptes de base (vacataires présents) et, depuis la 3.3,
    comptes de synthèse pour les deux périmètres comparables (tous / période en cours) → tendances et écarts."""
    base = {"status": "actif", "segment": "vacataires"}
    rows = R.grid_rows(db, dict(base, with_si=False))
    c = context(db)
    m_tous = _metrics(rows, c)
    kj = {"tous": m_tous}
    try:
        rows_p = R.grid_rows(db, dict(base, periode="courante", with_si=False))
        kj["periode"] = _metrics(rows_p, c)
    except Exception:                                    # pas de liste d'activité : périmètre absent
        pass
    k_nouveaux = sum(1 for r in rows if "Nouveau" in r["badges"])
    last = db.one("SELECT n_exited FROM si_import WHERE state='validé' ORDER BY id DESC LIMIT 1")
    with db.tx() as cur:
        cur.execute("INSERT INTO dashboard_snapshot(at, event, actifs, nouveaux, sortis, traites, complets, valides, "
                    "kpis_json) VALUES (?,?,?,?,?,?,?,?,?)",
                    (now_iso(), event, m_tous["actifs"], k_nouveaux, last["n_exited"] if last else 0, m_tous["traites"],
                     m_tous["complets"], m_tous["valides"], dumps(kj)))


def pdf(db, filters, charts, filter_label=""):
    """PDF « note de synthèse » : page 1 messages clés + indicateurs phares + conformité ; page 2 graphiques ;
    page 3 matrice des départements et priorités. Graphiques = images envoyées par le navigateur."""
    import base64
    import datetime as dt

    from .pdf import PAGE_BREAK, esc, html_to_pdf
    d = compute(db, filters)
    tone = {"ok": "#2e7d32", "warn": "#b26a00", "ko": "#b42318", "info": "#1f4e79"}
    fr = d["fraicheur"]
    meta = [f"Édité le {dt.datetime.now().strftime('%d/%m/%Y à %H:%M')}",
            esc(filter_label or "tous les vacataires présents")]
    if fr["import_si"]:
        meta.append(f"extrait SI du {_fr_date(fr['import_si'])}")
    if fr["ocr"]:
        meta.append(f"lecture OCR du {_fr_date(fr['ocr'])}")
    parts = ["<p class='muted' style='font-size:8pt;letter-spacing:1pt'>"
             "CONTRÔLE DES DOSSIERS VACATAIRES – NOTE DE SYNTHÈSE</p>",
             f"<h1>{esc(d['insights'][0]['text']) if d['insights'] else 'Tableau de bord'}</h1>",
             f"<p class='muted'>Tableau de bord · {' · '.join(meta)}</p>",
             "<h2>Messages clés</h2><table style='border:0'>"]
    for it in d["insights"]:
        parts.append(f"<tr><td style='border:0;width:10pt;color:{tone.get(it['tone'], '#1f4e79')};font-size:12pt'>■</td>"
                     f"<td style='border:0'>{esc(it['text'])}</td></tr>")
    parts.append("</table><h2>Indicateurs phares</h2><table><tr>")
    for hcard in d["hero"]:
        parts.append(f"<th>{esc(hcard['label'])}</th>")
    parts.append("</tr><tr>")
    for hcard in d["hero"]:
        sub = f"{hcard['num']} / {hcard['den']}" if hcard["den"] is not None else esc(hcard["hint"])
        dl = ""
        if hcard["delta"]:
            better = (hcard["delta"] > 0) == (hcard["good"] == "up")
            dl = (f"<br/><span style='color:{'#2e7d32' if better else '#b42318'}'>{'▲' if hcard['delta'] > 0 else '▼'} "
                  f"{abs(hcard['delta'])}{' pts' if hcard['unit'] else ''} depuis le {hcard['delta_ref']}</span>")
        unit = " %" if hcard["unit"] else ""
        parts.append(f"<td><span style='font-size:18pt;font-weight:bold'>{hcard['value']}{unit}</span>"
                     f"<br/><span class='muted'>{sub}</span>{dl}</td>")
    parts.append("</tr></table><h2>Conformité par domaine (dossiers traités)</h2><table>"
                 "<tr><th>Domaine</th><th>Taux</th><th>Dossiers</th></tr>")
    for lab, pct, v, tot in d["charts"]["conformite"]:
        parts.append(f"<tr><td>{esc(lab)}</td><td><b>{pct} %</b></td><td>{v} / {tot}</td></tr>")
    parts.append("</table>")
    images = {}
    if charts:
        parts.append(PAGE_BREAK + "<h2>Analyses</h2><table style='border:0'>")
        talls, shorts = [], []                     # graphiques de même hauteur côte à côte (barres empilées ensemble)
        for i, ch in enumerate(charts[:8]):
            name = f"g{i}.png"
            images[name] = base64.b64decode(ch["png"].split(",", 1)[-1])
            png = images[name]
            is_png = png[:8] == b"\x89PNG\r\n\x1a\n"
            wh = (int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")) if is_png else (1, 1)
            (shorts if wh[0] and wh[1] / wh[0] < .35 else talls).append((name, ch.get("title", "")))
        for group in (talls, shorts):
            for k in range(0, len(group), 2):
                pair = group[k:k + 2]
                width = 360 if len(pair) == 2 else 520
                parts.append("<tr>" + "".join(f"<td style='border:0;vertical-align:top'><b>{esc(title)}</b><br/>"
                                              f"<img src='{name}' width='{width}'/></td>" for name, title in pair) + "</tr>")
        parts.append("</table>")
    parts.append(PAGE_BREAK + "<h2>Matrice des départements</h2><table><tr><th>Département</th>"
                 "<th>Effectif</th><th>Lus OCR</th><th>Complets</th><th>Contrats valides</th><th>RIB certains</th>"
                 "<th>Validés</th><th>Prêts paiement</th><th>Anomalies bloquantes</th></tr>")
    for m in d["departements"][:25]:
        parts.append(f"<tr><td>{esc(m['departement'])}</td><td>{m['effectif']}</td><td>{m['traites']} %</td>"
                     f"<td>{m['complets']} %</td><td>{m['contrats']} %</td><td>{m['rib']} %</td><td>{m['valides']} %</td>"
                     f"<td><b>{m['prets']} %</b></td><td>{m['bloquants']}</td></tr>")
    parts.append("</table>")
    parts.append(f"<h2>Priorités ({d['n_priorites']})</h2><table>"
                 "<tr><th>Enseignant</th><th>Département</th><th>Raisons</th></tr>" +
                 "".join(f"<tr><td>{esc(p['nom'])} {esc(p['prenom'])}</td><td>{esc(p['departement'])}</td>"
                         f"<td>{esc(' ; '.join(p['raisons']))}</td></tr>" for p in d["priorites"][:30]) + "</table>")
    parts.append("<p class='muted' style='font-size:7pt'>Définitions : prêt pour paiement = contrat signé et légalisé, RIB "
                 "certain (100 %) et autorisation de l'année présente ; dossier complet = lu par l'OCR sans pièce "
                 "manquante. "
                 "Taux calculés sur les valeurs affichées (corrections comprises).</p>")
    return html_to_pdf("".join(parts), images)
