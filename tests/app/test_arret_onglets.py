"""3.40.2 (D-161, anomalie signalée par l'utilisateur le 29/12/2026) : fermer l'onglet laissait le programme en marche.
Plus aucun onglet depuis 3 minutes → arrêt comme « Quitter », sauf pendant une lecture OCR."""
import time
import types


def _st(seen):
    return types.SimpleNamespace(server=types.SimpleNamespace(should_exit=False), last_seen=seen, db=None)


def test_onglets_fermes_arret(monkeypatch):
    from server import runner
    from server.api import auth
    stopped = []
    monkeypatch.setattr(auth, "_stop", lambda st: stopped.append(st) or st.server.__setattr__("should_exit", True))
    st = _st(time.time() - 400)
    assert runner.watch_tabs(st, grace=180, sleep=lambda s: None) is True and stopped == [st]


def test_jamais_d_onglet_ou_onglet_recent_pas_d_arret(monkeypatch):
    from server import runner
    from server.api import auth
    monkeypatch.setattr(auth, "_stop", lambda st: (_ for _ in ()).throw(AssertionError("arrêt à tort")))
    for seen in (None, time.time()):
        st = _st(seen)
        n = []

        def sleep(_s, st=st, n=n):
            n.append(1)
            if len(n) > 3:
                st.server.should_exit = True
        assert runner.watch_tabs(st, grace=180, sleep=sleep) is False


def test_lecture_en_cours_terminee_d_abord(monkeypatch):
    from server import runner
    from server.api import auth
    stopped = []
    monkeypatch.setattr(auth, "_stop", lambda st: stopped.append(1))
    states = iter(["lecture en cours", "lecture en cours", None])
    monkeypatch.setattr(runner, "busy", lambda st: next(states))
    assert runner.watch_tabs(_st(time.time() - 400), grace=180, sleep=lambda s: None) is True and stopped == [1]


def test_signe_de_vie_sans_session(client):
    from server.state import get_state
    get_state().last_seen = None
    assert client.get("/api/system/alive").json() == {"ok": True}
    assert get_state().last_seen and time.time() - get_state().last_seen < 5
