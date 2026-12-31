"""Contrôle du grade saisi dans le SI (colonne C) à partir des pièces du dossier.

La table des grades (FR / AR) est lue dans « Table_grades_FR_AR.xlsx » à côté du programme.
Chaque ligne de la table est rattachée à une règle d'après son libellé ; les pièces
fournissent des « faits » (rang universitaire, profession, employeur public, diplômes).
Priorité (validée) : 1) rang universitaire  2) employeur public de santé  3) diplôme le plus élevé.
"""
import os
import re

from . import config as C
from . import extract as E

# ----------------------------------------------------------------------------- faits
FACTS = {
    # rangs universitaires (niveau 1)
    # le qualificatif final l'emporte : « أستاذ التعليم العالي المبرز » = agrégé (et non PES),
    # « ... مساعد » = assistant, « ... مؤهل » = habilité ; idem en français
    # 3.42.0 (D-168) : « ENSEIGNEMENT SUPER » / « SUP. » tronqués dans un tableau (attestation de salaire) comptent aussi
    "PES": [r"professeur (de l'|d'|de )?enseignement (superieur|super|sup)\b\.?(?!\s*,?\s*(assistant|agrege|habilite))",
            r"\brangpes\b", r"استاذ التعليم العالي(?!(\s+\S+){0,2}\s+(ال)?(مبرز|مساعد|مؤهل))",
            r"professeur titulaire"],
    "AGR": [r"professeur agrege", r"maitre de conferences agrege", r"professeur (de l'|d')?enseignement superieur\s*,?\s*agrege",
            r"استاذ(\s+\S+){0,3}\s+(ال)?مبرز", r"استاذ مبرز", r"الاساتذه المبرزين"],
    "HAB": [r"professeur habilite", r"professeur (de l'|d')?enseignement superieur\s*,?\s*habilite",
            r"استاذ(\s+\S+){0,3}\s+(ال)?مؤهل", r"استاذ مؤهل"],
    # 3.41.2 (D-166, règle de l'utilisateur du 31/12/2026) : « أستاذ محاضر » (maître de conférences) = professeur
    # assistant ; « maître de conférences agrégé » reste agrégé
    "PA": [r"professeur assistant", r"professeur (de l'|d')?enseignement superieur\s*,?\s*assistant",
           r"استاذ(\s+\S+){0,3}\s+(ال)?مساعد", r"استاذ مساعد",
           r"استاذ(\s+\S+){0,2}\s+(ال)?محاضر(?!(\s+\S+){0,1}\s+(ال)?مبرز)", r"maitre de conferences(?!\s+agrege)"],
    "EC": [r"enseignant[- ]chercheur\b", r"استاذ باحث\b"],
    "CHARGE": [r"charge(e)? d'enseignement", r"مكلف(ه)? بالتدريس"],
    "INSP": [r"inspecteur pedagogique", r"مفتش تربوي"],
    "ETRANGER": [r"professeur etranger", r"professeur invite", r"visiting professor"],
    # employeur public de santé (niveau 2)
    "PUB_SANTE": [r"ministere de la sante", r"delegation (du ministere|de la prefecture|provinciale)",
                  r"وزاره الصحه", r"centre hospitalier (regional|provincial|prefectoral)", r"\bchr\b", r"\bchp\b",
                  r"hopital (de proximite|provincial|regional|prefectoral)", r"centre de sante",
                  r"medecin (de )?grade (principal|exceptionnel|hors grade|[a-d]\b)", r"طبيب (رييس|رئيس|ممتاز)",
                  r"القطاع ?: ?العام", r"sante publique", r"\bppr\b", r"directeur de l'hopital(?! prive)",
                  r"centre hospitalier universitaire", r"\bchu\b"],
    # diplômes et métiers (niveau 3)
    "SPEC": [r"diplome (national )?de specialite", r"specialiste en", r"دبلوم التخصص", r"متخصص(ين|ه)?\b",
             r"qualification en (?!medecine generale)", r"medecin specialiste"],
    "DOC_MED": [r"doctorat (en|de) (medecine|pharmacie)", r"docteur en (medecine|pharmacie)",
                r"diplome de doctorat en (medecine|pharmacie)", r"دكتوراه في (الطب|الصيدله)",
                r"الدكتوراه في (الطب|الصيدله)", r"الدكتوراه في طب"],
    "DOCTORAT": [r"\bdoctorat\b", r"\bph\.? ?d\b", r"دكتوراه", r"الدكتوراه"],
    "DOCTORANT": [r"\bdoctorant", r"طالب دكتوراه", r"inscri\w* en (these|doctorat)", r"cycle (du |de )?doctorat",
                  r"inscri\w*.{0,40}annee (du |de )?(cycle (du |de )?)?doctorat", r"formation doctorale",
                  r"centre d'etudes doctorales|\bcedoc\b", r"باحث في سلك الدكتوراه|سلك الدكتوراه"],
    "MASTER": [r"\bmaster\b", r"ماستر"],
    "DESA": [r"\bdesa\b", r"\bdea\b", r"\bdess\b", r"etudes superieures approfondies", r"الدراسات العليا المعمقه",
             r"الدراسات المعمقه"],
    "ENS": [r"ecole normale superieure", r"المدرسه العليا للاساتذه"],
    "LANGUE": [r"enseignant de langue", r"professeur de (francais|anglais|langue|arabe|espagnol|allemand)",
               r"langue (francaise|anglaise|arabe|espagnole)", r"استاذ لغه", r"\bfle\b", r"\btoefl\b"],
    "ARCHI_INT": [r"architecte d'interieur", r"architecture d'interieur", r"design d'interieur", r"ديكور داخلي"],
    "ARCHI": [r"\barchitecte\b", r"مهندس معماري"],
    "AVOCAT": [r"\bavocat", r"barreau", r"محام"],
    "CADRE_SANTE": [r"cadre de sante", r"ecole des cadres", r"اطار صحي"],
    "INFIRMIER": [r"\binfirmier", r"soins infirmiers", r"\bispits\b", r"ممرض"],
    "ING_GC": [r"genie civil", r"الهندسه المدنيه"],
    "ING": [r"ingenieur d'etat", r"diplome d'ingenieur", r"مهندس دوله"],
    "KINE": [r"kinesitherap", r"physiotherap", r"ترويض"],
    "PSY": [r"psycholog", r"اخصايي نفسي", r"علم النفس"],
    "TECH": [r"\btechnicien", r"تقني\b"],
    "TOURISME": [r"tourisme", r"سياحه"],
    "LICENCE": [r"\blicence\b", r"اجازه"],
}
# paramédical (infirmier, sage-femme, technicien de santé...) : profession hors médecine
PARA = [r"\binfirmi(er|ere)s?\b", r"soins infirmiers", r"sciences infirmieres", r"\bispits\b",
        r"professions infirmieres", r"sage[- ]femme", r"techniques? de sante", r"technicien(ne)? de sante",
        r"kinesitherap", r"ممرض", r"التمريض", r"المهن التمريضيه", r"مولده"]
# mentions d'une AUTRE personne (directeur de thèse, jury, doyen, signataire) : son rang ne compte pas
OTHER_PERSON = (r"sous la (direction|responsabilite|supervision)|direct(eur|rice) de (la )?these|encadr|supervis|"
                r"rapporteur|\bjury\b|\bvisa\b|signature|تحت اشراف|المشرف")
# bloc de signature (« Le Doyen / Pr Y / PES ») — sauf s'il s'agit de l'émetteur (« Le Doyen ... atteste que »)
SIGNATORY = r"\b(le|la) (doyen(ne)?|direct(eur|rice)|president(e)?|recteur|chef)\b|العميد|المدير|الرييس"
ISSUER = r"atteste|certifie|soussigne|يشهد"
# 3.40.3 (D-162) : « Je soussigné(e) Pr Y, Professeur de l'enseignement supérieur…, atteste que Dr X… » : le rang écrit
# entre « soussigné » (ou « Le Président… ») et le verbe « atteste / certifie » est celui du signataire
SIGNER = r"soussigne|الموقع(ه)? اسفله|" + SIGNATORY
VERB = r"atteste|certifie|declare|يشهد|تشهد"

PROF = {
    "DENT": [r"\(\s*(dent|md)\s*\)", r"medecine dentaire", r"chirurgien[- ]dentiste", r"\bdentiste\b", r"odontolog",
             r"طب الاسنان", r"طبيب اسنان", r"جراح(ي)? الاسنان"],
    "PHARM": [r"\(\s*pharm?\s*\)", r"doctorat en pharmacie", r"docteur en pharmacie", r"\bpharmacien", r"\bصيدلي\b", r"هييه الصيادله"],
    "MED": [r"\(\s*med\s*\)", r"doctorat (en|de) medecine(?! dentaire)", r"\bmedecin\b(?! colonel| general de brigade)",
            r"ordre national des medecins", r"الطبيبات و ?الاطباء", r"دكتوراه في الطب", r"\bطبيب\b(?! اسنان)"],
}
# pièces qui parlent de la personne (pas des signataires ni de la banque)
SOURCES = {"AUTORISATION", "ATT_TRAVAIL", "ATT_ORDRE", "CV", "DIPLOME", "AUTRE", "ENGAGEMENT"}  # pas le contrat (document UPM)
_P = {"AUTORISATION": 6, "ATT_TRAVAIL": 5, "ATT_ORDRE": 5, "DIPLOME": 4, "CONTRAT": 4, "CV": 3,
      "ENGAGEMENT": 2, "AUTRE": 1}
# pièces écrites et signées par la personne elle-même : « Je soussigné(e) » la désigne
OWN = {"ENGAGEMENT", "CV"}
# 3.41.1 (D-165, règle de l'utilisateur) : un rang qui n'est lu que sur le CV n'est pas justifié (pièces justificatives :
# autorisation, attestation de travail, attestation de l'Ordre, engagement, diplôme, autre pièce)
SELF_DECLARED = {"CV"}
# pièces dont la spécialité tranche la filière médecin / dentiste / pharmacien (3.41.3, D-167)
SPEC_PROOF = {"DIPLOME", "AUTORISATION", "ATT_TRAVAIL", "ATT_ORDRE"}
RANK_ORDER = ["PES", "HAB", "AGR", "PA", "EC", "CHARGE", "INSP", "ETRANGER"]
# 3.42.0 (D-168, refonte validée le 31/12/2026) : le CV et les diplômes ne donnent jamais le grade (les diplômes servent
# seulement à la filière). Le grade vient des attestations (travail, salaire), de l'autorisation, de l'attestation de
# l'Ordre, de l'engagement ou d'une autre pièce (arrêté…).
NO_RANK = {"CV", "DIPLOME"}
# liste fermée des grades que le moteur peut proposer : jamais un diplôme
PROPOSABLE = {"PES", "AGR", "HAB", "PA"}


ISSUER_DENT = [r"faculte de medecine dentaire", r"\bfmd[a-z]?\b", r"كليه طب الاسنان"]
ISSUER_PHARM = [r"faculte de pharmacie(?! et)"]
ISSUER_SANTE = [r"faculte de medecine", r"\bfmp[a-z]?\b", r"centre hospitalier", r"\bchu\b", r"\bchr\b", r"\bchp\b",
                r"\bhopital\b", r"ministere de la sante", r"delegation (du ministere|de la sante|provinciale)",
                r"institut pasteur", r"ecole nationale de sante publique", r"كليه الطب", r"المركز الاستشفايي",
                r"وزاره الصحه", r"المستشفى"]
ISSUER_NONSANTE = [r"faculte des sciences(?! de la sante| medicales| infirmieres)", r"faculte des lettres",
                   r"faculte des sciences juridiques", r"\bfsjes\b", r"faculte polydisciplinaire", r"\bfst\b",
                   r"\bfssm\b", r"faculte de (droit|langue|chariaa|theologie|l'education)", r"ecole normale superieure",
                   r"ecole nationale des sciences appliquees", r"\bensa\b", r"ecole nationale de commerce", r"\bencg\b",
                   r"ecole superieure de technologie", r"ecole nationale (d'architecture|superieure|forestiere|d'agriculture)",
                   r"institut agronomique", r"\bensam\b", r"ecole mohammadia", r"\bemi\b", r"\bensias\b",
                   r"كليه العلوم", r"كليه الاداب", r"كليه الحقوق", r"الكليه المتعدده التخصصات", r"المدرسه الوطنيه للعلوم",
                   r"المدرسه العليا للاساتذه", r"المدرسه العليا للتكنولوجيا"]
_ISSUER_PHRASE = (r"\b(le|la|monsieur le|madame la) (doyen(ne)?|direct(eur|rice)|president(e)?|recteur|chef d'etablissement)"
                  r"\b(.{0,120}?)(atteste|certifie|autorise|soussigne|$)")


def _issuer_category(text):
    """Catégorie d'un texte d'en-tête / de phrase d'émetteur : (catégorie, libellé) ou (None, None)."""
    hits = []
    for cat, pats in (("DENT", ISSUER_DENT), ("PHARM", ISSUER_PHARM), ("NONSANTE", ISSUER_NONSANTE),
                      ("SANTE", ISSUER_SANTE)):
        for x in pats:
            m = E.rx(x).search(text)
            if m:
                hits.append((m.start(), cat, m.group(0)))
    if not hits:
        return None, None
    hits.sort()
    return hits[0][1], hits[0][2]


def issuer_of(pages):
    """Établissement qui délivre l'attestation de travail ou l'autorisation : en-tête du document
    (premières lignes) et phrase « Le Doyen de la Faculté ... atteste que »."""
    for typ in ("AUTORISATION", "ATT_TRAVAIL"):
        for p in pages:
            if p["typ"] != typ:
                continue
            raw = [l for l in p["text"].splitlines() if l.strip()]
            flat = re.sub(r"\s+", " ", E.norm(" ".join(raw[:40])))
            m = E.rx(_ISSUER_PHRASE).search(flat)
            if m:
                cat, lab = _issuer_category(m.group(5) or "")
                if cat:
                    return cat, lab
            head = re.sub(r"\s+", " ", E.norm(" ".join(raw[:12])))
            cat, lab = _issuer_category(head)
            if cat:
                return cat, lab
    return None, None


def _rank_about_person(lines, pats, own=False):
    """Le rang est-il celui de la personne ? Non s'il est sur la ligne (ou juste après la ligne)
    d'un directeur de thèse, d'un jury, d'un doyen ou d'une signature."""
    for i, l in enumerate(lines):
        m = next((m for m in (E.rx(x).search(l) for x in pats) if m), None)
        if m:
            ctx = " ".join(lines[max(0, i - 2):i + 1])
            if E.rx(OTHER_PERSON).search(ctx):
                continue
            if E.rx(SIGNATORY).search(ctx) and not E.rx(ISSUER).search(ctx):
                continue
            if not own and _signer_rank(" ".join(lines[max(0, i - 3):i] + [l[:m.start()]])):
                continue
            return True
    return False


def _signer_rank(before):
    """Vrai si le texte qui précède le rang ouvre la présentation du signataire (« Je soussigné », « Le Président… »)
    sans que le verbe « atteste / certifie » soit encore venu : le rang est alors celui du signataire, pas de la
    personne dont parle la pièce (3.40.3, D-162)."""
    sig = [m.end() for m in E.rx(SIGNER).finditer(before)]
    if not sig:
        return False
    verb = [m.start() for m in E.rx(VERB).finditer(before)]
    return not verb or max(verb) < max(sig)


# 3.40.4 (D-163, anomalie signalée le 30/12/2026) : le sigle « PES » ne compte qu'écrit en capitales (« PES », « P.E.S. »),
# et pas sur une page non reconnue (« Autre ») : sur une carte d'immatriculation CNSS, un « pes » sorti du bruit de lecture
# (signature, tampon) faisait proposer « Professeur de l'enseignement supérieur ». Le titre écrit en toutes lettres compte
# toujours, sur toutes les pages.
_PES = re.compile(r"(?<![A-Za-z])P\.?E\.?S\.?(?![A-Za-z])")


def _acronym(text, typ):
    if typ == "AUTRE" or not text:
        return text or ""
    # 3.41.2 (D-166) : une page qui écrit le rang en toutes lettres (« أستاذ محاضر », « Professeur assistant »…) le donne ;
    # un « PES » isolé sur la même page (bruit de lecture d'une écriture manuscrite) ne le contredit pas
    t = re.sub(r"\s+", " ", E.norm(text))
    if any(E.rx(x).search(t) for f in ("AGR", "HAB", "PA") for x in FACTS[f]):
        return text
    return _PES.sub(" rangpes ", text)


def detect_facts(pages):
    """Renvoie (faits:set, profession:str|None, preuves:dict fait->type de pièce)."""
    facts, proof, rank_src = set(), {}, {}
    prof_score = {"DENT": 0, "PHARM": 0, "MED": 0}
    para_score = 0
    doc_pages = 0                                  # pages citant un doctorat ailleurs que comme doctorant
    for p in pages:
        if p["typ"] not in SOURCES:
            continue
        raw = _acronym(p["text"], p["typ"])
        t = re.sub(r"\s+", " ", E.norm(raw))
        lines = [re.sub(r"\s+", " ", E.norm(l)) for l in raw.splitlines()]
        doctorant_page = any(E.rx(x).search(t) for x in FACTS["DOCTORANT"])
        for f, pats in FACTS.items():
            if f in RANK_ORDER:
                if p["typ"] == "DIPLOME":
                    continue                       # un diplôme ne donne jamais le grade (D-168)
                # rang universitaire : seulement s'il qualifie la personne elle-même
                if doctorant_page:
                    continue                       # document d'un doctorant : le rang cité est celui de l'encadrant
                if not _rank_about_person(lines, pats, own=p["typ"] in OWN):
                    continue
            elif not any(E.rx(x).search(t) for x in pats):
                continue
            if f == "DOCTORAT" and doctorant_page:
                continue                           # « doctorant » n'est pas « docteur »
            facts.add(f)
            if f in RANK_ORDER:
                rank_src.setdefault(f, set()).add(p["typ"])
            if f not in proof or _P.get(p["typ"], 0) > _P.get(proof[f], 0):
                proof[f] = p["typ"]
        w = 3 if p["typ"] in ("DIPLOME", "ATT_ORDRE") else 1
        for k, pats in PROF.items():
            if any(E.rx(x).search(t) for x in pats):
                prof_score[k] += w
        if any(E.rx(x).search(t) for x in PARA):
            para_score += w
    # 3.41.1 (D-165, règle de l'utilisateur du 30/12/2026) : un rang lu seulement sur le CV n'est pas justifié : il doit
    # être appuyé par une pièce justificative
    for f, srcs in rank_src.items():
        if not srcs - SELF_DECLARED:
            facts.discard(f)
            proof.setdefault("_cv_seul", []).append(f)
    # un CV cite des rangs passés : on garde seulement le plus élevé
    ranks = [r for r in RANK_ORDER if r in facts]
    for r in ranks[1:]:
        if r in ("PES", "HAB", "AGR", "PA"):
            facts.discard(r)
    prof = None
    best = max(prof_score.values())
    # infirmier / paramédical : hors médecine, sauf diplôme de médecin, dentiste ou pharmacien prouvé
    if para_score and "DOC_MED" not in facts and not prof_score["DENT"] and not prof_score["PHARM"] \
            and para_score >= prof_score["MED"]:
        prof = "NONSANTE"
        proof["_prof"] = "paramédical (soins infirmiers, sage-femme, technicien de santé…)"
        facts.add("PARA")
        best = 0
    if best > 0:
        for k in ("DENT", "PHARM", "MED"):           # à égalité : dentiste > pharmacien > médecin
            if prof_score[k] == best:
                prof = k
                proof["_prof"] = "mention explicite"
                break
    # pas de mot « médecin/dentiste/pharmacien » : on déduit la profession de la spécialité
    if not prof:
        specs = []
        for p in sorted((p for p in pages if p["typ"] in SOURCES),
                        key=lambda p: -_P.get(p["typ"], 0)):
            sp = E.specialite_in(p["text"])
            if sp:
                specs.append(sp)
        if specs:
            sp = specs[0]
            grp = next((g for g, lst in C.SPEC_GROUP.items() if sp in lst), "MED")
            prof = {"MED": "MED", "DENT": "DENT", "PHARM": "PHARM", "BIO": "MED_OR_PHARM", "PARA": "NONSANTE"}[grp]
            if grp == "PARA":
                facts.add("PARA")
            proof["_prof"] = f"déduit de la spécialité « {sp} »"
    # 3.41.3 (D-167, anomalie signalée le 31/12/2026) : la spécialité écrite sur un diplôme de spécialité (ou une pièce
    # justificative qui le cite) tranche la filière : un ophtalmologue est médecin, même si le CV parle de médecine
    # dentaire (jury, encadrement)
    if prof in ("MED", "DENT", "PHARM"):
        for p in sorted((p for p in pages if p["typ"] in SPEC_PROOF), key=lambda p: -_P.get(p["typ"], 0)):
            t = re.sub(r"\s+", " ", E.norm(p["text"]))
            if not any(E.rx(x).search(t) for x in FACTS["SPEC"]):
                continue
            sp = E.specialite_in(p["text"])
            if not sp or sp == "Chirurgie (autre)":
                continue
            grp = next((g for g, lst in C.SPEC_GROUP.items() if sp in lst), "MED")
            if grp in ("MED", "DENT", "PHARM") and grp != prof:
                prof = grp
                proof["_prof"] = f"déduit de la spécialité « {sp} » du diplôme"
            break
    # sinon : d'après la faculté / l'établissement
    if not prof:
        alltxt = " ".join(re.sub(r"\s+", " ", E.norm(p["text"])) for p in pages if p["typ"] in SOURCES)
        if E.rx(r"faculte de medecine dentaire|كليه طب الاسنان|\bfmd[rc]\b").search(alltxt):
            prof, proof["_prof"] = "DENT", "déduit de la faculté (médecine dentaire)"
        elif E.rx(r"faculte de pharmacie").search(alltxt):
            prof, proof["_prof"] = "PHARM", "déduit de la faculté (pharmacie)"
        elif E.rx(r"faculte de medecine|كليه الطب|\bfmp[a-z]\b|\bchu\b").search(alltxt):
            prof, proof["_prof"] = "MED_OR_PHARM", "déduit de la faculté de médecine et de pharmacie"
        elif any(E.rx(k).search(alltxt) for k in C.NON_SANTE_KW):
            prof, proof["_prof"] = "NONSANTE", "discipline hors santé"
    # l'établissement qui délivre l'attestation de travail / l'autorisation tranche (règle validée) :
    # faculté de médecine, pharmacie, médecine dentaire, hôpital -> grade lié à la santé ;
    # faculté des sciences, lettres, droit, école d'ingénieurs... -> non-médecin, quelle que soit la spécialité
    iss, iss_label = issuer_of(pages)
    if iss == "NONSANTE":
        prof, proof["_prof"] = "NONSANTE", f"établissement émetteur : {iss_label} (hors médecine)"
        for f in ("MED", "DENT", "PHARM", "MED_OR_PHARM"):
            facts.discard(f)
    elif iss in ("DENT", "PHARM", "SANTE") and prof != "NONSANTE" or (iss and prof == "NONSANTE"
                                                                       and "PARA" not in facts):
        if iss == "DENT" and prof in (None, "MED_OR_PHARM", "NONSANTE"):
            prof, proof["_prof"] = "DENT", f"établissement émetteur : {iss_label}"
        elif iss == "PHARM" and prof in (None, "MED_OR_PHARM", "NONSANTE"):
            prof, proof["_prof"] = "PHARM", f"établissement émetteur : {iss_label}"
        elif prof in (None, "NONSANTE"):
            prof, proof["_prof"] = "MED_OR_PHARM", f"établissement émetteur : {iss_label}"
    facts.add(prof or "PROF_INCONNUE")
    if "DOC_MED" in facts or prof in ("MED", "PHARM", "MED_OR_PHARM"):
        facts.discard("DOCTORAT")                     # le doctorat est déjà médical
    return facts, prof, proof


# ----------------------------------------------------------------------------- règles
HEALTH = {"MED", "DENT", "PHARM", "MED_OR_PHARM"}


PROF_OK = {
    "MED": {"MED", "MED_OR_PHARM", "PROF_INCONNUE"},
    "PHARM": {"PHARM", "MED_OR_PHARM", "PROF_INCONNUE"},
    "DENT": {"DENT", "PROF_INCONNUE"},
    "NONMED": {"NONSANTE", "PROF_INCONNUE"},     # « non-médecin » seulement sur preuve positive
}


def _prof_rule(rank, prof):
    if prof is None:
        return lambda f: rank in f
    ok = PROF_OK[prof]
    return lambda f: rank in f and bool(f & ok)


def rule_for_label(label):
    """Associe un libellé de la table à (clé, niveau, prédicat, spécificité)."""
    n = E.norm(label)
    prof = None
    if re.search(r"non[- ]?medecin", n):
        prof = "NONMED"
    elif re.search(r"dentiste", n):
        prof = "DENT"
    elif re.search(r"pharmacien", n):
        prof = "PHARM"
    elif re.search(r"medecin", n):
        prof = "MED"
    if re.search(r"enseignement superieur|^pes\b", n):
        return ("PES", prof), 1, _prof_rule("PES", prof), 10 if prof else 5
    if re.search(r"agrege", n):
        return ("AGR", prof), 1, _prof_rule("AGR", prof), 10 if prof else 5
    if re.search(r"professeur assistant|^pa\b", n):
        return ("PA", prof), 1, _prof_rule("PA", prof), 10 if prof else 5
    if re.search(r"habilite", n):
        return ("HAB", None), 1, _prof_rule("HAB", None), 5
    if re.search(r"enseignant[- ]chercheur", n):
        return ("EC", None), 1, lambda f: "EC" in f, 4
    if re.search(r"charge(e)? d'enseignement", n):
        return ("CHARGE", None), 1, lambda f: "CHARGE" in f, 4
    if re.search(r"inspecteur", n):
        return ("INSP", None), 1, lambda f: "INSP" in f, 4
    if re.search(r"etranger", n):
        return ("ETRANGER", None), 1, lambda f: "ETRANGER" in f, 4
    if re.search(r"sante publique", n):
        return ("MSP", None), 2, lambda f: "PUB_SANTE" in f and "MED" in f, 5
    if re.search(r"dentiste specialiste", n):
        return ("DENT_SPEC", None), 3, lambda f: "DENT" in f and "SPEC" in f, 9
    if re.search(r"\bdentiste\b", n):
        return ("DENT", None), 3, lambda f: "DENT" in f, 8
    if re.search(r"doctorat specialite|specialite en medecine", n):
        return ("DOC_SPEC", None), 3, lambda f: bool(f & {"MED", "PHARM", "MED_OR_PHARM"}) and "SPEC" in f, 9
    if re.search(r"doctorat en medecine|medecine et pharmacie", n):
        return ("DOC_MED", None), 3, lambda f: bool(f & {"MED", "PHARM", "MED_OR_PHARM"}) or "DOC_MED" in f, 8
    if re.search(r"cadre de sante", n):
        return ("CADRE_SANTE", None), 3, lambda f: "CADRE_SANTE" in f, 7
    if re.search(r"architecte d'interieur", n):
        return ("ARCHI_INT", None), 3, lambda f: "ARCHI_INT" in f, 7
    if re.search(r"architecte", n):
        return ("ARCHI", None), 3, lambda f: "ARCHI" in f and "ARCHI_INT" not in f, 7
    if re.search(r"avocat", n):
        return ("AVOCAT", None), 3, lambda f: "AVOCAT" in f, 7
    if re.search(r"ingenieur", n) and re.search(r"hors", n):
        return ("ING", None), 3, lambda f: "ING" in f and "ING_GC" not in f, 7
    if re.search(r"ingenieur", n):
        return ("ING_GC", None), 3, lambda f: "ING" in f and "ING_GC" in f, 7
    if re.search(r"kinesi", n):
        return ("KINE", None), 3, lambda f: "KINE" in f, 7
    if re.search(r"psycholog", n):
        return ("PSY", None), 3, lambda f: "PSY" in f, 7
    if re.search(r"desa.*ens|langue", n) and re.search(r"desa|ens|doctorant", n) and not n.startswith("master"):
        return ("DESA_LANGUE", None), 3, lambda f: "LANGUE" in f and bool(f & {"DESA", "ENS", "DOCTORANT"}), 6
    if re.search(r"master.*langue", n):
        return ("MASTER_LANGUE", None), 3, lambda f: "LANGUE" in f and "MASTER" in f, 6
    if re.search(r"^doctorat$", n.strip()):
        return ("DOCTORAT", None), 3, lambda f: "DOCTORAT" in f and not (f & HEALTH), 6
    if re.search(r"master|desa|dea|doctorant", n):
        return ("MASTER", None), 3, lambda f: bool(f & {"MASTER", "DESA", "DOCTORANT"}), 4
    if re.search(r"infirmier", n):
        return ("INFIRMIER", None), 3, lambda f: "INFIRMIER" in f, 5
    if re.search(r"technicien", n):
        return ("TECH", None), 3, lambda f: "TECH" in f, 3
    if re.search(r"tourisme", n):
        return ("TOURISME", None), 3, lambda f: "TOURISME" in f, 3
    return None, None, None, 0


# un grade « dominé » n'est pas accepté si le grade supérieur est prouvé
DOMINATES = {("DOC_SPEC", None): [("DOC_MED", None)], ("DENT_SPEC", None): [("DENT", None)],
             ("DOCTORAT", None): [("MASTER", None)], ("ARCHI_INT", None): [], }


class GradeTable:
    def __init__(self, rows):
        self.rows = []                    # (fr, ar, key, niveau, prédicat, spécificité)
        for fr, ar in rows:
            if not fr:
                continue
            key, lvl, pred, spec = rule_for_label(fr)
            self.rows.append((fr.strip(), (ar or "").strip(), key, lvl, pred, spec))

    @classmethod
    def load(cls, path):
        from openpyxl import load_workbook
        ws = load_workbook(path, read_only=True).worksheets[0]
        rows = []
        for i, r in enumerate(ws.iter_rows(values_only=True)):
            if i == 0 and r and str(r[0] or "").strip().lower().startswith("grade"):
                continue
            if r and r[0]:
                rows.append((str(r[0]), str(r[1]) if len(r) > 1 and r[1] else ""))
        return cls(rows)

    # -------------------------------------------------------------- SI -> ligne de la table
    def match(self, si_grade):
        if not si_grade or not str(si_grade).strip():
            return None, 0
        from rapidfuzz import fuzz
        s = E.norm(str(si_grade)).strip()
        best, score = None, 0
        for row in self.rows:
            for lab in (row[0], row[1]):
                if not lab:
                    continue
                l = E.norm(lab).strip()
                sc = 100 if l == s else max(fuzz.ratio(s, l), fuzz.token_sort_ratio(s, l) - 3)
                if sc > score:
                    best, score = row, sc
        return (best, score) if score >= 82 else (None, score)

    # -------------------------------------------------------------- verdict
    def check(self, si_grade, pages):
        """Renvoie dict(verdict, proposé, note, conf)."""
        facts, prof, proof = detect_facts(pages)
        possible = [r for r in self.rows if r[4] and r[4](facts)]
        level = min((r[3] for r in possible), default=None)
        top = [r for r in possible if r[3] == level]
        # retire les grades dominés et les grades génériques quand une version précise existe
        keys = {r[2] for r in top}
        drop = set()
        for r in top:
            for d in DOMINATES.get(r[2], []):
                drop.add(d)
            if r[2] and r[2][1] is None and any(k[0] == r[2][0] and k[1] for k in keys) \
                    and "Indemnit" not in r[0]:
                drop.add(r[2])
        top = [r for r in top if r[2] not in drop]
        top.sort(key=lambda r: -r[5])
        proposed = None
        for r in top:                                     # proposition = ligne la plus précise
            if "Indemnit" not in r[0] and r[2] and r[2][0] in PROPOSABLE:     # liste fermée (D-168)
                proposed = r[0]
                break
        uncertain = bool(facts & {"PROF_INCONNUE", "MED_OR_PHARM"})
        if uncertain and proposed:
            rank = next((r[2][0] for r in top if r[0] == proposed), None)
            # libellés EXACTS de la table de correspondance (jamais une formulation recomposée)
            labels = []
            for r in top:
                if r[2] and r[2][0] == rank and r[2][1] and "Indemnit" not in r[0] and r[0] not in labels:
                    labels.append(r[0])
            if len(labels) > 1:
                proposed = " ou ".join(f"« {l} »" for l in labels) + " (profession à vérifier)"
        found = self._describe(facts, prof, proof)
        row, sc = self.match(si_grade)
        si_txt = str(si_grade).strip() if si_grade else ""
        if not si_txt:
            if proposed:
                return {"verdict": f"Non conforme → proposé : {proposed}", "etat": "KO",
                        "note": f"Grade SI absent ; pièces : {found}", "proposed": proposed}
            return {"verdict": "Non justifié (grade SI absent)", "etat": "NJ",
                    "note": "Grade SI absent et non déterminable à partir des pièces", "proposed": None}
        if row is None:
            pre = f"grade SI « {si_txt} » absent de la table des grades"
            if proposed:
                return {"verdict": f"Non conforme → proposé : {proposed}", "etat": "KO",
                        "note": f"{pre} ; pièces : {found}", "proposed": proposed}
            return {"verdict": "Non justifié", "etat": "NJ", "note": pre, "proposed": None}
        if row[2] is None:
            return {"verdict": "Non justifié (règle inconnue : contrôle manuel)", "etat": "NJ",
                    "note": f"aucune règle pour « {row[0]} » ; pièces : {found}", "proposed": None}
        ok_keys = {r[2] for r in top}
        if row[2] in ok_keys:
            if uncertain and row[2][1]:
                return {"verdict": "Conforme (profession non vérifiée)", "etat": "OK",
                        "note": f"rang confirmé, profession non lisible dans les pièces ; pièces : {found}",
                        "proposed": None}
            return {"verdict": "Conforme", "etat": "OK", "note": "", "proposed": None}
        if proposed:
            why = "le grade SI est confirmé mais un grade prioritaire est prouvé" if row[4](facts) \
                else "le grade SI n'est pas confirmé par les pièces"
            return {"verdict": f"Non conforme → proposé : {proposed}", "etat": "KO",
                    "note": f"Grade SI « {row[0]} » : {why} ; pièces : {found}", "proposed": proposed}
        # 3.42.0 (D-168) : sans pièce fiable qui donne un grade clair, rien n'est proposé : la fiche est à vérifier
        return {"verdict": "Non justifié – à vérifier", "etat": "NJ",
                "note": f"Grade SI « {row[0]} » : aucune pièce fiable (attestation, autorisation…) ne le confirme ; "
                        f"pièces : {found}", "proposed": None}

    @staticmethod
    def _describe(facts, prof, proof):
        lab = {"PES": "PES", "AGR": "professeur agrégé", "HAB": "professeur habilité", "PA": "professeur assistant",
               "EC": "enseignant-chercheur", "CHARGE": "chargé(e) d'enseignement", "INSP": "inspecteur",
               "PUB_SANTE": "employeur public de santé", "SPEC": "diplôme de spécialité",
               "DOC_MED": "doctorat médecine/pharmacie", "DOCTORAT": "doctorat", "MASTER": "master",
               "DESA": "DESA/DEA", "DOCTORANT": "doctorant", "ARCHI": "architecte", "ARCHI_INT": "architecte d'intérieur",
               "AVOCAT": "avocat", "CADRE_SANTE": "cadre de santé", "INFIRMIER": "infirmier", "ING": "ingénieur d'État",
               "ING_GC": "génie civil", "KINE": "kinésithérapeute", "PSY": "psychologue", "TECH": "technicien",
               "LANGUE": "langue", "TOURISME": "tourisme", "PARA": "paramédical"}
        from .config import DOC_LABEL
        parts = []
        if prof:
            lab_p = {"MED": "médecin", "DENT": "médecin dentiste", "PHARM": "pharmacien",
                     "MED_OR_PHARM": "médecin ou pharmacien", "NONSANTE": "hors santé"}[prof]
            src = proof.get("_prof")
            parts.append(f"{lab_p} ({src})" if src and src != "mention explicite" else lab_p)
        else:
            parts.append("profession non déterminée")
        for f in ["PES", "HAB", "AGR", "PA", "EC", "CHARGE", "INSP", "PUB_SANTE", "SPEC", "DOC_MED", "DOCTORAT",
                  "DESA", "MASTER", "DOCTORANT", "ARCHI_INT", "ARCHI", "AVOCAT", "CADRE_SANTE", "ING", "ING_GC",
                  "INFIRMIER", "KINE", "PSY", "TECH", "TOURISME", "LANGUE"]:  # noqa
            if f in facts:
                parts.append(f"{lab[f]} ({DOC_LABEL.get(proof.get(f), '?')})")
        if proof.get("_cv_seul"):
            parts.append(", ".join(lab[f] for f in proof["_cv_seul"]) + " lu seulement sur le CV, sans pièce justificative"
                         " (non retenu)")
        return ", ".join(parts) if parts else "aucun élément de grade lisible"


_TABLE = None


def table(app_dir=None):
    """Charge la table (Table_grades_FR_AR.xlsx à côté du programme)."""
    global _TABLE
    if _TABLE is None:
        cands = []
        if app_dir:
            cands += [os.path.join(app_dir, "Table_grades_FR_AR.xlsx"),
                      os.path.join(os.path.dirname(app_dir), "Table_grades_FR_AR.xlsx")]
        here = os.path.dirname(os.path.abspath(__file__))
        cands += [os.path.join(here, "..", "Table_grades_FR_AR.xlsx"),
                  os.path.join(here, "..", "..", "Table_grades_FR_AR.xlsx")]
        for c in cands:
            if os.path.isfile(c):
                _TABLE = GradeTable.load(c)
                _TABLE.path = os.path.abspath(c)
                break
        if _TABLE is None:
            raise FileNotFoundError("Table des grades « Table_grades_FR_AR.xlsx » introuvable à côté du programme.")
    return _TABLE
