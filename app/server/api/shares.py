"""Onglet Partages (phase 3) : liens réseau local en lecture seule et instantanés protégés."""
import datetime as dt
from urllib.parse import quote

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel

from ..logs import audit
from ..services import shares as SH
from ..state import get_state

router = APIRouter()


def _urls(db, st, token=None):
    port = int(db.get_setting("share_port") or SH.DEFAULT_PORT)
    host = st.share.host if st.share else "0.0.0.0"
    ips = ["127.0.0.1"] if host == "127.0.0.1" else SH.lan_addresses()
    if not ips and host != "127.0.0.1":
        import socket  # aucune adresse IPv4 détectée : nom du PC (résolu sur le réseau local)
        ips = [socket.gethostname()]
    return [f"http://{ip}:{port}/s/{token}/" if token else f"http://{ip}:{port}/" for ip in ips]


@router.get("/shares")
def shares():
    st = get_state()
    db = st.db
    return {"active": bool(db.get_setting("share_active")), "running": bool(st.share and st.share.running),
            "port": int(db.get_setting("share_port") or SH.DEFAULT_PORT), "addresses": _urls(db, st),
            "shares": SH.list_shares(db), "sections": SH.SECTIONS}


class ActiveIn(BaseModel):
    active: bool
    port: int | None = None


@router.put("/shares/active")
def set_active(body: ActiveIn):
    st = get_state()
    db = st.db
    if body.port is not None:
        if not 1024 <= body.port <= 65535:
            raise ValueError("Port invalide (1024 à 65535).")
        db.set_setting("share_port", body.port)
    if st.share is None:
        st.share = SH.ShareServer(st)
    if body.active:
        st.share.start(int(db.get_setting("share_port") or SH.DEFAULT_PORT))     # ValueError si le port est pris
    else:
        st.share.stop()
    from ..services import operations as OPS
    with OPS.operation(db, "partage", "Partage réseau activé" if body.active else "Partage réseau désactivé"):
        db.set_setting("share_active", body.active)
    audit(db, "partage activé" if body.active else "partage désactivé", None, None,
          {"port": db.get_setting("share_port") or SH.DEFAULT_PORT})
    return shares()


class ShareIn(BaseModel):
    recipient: str
    sections: list[str]
    filters: dict = {}
    show_cin: bool = False
    show_rib: bool = False
    allow_pieces: bool = False
    expires_at: str | None = None


@router.post("/shares")
def create(body: ShareIn):
    st = get_state()
    db = st.db
    from ..services import operations as OPS
    with OPS.operation(db, "partage", f"Lien de partage créé pour « {body.recipient} »"):
        sid, tok = SH.create(db, body.recipient, body.sections, body.filters, body.show_cin, body.show_rib,
                             body.allow_pieces, body.expires_at)
    audit(db, "partage créé", "share", sid, {"destinataire": body.recipient, "rubriques": ", ".join(body.sections),
                                            "CIN visible": "oui" if body.show_cin else "non",
                                            "RIB visible": "oui" if body.show_rib else "non",
                                            "pièces": "oui" if body.allow_pieces else "non",
                                            "expire le": body.expires_at or "jamais"})
    return {"id": sid, "urls": _urls(db, st, tok)}


@router.post("/shares/{sid}/revoke")
def revoke(sid: int):
    db = get_state().db
    from ..services import operations as OPS
    rec = db.val("SELECT recipient FROM share WHERE id=?", (sid,)) or ""
    with OPS.operation(db, "partage", f"Lien de partage de « {rec} » révoqué"):
        who = SH.revoke(db, sid)
    audit(db, "partage révoqué", "share", sid, {"destinataire": who})
    return {"ok": True}


@router.get("/shares/{sid}/accesses")
def accesses(sid: int):
    return SH.accesses(get_state().db, sid)


class SnapshotIn(BaseModel):
    title: str = ""
    sections: list[str]
    filters: dict = {}
    filter_label: str = ""
    show_cin: bool = False
    show_rib: bool = False
    password: str
    confirm: str
    expires_at: str | None = None


@router.post("/snapshots")
def snapshot(body: SnapshotIn):
    if body.password != body.confirm:
        raise ValueError("Les deux mots de passe ne sont pas identiques.")
    db = get_state().db
    html = SH.snapshot_html(db, body.title, body.sections, body.filters, body.show_cin, body.show_rib, body.password,
                            body.expires_at, body.filter_label)
    from ..services import operations as OPS
    OPS.log(db, "instantane", f"Instantané protégé « {body.title or 'sans titre'} »",
            reason="un fichier envoyé ne peut pas être révoqué")
    audit(db, "instantané protégé créé", None, None, {"titre": body.title, "rubriques": ", ".join(body.sections),
                                                      "expire le": body.expires_at,
                                                      "CIN visible": "oui" if body.show_cin else "non",
                                                      "RIB visible": "oui" if body.show_rib else "non"})
    name = f"Instantane_protege_{dt.date.today().strftime('%Y-%m-%d')}.html"
    return Response(html.encode("utf-8"), media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(name)}"})
