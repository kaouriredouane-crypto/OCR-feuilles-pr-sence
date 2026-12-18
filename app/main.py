"""Point d'entrée de « Contrôle des dossiers vacataires ».

  main.py [--serve] [--port N] [--open]   serveur local (défaut) — lancé par ControleDossiers.exe
  main.py fichier.xlsx source.zip         ancien mode ligne de commande du moteur v1.x (conservé)
"""
import sys

sys.dont_write_bytecode = True        # aucune écriture dans le dossier de l'application (code précompilé)

import multiprocessing  # noqa: E402
import os  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_engine = os.path.join(os.path.dirname(HERE), "moteur")       # dépôt de développement
if not os.path.isdir(os.path.join(HERE, "ocr_dossiers")) and os.path.isdir(_engine):
    sys.path.insert(0, _engine)


def _redirect_streams():
    """Sous pythonw.exe il n'y a pas de console : sorties vers le journal technique."""
    if sys.stdout is None or sys.stderr is None:
        from server import paths
        fh = open(paths.home_sub("journaux", "console.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or fh
        sys.stderr = sys.stderr or fh


def main(argv):
    _redirect_streams()
    args = [a for a in argv if not a.startswith("--")]
    if len(args) >= 2:
        from ocr_dossiers import engine
        from server import paths
        r = engine.run(args[0], args[1], paths.tessdata_dir(),
                       progress=lambda d, t, m: print(f"[{d}/{t}] {m}", flush=True), app_dir=paths.referentiels_dir())
        print(r)
        return
    port = None
    if "--port" in argv:
        port = int(argv[argv.index("--port") + 1])
    from server.runner import serve
    serve(port=port, open_browser="--open" in argv)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main(sys.argv[1:])
