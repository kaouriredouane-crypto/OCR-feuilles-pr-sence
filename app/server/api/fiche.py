"""Fiche enseignant : corrections, validation, historique ; onglet À traiter (anomalies)."""
from fastapi import APIRouter, File, Form, Request, UploadFile
from pydantic import BaseModel

from ..db import loads
from ..logs import audit
from ..services import anomalies as AN
from ..services import operations as OPS
from ..services import overrides as OV
from ..services import results as R
from ..state import get_state

router = APIRouter()


class CorrectionIn(BaseModel):
    field: str
    value: str | None = None
    comment: str = ""


class ValidationIn(BaseModel):
    comment: str = ""


class ActionIn(BaseModel):
    action: str
    ids: list[int]
    comment: str = ""


class AnomalyIn(BaseModel):
    state: str
    reason: str = ""


def fiche(db, tid):
    from ..services import activity, authorizations, bundles
    from ..services.formatting import display_si
    t = db.one("SELECT * FROM teacher WHERE id=?", (tid,))
    if not t:
        raise ValueError("Enseignant introuvable.")
    rec = db.one("SELECT raw_json FROM si_record WHERE teacher_id=? ORDER BY import_id DESC LIMIT 1", (tid,))
    m = db.one("SELECT mapping_json FROM field_mapping WHERE is_current=1 ORDER BY id DESC LIMIT 1")
    res = db.one("SELECT * FROM result WHERE teacher_id=? AND is_current=1", (tid,))
    ovs = db.q("SELECT * FROM override WHERE teacher_id=? AND active=1 ORDER BY id", (tid,))
    vals, corrected = R.displayed(res, ovs)
    ocr = loads(res["values_json"], {}) if res else {}
    st = R.cell_status(vals, loads(res["doubtful_json"], []) if res else [])
    for k in corrected:
        st[k] = "corrige"
    ovinfo = {o["field"]: {"comment": o["comment"], "at": o["created_at"], "verified": bool(o["verified"]),
                           "ocr": R.fmt(loads(o["ocr_value"]))} for o in ovs if not o["field"].startswith("_")}
    docs = []
    from ..services import reclass as RC
    tdocs = bundles.teacher_documents(db, tid)
    forced = RC.overrides_for(db, [d["id"] for d in tdocs])
    from ..services import pages as PG
    gone = PG.removed(db, [d["id"] for d in tdocs])
    import os

    from ..services.ocr_queue import cache_path
    for d in tdocs:
        pages = db.q("SELECT page_no, typ, method, conf FROM page WHERE document_id=? ORDER BY page_no", (d["id"],))
        pages = [p for p in pages if p["page_no"] not in gone.get(d["id"], ())]
        for p in pages:
            p["forced"] = forced.get((d["id"], p["page_no"])) or forced.get((d["id"], None))
        read = bool(pages) or os.path.exists(cache_path(d["cache_key"]))     # 3.5 : pièce jamais lue → signalée
        err = None if read else db.val("SELECT error FROM reserve_read_error WHERE document_id=?", (d["id"],))
        docs.append({"id": d["id"], "rel_path": d["rel_path"], "ext": d["ext"], "pages": pages, "read": read,
                     "forced_doc": forced.get((d["id"], None)), "removed": sorted(gone.get(d["id"], ())), "read_error": err,
                     "absent_since": d.get("absent_since"), "file_date": d.get("file_date"),
                     "arrived_at": d.get("arrived_at")})
    hist = authorizations.by_teacher(db, tid)
    cur = authorizations.current_year(db)
    from ..services import dispense as DSP
    disp = DSP.status(vals) if res else None
    av, ae = authorizations.verdict(hist, cur, disp)
    v = db.one("SELECT * FROM validation WHERE teacher_id=? AND active=1", (tid,))
    changed = OV.changed_since_validation(db, tid)
    from ocr_dossiers import config as C

    from ..services import year_close as YC
    out = {
        "teacher": t, "si": display_si(loads(rec["raw_json"], {}) if rec else {}, loads(m["mapping_json"], {}) if m else {}),
        "values": {k: R.fmt(vals.get(k)) for k in R.OCR_FIELDS if k != "obs"},
        "ocr": {k: R.fmt(ocr.get(k)) for k in R.OCR_FIELDS},
        "labels": R.OCR_LABELS, "status": st, "corrected": sorted(k for k in corrected if not k.startswith("_")),
        "overrides": ovinfo, "notes": DSP.adjust_notes(loads(res["notes_json"], []), vals, ocr) if res else [],
        "computed_at": res["computed_at"] if res else None, "score": vals.get("score"),
        "documents": docs, "unread": sum(1 for d in docs if not d["read"]), "possible": bundles.teacher_possible(db, tid),
        "doubtful": [{"document_id": d, "rel_path": r, "reason": w}
                     for d, r, w in bundles.doubtful_links(db, {tid}).get(tid, [])
                     if db.val("SELECT state FROM anomaly WHERE fingerprint=?", (f"{tid}|rattachement|{d}",)) != "ignorée"],
        "doc_labels": C.DOC_LABEL, "doc_types": RC.doc_types(), "field_types": RC.FIELD_TYPES,
        "validation": ({"at": v["validated_at"], "comment": v["comment"],
                        "hours_only": YC.hours_only([k for k, _b, _n in (changed or [])], v["validated_at"],
                                                    YC.current_closure(db)),
                        "changes": [{"field": R.OCR_LABELS.get(k, k), "before": b, "now": n} for k, b, n in (changed or [])]}
                       if v else None),
        "autorisations": {"annee_courante": cur, "verdict": av, "etat": ae, "historique": hist or [],
                          "dispense": disp},
        "activite": activity.teacher_history(db, tid),
        "anomalies": [a for a in AN.queue(db, state="toutes")
                      if a["teacher_id"] == tid and a["state"] != "résolue automatiquement"],
        "history": OV.history(db, tid),
        "editable": OV.EDITABLE, "choices": {**OV.CHOICES, "grade_check": OV.grade_choices()},
    }
    from ..services import carryover  # 3.29 (D-140) : pièces reprises d'une année sur l'autre
    out["pieces_reprises"] = carryover.card(db, tdocs, vals, out["notes"], hist, ae,
                                            loads(res.get("extra_json"), {}) if res else {})
    from ..services import duplicates
    out["doublons"] = duplicates.listing(db, tid)["pairs"] if t["status"] in ("actif", "sorti") else []      # 3.35 (D-153)
    from ..services import relances as RL  # 3.18 : pièces à demander et relances déjà faites
    todo = RL.items_of_fiche(out)
    out["relances"] = {"a_fournir": todo, "labels": RL.labels(db),
                       "history": RL.history(db, tid, todo), "langs": RL.LANG_LABELS,
                       "default_langs": RL.settings(db)["langs"],
                       "email": RL.emails(db).get(tid) or ""}
    return out


@router.get("/teachers/{tid}/fiche")
def get_fiche(tid: int):
    return fiche(get_state().db, tid)


def apply_correction(db, tid, field, value, comment):
    """Correction manuelle : journal des opérations (annulable), anomalies recalculées, audit (CIN/RIB masqués)."""
    lab = R.OCR_LABELS.get(field, field)
    with OPS.operation(db, "correction", f"Correction « {lab} » – {OPS.tname(db, tid)}",
                       {"teacher_id": tid, "field": field, "comment": comment}):
        new = OV.correct(db, tid, field, value, comment)
        AN.compute(db, [tid])
    from ..logs import mask_value
    shown = {k: (mask_value(v) if k in ("rib", "cin") and v else v) for k, v in new.items() if not k.startswith("_")}
    audit(db, "correction manuelle", "teacher", tid, {"champ": field, "valeur": str(shown), "commentaire": comment})
    return new


@router.post("/teachers/{tid}/overrides")
def add_override(tid: int, body: CorrectionIn, request: Request):
    db = get_state().db
    apply_correction(db, tid, body.field, body.value, body.comment)
    return fiche(db, tid)


@router.delete("/teachers/{tid}/overrides/{field}")
def del_override(tid: int, field: str):
    db = get_state().db
    lab = R.OCR_LABELS.get(field, field)
    with OPS.operation(db, "correction_annulee", f"Retour à la valeur lue « {lab} » – {OPS.tname(db, tid)}",
                       {"teacher_id": tid, "field": field}):
        OV.revert(db, tid, field)
        AN.compute(db, [tid])
    audit(db, "correction annulée", "teacher", tid, {"champ": field})
    return fiche(db, tid)


class DispenseIn(BaseModel):
    confirm: bool
    comment: str = ""


@router.post("/teachers/{tid}/autorisation-dispense")
def set_dispense(tid: int, body: DispenseIn):
    """D-124 : confirmer (ou retirer) « autorisation non requise » quand seuls un engagement sur l'honneur ou une
    attestation de l'Ordre la justifient."""
    db = get_state().db
    what = "confirmée" if body.confirm else "retirée"
    with OPS.operation(db, "correction", f"Dispense d'autorisation {what} – {OPS.tname(db, tid)}",
                       {"teacher_id": tid, "field": "_aut_dispense", "comment": body.comment}):
        OV.set_dispense(db, tid, body.confirm, body.comment)
        AN.compute(db, [tid])
    audit(db, "dispense d'autorisation " + what, "teacher", tid, {"commentaire": body.comment})
    return fiche(db, tid)


@router.post("/teachers/{tid}/validation")
def validate(tid: int, body: ValidationIn):
    db = get_state().db
    with OPS.operation(db, "validation", f"Validation du dossier – {OPS.tname(db, tid)}",
                       {"teacher_id": tid, "comment": body.comment}):
        OV.validate(db, tid, body.comment)
    audit(db, "dossier validé", "teacher", tid, {"commentaire": body.comment})
    return fiche(db, tid)


@router.delete("/teachers/{tid}/validation")
def unvalidate(tid: int):
    db = get_state().db
    with OPS.operation(db, "devalidation", f"Validation retirée – {OPS.tname(db, tid)}", {"teacher_id": tid}):
        OV.unvalidate(db, tid)
    audit(db, "validation retirée", "teacher", tid)
    return fiche(db, tid)


@router.post("/teachers/actions")
def actions(body: ActionIn):
    db = get_state().db
    if body.action != "valider":
        raise ValueError("Action inconnue.")
    with OPS.operation(db, "validation", f"Validation groupée de {len(body.ids)} dossier(s)",
                       {"teacher_ids": body.ids[:500], "comment": body.comment}):
        for tid in body.ids:
            OV.validate(db, tid, body.comment)
    audit(db, "validation groupée", None, None, {"dossiers": len(body.ids), "commentaire": body.comment})
    return {"ok": True, "n": len(body.ids)}


def _filtered_ids(db, q):
    """Enseignants retenus par le filtre global (département, pôle, période), ou None."""
    ids = None
    if q.get("periode") or q.get("departement") or q.get("pole"):
        rows = R.grid_rows(db, {"status": "actif", "departement": q.get("departement") or None,
                                "pole": q.get("pole") or None, "periode": q.get("periode") or None,
                                "segment": "vacataires", "with_si": False})
        ids = {r["id"] for r in rows}
    return ids


@router.get("/anomalies/summary")
def anomaly_summary(request: Request):
    db = get_state().db
    AN.sync_relances(db)                       # 3.25 (D-134) : relances sans réponse (date du jour)
    return AN.summary(db, _filtered_ids(db, request.query_params))


@router.get("/anomalies")
def anomaly_list(request: Request):
    q = request.query_params
    db = get_state().db
    return AN.queue(db, q.get("type") or None, q.get("state", "ouverte"), _filtered_ids(db, q))


@router.patch("/anomalies/{aid}")
def anomaly_state(aid: int, body: AnomalyIn):
    db = get_state().db
    a = db.one("SELECT teacher_id, message FROM anomaly WHERE id=?", (aid,))
    who = OPS.tname(db, a["teacher_id"]) if a and a["teacher_id"] else ""
    with OPS.operation(db, "anomalie", f"Anomalie « {(a or {}).get('message', '')[:80]} » {body.state} – {who}",
                       {"anomaly_id": aid, "state": body.state, "reason": body.reason}):
        AN.set_state(db, aid, body.state, body.reason)
    audit(db, f"anomalie {body.state}", "anomaly", aid, {"motif": body.reason})
    return {"ok": True}


@router.post("/teachers/{tid}/documents")
async def add_document(tid: int, file: UploadFile = File(...), typ: str = Form("auto"), field: str = Form("")):
    """Pièce ajoutée à la main sur un champ de la fiche (3.3, D-087) : rangée, rattachée, type imposé, puis lue."""
    from ..services import ocr_queue as Q
    from ..services import reclass as RC
    st = get_state()
    db = st.db
    data = await file.read()
    if len(data) > 60 * 1024 * 1024:
        raise ValueError("Fichier trop volumineux (60 Mo au plus).")
    lab = R.OCR_LABELS.get(field, field) if field else "fiche"
    with OPS.operation(db, "ajout_piece", f"Pièce « {file.filename} » ajoutée sur « {lab} » – {OPS.tname(db, tid)}",
                       {"teacher_id": tid, "field": field}):
        did = RC.add_document(st, tid, file.filename or "piece", data, typ)
    audit(db, "pièce ajoutée à la main", "teacher", tid, {"fichier": file.filename, "champ": lab})
    queued, msg = False, ""
    try:
        Q.create_job(st, "sélection", [tid])
        queued = True
    except ValueError as e:                       # un traitement est déjà en cours
        msg = str(e)
    return {"document_id": did, "queued": queued, "message": msg}



# ---- 3.5 : lire les pièces jamais lues d'un dossier ; extraire des pièces (fichiers d'origine)
def unread_count(state, tid):
    import os

    from ..services import bundles
    from ..services.ocr_queue import cache_path
    return sum(1 for d in bundles.teacher_documents(state.db, tid) if not os.path.exists(cache_path(d["cache_key"])))


@router.post("/teachers/{tid}/read")
def read_now(tid: int):
    from ..services import ocr_queue as Q
    st = get_state()
    n = unread_count(st, tid)
    Q.create_job(st, "sélection", [tid])          # ValueError (message clair) si un traitement est déjà en cours
    return {"queued": True, "unread": n}


class ExportPiecesIn(BaseModel):
    doc_ids: list[int]


@router.post("/teachers/{tid}/documents/export")
def export_pieces(tid: int, body: ExportPiecesIn):
    import io
    import os
    import re
    import zipfile
    from urllib.parse import quote

    from fastapi.responses import Response

    from ..services import bundles
    from ..services import pages as PG  # 3.33 : la pièce sort telle que modifiée (sans ses pages retirées)
    st = get_state()
    db = st.db
    t = db.one("SELECT nom, prenom FROM teacher WHERE id=?", (tid,))
    if not t:
        raise ValueError("Enseignant introuvable.")
    docs = {d["id"]: d for d in bundles.teacher_documents(db, tid)}
    chosen = [docs[i] for i in dict.fromkeys(body.doc_ids) if i in docs]
    if not chosen:
        raise ValueError("Aucune pièce de ce dossier n'est choisie.")
    who = re.sub(r'[\\/:*?"<>|]+', "_", f"{t['nom'] or ''} {t['prenom'] or ''}".strip()) or f"enseignant_{tid}"
    if len(chosen) == 1:
        d = chosen[0]
        data = PG.read_modified(st, d)
        name = os.path.basename(d["rel_path"])
        media = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(
            (d["ext"] or "").lower(), "application/octet-stream")
    else:
        buf = io.BytesIO()
        used = set()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for d in chosen:
                base = os.path.basename(d["rel_path"]) or f"piece_{d['id']}"
                arc = f"{who}/{base}"
                k = 2
                while arc in used:                      # deux pièces de même nom dans des dossiers différents
                    stem, ext = os.path.splitext(base)
                    arc = f"{who}/{stem} ({k}){ext}"
                    k += 1
                used.add(arc)
                z.writestr(arc, PG.read_modified(st, d))
        data = buf.getvalue()
        name = f"Pieces - {who}.zip"
        media = "application/zip"
    files = ", ".join(os.path.basename(d["rel_path"]) for d in chosen[:5]) + (" …" if len(chosen) > 5 else "")
    OPS.log(db, "export", f"Extraction de {len(chosen)} pièce(s) – {OPS.tname(db, tid)}",
            {"teacher_id": tid, "documents": len(chosen)}, reason="fichiers sortis de l'application")
    audit(db, "pièces extraites", "teacher", tid, {"nombre": len(chosen), "fichiers": files})
    return Response(data, media_type=media, headers={
        "Content-Disposition": f"attachment; filename*=utf-8''{quote(name)}", "Cache-Control": "no-store"})


# ---- 3.5.5 : import de pièces en vrac sur un profil (un ou plusieurs fichiers, ou un ZIP), lecture OCR proposée
MAX_BULK = 500 * 1024 * 1024


@router.post("/teachers/{tid}/documents/bulk")
async def add_documents_bulk(tid: int, files: list[UploadFile] = File(...)):
    import io
    import os
    import zipfile

    from ocr_dossiers import engine

    from ..services import reclass as RC
    st = get_state()
    db = st.db
    if not db.one("SELECT 1 FROM teacher WHERE id=? AND status NOT IN ('fusionné','exclu','supprimé')", (tid,)):
        raise ValueError("Enseignant introuvable.")
    items, ignored, total = [], [], 0

    def take(name, data):
        nonlocal total
        base = os.path.basename(name.replace("\\", "/"))
        if not base or base.startswith((".", "~$")) or base.lower() == "thumbs.db":
            return
        if os.path.splitext(base)[1].lower() not in engine.SUPPORTED:
            ignored.append(base)
            return
        if not data:
            ignored.append(base)
            return
        total += len(data)
        if total > MAX_BULK:
            raise ValueError("Trop volumineux : 500 Mo au plus en une fois.")
        items.append((base, data))
    for f in files:
        data = await f.read()
        name = f.filename or "piece"
        if name.lower().endswith(".zip"):
            try:
                z = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile:
                raise ValueError(f"« {name} » n'est pas un fichier ZIP lisible.") from None
            if sum(i.file_size for i in z.infolist()) > MAX_BULK:
                raise ValueError("ZIP trop volumineux une fois décompressé (500 Mo au plus).")
            for info in z.infolist():
                if not info.is_dir():
                    take(info.filename, z.read(info))
        else:
            if len(data) > 60 * 1024 * 1024:
                raise ValueError(f"« {name} » est trop volumineux (60 Mo au plus par fichier).")
            take(name, data)
    if not items:
        raise ValueError("Aucune pièce lisible : PDF, image (JPG, PNG, TIFF…), Word (.docx) ou ZIP qui en contient.")
    with OPS.operation(db, "ajout_piece", f"{len(items)} pièce(s) importée(s) en vrac – {OPS.tname(db, tid)}",
                       {"teacher_id": tid, "documents": len(items)}):
        ids = [RC.add_document(st, tid, n, d, "auto") for n, d in items]
    audit(db, "pièces importées en vrac", "teacher", tid, {"nombre": len(ids), "ignorées": len(ignored)})
    return {"added": len(ids), "document_ids": ids, "ignored": ignored, "unread": unread_count(st, tid)}
