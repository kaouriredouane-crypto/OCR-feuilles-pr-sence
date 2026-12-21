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
            "langs": ["fr"]}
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
           "place": "{ville}, le {today}", "to": "À l'attention de"},
    "ar": {"subject": "ملف الأستاذ العرضي – الوثائق المطلوبة", "objet": "الموضوع",
           "greet": "السيدة، السيد،",
           "intro": "في إطار مراقبة ملفكم بصفتكم أستاذا عرضيا برسم السنة الجامعية {annee}، نرجو منكم موافاتنا، في أجل "
                    "أقصاه {date}، بالوثائق التالية:",
           "outro": "وبدون هذه الوثائق، لا يمكن استكمال ملفكم. ونشكركم على تعاونكم.",
           "close": "وتقبلوا فائق عبارات التقدير والاحترام.",
           "place": "{ville} في {today}", "to": "إلى عناية"},
    "en": {"subject": "Visiting lecturer file – documents required", "objet": "Subject",
           "greet": "Dear Madam, Dear Sir,",
           "intro": "As part of the review of your visiting lecturer file for the {annee} academic year, please send "
                    "us the following documents no later than {date}:",
           "outro": "Without these documents, your file cannot be finalised. Thank you for your prompt attention.",
           "close": "Yours faithfully,",
           "place": "{ville}, {today}", "to": "For the attention of"},
}


# ----------------------------------------------------------------------- réglages
def settings(db):
    s = dict(DEFAULTS, **(db.get_setting("relances") or {}))
    s["langs"] = [x for x in s.get("langs") or [] if x in LANGS] or ["fr"]
    return s


def save_settings(db, body):
    s = settings(db)
    for k in ("signataire", "entete", "ville"):
        if k in body:
            s[k] = str(body[k] or "").strip()[:500]
    if "delai" in body:
        try:
            d = int(body["delai"])
        except (TypeError, ValueError):
            raise ValueError("Délai de réponse : un nombre de jours est attendu.") from None
        if not 1 <= d <= 90:
            raise ValueError("Délai de réponse : entre 1 et 90 jours.")
        s["delai"] = d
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
def _missing(notes):
    for n in notes or []:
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
    out = []
    for r in db.q("SELECT * FROM relance WHERE teacher_id=? ORDER BY created_at DESC, id DESC", (tid,)):
        st, left = state_of(r, current)
        out.append({"id": r["id"], "at": r["created_at"], "le": _fr(r["created_at"]), "channel": r["channel"],
                    "langs": r["langs"].split(","), "items": loads(r["items_json"], []), "left": left,
                    "due": _fr(r["due_date"]), "state": st})
    return out


def last_by_teacher(db):
    """{tid: dernière relance} (pour la grille et la liste des relances)."""
    out = {}
    for r in db.q("SELECT * FROM relance ORDER BY created_at, id"):
        out[r["teacher_id"]] = r
    return out


def summary_text(rel, current):
    st, _left = state_of(rel, current)
    return f"Relancé le {_fr(rel['created_at'])} ({st})"


def record(db, tids, items_by_tid, langs, channel, today=None):
    """Une ligne par enseignant relancé. À appeler dans une opération du journal (annulable)."""
    s = settings(db)
    today = today or dt.date.today()
    due = (today + dt.timedelta(days=int(s["delai"]))).isoformat()
    ts = now_iso()
    with db.tx() as c:
        for tid in tids:
            c.execute("INSERT INTO relance(teacher_id, created_at, channel, langs, items_json, due_date) "
                      "VALUES (?,?,?,?,?,?)", (tid, ts, channel, ",".join(langs), dumps(items_by_tid[tid]), due))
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
        lines = [T["greet"], "", T["intro"].format(**cx), ""]
        lines += [f"- {item_text(c, lg, cx)}" for c in items]
        lines += ["", T["outro"], "", T["close"], cx["signataire"]]
        parts.append("\n".join(lines))
    subject = " / ".join(TEXT[lg]["subject"] for lg in langs)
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
    return (f'<div{d} style="text-align:{align}">'
            f'<div style="font-weight:bold;color:#1f4e79">{head}</div>'
            f'<p class="place">{e(place)}</p>'
            f'<p style="margin-top:14pt">{e(T["to"])} : <b>{who}</b>{" – " + dept if dept else ""}</p>'
            f'<p style="margin-top:14pt"><b>{e(T["objet"])} : {e(T["subject"])}</b></p>'
            f'<p style="margin-top:12pt">{e(T["greet"])}</p>'
            f'<p>{e(T["intro"].format(**ctx))}</p><ul>{li}</ul>'
            f'<p>{e(T["outro"])}</p><p style="margin-top:8pt">{e(T["close"])}</p>'
            f'<p style="margin-top:28pt;font-weight:bold">{e(ctx["signataire"])}</p></div>')


LETTER_CSS = ("body { font-size: 11pt; } p { margin: 3pt 0; line-height: 1.35; } li { margin: 2pt 0; } "
              ".place { text-align: right; } .rtl p, .rtl li { text-align: right; } .rtl .place { text-align: left; }")


def letters_pdf(db, batch, langs, today=None):
    """batch = [(teacher, items)] → un PDF (A4 portrait), une page par enseignant et par langue."""
    import fitz

    from .pdf import CSS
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
            more, _ = story.place(where)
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
            add(f"{T['objet']} : {T['subject']}", bold=True)
            add(T["greet"])
            add(T["intro"].format(**cx))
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


def to_do(db, filters=None, today=None):
    """Dossiers traités, non validés (ou validés l'an dernier : D-132), avec au moins une pièce à fournir ; dernière
    relance et son état."""
    from .results import grid_rows
    rows = grid_rows(db, dict(filters or {}, with_si=False))
    last = last_by_teacher(db)
    mails = emails(db)
    from .year_close import current_closure
    clo = current_closure(db)
    out = []
    for r in rows:
        # validé : rien à demander… sauf s'il l'a été avant la clôture qui a ouvert l'année (autorisation à présenter)
        if r["valide_le"] and not (clo and r["valide_le"] <= clo["at"]):
            continue
        items = items_of_row(r)
        if not items:
            continue
        rel = last.get(r["id"])
        st, left = state_of(rel, items, today) if rel else (None, [])
        out.append({"teacher_id": r["id"], "nom": r["nom"], "prenom": r["prenom"], "departement": r["departement"],
                    "items": items, "email": mails.get(r["id"]), "last": _fr(rel["created_at"]) if rel else None,
                    "due": _fr(rel["due_date"]) if rel else None, "state": st})
    return out
