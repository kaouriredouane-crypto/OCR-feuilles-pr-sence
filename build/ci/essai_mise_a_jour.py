"""Essai réel de la mise à jour en un clic (D-130) sur le programme installé et lancé (Windows ou Wine).

  python essai_mise_a_jour.py <dossier des données> <dossier du programme> <Téléchargements> <mot de passe> <mode>

  mode « compte »   : crée le compte (programme neuf) ;
  mode « reussite » : ajoute un profil fictif, installe ControleDossiers-<v>.zip trouvé dans Téléchargements, vérifie la
                      nouvelle version, le message, les données et qu'il ne reste aucun dossier à côté du programme ;
  mode « echec »    : installe une version qui ne démarre pas et vérifie le retour automatique à l'ancienne version.
  Options : --version <attendue après l'installation> --zip <nom du ZIP>.
"""
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.request

DATA, PROG, DL, PW, MODE = sys.argv[1:6]
OPT = dict(zip(sys.argv[6::2], sys.argv[7::2], strict=True))
jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
csrf = None


def base():
    with open(os.path.join(DATA, "server.json"), encoding="utf-8") as fh:
        return f"http://127.0.0.1:{json.load(fh)['port']}"


def call(path, body=None):
    h = {"Content-Type": "application/json", "X-Requested-With": "cd"}
    if csrf:
        h["X-CSRF-Token"] = csrf
    req = urllib.request.Request(base() + "/api" + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers=h, method="POST" if body is not None else "GET")
    try:
        with op.open(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"ÉCHEC {path} : {e.code} {e.read()[:300]!r}") from e


def health():
    try:
        with urllib.request.urlopen(base() + "/api/health", timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def login():
    global csrf
    jar.clear()
    csrf = None
    csrf = call("/auth/login", {"password": PW})["csrf"]


def check(cond, what):
    if not cond:
        raise SystemExit("ÉCHEC : " + what)


def leftovers(wait=90):
    """Dossiers restant à côté du programme (l'ancienne version est supprimée juste après le redémarrage)."""
    parent, name = os.path.split(os.path.normpath(PROG))
    t0 = time.time()
    while True:
        left = [d for d in os.listdir(parent) if d != name and d.startswith(name)]
        if not left or time.time() - t0 > wait:
            return left
        time.sleep(2)


def install(zipname, want):
    old = time.time() - 3600
    os.utime(os.path.join(DL, zipname), (old, old))
    u = call("/update")
    print("  version", u["version"], "; trouvées :", [c["version"] for c in u["candidates"]], "; installable :",
          u["can_install"])
    c = next((c for c in u["candidates"] if c["name"] == zipname), None)
    check(c, f"{zipname} non proposé")
    first = health()["instance"]
    call("/update/install", {"path": c["path"]})
    while True:
        try:
            j = call("/update/job")
        except (OSError, urllib.error.URLError, SystemExit):   # arrêtée, ou déjà la nouvelle instance (non connecté)
            j = {"state": "terminé", "error": "(arrêt de l'application en cours)"}
        if j.get("state") != "en cours":
            break
        time.sleep(1)
    print("  préparation :", j.get("state"), j.get("error") or "")
    check(j["state"] == "terminé", "préparation")
    t0 = time.time()
    while time.time() - t0 < 420:
        h = health()
        if h and h["instance"] != first:
            print(f"  nouvelle instance après {time.time() - t0:.0f} s : version {h['version']}")
            check(h["version"] == want, f"version {h['version']} au lieu de {want}")
            break
        time.sleep(2)
    else:
        raise SystemExit("ÉCHEC : l'application n'a pas redémarré")
    time.sleep(3)
    login()
    n = call("/update/notice", {})["notice"]
    print("  message :", n and (n.get("message") or "installée"))
    return n


if MODE == "compte":
    csrf = call("/auth/setup", {"password": PW, "confirm": PW})["csrf"]
    print("compte créé ; version", health()["version"])
elif MODE == "reussite":
    login()
    call("/teachers", {"nom": "FICTIF", "prenom": "Avant Maj", "cin": "ZZ999999"})
    n = install(OPT["--zip"], OPT["--version"])
    check(n and n["ok"] and n["version"] == OPT["--version"], "message de réussite")
    check("FICTIF" in [t["nom"] for t in call("/teachers")], "données conservées")
    left = leftovers()
    check(not left, f"dossiers restants : {left}")
    with open(os.path.join(PROG, "MANIFEST.json"), encoding="utf-8") as fh:
        check(json.load(fh)["version"] == OPT["--version"], "programme remplacé")
    print("MISE A JOUR OK")
elif MODE == "echec":
    login()
    call("/teachers", {"nom": "AVANTECHEC", "prenom": "Fictif", "cin": "ZZ888888"})
    n = install(OPT["--zip"], OPT["--version"])
    check(n and n["ok"] is False and "remise en place" in n["message"], "message de retour arrière")
    names = [t["nom"] for t in call("/teachers")]
    check("FICTIF" in names and "AVANTECHEC" in names, "données d'avant la mise à jour")
    left = leftovers()
    check(not left, f"dossiers restants : {left}")
    with open(os.path.join(PROG, "MANIFEST.json"), encoding="utf-8") as fh:
        check(json.load(fh)["version"] == OPT["--version"], "ancienne version remise")
    print("RETOUR ARRIERE OK")
