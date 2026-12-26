"""Relances aux enseignants (3.18, D-127) : pièces à fournir, lettres PDF / Word en français, arabe et anglais (au
choix à chaque relance), texte du courriel, suivi (date, pièces demandées, date limite, état).

« À fournir » = pièces manquantes (liste du moteur, ajustée par la dispense d'autorisation) encore absentes des
valeurs AFFICHÉES (une correction manuelle compte), contrat non signé ou non légalisé, RIB illisible ou invalide,
autorisation de l'année universitaire en cours absente (verdict A13 rouge). Rien n'est envoyé par l'application :
elle produit des fichiers, ou ouvre la messagerie de l'ordinateur avec le texte prêt (lien « mailto: »).
"""
import datetime as dt
import html as H
import io

from ..db import dumps, loads, now_iso
from .overrides import CONTRAT_CHOICES

LANGS = ("fr", "ar", "en")
LANG_LABELS = {"fr": "Français", "ar": "العربية", "en": "English"}
DEFAULTS = {"signataire": "Le Service des ressources humaines", "entete": "", "ville": "", "delai": 8,
            "langs": ["fr"], "escalade": 2,
            # 3.37 (D-155) : relance à la scolarité (état des pièces manquantes), qui relance elle-même les enseignants
            "scolarite_nom": "Service de la scolarité", "scolarite_email": "", "delai_scolarite": 8,
            "organisation": "departement"}
SCOLARITE = "scolarite"                       # canal d'une relance passée par la scolarité
ORGANISATIONS = {"departement": "Un état, par département", "fichiers": "Un fichier par département",
                 "alpha": "Une seule liste de A à Z"}
EMPTY = ("", "Non", None)

# libellés des pièces demandées ({annee} = année universitaire en cours)
ITEMS = {
    "cin": {"fr": "Copie de la carte nationale d'identité (CIN), recto et verso",
            "ar": "نسخة من البطاقة الوطنية للتعريف (الوجهان)",
            "en": "Copy of your national identity card (CIN), both sides"},
    "cin_expiree": {"fr": "Copie de votre nouvelle carte nationale d'identité (CIN), recto et verso : la carte reçue "
                          "a expiré",
                    "ar": "نسخة من بطاقتكم الوطنية للتعريف الجديدة (الوجهان) : البطاقة المتوصل بها منتهية الصلاحية",
                    "en": "Copy of your new national identity card (CIN), both sides: the card received has expired"},
    "cv": {"fr": "Curriculum vitae (CV) à jour", "ar": "سيرة ذاتية محينة", "en": "Up-to-date curriculum vitae (CV)"},
    "diplome": {"fr": "Copie du diplôme", "ar": "نسخة من الشهادة", "en": "Copy of your degree certificate"},
    "contrat": {"fr": "Contrat de vacation signé par vous et légalisé",
                "ar": "عقد العمل العرضي موقع من طرفكم ومصادق على توقيعه",
                "en": "Teaching contract signed by you, with your signature certified (légalisation)"},
    "contrat_legal": {"fr": "Contrat de vacation signé par vous et légalisé (le contrat reçu n'est pas signé ou pas "
                            "légalisé)",
                      "ar": "عقد العمل العرضي موقع من طرفكم ومصادق على توقيعه (العقد المتوصل به غير موقع أو غير مصادق "
                            "على توقيعه)",
                      "en": "Teaching contract signed by you, with your signature certified (the contract received "
                            "is not signed or not certified)"},
    "autorisation": {"fr": "Autorisation de votre administration d'origine pour l'année universitaire {annee}",
                     "ar": "ترخيص من إدارتكم الأصلية برسم السنة الجامعية {annee}",
                     "en": "Authorisation from your employing administration for the {annee} academic year"},
    "attestation": {"fr": "Attestation de travail ou attestation d'inscription à l'Ordre",
                    "ar": "شهادة العمل أو شهادة التسجيل في الهيئة",
                    "en": "Certificate of employment or certificate of registration with the professional Order"},
    "rib": {"fr": "Relevé d'identité bancaire (RIB)", "ar": "شهادة التعريف البنكي (RIB)",
            "en": "Bank account details (RIB)"},
    "rib_valide": {"fr": "Relevé d'identité bancaire (RIB) lisible et complet (le RIB reçu est illisible ou invalide)",
                   "ar": "شهادة تعريف بنكي واضحة وكاملة (الشهادة المتوصل بها غير مقروءة أو غير صحيحة)",
                   "en": "Legible, complete bank account details (RIB) (the one received is illegible or invalid)"},
}
ITEM_ORDER = list(ITEMS)

TEXT = {
    "fr": {"subject": "Dossier de vacation – pièces à fournir", "objet": "Objet",
           "greet": "Madame, Monsieur,",
           "intro": "Dans le cadre du contrôle de votre dossier de professeur vacataire pour l'année universitaire "
                    "{annee}, nous vous prions de bien vouloir nous transmettre, au plus tard le {date}, les pièces "
                    "suivantes :",
           "outro": "Sans ces pièces, votre dossier ne pourra pas être finalisé. Nous vous remercions de votre "
                    "diligence.",
           "close": "Veuillez agréer, Madame, Monsieur, l'expression de nos salutations distinguées.",
           "place": "{ville}, le {today}", "to": "À l'attention de",
           "subject_n": "Dossier de vacation – pièces à fournir (relance n° {n})",
           "intro_n": "Nous vous avons écrit le {premiere} au sujet de votre dossier de professeur vacataire pour "
                      "l'année universitaire {annee}. À ce jour, les pièces suivantes manquent encore ; nous vous "
                      "prions de bien vouloir nous les transmettre au plus tard le {date} :"},
    "ar": {"subject": "ملف الأستاذ العرضي – الوثائق المطلوبة", "objet": "الموضوع",
           "greet": "السيدة، السيد،",
           "intro": "في إطار مراقبة ملفكم بصفتكم أستاذا عرضيا برسم السنة الجامعية {annee}، نرجو منكم موافاتنا، في أجل "
                    "أقصاه {date}، بالوثائق التالية:",
           "outro": "وبدون هذه الوثائق، لا يمكن استكمال ملفكم. ونشكركم على تعاونكم.",
           "close": "وتقبلوا فائق عبارات التقدير والاحترام.",
           "place": "{ville} في {today}", "to": "إلى عناية",
           "subject_n": "ملف الأستاذ العرضي – الوثائق المطلوبة (تذكير رقم {n})",
           "intro_n": "سبق أن راسلناكم بتاريخ {premiere} بخصوص ملفكم بصفتكم أستاذا عرضيا برسم السنة الجامعية "
                      "{annee}. وإلى حدود اليوم، لا تزال الوثائق التالية ناقصة؛ نرجو منكم موافاتنا بها في أجل أقصاه "
                      "{date}:"},
    "en": {"subject": "Visiting lecturer file – documents required", "objet": "Subject",
           "greet": "Dear Madam, Dear Sir,",
           "intro": "As part of the review of your visiting lecturer file for the {annee} academic year, please send "
                    "us the following documents no later than {date}:",
           "outro": "Without these documents, your file cannot be finalised. Thank you for your prompt attention.",
           "close": "Yours faithfully,",
           "place": "{ville}, {today}", "to": "For the attention of",
           "subject_n": "Visiting lecturer file – documents required (reminder no. {n})",
           "intro_n": "We wrote to you on {premiere} about your visiting lecturer file for the {annee} academic year. "
                      "To date, the following documents are still missing; please send them no later than {date}:"},
}


# ----------------------------------------------------------------------- réglages
def settings(db):
    s = dict(DEFAULTS, **(db.get_setting("relances") or {}))
    s["langs"] = [x for x in s.get("langs") or [] if x in LANGS] or ["fr"]
    return s


def save_settings(db, body):
    s = settings(db)
    for k in ("signataire", "entete", "ville", "scolarite_nom", "scolarite_email"):
        if k in body:
            s[k] = str(body[k] or "").strip()[:500]
    s["scolarite_nom"] = s["scolarite_nom"] or DEFAULTS["scolarite_nom"]
    for k, what in (("delai", "Délai de réponse"), ("delai_scolarite", "Délai de réponse de la scolarité")):
        if k in body:
            try:
                d = int(body[k])
            except (TypeError, ValueError):
                raise ValueError(f"{what} : un nombre de jours est attendu.") from None
            if not 1 <= d <= 90:
                raise ValueError(f"{what} : entre 1 et 90 jours.")
            s[k] = d
    if "organisation" in body:
        if body["organisation"] not in ORGANISATIONS:
            raise ValueError("Organisation de l'état inconnue.")
        s["organisation"] = body["organisation"]
    if "escalade" in body:                    # 3.25 (D-134) : « sans réponse » après n relances (0 = jamais)
        try:
            n = int(body["escalade"])
        except (TypeError, ValueError):
            raise ValueError("« Sans réponse » : un nombre de relances est attendu.") from None
        if not 0 <= n <= 10:
            raise ValueError("« Sans réponse » : entre 1 et 10 relances (0 : jamais).")
        s["escalade"] = n
    if "langs" in body:
        s["langs"] = check_langs(body["langs"])
    db.set_setting("relances", s)
    return s


def check_langs(langs):
    out = [x for x in LANGS if x in (langs or [])]
    if not out:
        raise ValueError("Choisissez au moins une langue pour la lettre.")
    return out


# ----------------------------------------------------------------------- pièces à fournir
ALL_PIECES = ["CIN", "CV", "Diplôme", "Contrat", "Attestation Ordre/travail", "RIB"]


def _missing(notes):
    for n in notes or []:
        if n.startswith("AUCUN FICHIER"):         # 3.37 (D-155) : dossier vide, tout est à fournir
            return list(ALL_PIECES)
        if n.startswith("Pièces manquantes : "):
            return [x.strip() for x in n.split(" : ", 1)[1].split(",") if x.strip()]
    return []


def items_from(get, st, notes, aut_etat):
    """Codes des pièces à demander. get(k) = valeur affichée ; st = statuts des cellules ; notes = observations
    (ajustées par la dispense) ; aut_etat = couleur du verdict de l'autorisation de l'année en cours."""
    miss = set(_missing(notes))
    out = []
    if "CIN" in miss and get("cin") in EMPTY:
        out.append("cin")
    elif any(str(n).startswith("CIN expirée") for n in notes or []):     # 3.23 (D-132) : CIN gardée si non expirée
        out.append("cin_expiree")
    if "CV" in miss and get("cv") in EMPTY:
        out.append("cv")
    if "Diplôme" in miss and get("diplome_ok") in EMPTY:
        out.append("diplome")
    if get("contrat") in EMPTY:
        if "Contrat" in miss:
            out.append("contrat")
    elif st.get("contrat") == "ko" or CONTRAT_CHOICES.get(get("contrat")) == "KO":      # verdict lu ou corrigé
        out.append("contrat_legal")
    encadrant = str(get("total_h") or "").startswith("N/A")
    if not encadrant and (aut_etat == "ko" or "Autorisation" in miss):
        out.append("autorisation")
    if "Attestation Ordre/travail" in miss and get("attest_m") in EMPTY:
        out.append("attestation")
    if get("rib") in EMPTY:
        if "RIB" in miss:
            out.append("rib")
    elif st.get("rib") == "ko":
        out.append("rib_valide")
    return out


def items_of_row(row):
    """À fournir pour une ligne de la grille des enseignants (pas encore traité : rien)."""
    if not row.get("traite_le"):
        return []
    notes = [x for x in (row.get("obs") or "").split(" | ") if x]
    return items_from(row.get, row.get("_st") or {}, notes, (row.get("_st") or {}).get("aut_verdict"))


def items_of_fiche(f):
    if not f.get("computed_at"):
        return []
    return items_from(f["values"].get, f["status"], f["notes"], (f.get("autorisations") or {}).get("etat"))


# ----------------------------------------------------------------------- suivi
def _fr(d):
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d and len(d) >= 10 else ""


def state_of(rel, current, today=None):
    """« complète » si plus rien de ce qui a été demandé ne manque ; sinon « en retard » après la date limite."""
    asked = loads(rel["items_json"], [])
    left = [c for c in asked if c in current]
    if not left:
        return "complète", left
    t = (today or dt.date.today()).isoformat()
    return ("en retard" if t > rel["due_date"] else "en attente"), left


def history(db, tid, current):
    ranks = _ranks(db, tid)
    out = []
    for r in db.q("SELECT * FROM relance WHERE teacher_id=? ORDER BY created_at DESC, id DESC", (tid,)):
        st, left = state_of(r, current)
        out.append({"id": r["id"], "at": r["created_at"], "le": _fr(r["created_at"]), "channel": r["channel"],
                    "ref": etat_ref(r)[0],
                    "langs": r["langs"].split(","), "items": loads(r["items_json"], []), "left": left,
                    "due": _fr(r["due_date"]), "state": st, "n": ranks.get(r["id"], 1)})
    return out


# ----------------------------------------------------------------------- boucle relance → réception (3.25, D-134)
STAGES = {
    "a_lire": "Pièces reçues – lecture en attente",
    "reponse": "Réponse reçue – à revoir",
    "partielle": "Réponse partielle",
    "retard": "En retard",
    "attente": "En attente",
    "sans_reponse": "Sans réponse",
}


def etat_ref(rel):
    """(n° de l'état, année universitaire, périmètre) d'une relance passée par la scolarité ; vides pour les autres."""
    if rel["channel"] != SCOLARITE:
        return "", "", ""
    num, annee, per = ((rel["comment"] or "").split(" | ", 2) + ["", ""])[:3]
    return num, annee, per


def _t(ts):
    """Horodatage comparable (« 2026-12-21 10:00:00 » et « 2026-12-21T10:00:00+00:00 »)."""
    return (ts or "").replace(" ", "T")[:19]


def _bounds(db):
    """{enseignant: [débuts de cycle]} : clôture qui a ouvert l'année, puis chaque validation (dossier complet)."""
    from .year_close import current_closure
    clo = current_closure(db)
    c0 = _t(clo["at"]) if clo else ""
    out = {}
    for r in db.q("SELECT teacher_id, validated_at FROM validation WHERE active=1"):
        out.setdefault(r["teacher_id"], []).append(_t(r["validated_at"]))
    return c0, out


def _cycles(rels, c0, vals):
    """Relances (ordre chronologique) → {id: rang dans son cycle} et relances du cycle en cours (aucune validation
    depuis, et postérieures à la clôture)."""
    ranks, cur, start = {}, [], None
    marks = sorted(v for v in vals if v)
    for r in rels:
        at = _t(r["created_at"])
        b = max([c0] + [v for v in marks if v < at])
        if b != start:
            start, cur = b, []
        cur.append(r)
        # rang par destinataire (3.37) : l'enseignant ne lit pas « relance n° 2 » s'il n'a jamais été relancé directement
        ranks[r["id"]] = sum(1 for x in cur if (x["channel"] == SCOLARITE) == (r["channel"] == SCOLARITE))
    last = _t(rels[-1]["created_at"]) if rels else ""
    if not rels or any(v >= last for v in marks) or (c0 and last <= c0):
        cur = []
    return ranks, cur


def _ranks(db, tid):
    c0, vals = _bounds(db)
    rels = db.q("SELECT * FROM relance WHERE teacher_id=? ORDER BY created_at, id", (tid,))
    return _cycles(rels, c0, vals.get(tid, []))[0]


def _arrivals(db):
    """{enseignant: [arrivées de pièces]} : nouveau fichier importé, ou rattaché (à la main, par la réserve)."""
    out = {}
    for r in db.q("SELECT l.teacher_id, d.created_at AS dc, l.created_at AS lc FROM document_link l "
                  "JOIN document d ON d.id=l.document_id WHERE l.active=1 AND d.replaced_by IS NULL "
                  "AND l.kind IN ('auto','manuel','contenu')"):
        out.setdefault(r["teacher_id"], []).append(max(_t(r["dc"]), _t(r["lc"])))
    return out


def follow(db, rows, today=None):
    """Suivi du cycle de relances en cours, par dossier : {enseignant: {stage, rang, …}}.
    rows = lignes de la grille (valeurs affichées, « Traité le »). Rien n'est modifié."""
    s = settings(db)
    esc = int(s.get("escalade", 2) or 0)
    t = (today or dt.date.today()).isoformat()
    by = {r["id"]: r for r in rows}
    c0, vals = _bounds(db)
    rels = {}
    for r in db.q("SELECT * FROM relance ORDER BY created_at, id"):
        if r["teacher_id"] in by:
            rels.setdefault(r["teacher_id"], []).append(r)
    arr = _arrivals(db)
    out = {}
    for tid, lst in rels.items():
        _rk, cyc = _cycles(lst, c0, vals.get(tid, []))
        if not cyc:
            continue
        rel, row = cyc[-1], by[tid]
        asked = loads(rel["items_json"], [])
        current = items_of_row(row)
        left = [c for c in asked if c in current]
        got = sorted(a for a in arr.get(tid, []) if a > _t(rel["created_at"]))
        late = t > rel["due_date"]
        if got and _t(row.get("traite_le")) < got[-1]:
            stage = "a_lire"
        elif not left:
            stage = "reponse"
        elif got or len(left) < len(asked):
            stage = "partielle"
        else:
            stage = "retard" if late else "attente"
        if stage in ("partielle", "retard") and esc and len(cyc) >= esc and late:
            stage = "sans_reponse"
        direct = [r for r in cyc if r["channel"] != SCOLARITE]
        scol = [r for r in cyc if r["channel"] == SCOLARITE]
        out[tid] = {"stage": stage, "label": STAGES[stage], "rang": len(cyc), "premiere": _fr(cyc[0]["created_at"]),
                    "canal": rel["channel"], "etat": etat_ref(rel)[0],
                    "rang_direct": len(direct), "premiere_direct": _fr(direct[0]["created_at"]) if direct else "",
                    "rang_scolarite": len(scol), "premiere_scolarite": _fr(scol[0]["created_at"]) if scol else "",
                    "last": _fr(rel["created_at"]), "due": _fr(rel["due_date"]),
                    "due_iso": rel["due_date"], "asked": asked, "left": left,
                    "received": len(got)}
    return out


def priority_ids(db):
    """Dossiers relancés dont le cycle est en cours : lus avant les autres (D-134)."""
    c0, vals = _bounds(db)
    rels = {}
    for r in db.q("SELECT id, teacher_id, created_at, channel FROM relance ORDER BY created_at, id"):
        rels.setdefault(r["teacher_id"], []).append(r)
    return {tid for tid, lst in rels.items() if _cycles(lst, c0, vals.get(tid, []))[1]}


def rank_info(db, rows):
    """{enseignant: (rang de la prochaine relance directe, date de la première du cycle)} pour les lettres et courriels
    (les relances passées par la scolarité n'y comptent pas : l'enseignant n'a pas reçu de lettre)."""
    f = follow(db, rows)
    return {tid: (x["rang_direct"] + 1, x["premiere_direct"]) for tid, x in f.items()}


def sans_reponse_found(db, tids=None):
    """Anomalies « relances sans réponse » (à vérifier) : {empreinte: (enseignant, champ, message)}."""
    from .results import grid_rows
    if not priority_ids(db):
        return {}
    rows = grid_rows(db, {"status": "actif", "segment": "tous", "with_si": False})
    out = {}
    for tid, x in follow(db, rows).items():
        if x["stage"] == "sans_reponse" and (tids is None or tid in tids):
            out[f"{tid}|relance_sans_reponse|{x['premiere']}"] = (
                tid, "relance", f"{x['rang']} relance(s) depuis le {x['premiere']} (dernière le {x['last']}, échéance "
                f"{x['due']} dépassée) : {len(x['left'])} pièce(s) toujours manquante(s). À traiter autrement "
                "(appel, chef de département…) ; « Ignorer… » avec le motif si c'est réglé.")
    return out


def last_by_teacher(db):
    """{tid: dernière relance} (pour la grille et la liste des relances)."""
    out = {}
    for r in db.q("SELECT * FROM relance ORDER BY created_at, id"):
        out[r["teacher_id"]] = r
    return out


def summary_text(rel, current):
    st, _left = state_of(rel, current)
    what = "Signalé à la scolarité" if rel["channel"] == SCOLARITE else "Relancé"
    return f"{what} le {_fr(rel['created_at'])} ({st})"


def record(db, tids, items_by_tid, langs, channel, today=None, comment=None):
    """Une ligne par enseignant relancé. À appeler dans une opération du journal (annulable)."""
    s = settings(db)
    today = today or dt.date.today()
    due = (today + dt.timedelta(days=int(s["delai_scolarite" if channel == SCOLARITE else "delai"]))).isoformat()
    ts = now_iso()
    with db.tx() as c:
        for tid in tids:
            c.execute("INSERT INTO relance(teacher_id, created_at, channel, langs, items_json, due_date, comment) "
                      "VALUES (?,?,?,?,?,?,?)",
                      (tid, ts, channel, ",".join(langs), dumps(items_by_tid[tid]), due, comment))
    return due


# ----------------------------------------------------------------------- texte des lettres
def _ctx(db, today=None):
    from .periods import current_year
    s = settings(db)
    today = today or dt.date.today()
    due = today + dt.timedelta(days=int(s["delai"]))
    return {"annee": current_year(db), "date": due.strftime("%d/%m/%Y"), "today": today.strftime("%d/%m/%Y"),
            "ville": s["ville"], "signataire": s["signataire"], "entete": s["entete"]}


def ltr(text):
    """Texte latin ou chiffres dans une phrase arabe : « 2026-2027 » ne doit pas devenir « 2027-2026 », ni
    « Le Doyen (fictif) » perdre ses parenthèses (incorporation gauche-à-droite U+202A … U+202C)."""
    return f"\u202a{text}\u202c" if text else text


def texts(lg, teacher, cx):
    """Objet et introduction : 1re relance, ou relance n° 2, 3… (rappel de la date de la première, D-134)."""
    T = TEXT[lg]
    n = int(teacher.get("_rang") or 1)
    if n < 2:
        return T["subject"], T["intro"].format(**cx)
    prem = teacher.get("_premiere") or ""
    extra = {"n": n, "premiere": ltr(prem) if lg == "ar" else prem}
    return T["subject_n"].format(**extra), T["intro_n"].format(**cx, **extra)


def ctx_for(ctx, lang):
    if lang != "ar":
        return ctx
    return {k: (ltr(v) if k in ("annee", "date", "today", "ville", "signataire") else v) for k, v in ctx.items()}


def labels(db, lang="fr"):
    """Libellés des pièces pour l'écran (année universitaire en cours remplie)."""
    from .periods import current_year
    a = {"annee": current_year(db)}
    return {k: v[lang].format(**a) for k, v in ITEMS.items()}


def item_text(code, lang, ctx):
    return ITEMS[code][lang].format(**ctx)


def mail_text(db, teacher, items, langs, today=None):
    """Objet et corps du courriel (texte brut), une partie par langue."""
    ctx = _ctx(db, today)
    parts = []
    for lg in langs:
        T = TEXT[lg]
        cx = ctx_for(ctx, lg)
        lines = [T["greet"], "", texts(lg, teacher, cx)[1], ""]
        lines += [f"- {item_text(c, lg, cx)}" for c in items]
        lines += ["", T["outro"], "", T["close"], cx["signataire"]]
        parts.append("\n".join(lines))
    subject = " / ".join(texts(lg, teacher, ctx_for(ctx, lg))[0] for lg in langs)
    return subject, "\n\n----------\n\n".join(parts)


def _letter_html(teacher, items, lg, ctx):
    T = TEXT[lg]
    e = H.escape
    rtl = lg == "ar"
    ctx = ctx_for(ctx, lg)
    w = ltr if rtl else (lambda x: x)
    align = "right" if rtl else "left"
    d = ' dir="rtl" class="rtl"' if rtl else ""
    who = e(w(f"{teacher.get('nom') or ''} {teacher.get('prenom') or ''}".strip()))
    dept = e(w(teacher.get("departement") or ""))
    head = "".join(f"<p>{e(w(x))}</p>" for x in (ctx["entete"] or "").splitlines() if x.strip())
    place = T["place"].format(**ctx) if ctx["ville"] else ctx["today"]
    li = "".join(f"<li>{e(item_text(c, lg, ctx))}</li>" for c in items)
    subject, intro = texts(lg, teacher, ctx)
    return (f'<div{d} style="text-align:{align}">'
            f'<div style="font-weight:bold;color:#1f4e79">{head}</div>'
            f'<p class="place">{e(place)}</p>'
            f'<p style="margin-top:14pt">{e(T["to"])} : <b>{who}</b>{" – " + dept if dept else ""}</p>'
            f'<p style="margin-top:14pt"><b>{e(T["objet"])} : {e(subject)}</b></p>'
            f'<p style="margin-top:12pt">{e(T["greet"])}</p>'
            f'<p>{e(intro)}</p><ul>{li}</ul>'
            f'<p>{e(T["outro"])}</p><p style="margin-top:8pt">{e(T["close"])}</p>'
            f'<p style="margin-top:28pt;font-weight:bold">{e(ctx["signataire"])}</p></div>')


LETTER_CSS = ("body { font-size: 11pt; } p { margin: 3pt 0; line-height: 1.35; } li { margin: 2pt 0; } "
              ".place { text-align: right; } .rtl p, .rtl li { text-align: right; } .rtl .place { text-align: left; }")


def letters_pdf(db, batch, langs, today=None):
    """batch = [(teacher, items)] → un PDF (A4 portrait), une page par enseignant et par langue."""
    import fitz

    from .pdf import CSS, place_page
    ctx = _ctx(db, today)
    parts = [_letter_html(t, items, lg, ctx) for t, items in batch for lg in langs]
    out = io.BytesIO()
    w = fitz.DocumentWriter(out)
    mb = fitz.paper_rect("a4")
    where = mb + (56, 56, -56, -56)
    for part in parts:
        story = fitz.Story(html=f"<html><body>{part}</body></html>", user_css=CSS + LETTER_CSS)
        more = 1
        while more:
            dev = w.begin_page(mb)
            more = place_page(story, where)
            story.draw(dev)
            w.end_page()
    w.close()
    return out.getvalue()


def _rtl(par):
    """Paragraphe Word de droite à gauche (arabe)."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    ppr = par._p.get_or_add_pPr()
    b = OxmlElement("w:bidi")
    ppr.append(b)
    for r in par.runs:
        rpr = r._r.get_or_add_rPr()
        rpr.append(OxmlElement("w:rtl"))
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.append(fonts)
        fonts.set(qn("w:cs"), "Arial")


def letters_docx(db, batch, langs, today=None):
    """Même contenu que le PDF, en Word (modifiable avant impression)."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
    from docx.shared import Pt
    ctx = _ctx(db, today)
    doc = Document()
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].font.size = Pt(11)
    first = True
    for t, items in batch:
        for lg in langs:
            T = TEXT[lg]
            if not first:
                doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
            first = False
            rtl = lg == "ar"
            cx = ctx_for(ctx, lg)
            w = ltr if rtl else (lambda x: x)
            pars = []

            def add(text, bold=False, align=None, rtl=rtl, pars=pars):
                p = doc.add_paragraph()
                r = p.add_run(text)
                r.bold = bold
                if align is not None:
                    p.alignment = align
                pars.append((p, rtl and align is None))
                return p
            for x in (ctx["entete"] or "").splitlines():
                if x.strip():
                    add(w(x.strip()), bold=True)
            place = T["place"].format(**cx) if ctx["ville"] else cx["today"]
            add(place, align=WD_ALIGN_PARAGRAPH.LEFT if rtl else WD_ALIGN_PARAGRAPH.RIGHT)
            who = w(f"{t.get('nom') or ''} {t.get('prenom') or ''}".strip())
            add(f"{T['to']} : {who}" + (f" – {w(t['departement'])}" if t.get("departement") else ""))
            subject, intro = texts(lg, t, cx)
            add(f"{T['objet']} : {subject}", bold=True)
            add(T["greet"])
            add(intro)
            for c in items:
                add("• " + item_text(c, lg, cx))
            add(T["outro"])
            add(T["close"])
            add(cx["signataire"], bold=True)
            for p, is_rtl in pars:
                if is_rtl:
                    _rtl(p)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------------- liste (onglet Relances)
def emails(db):
    from .results import LATEST_RECORDS
    out = {}
    for r in db.q(LATEST_RECORDS):
        m = loads(r["mapped_json"], {}) or {}
        v = m.get("email")
        if v and "@" in str(v):
            out[r["teacher_id"]] = str(v).strip()
    return out


def unread(row, arrivals):
    """Pièces arrivées après la dernière lecture du dossier : « manquant » n'est pas encore certain."""
    a = arrivals.get(row["id"])
    return bool(a) and _t(row.get("traite_le")) < max(a)


def to_do(db, filters=None, today=None, rows=None):
    """Dossiers traités, non validés (ou validés l'an dernier : D-132), avec au moins une pièce à fournir, ou dont la
    relance a reçu une réponse à revoir ; suivi du cycle de relances en cours (D-134)."""
    from .results import grid_rows
    if rows is None:
        rows = grid_rows(db, dict(filters or {}, with_si=False))
    fol = follow(db, rows, today)
    mails = emails(db)
    arr = _arrivals(db)
    from .year_close import current_closure
    clo = current_closure(db)
    out = []
    for r in rows:
        # validé : rien à demander… sauf s'il l'a été avant la clôture qui a ouvert l'année (autorisation à présenter)
        if r["valide_le"] and not (clo and r["valide_le"] <= clo["at"]):
            continue
        items = items_of_row(r)
        f = fol.get(r["id"])
        if not items and not (f and f["stage"] in ("reponse", "a_lire")):
            continue
        st = None
        if f:
            st = "complète" if f["stage"] == "reponse" else "en retard" if f["stage"] in ("retard", "sans_reponse") \
                else "en attente"
        out.append({"teacher_id": r["id"], "nom": r["nom"], "prenom": r["prenom"], "departement": r["departement"],
                    "items": items, "email": mails.get(r["id"]), "last": f["last"] if f else None,
                    "due": f["due"] if f else None, "due_iso": f["due_iso"] if f else None,
                    "state": st, "stage": f["stage"] if f else None,
                    "stage_label": f["label"] if f else None, "rang": f["rang"] if f else 0,
                    "premiere": f["premiere"] if f else None, "received": f["received"] if f else 0,
                    "canal": f["canal"] if f else None, "etat": f["etat"] if f else "",
                    "rang_direct": f["rang_direct"] if f else 0, "rang_scolarite": f["rang_scolarite"] if f else 0,
                    "non_lu": unread(r, arr)})
    return out
