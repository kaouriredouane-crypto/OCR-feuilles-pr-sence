"""Pas de mise en veille du PC pendant une lecture (3.39, D-157). L'écran peut s'éteindre ; aucun réglage de Windows n'est
modifié : la demande vaut pour le fil de la file de lecture et disparaît avec lui, même si l'application s'arrête net."""
import logging
import sys
import time

log = logging.getLogger(__name__)
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
CHECK_EVERY = 20             # s : le PC peut être débranché en cours de lecture


def _set_state(flags):
    """Vrai si Windows a accepté. À appeler depuis le fil qui lit : la demande est propre à ce fil."""
    if sys.platform != "win32":
        return False
    import ctypes
    fn = ctypes.windll.kernel32.SetThreadExecutionState
    fn.argtypes, fn.restype = [ctypes.c_uint32], ctypes.c_uint32
    return bool(fn(flags))


def on_battery():
    """Vrai seulement si Windows dit que le PC n'est pas branché."""
    if sys.platform != "win32":
        return False
    import ctypes

    class Power(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
                    ("life", ctypes.c_uint32), ("full", ctypes.c_uint32)]
    p = Power()
    return bool(ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p))) and p.ac == 0


class Awake:
    def __init__(self, enabled):
        self.enabled = enabled               # fonction : réglage de l'utilisateur
        self.held = False
        self._next = 0.0

    def update(self, reading):
        """Appelé par le fil de la file à chaque tour. Ne lève jamais d'erreur : une lecture ne doit pas en dépendre."""
        try:
            now = time.monotonic()
            if not reading:
                self._next = 0.0
                want = False
            elif now < self._next:
                return
            else:
                self._next = now + CHECK_EVERY
                want = self.enabled() and not on_battery()
            if want and not self.held:
                self.held = _set_state(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
            elif self.held and not want:
                _set_state(ES_CONTINUOUS)
                self.held = False
        except Exception:
            log.exception("mise en veille")
            self._next = time.monotonic() + CHECK_EVERY
