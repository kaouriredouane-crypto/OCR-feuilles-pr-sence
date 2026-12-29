"""Compte, connexion, code de secours, arrêt de l'application."""
import threading

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from .. import paths
from ..crypto import MIN_PASSWORD
from ..logs import audit
from ..state import SESSION_IDLE, get_state

router = APIRouter()
COOKIE = "cd_session"


class Setup(BaseModel):
    password: str
    confirm: str


class Login(BaseModel):
    password: str


class Recover(BaseModel):
    code: str
    password: str
    confirm: str


class ChangePw(BaseModel):
    old: str
    new: str
    confirm: str


def _set_cookie(resp: Response, tok):
    resp.set_cookie(COOKIE, tok, httponly=True, samesite="strict", path="/")


def _ip(request):
    return request.client.host if request.client else None


@router.get("/health")
def health():
    st = get_state()
    # app_dir : permet au lanceur de reconnaître une instance lancée depuis un autre dossier (ancienne version)
    return {"app": paths.APP_NAME, "version": paths.VERSION, "instance": st.instance_id, "app_dir": paths.ROOT_DIR}


@router.get("/system/alive")
def alive():
    """3.40.2 (D-161) : un onglet de l'application est ouvert (signe envoyé toutes les 20 s par l'interface)."""
    import time
    get_state().last_seen = time.time()
    return {"ok": True}


class StopIn(BaseModel):
    instance: str


@router.post("/system/stop")
def stop_for_update(body: StopIn, request: Request):
    """Arrêt demandé par le lanceur d'une autre version (mise à jour). Preuve exigée : l'identifiant d'instance,
    lisible seulement dans le dossier de données de l'utilisateur (server.json)."""
    import secrets as _s
    st = get_state()
    if not _s.compare_digest(body.instance, st.instance_id):
        raise ValueError("Identifiant d'instance incorrect.")
    if st.db is not None:
        audit(st.db, "application arrêtée pour mise à jour", ip=_ip(request))
    return _stop(st)


@router.get("/session")
def session(request: Request):
    st = get_state()
    sess = st.session(request.cookies.get(COOKIE), touch=False)
    return {"initialized": st.keystore.initialized, "unlocked": st.unlocked, "authenticated": bool(sess and st.unlocked),
            "csrf": sess["csrf"] if sess and st.unlocked else None, "version": paths.VERSION,
            "idle_minutes": SESSION_IDLE // 60, "min_password": MIN_PASSWORD}


@router.post("/auth/setup")
def setup(body: Setup, request: Request, response: Response):
    st = get_state()
    if st.keystore.initialized:
        raise ValueError("Le compte existe déjà : connectez-vous.")
    if body.password != body.confirm:
        raise ValueError("Les deux mots de passe ne sont pas identiques.")
    code = st.setup(body.password)
    tok = st.new_session("admin")
    _set_cookie(response, tok)
    audit(st.db, "compte créé", ip=_ip(request))
    return {"recovery_code": code, "csrf": st.sessions[tok]["csrf"]}


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response):
    st = get_state()
    if not st.keystore.initialized:
        raise ValueError("Aucun compte : créez d'abord votre mot de passe.")
    try:
        tok = st.login(body.password)
    except Exception:
        if st.db is not None:
            audit(st.db, "connexion refusée", ip=_ip(request))
        raise
    _set_cookie(response, tok)
    audit(st.db, "connexion", ip=_ip(request))
    return {"csrf": st.sessions[tok]["csrf"]}


@router.post("/auth/recover")
def recover(body: Recover, request: Request, response: Response):
    st = get_state()
    if body.password != body.confirm:
        raise ValueError("Les deux mots de passe ne sont pas identiques.")
    tok, code = st.recover(body.code, body.password)
    _set_cookie(response, tok)
    audit(st.db, "mot de passe réinitialisé (code de secours)", ip=_ip(request))
    return {"recovery_code": code, "csrf": st.sessions[tok]["csrf"]}


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    st = get_state()
    st.logout(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


class RecoveryIn(BaseModel):
    password: str


@router.post("/auth/recovery-code")
def recovery_code(body: RecoveryIn, request: Request):
    st = get_state()
    code = st.keystore.new_recovery("admin", body.password)
    from ..services import operations as OPS
    OPS.log(st.db, "compte", "Nouveau code de secours créé", reason="sécurité du compte")
    audit(st.db, "nouveau code de secours créé", ip=_ip(request))
    return {"recovery_code": code}


@router.post("/auth/password")
def change_password(body: ChangePw, request: Request):
    st = get_state()
    if body.new != body.confirm:
        raise ValueError("Les deux nouveaux mots de passe ne sont pas identiques.")
    st.keystore.change_password("admin", body.old, body.new)
    from ..services import operations as OPS
    OPS.log(st.db, "compte", "Mot de passe modifié", reason="sécurité du compte")
    audit(st.db, "mot de passe modifié", ip=_ip(request))
    return {"ok": True}


@router.post("/system/quit")
def quit_app(request: Request):
    st = get_state()
    audit(st.db, "application quittée", ip=_ip(request))
    return _stop(st)


def _stop(st):
    def stop():
        import time
        time.sleep(0.5)
        if st.ocr:
            st.ocr.stop()
        if st.backups:
            st.backups.stop(wait=True)           # 3.40.2 : une sauvegarde en cours d'écriture se termine d'abord
        if st.watch:
            st.watch.stop()
        st.shutdown()
        if st.server is not None:
            st.server.should_exit = True
    threading.Thread(target=stop, daemon=True).start()
    return {"ok": True}
