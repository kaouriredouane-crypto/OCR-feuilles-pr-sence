"""Journal d'audit et paramètres (phase 1)."""
import os

from fastapi import APIRouter, File, UploadFile
from ocr_dossiers import config as C
from pydantic import BaseModel

from .. import paths
from ..crypto import MIN_PASSWORD
from ..db import loads
from ..logs import audit as log_audit
from ..services.ocr_queue import default_workers
from ..state import get_state

router = APIRouter()


class SettingsIn(BaseModel):
    ocr_workers: int | None = None
    ocr_sans_veille: bool | None = None


def _audit_rows(action=None, q=None, du=None, au=None, limit=1000):
    sql, params = "SELECT * FROM audit_log WHERE 1=1", []
    if action:
        sql += " AND action=?"
        params.append(action)
    if du:
        sql += " AND at>=?"
        params.append(du)
    if au:
        sql += " AND at<=?"
        params.append(au + "T23:59:59+99:99")
    rows = get_state().db.q(sql + " ORDER BY id DESC" + (f" LIMIT {int(limit)}" if limit else ""), params)
    for r in rows:
        r["details"] = loads(r.pop("details_json"), {})
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in (r["action"] + " " + str(r["details"]) + " " + str(r["object_id"] or "")).lower()]
    return rows


@router.get("/audit")
def audit(action: str = "", q: str = "", du: str = "", au: str = "", limit: int = 1000):
    db = get_state().db
    actions = [r["action"] for r in db.q("SELECT DISTINCT action FROM audit_log ORDER BY action")]
    return {"rows": _audit_rows(action or None, q or None, du or None, au or None, min(limit, 20000)), "actions": actions}


@router.get("/audit/export")
def audit_export(action: str = "", q: str = "", du: str = "", au: str = ""):
    import datetime as dt
    import os

    from fastapi.responses import FileResponse
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from starlette.background import BackgroundTask

    from ..state import tmp_dir
    rows = _audit_rows(action or None, q or None, du or None, au or None, limit=None)
    wb = Workbook()
    ws = wb.active
    ws.title = "Journal d'audit"
    ws.append(["Date", "Heure", "Action", "Objet", "Détails", "Adresse"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        at = dt.datetime.fromisoformat(r["at"]).astimezone()
        ws.append([at.strftime("%d/%m/%Y"), at.strftime("%H:%M:%S"), r["action"],
                   f"{r['object_type'] or ''} {r['object_id'] or ''}".strip(),
                   " · ".join(f"{k} : {v}" for k, v in (r["details"] or {}).items()), r["ip"] or ""])
    for col, w in zip("ABCDEF", (12, 10, 38, 18, 80, 14), strict=True):
        ws.column_dimensions[col].width = w
    name = f"Journal_audit_{dt.date.today().strftime('%Y-%m-%d')}.xlsx"
    out = os.path.join(tmp_dir(), os.urandom(6).hex() + "-" + name)
    wb.save(out)
    from ..services import operations as OPS
    OPS.log(get_state().db, "export", "Journal d'audit exporté (Excel)", reason="le fichier a quitté l'application")
    log_audit(get_state().db, "journal d'audit exporté", None, None, {"lignes": len(rows)})
    cleanup = BackgroundTask(lambda: os.remove(out) if os.path.exists(out) else None)
    return FileResponse(out, filename=name, background=cleanup,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---- reprise du fichier Excel de la v1.8 (D-032)
class MigrationApply(BaseModel):
    indexes: list[int] | None = None
    with_validations: bool = True


@router.post("/migration")
async def migration_prepare(file: UploadFile = File(...)):
    from ..fileio import check_table_upload
    from ..services import migration
    data = check_table_upload(await file.read(), "fichier Excel")
    return migration.prepare(get_state().db, file.filename or "fichier.xlsx", data)


@router.get("/migration")
def migration_get():
    from ..services import migration
    d = get_state().db.get_setting("migration_draft")
    return migration.summary(d) if d else {}


@router.post("/migration/apply")
def migration_apply(body: MigrationApply):
    from ..services import anomalies, migration
    db = get_state().db
    from ..services import operations as OPS
    with OPS.operation(db, "reprise_v18", "Reprise du fichier de l'ancienne version (v1.8)") as op:
        r = migration.apply(db, body.indexes, body.with_validations)
        anomalies.compute(db)
        op["label"] += f" : {r['corrections']} correction(s), {r['validations']} validation(s)"
    log_audit(db, "reprise du fichier v1.8", None, None, {"corrections": r["corrections"],
                                                         "refusées": len(r["refusees"]), "validations": r["validations"]})
    return r


@router.delete("/migration")
def migration_cancel():
    get_state().db.set_setting("migration_draft", None)
    return {"ok": True}


@router.get("/settings")
def settings():
    db = get_state().db
    return {"ocr_workers": db.get_setting("ocr_workers") or default_workers(), "default_workers": default_workers(),
            "ocr_sans_veille": db.get_setting("ocr_sans_veille") is not False,
            "cpu_count": os.cpu_count(), "data_dir": paths.data_dir(), "version": paths.VERSION,
            "engine_version": C.VERSION, "min_password": MIN_PASSWORD}


@router.put("/settings")
def save(body: SettingsIn):
    db = get_state().db
    if body.ocr_workers is not None:
        if not 1 <= body.ocr_workers <= 16:
            raise ValueError("Nombre de lectures en parallèle : entre 1 et 16.")
        from ..services import operations as OPS
        with OPS.operation(db, "parametre", f"Lectures OCR en parallèle : {body.ocr_workers}"):
            db.set_setting("ocr_workers", body.ocr_workers)
        if get_state().ocr:
            get_state().ocr.set_workers(body.ocr_workers)
        log_audit(db, "paramètre modifié", "settings", "ocr_workers", {"valeur": body.ocr_workers})
    if body.ocr_sans_veille is not None:
        from ..services import operations as OPS
        with OPS.operation(db, "parametre", "Mise en veille pendant une lecture : "
                           + ("empêchée" if body.ocr_sans_veille else "autorisée")):
            db.set_setting("ocr_sans_veille", body.ocr_sans_veille)
        log_audit(db, "paramètre modifié", "settings", "ocr_sans_veille", {"valeur": body.ocr_sans_veille})
    return settings()


# ----------------------------------------------------------------------- apparence et port (phase 4)
APPEARANCE_DEFAULT = {"primary": "#1f4e79", "theme": "clair", "logo": None, "title": "", "background": "image",
                      "skin": "majorelle", "primary_custom": False}
# thèmes au choix (D-109) : la structure est commune, seuls les couleurs, le motif et les surfaces changent
SKINS = ("majorelle", "merzouga", "tadelakt")


def _appearance(db):
    """Apparence enregistrée complétée par les valeurs par défaut. Avant les thèmes (3.6), la couleur principale était
    toujours enregistrée : une couleur différente de l'ancienne couleur d'origine est un choix de l'utilisateur, conservé."""
    saved = db.get_setting("appearance") or {}
    cur = {**APPEARANCE_DEFAULT, **saved}
    if "primary_custom" not in saved:
        cur["primary_custom"] = bool(saved.get("primary")) and saved["primary"].lower() != APPEARANCE_DEFAULT["primary"]
    return cur


def _contrast_white(hexcolor):
    """Contraste du blanc sur cette couleur (texte des boutons principaux) : AA exige 4,5."""
    h = hexcolor.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return 1.05 / (lum + 0.05)


@router.get("/appearance")
def appearance():
    return _appearance(get_state().db)


class AppearanceIn(BaseModel):
    primary: str | None = None
    theme: str | None = None
    title: str | None = None
    logo: str | None = None          # data:image/png;base64,… ; "" = retirer
    background: str | None = None    # « image » (fond photographique, 3.5.3) ou « uni »
    skin: str | None = None          # majorelle, merzouga ou tadelakt (D-109)
    primary_custom: bool | None = None  # vrai : la couleur principale remplace celle du thème


@router.put("/appearance")
def set_appearance(body: AppearanceIn):
    import base64
    import re
    db = get_state().db
    cur = _appearance(db)
    if body.skin is not None:
        if body.skin not in SKINS:
            raise ValueError("Thème inconnu.")
        cur["skin"] = body.skin
    if body.primary_custom is not None:
        cur["primary_custom"] = bool(body.primary_custom)
    if body.primary is not None:
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", body.primary):
            raise ValueError("Couleur invalide.")
        if _contrast_white(body.primary) < 4.5:
            raise ValueError("Couleur trop claire : le texte blanc des boutons ne serait pas lisible (contraste AA). "
                             "Choisissez une teinte plus foncée.")
        cur["primary"] = body.primary.lower()
    if body.theme is not None:
        if body.theme not in ("clair", "sombre"):
            raise ValueError("Thème inconnu.")
        cur["theme"] = body.theme
    if body.background is not None:
        if body.background not in ("image", "uni"):
            raise ValueError("Fond inconnu.")
        cur["background"] = body.background
    if body.title is not None:
        cur["title"] = re.sub(r"\s+", " ", body.title).strip()[:80]
    if body.logo is not None:
        if body.logo == "":
            cur["logo"] = None
        else:
            m = re.fullmatch(r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=]+)", body.logo)
            if not m:
                raise ValueError("Logo : image PNG ou JPEG uniquement.")
            raw = base64.b64decode(m.group(2))
            if len(raw) > 300_000:
                raise ValueError("Logo trop lourd (300 Ko au plus).")
            import fitz  # vérifie que c'est bien une image lisible
            try:
                pix = fitz.Pixmap(raw)
            except Exception:
                raise ValueError("Logo : fichier image illisible.") from None
            if pix.width > 2000 or pix.height > 2000:
                raise ValueError("Logo trop grand (2000 × 2000 pixels au plus).")
            cur["logo"] = body.logo
    from ..services import operations as OPS
    couleur = cur["primary"] if cur["primary_custom"] else "du thème"
    with OPS.operation(db, "parametre", f"Apparence (thème {cur['skin'].capitalize()} {cur['theme']}, couleur {couleur}"
                       f"{', logo' if cur['logo'] else ''})"):
        db.set_setting("appearance", cur)
    log_audit(db, "paramètre modifié", "settings", "apparence",
              {"couleur": couleur, "thème": f"{cur['skin']} {cur['theme']}", "logo": "oui" if cur["logo"] else "non"})
    return cur


class PortIn(BaseModel):
    port: int


@router.get("/local-port")
def get_port():
    from ..prefs import local_port
    from ..runner import DEFAULT_PORT
    st = get_state()
    return {"configured": local_port() or DEFAULT_PORT, "current": st.port, "default": DEFAULT_PORT}


@router.put("/local-port")
def set_port(body: PortIn):
    from ..prefs import save as save_prefs
    if not 1024 <= body.port <= 65535:
        raise ValueError("Port invalide (1024 à 65535).")
    db = get_state().db
    if body.port == int(db.get_setting("share_port") or 8742):
        raise ValueError("Ce port est déjà celui du partage réseau : choisissez-en un autre.")
    save_prefs(port=body.port)
    from ..services import operations as OPS
    OPS.log(db, "parametre", f"Port local : {body.port}",
            reason="réglage enregistré hors de la base ; modifiable dans Paramètres")
    log_audit(db, "paramètre modifié", "settings", "port local", {"port": body.port})
    return get_port()

