"""Partages en lecture seule (MASTER_PROMPT § 9, D-068 à D-072).

A. Lien réseau local : jeton aléatoire long (256 bits) remis une seule fois, stocké haché (SHA-256) ; expiration,
   révocation immédiate, rubriques et filtres imposés par le partage (le destinataire ne peut pas les élargir),
   CIN et RIB masqués sauf case explicite, pièces visibles (images des pages) seulement sur option, journal des
   consultations. Le serveur de partage (2ᵉ Uvicorn, routes /s/<jeton>/… uniquement, GET seulement) n'écoute le
   réseau local que lorsque « Partage actif » est activé.
B. Instantané protégé : fichier HTML autonome, contenu chiffré AES-256-GCM avec une clé PBKDF2-SHA256
   (600 000 itérations) tirée du mot de passe ; déchiffré dans le navigateur (WebCrypto). L'expiration (en clair,
   liée au contenu chiffré comme donnée associée) est affichée et vérifiée par la page.
"""
import base64
import datetime as dt
import hashlib
import json
import logging
import os
import secrets
import socket
import threading
import time

from ..db import dumps, loads, now_iso
from ..logs import mask_text, mask_value
from . import results as R

log = logging.getLogger("cd")
SECTIONS = {"tableau": "Tableau de bord", "liste": "Liste des enseignants", "fiches": "Fiches enseignants"}
FILTER_KEYS = ("status", "segment", "departement", "pole", "periode", "kpi")
LIST_FIELDS = ["nom", "prenom", "departement", "grade_si", "badges", "grade_check", "contrat", "cin", "rib", "rib_score",
               "banque", "score", "aut_verdict", "obs"]
FICHE_FIELDS = [k for k in R.OCR_FIELDS if k != "obs"]
DEFAULT_PORT = 8742
PBKDF2_ITER = 600_000


def token_hash(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def _clean_filters(filters):
    return {k: v for k, v in (filters or {}).items() if k in FILTER_KEYS and v}


def _check_expiry(expires_at):
    if not expires_at:
        return None
    try:
        d = dt.date.fromisoformat(str(expires_at)[:10])
    except ValueError:
        raise ValueError("Date d'expiration invalide.") from None
    if d < dt.date.today():
        raise ValueError("La date d'expiration est déjà passée.")
    return d.isoformat()


# ----------------------------------------------------------------------- A. liens réseau local
def create(db, recipient, sections, filters, show_cin=False, show_rib=False, allow_pieces=False, expires_at=None):
    recipient = (recipient or "").strip()
    if not recipient or len(recipient) > 120:
        raise ValueError("Indiquez le destinataire (120 caractères au plus).")
    sections = [s for s in SECTIONS if s in (sections or [])]
    if not sections:
        raise ValueError("Choisissez au moins une rubrique à partager.")
    if "fiches" in sections and "liste" not in sections:
        sections.insert(sections.index("fiches"), "liste")      # on ouvre une fiche depuis la liste
    tok = secrets.token_urlsafe(32)
    with db.tx() as c:
        sid = c.execute("INSERT INTO share(recipient, sections_json, filters_json, show_cin, show_rib, allow_pieces, "
                        "token_hash, created_at, expires_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (recipient, dumps(sections), dumps(_clean_filters(filters)), int(show_cin), int(show_rib),
                         int(allow_pieces), token_hash(tok), now_iso(), _check_expiry(expires_at))).lastrowid
    return sid, tok


def status_of(s, today=None):
    today = today or dt.date.today().isoformat()
    if s["revoked_at"]:
        return "révoqué"
    if s["expires_at"] and s["expires_at"] < today:
        return "expiré"
    return "actif"


def list_shares(db):
    out = []
    for s in db.q("SELECT * FROM share ORDER BY id DESC"):
        out.append({"id": s["id"], "recipient": s["recipient"], "sections": loads(s["sections_json"], []),
                    "filters": loads(s["filters_json"], {}), "show_cin": bool(s["show_cin"]),
                    "show_rib": bool(s["show_rib"]),
                    "allow_pieces": bool(s["allow_pieces"]), "created_at": s["created_at"], "expires_at": s["expires_at"],
                    "revoked_at": s["revoked_at"], "last_access_at": s["last_access_at"], "status": status_of(s),
                    "n_access": db.val("SELECT count(*) FROM share_access WHERE share_id=?", (s["id"],))})
    return out


def revoke(db, sid):
    s = db.one("SELECT * FROM share WHERE id=?", (sid,))
    if not s:
        raise ValueError("Partage introuvable.")
    if not s["revoked_at"]:
        with db.tx() as c:
            c.execute("UPDATE share SET revoked_at=? WHERE id=?", (now_iso(), sid))
    return s["recipient"]


def accesses(db, sid):
    return db.q("SELECT at, ip, section, path FROM share_access WHERE share_id=? ORDER BY id DESC LIMIT 500", (sid,))


def resolve(db, tok):
    """Partage valide pour ce jeton (sinon None : inconnu, expiré ou révoqué)."""
    if not tok or len(tok) > 100:
        return None
    s = db.one("SELECT * FROM share WHERE token_hash=?", (token_hash(tok),))
    if not s or status_of(s) != "actif":
        return None
    return s


def log_access(db, share, ip, section, path):
    ts = now_iso()
    with db.tx() as c:
        c.execute("INSERT INTO share_access(share_id, at, ip, section, path) VALUES (?,?,?,?,?)",
                  (share["id"], ts, ip, section, path[:200]))
        c.execute("UPDATE share SET last_access_at=? WHERE id=?", (ts, share["id"]))


# ----------------------------------------------------------------------- données partagées (masquées)
def _rows(db, filters):
    f = dict(_clean_filters(filters))
    f.setdefault("status", "actif")
    f.setdefault("segment", "vacataires")
    rows = R.grid_rows(db, dict(f, with_si=False))
    if f.get("kpi"):
        from . import dashboard
        rows = dashboard.filter_rows(db, rows, f["kpi"])
    return rows


def _mask_row(row, show_cin, show_rib, fields):
    out = {k: row.get(k) for k in fields}
    if not show_cin and out.get("cin"):
        out["cin"] = mask_value(out["cin"])
    if not show_rib and out.get("rib"):
        out["rib"] = mask_value(out["rib"])
    if out.get("obs"):
        # pas de noms de fichiers d'autres dossiers ; numéros CIN / RIB masqués dans le texte libre
        parts = [p for p in str(out["obs"]).split(" | ") if not p.lower().startswith("fichier(s) possible")]
        out["obs"] = " | ".join(parts)
        if not (show_cin and show_rib):
            out["obs"] = mask_text(out["obs"])
    return out


def columns():
    labels = dict(nom="Nom", prenom="Prénom", departement="Département d'attache", grade_si="Grade (SI)", badges="Badges",
                  aut_verdict="Autorisation (année en cours)")
    return [{"field": k, "title": labels.get(k) or R.OCR_LABELS.get(k, k)} for k in LIST_FIELDS]


def list_data(db, filters, show_cin, show_rib):
    rows = []
    for r in _rows(db, filters):
        m = _mask_row(r, show_cin, show_rib, LIST_FIELDS)
        m["id"] = r["id"]
        m["_st"] = {k: v for k, v in (r.get("_st") or {}).items() if k in LIST_FIELDS}
        m["_row"] = r.get("_row") or ""
        rows.append(m)
    return {"columns": columns(), "rows": rows}


def dashboard_data(db, filters):
    from . import dashboard
    f = dict(_clean_filters(filters))
    f.pop("kpi", None)
    d = dashboard.compute(db, dict({"status": "actif", "segment": "vacataires"}, **f))
    d.pop("criteres", None)
    return d


def fiche_data(db, share, tid):
    rows = {r["id"]: r for r in _rows(db, loads(share["filters_json"], {}))}
    r = rows.get(tid)
    if not r:
        raise LookupError
    keys = ["nom", "prenom", "departement", "grade_si", "badges", "aut_verdict", "aut_annees", "periodes", "obs"]
    vals = _mask_row(r, share["show_cin"], share["show_rib"], keys + FICHE_FIELDS)
    docs = []
    if share["allow_pieces"]:
        from . import bundles, pages
        for d in bundles.teacher_documents(db, tid):
            gone = pages.removed(db, [d["id"]]).get(d["id"], ())
            nos = [r["page_no"] for r in db.q("SELECT page_no FROM page WHERE document_id=? ORDER BY page_no", (d["id"],))
                   if r["page_no"] not in gone]
            docs.append({"id": d["id"], "name": os.path.basename(d["rel_path"]), "pages": len(nos), "page_nos": nos})
    return {"values": vals, "labels": dict(R.OCR_LABELS), "fields": FICHE_FIELDS,
            "status": {k: v for k, v in (r.get("_st") or {}).items()}, "documents": docs}


def doc_allowed(db, share, tid, did):
    if not share["allow_pieces"]:
        return False
    from . import bundles
    rows = {r["id"] for r in _rows(db, loads(share["filters_json"], {}))}
    return tid in rows and any(d["id"] == did for d in bundles.teacher_documents(db, tid))


# ----------------------------------------------------------------------- serveur de partage
def lan_addresses():
    """Adresses IPv4 du PC sur le réseau local (aucun paquet n'est envoyé : connect() UDP ne fait que choisir la route)."""
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))
            ips.append(s.getsockname()[0])
        finally:
            s.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return [ip for ip in ips if not ip.startswith("127.") and not ip.startswith("0.")]


class ShareServer:
    """2ᵉ serveur Uvicorn (lecture seule) dans un fil séparé ; n'existe que quand « Partage actif » est activé."""

    def __init__(self, state):
        self.state = state
        self.server = None
        self.thread = None
        self.port = None
        self.host = os.environ.get("CD_SHARE_HOST", "0.0.0.0")      # tests : 127.0.0.1

    @property
    def running(self):
        return bool(self.server and self.thread and self.thread.is_alive() and self.server.started)

    def start(self, port):
        import uvicorn

        from ..share_app import create_share_app
        if self.running:
            if port == self.port:
                return
            self.stop()
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.bind((self.host, port))
        except OSError:
            raise ValueError(f"Le port {port} est déjà utilisé sur ce PC : choisissez un autre port de partage.") from None
        finally:
            probe.close()
        cfg = uvicorn.Config(create_share_app(), host=self.host, port=port, log_config=None, access_log=False,
                             workers=1, lifespan="off")
        self.server = uvicorn.Server(cfg)
        self.port = port
        self.thread = threading.Thread(target=self._run, name="partage", daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.server.started or not self.thread.is_alive():
                break
            time.sleep(0.05)
        if not self.running:
            raise ValueError("Le serveur de partage n'a pas pu démarrer.")
        log.info("partage actif sur le port %s", port)

    def _run(self):
        try:
            self.server.run()
        except BaseException:                 # SystemExit d'Uvicorn si le port est pris entre-temps
            log.exception("serveur de partage arrêté")

    def stop(self):
        if self.server:
            self.server.should_exit = True
        if self.thread:
            self.thread.join(timeout=5)
        self.server = self.thread = None
        log.info("partage arrêté")


def apply_setting(state):
    """Démarre / arrête le serveur de partage selon le réglage « Partage actif » (appelé au déverrouillage)."""
    db = state.db
    if state.share is None:
        state.share = ShareServer(state)
    if db.get_setting("share_active"):
        try:
            state.share.start(int(db.get_setting("share_port") or DEFAULT_PORT))
        except ValueError:
            log.exception("partage : démarrage impossible")
    else:
        state.share.stop()


# ----------------------------------------------------------------------- B. instantané protégé
def snapshot_html(db, title, sections, filters, show_cin, show_rib, password, expires_at, filter_label=""):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    from .. import paths
    if len(password or "") < 10:
        raise ValueError("Le mot de passe de l'instantané doit compter au moins 10 caractères.")
    sections = [s for s in ("tableau", "liste") if s in (sections or [])]
    if not sections:
        raise ValueError("Choisissez au moins une rubrique.")
    exp = _check_expiry(expires_at)
    if not exp:
        raise ValueError("Indiquez une date d'expiration.")
    title = (title or "Contrôle des dossiers vacataires").strip()[:120]
    payload = {"title": title, "filter_label": filter_label, "created": dt.datetime.now().strftime("%d/%m/%Y %H:%M")}
    if "tableau" in sections:
        payload["dashboard"] = dashboard_data(db, filters)
    if "liste" in sections:
        payload["list"] = list_data(db, filters, show_cin, show_rib)
    meta = {"v": 1, "title": title, "expires": exp, "iter": PBKDF2_ITER}
    meta_json = json.dumps(meta, ensure_ascii=False, separators=(",", ":"))
    salt, iv = os.urandom(16), os.urandom(12)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITER, 32)
    ct = AESGCM(key).encrypt(iv, json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"), meta_json.encode())
    blob = {"meta": meta_json, "salt": base64.b64encode(salt).decode(), "iv": base64.b64encode(iv).decode(),
            "ct": base64.b64encode(ct).decode()}
    with open(os.path.join(paths.WEB_DIR, "share", "snapshot.html"), encoding="utf-8") as fh:
        tpl = fh.read()
    data = json.dumps(blob).replace("<", "\\u003c")
    import re
    repl = {"__TITLE__": _html_escape(title), "__EXPIRES__": _date_fr(exp), "__BLOB__": data}
    return re.sub(r"__(TITLE|EXPIRES|BLOB)__", lambda m: repl[m.group(0)], tpl)      # une seule passe


def _html_escape(s):
    import html
    return html.escape(s)


def _date_fr(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"
