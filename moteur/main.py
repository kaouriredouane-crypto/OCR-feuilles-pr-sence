"""Point d'entrée : Contrôle des dossiers vacataires (OCR local)."""
import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def find_tessdata():
    for p in (os.path.join(HERE, "tessdata"), os.path.join(os.path.dirname(HERE), "tessdata")):
        if os.path.isfile(os.path.join(p, "fra.traineddata")):
            return p
    raise SystemExit("Dossier 'tessdata' introuvable à côté du programme.")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    td = find_tessdata()
    if len(sys.argv) >= 3:                       # mode ligne de commande : main.py fichier.xlsx source.zip
        from ocr_dossiers import engine
        r = engine.run(sys.argv[1], sys.argv[2], td,
                       progress=lambda d, t, m: print(f"[{d}/{t}] {m}", flush=True), app_dir=HERE)
        print(r)
    else:
        from ocr_dossiers import gui
        gui.main(td, HERE)
