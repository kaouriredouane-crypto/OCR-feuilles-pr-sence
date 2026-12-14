"""Contexte de l'opération en cours, propre à chaque fil d'exécution (journal des opérations, D-081).

La fonction SQL `cd_op()` (enregistrée sur chaque connexion) renvoie l'identifiant de l'opération du fil appelant :
les déclencheurs SQL n'enregistrent les modifications que pendant une opération de l'utilisateur, jamais celles du
traitement en arrière-plan d'un autre fil.
"""
import threading

_LOCAL = threading.local()


def current():
    return getattr(_LOCAL, "op", None)


def set_current(op_id):
    _LOCAL.op = op_id
