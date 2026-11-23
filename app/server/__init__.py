"""Serveur de l'application « Contrôle des dossiers vacataires »."""
import sys

from . import paths

if paths.engine_dir() not in sys.path:
    sys.path.insert(0, paths.engine_dir())
