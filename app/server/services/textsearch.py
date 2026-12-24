"""Recherche dans le texte des pièces (3.30, D-141).

- Index séparé `data/recherche.db`, chiffré avec la clé de la base (SQLCipher). Il ne contient que des mots normalisés et
  leurs positions, pas le texte des pages ; l'extrait affiché est relu dans le cache OCR chiffré.
- Il n'est PAS sauvegardé : absent, abîmé ou d'une autre clé (restauration), il est refait en arrière-plan à partir des
  lectures déjà faites. Aucune relecture OCR.
- CIN et RIB : retrouvés par leur numéro (entier ou en partie), masqués dans les extraits (4 derniers caractères).
- La demande de l'utilisateur n'est jamais écrite dans un journal (elle peut contenir un nom ou un numéro).
"""
import logging
import os
import re
import threading

from ocr_dossiers import extract as E
from sqlcipher3 import dbapi2 as sqlcipher

from .. import paths

log = logging.getLogger(__name__)
FORMAT = "1"                       # à augmenter si la préparation du texte change : l'index est alors refait
LIMIT = 50                         # pièces affichées
FEW = 10                           # moins de pièces exactes que cela : les pages approchantes sont ajoutées
MAX_PAGES = 5000                   # pages examinées pour une demande
_MARKS = "\u0300-\u036f\u0640\u064b-\u065f\u0670"
_TOKEN = re.compile(rf"[^\W_](?:[^\W_]|[{_MARKS}])*")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_SEP = r"[ \t.\-/|]{0,3}"
_RUN = re.compile(rf"(?:(?<![^\W\d_])[A-Za-z]{{1,2}} ?)?[0-9](?:{_SEP}[0-9]){{4,}}")
_DATE = re.compile(r"(?<!\d)(?:\d{1,2} ?[/.-] ?\d{1,2} ?[/.-] ?(?:19|20)\d\d|(?:19|20)\d\d ?[/.-] ?(?:19|20)\d\d)(?!\d)")
_AL = ("ال", "وال", "بال", "لل")


# ------------------------------------------------------------------ préparation du texte
def fold(s):
    return E.norm(s.translate(_DIGITS).replace("œ", "oe").replace("Œ", "oe").replace("æ", "ae")).strip()


def tokens(text):
    """[(mot normalisé, début, fin)] ; mêmes règles pour l'index, la demande et le surlignage."""
    out = []
    for m in _TOKEN.finditer(text):
        f = re.sub(r"[\W_]+", "", fold(m.group()))
        if f:
            out.append((f, m.start(), m.end()))
    return out


def _compact(s):
    return re.sub(r"[^0-9A-Z]", "", s.upper())


def runs(text):
    """Suites de 5 chiffres ou plus, séparateurs ignorés : [(numéro compact, début, fin)]."""
    t = text.translate(_DIGITS)
    return [(_compact(m.group()), m.start(), m.end()) for m in _RUN.finditer(t)]


def mask(text):
    """Texte de même longueur où les longs numéros (CIN, RIB, téléphone…) sont masqués, sauf 4 caractères. Dates lisibles."""
    t = text.translate(_DIGITS)
    dates = [m.span() for m in _DATE.finditer(t)]
    chars = list(text)

    def hide(a, b):
        idx = [i for i in range(a, b) if t[i].isalnum() and t[i].isascii()]
        if sum(t[i].isdigit() for i in idx) < 5:
            return
        for i in idx[:-4]:
            chars[i] = "•"
    for m in _RUN.finditer(t):
        a = m.start()
        if re.match(r"[a-z]{1,2} ", m.group()):       # « de 400001 » : le petit mot n'appartient pas au numéro
            a += m.group().index(" ") + 1
        for d0, d1 in dates:                          # une date au milieu d'une suite n'est pas masquée
            if a <= d0 and d1 <= m.end():
                hide(a, d0)
                a = d1
        hide(a, m.end())
    for ln in re.finditer(r"[^\n]*<<[^\n]*", t):      # lignes codées de la CIN ou du passeport
        for m in re.finditer(r"[A-Z0-9]*\d[A-Z0-9]*", ln.group()):
            hide(ln.start() + m.start(), ln.start() + m.end())
    return "".join(chars)


# ------------------------------------------------------------------ demande
class Query:
    """Mots (tous exigés, le début suffit), « "mots entre guillemets" » (suite exacte), numéros (5 chiffres et plus)."""

    def __init__(self, text):
        text = " ".join((text or "").split())[:200]
        self.phrases, self.nums, self.words = [], [], []

        def phrase(m):
            p = [t for t, _a, _b in tokens(m.group(1))]
            if p:
                self.phrases.append(p)
            return " "
        rest = re.sub(r"[\"«“]([^\"»”]+)[\"»”]", phrase, text)

        def num(m):
            g = m.group().translate(_DIGITS)
            head = re.match(r"[A-Za-z]{1,2} ", g)     # « de 400001 » : le mot reste un mot
            self.nums.append(_compact(g[head.end():] if head else g))
            return f" {head.group()} " if head else " "
        rest = _RUN.sub(num, rest.translate(_DIGITS))
        toks = [t for t, _a, _b in tokens(rest)]
        self.words = [t for t in toks if len(t) > 1] or ([] if self.nums or self.phrases else toks)

    def __bool__(self):
        return bool(self.phrases or self.nums or self.words)

    def match(self, near=None):
        """Expression FTS5 ; near = {mot: [mots proches]} pour la recherche approchante."""
        parts = ['"' + " ".join(p) + '"' for p in self.phrases]
        for w in self.words:
            alts = [f'"{v}"*' for v in _arabic(w)] + [f'"{n}"' for n in (near or {}).get(w, [])]
            parts.append("(" + " OR ".join(alts) + ")")
        return " AND ".join(parts)

    def spans(self, text, near=None):
        """Passages trouvés dans un texte : [(début, fin, rang du terme)]."""
        toks = tokens(text)
        out = []
        for i, w in enumerate(self.words):
            v, n = tuple(_arabic(w)), set((near or {}).get(w, []))
            out += [(a, b, i) for t, a, b in toks if t.startswith(v) or t in n]
        for i, p in enumerate(self.phrases, 100):
            out += [(toks[k][1], toks[k + len(p) - 1][2], i) for k in range(len(toks) - len(p) + 1)
                    if [t for t, _a, _b in toks[k:k + len(p)]] == p]
        for i, n in enumerate(self.nums, 200):
            out += [(a, b, i) for c, a, b in runs(text) if n in c]
        return sorted(out)


def _arabic(w):
    """Mot arabe : avec ou sans article."""
    if not ("\u0600" <= w[0] <= "\u06ff"):
        return [w]
    base = next((w[len(a):] for a in ("وال", "بال", "ال") if w.startswith(a) and len(w) - len(a) >= 3), w)
    return list(dict.fromkeys([w, base] + [a + base for a in _AL]))


def distance_max(a, b, k):
    """Vrai si l'on passe de a à b en k changements au plus (lettre remplacée, ajoutée ou manquante)."""
    if abs(len(a) - len(b)) > k:
        return False
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (x != y)))
        if min(cur) > k:
            return False
        prev = cur
    return prev[-1] <= k


def tolerance(w):
    return 0 if len(w) < 4 else (1 if len(w) < 8 else 2)


def _stamp(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


# ------------------------------------------------------------------ index
class TextIndex:
    def __init__(self, state):
        self.state = state
        self.path = paths.sub("data", "recherche.db")
        self._key = state.keys["db"]
        self._lock = threading.RLock()
        self._c = None
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._dirty = set()
        self._dlock = threading.Lock()
        self._thread = None
        self._checked = False                          # dates des lectures comparées une fois par session
        self.pending = 0                               # pièces restant à ajouter (affiché à l'écran)
        self._open()

    # ---- fichier
    def _connect(self):
        c = sqlcipher.connect(self.path, check_same_thread=False, isolation_level=None, timeout=30)
        try:
            c.execute(f"PRAGMA key = \"x'{self._key.hex()}'\"")
            c.execute("PRAGMA journal_mode = WAL")
            c.execute("PRAGMA synchronous = NORMAL")
            c.execute("PRAGMA secure_delete = ON")
            c.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
            v = c.execute("SELECT v FROM meta WHERE k='format'").fetchone()
            if v and v[0] != FORMAT:
                raise sqlcipher.DatabaseError("ancien format")
            c.execute("CREATE TABLE IF NOT EXISTS piece(ck TEXT PRIMARY KEY, stamp INTEGER)")
            c.execute("CREATE TABLE IF NOT EXISTS page(id INTEGER PRIMARY KEY, ck TEXT NOT NULL, no INTEGER NOT NULL, "
                      "nums TEXT)")
            c.execute("CREATE INDEX IF NOT EXISTS ix_page_ck ON page(ck)")
            c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS mots USING fts5(x, content='', contentless_delete=1, "
                      "tokenize='unicode61 remove_diacritics 0')")
            c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS vocab USING fts5vocab(mots, 'row')")
            c.execute("INSERT OR IGNORE INTO meta VALUES ('format', ?)", (FORMAT,))
        except BaseException:
            c.close()
            raise
        return c

    def _open(self):
        with self._lock:
            try:
                self._c = self._connect()
            except sqlcipher.DatabaseError as e:       # abîmé, autre clé ou ancien format : refait depuis le cache
                log.warning("index de recherche à refaire (%s)", type(e).__name__)
                self._reset()

    def _reset(self):
        with self._lock:
            if self._c is not None:
                self._c.close()
                self._c = None
            for s in ("", "-wal", "-shm"):
                if os.path.exists(self.path + s):
                    os.remove(self.path + s)
            self._c = self._connect()

    def close(self):
        self._stop.set()
        self._wake.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=30)
        with self._lock:
            if self._c is not None:
                self._c.close()
                self._c = None

    # ---- mise à jour
    def _live(self):
        return {r["cache_key"] for r in self.state.db.q(
            "SELECT DISTINCT cache_key FROM document WHERE replaced_by IS NULL AND piece_path IS NOT NULL")}

    def _drop(self, cks):
        with self._lock:
            self._c.execute("BEGIN")
            try:
                for ck in cks:
                    self._c.execute("DELETE FROM mots WHERE rowid IN (SELECT id FROM page WHERE ck=?)", (ck,))
                    self._c.execute("DELETE FROM page WHERE ck=?", (ck,))
                    self._c.execute("DELETE FROM piece WHERE ck=?", (ck,))
                self._c.execute("COMMIT")
            except BaseException:
                self._c.execute("ROLLBACK")
                raise

    def _add(self, ck, pages, stamp):
        rows = [(p.get("page"), p.get("text") or "") for p in pages if isinstance(p, dict) and p.get("page")]
        rows = [(n, " ".join(t for t, _a, _b in tokens(x)), "\n".join(c for c, _a, _b in runs(x))) for n, x in rows]
        with self._lock:
            if self._c is None:
                return
            self._drop([ck])
            self._c.execute("BEGIN")
            try:
                for no, words, nums in rows:
                    rid = self._c.execute("INSERT INTO page(ck, no, nums) VALUES (?,?,?)", (ck, no, nums)).lastrowid
                    self._c.execute("INSERT INTO mots(rowid, x) VALUES (?,?)", (rid, words))
                self._c.execute("INSERT INTO piece(ck, stamp) VALUES (?,?)", (ck, stamp))
                self._c.execute("COMMIT")
            except BaseException:
                self._c.execute("ROLLBACK")
                raise

    def sync(self):
        """Ajoute les pièces lues qui manquent et celles relues ; retire celles qui ne sont plus utilisées."""
        from .ocr_queue import cache_get, cache_path
        with self._dlock:
            dirty, self._dirty = self._dirty, set()
        live = self._live()
        with self._lock:
            known = dict(self._c.execute("SELECT ck, stamp FROM piece").fetchall())
        gone = set(known) - live
        if gone:
            self._drop(gone)
        todo = []
        for ck in live:
            if ck not in known or ck in dirty or not self._checked:
                stamp = _stamp(cache_path(ck))
                if stamp and stamp != known.get(ck):
                    todo.append((ck, stamp))
        self._checked = True
        self.pending = len(todo)
        n = 0
        for ck, stamp in todo:
            if self._stop.wait(0.002):                 # laisse la main à l'interface
                break
            pages = cache_get(self.state, ck)
            if isinstance(pages, list):
                self._add(ck, pages, stamp)
                n += 1
            self.pending -= 1
        self.pending = 0
        return n

    def forget(self, cks):
        """Effacement (durée de conservation) : les mots de ces pièces disparaissent du fichier, tout de suite."""
        with self._lock:
            self._drop(cks)
            self._c.execute("INSERT INTO mots(mots) VALUES ('optimize')")
            self._c.execute("VACUUM")
            self._c.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def wake(self):
        self._wake.set()

    def touched(self, ck):
        with self._dlock:
            self._dirty.add(ck)
        self._wake.set()

    # ---- arrière-plan
    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="index-recherche", daemon=True)
            self._thread.start()
        self._wake.set()

    def _loop(self):
        errors = 0
        while True:
            self._wake.wait()
            if self._stop.wait(2):                     # regroupe les pièces lues à la suite
                return
            self._wake.clear()
            try:
                self.sync()
                errors = 0
            except Exception as e:
                errors += 1
                if self._stop.is_set():
                    return
                log.exception("mise à jour de l'index de recherche")
                if isinstance(e, sqlcipher.DatabaseError) and errors == 1:
                    try:
                        self._reset()
                        self._wake.set()
                    except OSError:
                        log.exception("index de recherche non recréé")

    # ---- lecture
    def rows(self, sql, params=()):
        with self._lock:
            return self._c.execute(sql, params).fetchall()

    def near(self, w):
        """Mots de l'index très proches de w (faute d'OCR ou de frappe), les plus fréquents d'abord."""
        k = tolerance(w)
        if not k or w.isdigit():
            return []
        size = -(-len(w) // (k + 1))                   # k changements : un des k+1 morceaux est forcément intact
        bits = [w[i:i + size] for i in range(0, len(w), size)]
        cand = self.rows("SELECT term FROM vocab WHERE length(term) BETWEEN ? AND ? AND ("
                         + " OR ".join("instr(term, ?)" for _ in bits) + ") ORDER BY doc DESC",
                         (len(w) - k, len(w) + k, *bits))
        return [t for (t,) in cand if not t.startswith(w) and distance_max(w, t, k)][:40]

    def pages(self, q, near=None):
        """[(clé de cache, page)] par pertinence ; None pour near = mots exacts."""
        cond, params = [], []
        for n in q.nums:
            cond.append("instr(p.nums, ?) > 0")
            params.append(n)
        m = q.match(near)
        if m:
            sql = ("SELECT p.ck, p.no FROM mots JOIN page p ON p.id = mots.rowid WHERE mots MATCH ?"
                   + "".join(" AND " + c for c in cond) + " ORDER BY mots.rank LIMIT ?")
            return self.rows(sql, (m, *params, MAX_PAGES))
        return self.rows("SELECT p.ck, p.no FROM page p WHERE " + " AND ".join(cond) + " ORDER BY p.id DESC LIMIT ?",
                         (*params, MAX_PAGES))


_GET_LOCK = threading.Lock()


def get(state):
    with _GET_LOCK:
        if state.search is None:
            state.search = TextIndex(state)
        return state.search


def start(state):
    """Au déverrouillage : complète l'index en arrière-plan."""
    try:
        get(state).start()
    except Exception:                                  # la recherche est un confort : jamais bloquante
        log.exception("index de recherche indisponible")


def stop(state):
    with _GET_LOCK:
        idx, state.search = state.search, None
    if idx is not None:
        idx.close()


def forget(state, cks):
    """Effacement : index nettoyé ; s'il est en panne, il est supprimé puis refait (l'effacement n'est jamais interrompu)."""
    try:
        idx = get(state)
        try:
            idx.forget(cks)
        except sqlcipher.Error:
            log.exception("index de recherche refait après un effacement")
            idx._reset()
            idx.wake()
    except Exception:
        log.exception("index de recherche non nettoyé après un effacement")


def touched(state, ck):
    if state.search is not None:
        state.search.touched(ck)


# ------------------------------------------------------------------ recherche
def _documents(db, cks):
    """Pièces actuelles de ces lectures, avec leur enseignant (ou « non attribué », « réserve »)."""
    from .bundles import EFFECTIVE_LINKS
    out, cks = {}, list(cks)
    for i in range(0, len(cks), 500):
        part = cks[i:i + 500]
        qm = ",".join("?" * len(part))
        docs = db.q("SELECT d.id, d.cache_key, d.rel_path, d.ext, d.created_at, d.file_date, "
                    "EXISTS(SELECT 1 FROM document_reserve r WHERE r.document_id=d.id AND r.active=1) AS reserve "
                    f"FROM document d WHERE d.replaced_by IS NULL AND d.piece_path IS NOT NULL AND d.cache_key IN ({qm})",
                    tuple(part))
        ids = tuple(d["id"] for d in docs)
        who = {}
        if ids:
            for r in db.q(f"SELECT e.document_id, t.id, t.nom, t.prenom, t.departement, t.status FROM ({EFFECTIVE_LINKS}) e "
                          "JOIN teacher t ON t.id=e.teacher_id WHERE t.status NOT IN ('fusionné','exclu','supprimé') "
                          f"AND e.document_id IN ({','.join('?' * len(ids))}) ORDER BY t.nom, t.prenom", ids):
                who.setdefault(r.pop("document_id"), []).append(r)
        for d in docs:
            d["enseignants"] = who.get(d["id"], [])
            out.setdefault(d.pop("cache_key"), []).append(d)
    return out


def excerpt(text, q, near=None, size=220):
    """Extrait autour des passages trouvés : [{t, hit}], longs numéros masqués."""
    spans = q.spans(text, near)
    safe = mask(text)
    if not spans:
        return [{"t": " ".join(safe[:size].split()), "hit": False}] if safe.strip() else []
    start = max(spans, key=lambda s: (len({x[2] for x in spans if s[0] <= x[0] and x[1] <= s[0] + size - 60}), -s[0]))[0]
    a = max(0, start - 60)
    b = min(len(text), max(a + size, start + 40))
    while a > 0 and not safe[a - 1].isspace():         # mots entiers
        a -= 1
    while b < len(text) and not safe[b].isspace():
        b += 1
    out, pos = [], a
    for s, e, _i in spans:
        if s < pos or e > b:
            continue
        out += [{"t": safe[pos:s], "hit": False}, {"t": safe[s:e], "hit": True}]
        pos = e
    out.append({"t": safe[pos:b], "hit": False})
    out = [{"t": re.sub(r"\s+", " ", x["t"]), "hit": x["hit"]} for x in out if x["t"]]
    if a > 0:
        out.insert(0, {"t": "… ", "hit": False})
    if b < len(text):
        out.append({"t": " …", "hit": False})
    return out


def _collect(state, idx, q, near, seen):
    """Pièces trouvées (par pertinence), une entrée par pièce avec ses pages."""
    hits = {}
    for ck, no in idx.pages(q, near):
        hits.setdefault(ck, []).append(no)
    docs = _documents(state.db, hits)
    from .pages import removed
    gone, out = removed(state.db), []                      # 3.33 : une page retirée n'est plus trouvée
    for ck, pages in hits.items():
        for d in docs.get(ck, []):
            left = [n for n in pages if n not in gone.get(d["id"], ())]
            if left and d["id"] not in seen:
                seen.add(d["id"])
                out.append({**d, "ck": ck, "pages": left})
    return out


def search(state, text, scope="", limit=LIMIT):
    """scope : "" (toutes), "dossiers" (rattachées), "libres" (non attribuées ou en réserve)."""
    from ocr_dossiers import config as C

    from .ocr_queue import cache_get
    q = Query(text)
    if not q:
        raise ValueError("Tapez au moins un mot ou un numéro.")
    idx = get(state)
    seen = set()

    def keep(rows):
        if scope not in ("dossiers", "libres"):
            return rows
        return [r for r in rows if bool(r["enseignants"]) == (scope == "dossiers")]
    found = [{**r, "approchant": False} for r in keep(_collect(state, idx, q, None, seen))]
    exact, near = len(found), {}
    if exact < FEW and q.words:
        near = {w: n for w in q.words if (n := idx.near(w))}
        if near:
            found += [{**r, "approchant": True} for r in keep(_collect(state, idx, q, near, seen))]
    rows = []
    types = {}
    top = found[:limit]
    ids = tuple(r["id"] for r in top)
    if ids:
        for p in state.db.q(f"SELECT document_id, page_no, typ FROM page WHERE document_id IN ({','.join('?' * len(ids))})",
                            ids):
            types[(p["document_id"], p["page_no"])] = p["typ"]
    cache = {}
    for r in top:
        ck, no = r.pop("ck"), r["pages"][0]
        if ck not in cache:
            cache[ck] = cache_get(state, ck) or []
        page = next((p for p in cache[ck] if isinstance(p, dict) and p.get("page") == no), {})
        typ = types.get((r["id"], no))
        rows.append({**r, "reserve": bool(r["reserve"]), "page": no, "pages": sorted(r["pages"]),
                     "type": C.DOC_LABEL.get(typ, "") if typ else "",
                     "extrait": excerpt(page.get("text") or "", q, near if r["approchant"] else None)})
    return {"rows": rows, "total": len(found), "exacts": exact, "approchants": len(found) - exact,
            "limite": limit, **status(state)}


def status(state):
    idx = get(state)
    return {"indexees": idx.rows("SELECT count(*) FROM piece")[0][0],
            "pages_indexees": idx.rows("SELECT count(*) FROM page")[0][0], "en_attente": idx.pending}


def match_lines(lines, text):
    """Lignes de la page à surligner dans la visionneuse (mots exacts, sinon mots très proches)."""
    q = Query(text)
    if not q:
        return []
    out = [ln for ln in lines if q.spans(ln["t"])]
    if q.words and len(out) < 12:
        for ln in lines:
            if ln not in out and any(tolerance(w) and distance_max(w, t, tolerance(w))
                                     for t, _a, _b in tokens(ln["t"]) for w in q.words):
                out.append(ln)
    return out[:12]
