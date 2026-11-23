"""Fenêtre de l'application (français)."""
import json
import os
import queue
import sys
import threading
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import config as C
from . import engine

APP_TITLE = "Contrôle des dossiers vacataires"


def _settings_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "ControleDossiers")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "parametres.json")


def load_settings():
    try:
        with open(_settings_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_settings(s):
    try:
        with open(_settings_path(), "w", encoding="utf-8") as fh:
            json.dump(s, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


class App(tk.Tk):
    def __init__(self, tessdata):
        super().__init__()
        self.tessdata = tessdata
        self.title(f"{APP_TITLE}  –  v{C.VERSION}")
        self.geometry("780x560")
        self.minsize(640, 460)
        self.q = queue.Queue()
        self.running = False
        st = load_settings()
        self.excel = tk.StringVar(value=st.get("excel", ""))
        latest = engine.latest_zip_in_downloads()
        self.source = tk.StringVar(value=latest or st.get("source", ""))
        self._build()
        self.after(150, self._poll)

    # ------------------------------------------------------------------ interface
    def _build(self):
        pad = {"padx": 10, "pady": 4}
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure("Go.TButton", font=("Segoe UI", 11, "bold"), padding=8)

        head = ttk.Label(self, text=APP_TITLE, font=("Segoe UI", 15, "bold"))
        head.pack(anchor="w", padx=12, pady=(12, 0))
        ttk.Label(self, text="Lecture 100 % locale (OCR hors ligne). Aucune donnée n'est envoyée sur Internet.",
                  foreground="#555").pack(anchor="w", padx=12, pady=(0, 8))

        f1 = ttk.LabelFrame(self, text="1. Fichier Excel de contrôle (noms en colonnes A et B)")
        f1.pack(fill="x", **pad)
        ttk.Entry(f1, textvariable=self.excel).pack(side="left", fill="x", expand=True, padx=6, pady=6)
        ttk.Button(f1, text="Choisir…", command=self._pick_excel).pack(side="left", padx=6)

        f2 = ttk.LabelFrame(self, text="2. Dossiers : ZIP téléchargé depuis OneDrive (ou un dossier)")
        f2.pack(fill="x", **pad)
        ttk.Entry(f2, textvariable=self.source).pack(side="left", fill="x", expand=True, padx=6, pady=6)
        ttk.Button(f2, text="ZIP…", command=self._pick_zip).pack(side="left", padx=2)
        ttk.Button(f2, text="Dossier…", command=self._pick_dir).pack(side="left", padx=(2, 6))
        ttk.Label(self, text="Astuce : le ZIP le plus récent de « Téléchargements » est proposé automatiquement.",
                  foreground="#555").pack(anchor="w", padx=14)

        f3 = ttk.Frame(self)
        f3.pack(fill="x", padx=10, pady=(10, 4))
        self.btn = ttk.Button(f3, text="▶  Lancer le contrôle", style="Go.TButton", command=self._start)
        self.btn.pack(side="left")
        self.btn_open = ttk.Button(f3, text="Ouvrir le fichier Excel", command=self._open_excel)
        self.btn_open.pack(side="left", padx=8)

        self.pb = ttk.Progressbar(self, mode="determinate")
        self.pb.pack(fill="x", padx=12, pady=6)
        self.status = ttk.Label(self, text="Prêt.")
        self.status.pack(anchor="w", padx=12)

        f4 = ttk.LabelFrame(self, text="Journal")
        f4.pack(fill="both", expand=True, **pad)
        self.log = tk.Text(f4, height=10, wrap="word", font=("Consolas", 9), state="disabled")
        sb = ttk.Scrollbar(f4, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    def _pick_excel(self):
        p = filedialog.askopenfilename(title="Fichier Excel de contrôle",
                                       filetypes=[("Excel", "*.xlsx *.xlsm"), ("Tous", "*.*")])
        if p:
            self.excel.set(p)

    def _pick_zip(self):
        d = os.path.join(os.path.expanduser("~"), "Downloads")
        p = filedialog.askopenfilename(title="ZIP téléchargé depuis OneDrive", initialdir=d,
                                       filetypes=[("ZIP", "*.zip")])
        if p:
            self.source.set(p)

    def _pick_dir(self):
        p = filedialog.askdirectory(title="Dossier contenant les dossiers des enseignants")
        if p:
            self.source.set(p)

    def _open_excel(self):
        p = self.excel.get()
        if p and os.path.exists(p) and sys.platform.startswith("win"):
            os.startfile(p)

    def _write(self, msg):
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    # ------------------------------------------------------------------ traitement
    def _start(self):
        if self.running:
            return
        x, s = self.excel.get().strip(), self.source.get().strip()
        if not x or not os.path.isfile(x):
            messagebox.showwarning(APP_TITLE, "Choisissez d'abord le fichier Excel de contrôle.")
            return
        if not s or not os.path.exists(s):
            messagebox.showwarning(APP_TITLE, "Choisissez le ZIP téléchargé depuis OneDrive (ou un dossier).")
            return
        save_settings({"excel": x, "source": s})
        self.running = True
        self.btn.state(["disabled"])
        self.pb["value"] = 0
        self._write(f"— Démarrage : {os.path.basename(x)}  ←  {os.path.basename(s)}")
        threading.Thread(target=self._worker, args=(x, s), daemon=True).start()

    def _worker(self, x, s):
        try:
            res = engine.run(x, s, self.tessdata, progress=lambda d, t, m: self.q.put(("p", d, t, m)),
                             app_dir=getattr(self, "app_dir", None))
            self.q.put(("ok", res))
        except Exception as e:
            from .excel_io import ExcelLocked
            if isinstance(e, (ExcelLocked, ValueError, FileNotFoundError)):
                self.q.put(("err", str(e)))
            else:
                self.q.put(("err", f"Erreur inattendue : {e}\n\n{traceback.format_exc(limit=3)}"))

    def _poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                if item[0] == "p":
                    _, d, t, m = item
                    self.pb["maximum"] = max(t, 1)
                    self.pb["value"] = d
                    self.status.configure(text=m)
                    self._write(m)
                elif item[0] == "ok":
                    self._done(item[1])
                elif item[0] == "err":
                    self.running = False
                    self.btn.state(["!disabled"])
                    self.status.configure(text="Erreur.")
                    self._write("ERREUR : " + item[1])
                    messagebox.showerror(APP_TITLE, item[1])
        except queue.Empty:
            pass
        self.after(150, self._poll)

    def _done(self, r):
        self.running = False
        self.btn.state(["!disabled"])
        self.pb["value"] = self.pb["maximum"]
        lines = [
            f"{r['enseignants']} enseignant(s) traité(s), {r['fichiers_lus']} fichier(s) lu(s).",
            f"{r['a_verifier']} ligne(s) à contrôler (score < {C.SCORE_THRESHOLD} %, en jaune).",
        ]
        lines.append(f"Grades (colonne C) : {r['grades_ok']} conforme(s), {r['grades_ko']} non conforme(s) "
                     f"(en rouge), {r['grades_nj']} non justifié(s) (en orange) — voir colonne V.")
        lines.append(f"Contrats : {r['contrats_ok']} signé(s) et légalisé(s), {r['contrats_ko']} non valide(s) "
                     f"(non signé ou non légalisé, en rouge), {r['contrats_av']} à vérifier (en orange), "
                     f"{r['contrats_absents']} absent(s).")
        lines.append(f"RIB : {r['rib_100']} certain(s) à 100 %, {r['rib_70']} à vérifier (70 %), "
                     f"{r['rib_0']} absent(s) ou illisible(s) (0 %).")
        if r["sans_fichier"]:
            lines.append(f"{r['sans_fichier']} enseignant(s) sans aucun fichier trouvé.")
        if r["non_attribues"]:
            lines.append(f"{r['non_attribues']} fichier(s) non attribué(s) (voir l'onglet « Détail fichiers »).")
        if r["valides_modifies"]:
            lines.append(f"\n{len(r['valides_modifies'])} enseignant(s) validé(s) en colonne U ont été modifiés "
                         f"(lignes en bleu) :\n  • " + "\n  • ".join(r["valides_modifies"]))
        lines.append(f"\nSauvegarde avant mise à jour :\n{r['sauvegarde']}")
        msg = "\n".join(lines)
        self.status.configure(text="Terminé.")
        self._write("— Terminé.\n" + msg)
        messagebox.showinfo(APP_TITLE, "Contrôle terminé.\n\n" + msg)


def main(tessdata, app_dir=None):
    app = App(tessdata)
    app.app_dir = app_dir
    app.mainloop()
