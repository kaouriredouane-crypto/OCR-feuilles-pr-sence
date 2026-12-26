"""Nombre de lectures en parallèle conseillé et temps restant d'un traitement (3.38, D-156)."""
import os
import sys

GB = 1024 ** 3
MAX_WORKERS = 8
MIN_SAMPLES = 3
MAX_STEP = 30                # s : au-delà, le PC était en veille (ou bloqué) ; ce temps n'est pas du temps de lecture


def total_memory():
    """Mémoire vive du PC en octets ; None si inconnue."""
    try:
        if sys.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (k, ctypes.c_ulonglong) for k in ("total", "avail", "ptotal", "pavail", "vtotal", "vavail", "ext")]
            st = Status()
            st.length = ctypes.sizeof(Status)
            return int(st.total) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)) else None
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except Exception:
        return None


def advised_workers(cpus=None, memory=None):
    """Jamais moins qu'avant la 3.38 (4 au plus, un cœur laissé libre). Au-delà : deux cœurs laissés libres, et environ
    1 Go de mémoire par lecture après 4 Go gardés pour Windows et les autres logiciels."""
    cpus = cpus or os.cpu_count() or 2
    base = max(1, min(4, cpus - 1))
    memory = memory or total_memory()
    if not memory:
        return base
    return max(base, min(MAX_WORKERS, cpus - 2, round(memory / GB) - 4))


def _group(ext, size):
    """Fichiers comparables : même type, taille voisine (d'un facteur 4)."""
    return (ext or "").lower(), max(1, size or 1).bit_length() // 2


class Speed:
    """Temps restant d'un traitement. Chaque fichier restant compte pour la durée moyenne des fichiers comparables déjà
    lus (type, taille) ; le total est divisé par le nombre de lectures réellement menées de front. Le temps de pause ou
    de veille du PC n'est pas compté. Mesures de CE traitement seulement."""

    def __init__(self, job_id, left):
        self.job_id = job_id
        self.left = dict(left)               # contenu à lire -> (type, taille)
        self.groups = {}                     # groupe -> [nombre, secondes]
        self.n = self.secs = self.active = 0
        self.dossiers = 0                    # dossiers terminés depuis le début des mesures
        self._last = None

    def tick(self, now, running):
        """Appelé à chaque tour de la file : cumule le temps de travail effectif."""
        if running and self._last is not None:
            self.active += min(max(0, now - self._last), MAX_STEP)
        self._last = now

    def read(self, key, secs):
        kind = self.left.pop(key, None)
        if secs is None or kind is None:
            return
        g = self.groups.setdefault(_group(*kind), [0, 0.0])
        g[0] += 1
        g[1] += secs
        self.n += 1
        self.secs += secs

    def skip(self, key):
        """Fichier qui n'est plus à lire (déjà en mémoire, introuvable, illisible)."""
        return self.left.pop(key, None) is not None

    def eta(self, dossiers_left=0):
        if self.left:
            if self.n < MIN_SAMPLES or self.active <= 0 or self.secs <= 0:
                return None
            mean = self.secs / self.n
            todo = 0.0
            for kind in list(self.left.values()):
                n, s = self.groups.get(_group(*kind), (0, 0.0))
                todo += (s + mean) / (n + 1)                  # peu de mesures : proche de la moyenne générale
            return int(todo * self.active / self.secs)
        # rien à lire (recalcul, dossiers déjà lus) : cadence des dossiers
        if dossiers_left > 0 and self.dossiers >= MIN_SAMPLES and self.active > 0 and not self.n:
            return int(dossiers_left * self.active / self.dossiers)
        return None
