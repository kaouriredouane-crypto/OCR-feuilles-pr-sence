"""Profils à créer à partir des fichiers importés (3.31, D-144).

Des fichiers « non attribués » ou « en réserve » portent souvent le nom d'un enseignant qui n'a pas encore de profil.
Ce module regroupe ces fichiers par personne et propose le nom et le prénom à créer. Rien n'est créé sans l'utilisateur.

- Nom retenu : 2 à 5 mots du nom du fichier, sinon du dossier parent le plus proche, une fois retirés les mots qui
  décrivent la pièce (« CIN », « autorisation », « DSH », mois…), les titres et les noms de départements.
- Ordre nom / prénom : mots en MAJUSCULES = nom ; sinon noms et prénoms déjà connus dans la base ; sinon « nom d'abord »,
  marqué « ordre à vérifier ».
- Même personne = mêmes mots, sans tenir compte de l'ordre, des accents ni de la casse. Un nom seulement très proche n'est
  jamais regroupé : il est signalé.
- L'export Excel est fait pour être communiqué : ni CIN ni RIB, seulement « CIN lue : oui / non ».
"""
import re
from collections import Counter

from ocr_dossiers import config as C
from ocr_dossiers import extract as E

from . import bundles, profiles
from .si_import import name_key

NOISE = set("""
 autorisation autorisations dsh declaration declarations honneur attestation attestations contrat contrats convention
 conventions engagement engagements cin cine cnie carte cartes nationale national identite passeport rib ribs iban banque
 bancaire releve compte cv curriculum vitae diplome diplomes doctorat doctorats certificat certificats decision arrete
 ordre medecins medecin pharmaciens chirurgiens conseil travail retraite demission nomination affectation autres autre
 dossier dossiers document documents doc docs piece pieces fichier fichiers scan scans scanne scannes numerise numerises
 image images img photo photos page pages copie copies copy original originaux signe signes signee signees legalise
 legalises legalisee non final finale definitif definitive nouveau nouveaux nouvelle nouvelles ancien version maj vf ok bis
 recto verso annee annees universitaire universitaires semestre vacataire vacataires vacation vacations enseignant
 enseignants enseignement professeur professeurs prof encadrement encadrant encadrants stage stages stagiaires heures
 universite faculte fac ecole institut hopital clinique chu ministere public prive militaire et de du des la le les au aux
 en par pour avec sur sans dans avenant avenants liste listes janvier fevrier mars avril mai juin juillet aout septembre
 octobre novembre decembre pdf jpg jpeg png docx zip whatsapp camscanner complet complets incomplet recu recus envoi
 mail email drive partage lot lots divers vrac dr pr mr mme mlle monsieur madame docteur
""".split())
# mots descriptifs qui sont aussi des noms de famille ou des prénoms possibles : gardés si rien d'autre n'a été trouvé
WEAK = set("""nouveau nouveaux nouvelle nouvelles ancien mars avril mai carte original final complet image public prive
 conseil ordre page bis hopital ecole banque stage docteur honneur""".split())
PARTICLES = {"el", "al", "ait", "ben", "bent", "bou", "ibn", "abou", "oulad", "ould", "moulay", "sidi", "lalla", "ouled"}
_WORD = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*")
MAX_NEAR = 3


def _fold(w):
    return re.sub(r"[^a-z]", "", E.strip_accents(w).lower())


def _words(segment, noise):
    """Mots du segment qui peuvent faire partie d'un nom de personne."""
    out = []
    for w in _WORD.findall(segment):
        parts = re.split(r"[-]", w)
        if len(parts) > 1 and any(_fold(p) in noise for p in parts):       # « DSH-NOM » : tirets de séparation
            out += [p for p in parts if _fold(p) not in noise and len(_fold(p)) >= 2]
        elif _fold(w) not in noise and len(_fold(w)) >= 2:                 # initiales et mots non latins ignorés
            out.append(w)
    return out


class Names:
    """Noms, prénoms et départements déjà connus (aident à séparer le nom du prénom)."""

    def __init__(self, db):
        self.nom, self.prenom, self.by_key = Counter(), Counter(), {}
        soft = set()
        for t in db.q("SELECT id, nom, prenom, departement, name_key, status FROM teacher WHERE status<>'fusionné'"):
            self.nom.update({_fold(w) for w in _WORD.findall(t["nom"] or "")})
            self.prenom.update({_fold(w) for w in _WORD.findall(t["prenom"] or "")})
            if t["name_key"]:
                self.by_key.setdefault(t["name_key"], []).append(t)
        for r in db.q("SELECT DISTINCT departement AS a, pole AS b FROM teacher"):
            soft |= {_fold(w) for v in (r["a"], r["b"]) for w in _WORD.findall(v or "")}
        self.noise = NOISE | {w for w in soft if len(w) >= 4 and not self.nom[w] and not self.prenom[w]}

    def split(self, words):
        """(nom, prénom, sûr) ; l'ordre est « sûr » s'il vient des majuscules ou des noms déjà connus."""
        up = [len(w) > 1 and w.isupper() for w in words]
        k = sum(up)
        if 0 < k < len(words) and (all(up[:k]) or all(up[-k:])):
            a, b = (words[:k], words[k:]) if all(up[:k]) else (words[-k:], words[:-k])
            return _nom(a), _prenom(b), True
        base = 1
        while base < len(words) - 1 and _fold(words[base - 1]) in PARTICLES:
            base += 1

        def lean(w):                               # +1 : connu comme nom ; -1 : connu comme prénom
            f = _fold(w)
            return (self.nom[f] > self.prenom[f]) - (self.nom[f] < self.prenom[f])
        best = None
        for i in range(1, len(words)):
            for a, b, first in ((words[:i], words[i:], True), (words[i:], words[:i], False)):
                pts = sum(map(lean, a)) - sum(map(lean, b)) + (0.5 if first and i == base else 0)
                if best is None or pts > best[0]:
                    best = (pts, a, b)
        assert best is not None
        return _nom(best[1]), _prenom(best[2]), best[0] >= 2


def _nom(words):
    return " ".join(words).upper()


def _prenom(words):
    s = " ".join(words)
    return s.title() if s.isupper() or s.islower() else s


def person_words(rel_path, noise):
    segs = [s for s in re.split(r"[/\\]", rel_path or "") if s]
    if len(segs) > 2 and segs[0] == "Ajouts manuels":         # rangement interne des pièces ajoutées sur une fiche
        segs = segs[2:]
    if not segs:
        return None
    segs[-1] = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", segs[-1])
    for skip in (noise, noise - WEAK):
        for s in reversed(segs):
            w = _words(s, skip)
            if 2 <= len(w) <= 5 and (skip is noise or sum(_fold(x) not in WEAK for x in w) == len(w) - 1):
                return w
    return None


def _files(db):
    from . import reserve
    ids = {r["id"]: False for r in bundles.unassigned(db)}
    ids.update({d["id"]: True for d in reserve.reserved_docs(db)})
    if not ids:
        return []
    rows = db.q("SELECT d.id, d.rel_path, d.size, d.ext, d.cache_key, d.bundle_id, d.file_date, d.arrived_at, "
                "b.imported_at FROM document d LEFT JOIN source_bundle b ON b.id=d.bundle_id WHERE d.replaced_by IS NULL "
                "ORDER BY d.rel_path")
    return [dict(r, reserve=ids[r["id"]]) for r in rows if r["id"] in ids]


def groups(db, near=True):
    """(groupes, nombre de fichiers sans nom reconnaissable). near=False : sans la recherche des noms proches."""
    if not db.val("SELECT 1 FROM si_import WHERE state='validé' LIMIT 1"):
        return [], 0                               # avant le premier extrait SI, tout serait « à créer »
    files = _files(db)
    if not files:
        return [], 0
    names = Names(db)
    by_key, unnamed = {}, 0
    for f in files:
        w = person_words(f["rel_path"], names.noise)
        if not w:
            unnamed += 1
            continue
        nom, prenom, sure = names.split(w)
        g = by_key.setdefault(name_key(nom, prenom), {"files": [], "sure": False, "nom": nom, "prenom": prenom})
        if sure and not g["sure"]:
            g.update(nom=nom, prenom=prenom, sure=True)
        g["files"].append(f)
    out = []
    for key, g in by_key.items():
        out.append({"key": key, "nom": g["nom"], "prenom": g["prenom"], "sure": g["sure"], "files": g["files"],
                    "existing": [_person(t) for t in names.by_key.get(key, [])], "near": [], "near_new": []})
    if near:
        _near(db, out, names)
    out.sort(key=lambda g: (all(f["reserve"] for f in g["files"]), g["nom"], g["prenom"]))      # réserve en dernier
    return out, unnamed


def _person(t):
    return {"id": t["id"], "nom": t["nom"], "prenom": t["prenom"], "departement": t["departement"], "status": t["status"]}


def _near(db, out, names):
    """Signale les noms très proches : enseignants existants, ou autre groupe (faute de frappe probable)."""
    from rapidfuzz import fuzz, process

    from .reserve import R_NAME
    known = [k for k, ts in names.by_key.items() if any(t["status"] in ("actif", "sorti") for t in ts)]
    keys = [g["key"] for g in out]
    prop = {}
    for r in db.q("SELECT m.document_id, m.reason, t.id, t.nom, t.prenom, t.departement, t.status FROM reserve_match m "
                  "JOIN teacher t ON t.id=m.teacher_id WHERE m.state='proposé' AND t.status='actif'"):
        prop.setdefault(r["document_id"], []).append(r)
    for g in out:
        found = {}
        for f in g["files"]:
            for t in prop.get(f["id"], []):
                # nom d'une autre personne citée dans la pièce (signataire…) : pas une piste si le fichier porte un autre nom
                if t["reason"] == R_NAME and not _share_word(g, t):
                    continue
                found[t["id"]] = dict(_person(t), why=t["reason"])
        for k, _s, _i in process.extract(g["key"], known, scorer=fuzz.ratio, score_cutoff=86, limit=MAX_NEAR):
            for t in names.by_key[k]:
                if k != g["key"] and t["status"] in ("actif", "sorti"):
                    found[t["id"]] = _person(t)
        g["near"] = list(found.values())[:MAX_NEAR]
        g["near_new"] = [out[i]["nom"] + " " + out[i]["prenom"] for k, _s, i in
                         process.extract(g["key"], keys, scorer=fuzz.ratio, score_cutoff=86, limit=MAX_NEAR + 1)
                         if k != g["key"]]


def _share_word(g, t):
    from rapidfuzz import fuzz
    a, b = ({_fold(w) for w in _WORD.findall(f"{x['nom'] or ''} {x['prenom'] or ''}")} for x in (g, t))
    return any(fuzz.ratio(x, y) >= 80 for x in a for y in b if len(x) >= 3 and len(y) >= 3)


def remarks(g):
    out = []
    for t in g["existing"]:
        lab = f"{t['nom']} {t['prenom']}"
        if t["status"] in ("actif", "sorti"):
            out.append(f"un profil {'« sorti » ' if t['status'] == 'sorti' else ''}à ce nom existe déjà : {lab}")
        else:
            out.append(f"un profil à ce nom a été {t['status']}")
    out += [f"{t.get('why') or 'nom très proche d’un enseignant existant'} : {t['nom']} {t['prenom']}" for t in g["near"]]
    out += [f"nom très proche d'un autre profil à créer : {n}" for n in g["near_new"]]
    if not g["sure"]:
        out.append("ordre nom / prénom à vérifier")
    if all(f["reserve"] for f in g["files"]):
        out.append("fichier(s) en réserve")
    return out


def listing(db):
    out, unnamed = groups(db)
    keep = ("id", "rel_path", "size", "ext", "bundle_id", "file_date", "arrived_at", "imported_at", "reserve")
    res = []
    for g in out:
        first, files = {}, []
        for f in g["files"]:                       # 3.33 : même contenu rangé à deux endroits → affiché une seule fois
            x = dict({k: f[k] for k in keep}, same_as=first.setdefault(f["cache_key"], f["id"]))
            x["same_as"] = None if x["same_as"] == f["id"] else x["same_as"]
            files.append(x)
        res.append(dict(g, files=files, remarks=remarks(g)))
    return {"groups": res, "unnamed": unnamed}


def count_for_bundle(db, bid):
    return sum(1 for g in groups(db, near=False)[0] if any(f["bundle_id"] == bid for f in g["files"]))


def read_info(state, files):
    """Ce que l'OCR a déjà lu dans ces fichiers : types de pièces, n° de CIN (s'il est le même partout)."""
    from .ocr_queue import cache_get
    from .pages import kept, removed
    types, cins, n = set(), set(), 0
    gone = removed(state.db, [f["id"] for f in files])
    for f in files:
        pages = kept(cache_get(state, f["cache_key"]), gone.get(f["id"]))
        if not isinstance(pages, list) or not pages:
            continue
        n += 1
        for p in pages:
            text = p.get("text") or ""
            typ = E.classify(text, f["rel_path"])[0]
            if typ != "AUTRE":
                types.add(C.DOC_LABEL[typ])
            cin = E.cin_from_front(text) if typ == "CIN" else E.cin_labelled(text)
            if cin:
                cins.add(cin)
    return {"read": n, "types": sorted(types), "cin": next(iter(cins)) if len(cins) == 1 else "", "cin_seen": bool(cins)}


def options(db):
    """Valeurs déjà utilisées, proposées à la saisie (l'utilisateur peut en taper une nouvelle, sauf pour le grade)."""
    from ..db import loads
    from . import referentials, results
    spec = set(C.SPECIALITES)
    for r in db.q("SELECT DISTINCT new_value FROM override WHERE field='specialite' AND active=1"):
        v = loads(r["new_value"])
        if v:
            spec.add(str(v))
    return {"departements": results.departments(db), "poles": results.poles(db), "specialites": sorted(spec),
            "grades": [g["fr"] for g in referentials.current(db, "grades")]}


def homonyms(db, nom, prenom):
    return [_person(t) for t in db.q("SELECT id, nom, prenom, departement, status FROM teacher WHERE name_key=? AND "
                                     "status IN ('actif','sorti')", (name_key(nom or "", prenom or ""),))]


def create(db, items):
    """Crée les profils et leur rattache les fichiers indiqués (sortis de la réserve). Renvoie les identifiants."""
    from . import reserve
    seen = set()
    for it in items:                               # tout est contrôlé avant la première écriture
        d = profiles.check(db, it)
        for k in ("cin", "matricule", "passeport"):
            if d[k] and (k, d[k]) in seen:
                raise ValueError("Le même identifiant est saisi pour deux profils.")
            seen.add((k, d[k]))
    free = {f["id"] for f in _files(db)}
    tids = []
    for it in items:
        tid = profiles.create(db, it, rematch=False)
        tids.append(tid)
        docs = [d for d in it.get("doc_ids") or [] if d in free]
        for d in docs:
            bundles.assign(db, d, tid)
        free -= set(docs)
        reserve.release(db, docs)
    bundles.rematch(db)
    return tids


def to_xlsx(state, out_groups, out_path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from ..logs import mask_text
    from .import_report import _fr
    wb = Workbook()
    ws = wb.active
    ws.title = "Profils à créer"
    cols = [("Nom", 22), ("Prénom", 22), ("N° de CIN", 14), ("Département d'attache", 26), ("Pôle", 20),
            ("Spécialité", 24), ("Grade", 28), ("Nombre de fichiers", 11), ("Pièces reconnues", 34), ("CIN lue", 10),
            ("Fichiers", 60), ("Date d'import", 17), ("Arrivé sur ce PC", 17), ("Remarque", 46)]
    ws.append(["Enseignants sans profil : liste des profils à créer"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([f"{len(out_groups)} enseignant(s). Colonnes en jaune : à compléter. Nom et prénom déduits du nom des "
               "fichiers, à vérifier. Aucun numéro de CIN ni de RIB n'est indiqué."])
    ws.append([])
    ws.append([c for c, _w in cols])
    for c in ws[4]:
        c.font = Font(bold=True)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    yellow = PatternFill("solid", fgColor="FFF2CC")
    for g in out_groups:
        info = read_info(state, g["files"])
        types = ", ".join(info["types"]) or ("non reconnues" if info["read"] else "pas encore lues")
        last_imp = max((f["imported_at"] or "" for f in g["files"]), default="")
        last_arr = max((f["arrived_at"] or "" for f in g["files"]), default="")
        ws.append([g["nom"], g["prenom"], "", "", "", "", "", len(g["files"]), types, "oui" if info["cin_seen"] else "non",
                   "\n".join(mask_text(f["rel_path"]) for f in g["files"]), _fr(last_imp), _fr(last_arr),
                   " ; ".join(remarks(g))])
        for i, c in enumerate(ws[ws.max_row], 1):
            c.alignment = Alignment(wrap_text=True, vertical="top")
            if isinstance(c.value, str):
                c.data_type = "s"                  # un nom de fichier commençant par « = » n'est pas une formule
            if 3 <= i <= 7:
                c.fill = yellow
    for i, (_c, w) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "C5"
    wb.save(out_path)
