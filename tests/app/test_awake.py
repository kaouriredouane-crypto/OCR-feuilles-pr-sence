"""Pas de mise en veille pendant une lecture (3.39, D-157). Données fictives."""
import sys
import time

import pytest

from .test_ocr_queue_control import _fake_runner, _prepare, _wait


@pytest.fixture()
def calls(monkeypatch):
    from server.services import awake as A
    out = []
    monkeypatch.setattr(A, "_set_state", lambda f: out.append(f) or True)
    monkeypatch.setattr(A, "on_battery", lambda: False)
    monkeypatch.setattr(A, "CHECK_EVERY", 0)
    return out


ON, OFF = 0x80000001, 0x80000000


def test_demande_puis_retrait_y_compris_debranche_et_reglage(calls, monkeypatch):
    from server.services import awake as A
    want = [True]
    a = A.Awake(lambda: want[0])
    a.update(True)
    a.update(True)
    assert calls == [ON] and a.held
    monkeypatch.setattr(A, "on_battery", lambda: True)
    a.update(True)
    assert calls == [ON, OFF] and not a.held
    monkeypatch.setattr(A, "on_battery", lambda: False)
    a.update(True)
    want[0] = False
    a.update(True)
    assert calls == [ON, OFF, ON, OFF]
    monkeypatch.setattr(A, "on_battery", lambda: 1 / 0)          # une erreur ne gêne jamais la lecture
    want[0] = True
    a.update(True)
    a.update(False)
    assert not a.held


def test_pendant_un_traitement_seulement(unlocked, tmp_path, monkeypatch, calls):
    from server.services import ocr_queue as Q
    st = unlocked
    _prepare(st, tmp_path)
    st.ocr = _fake_runner(st, monkeypatch, delay=0.3)
    jid = Q.create_job(st, "tout")
    assert calls == [] and Q.job_status(st)["awake"] is False
    st.ocr.start()
    time.sleep(0.6)
    assert Q.job_status(st)["awake"] is True
    st.ocr.pause(jid)
    time.sleep(1.5)
    assert calls[-1] == OFF and Q.job_status(st)["awake"] is False      # en pause : veille normale
    st.ocr.resume(jid)
    assert _wait(st, jid, ("terminé",)) == "terminé"
    time.sleep(0.5)
    assert calls == [ON, OFF, ON, OFF]


def test_reglage(client):
    from .conftest import login_client
    hd = login_client(client)
    assert client.get("/api/settings").json()["ocr_sans_veille"] is True
    assert client.put("/api/settings", json={"ocr_sans_veille": False}, headers=hd).json()["ocr_sans_veille"] is False
    assert client.get("/api/settings").json()["ocr_sans_veille"] is False


@pytest.mark.skipif(sys.platform != "win32", reason="fonction de Windows")
def test_vrai_windows():
    from server.services import awake as A
    assert A.on_battery() in (True, False)
    assert A._set_state(ON) is True
    try:                                                         # la demande est bien enregistrée : état précédent renvoyé
        import ctypes
        assert ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint32(ON)) & 1
    finally:
        assert A._set_state(OFF) is True
