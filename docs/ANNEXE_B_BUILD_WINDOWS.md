# Annexe B — Fabriquer et tester le paquet Windows depuis Linux (Claude Code web)

Méthode **éprouvée** : toutes les versions 1.0 → 1.8 du moteur ont été construites ainsi, depuis un environnement
Linux sans accès au PC de l'utilisateur, puis testées sous Wine avant livraison.

## B1. Réseau disponible dans l'environnement (constaté)
- OK : PyPI (`pip`, y compris roues Windows), `conda.anaconda.org` (paquets conda-forge), `raw.githubusercontent.com`,
  dépôts apt (Debian/Ubuntu), proxy Go.
- Bloqué : `python.org` (installeurs), `api.github.com`, la plupart des sites. Ne pas insister : passer par conda-forge / PyPI.

## B2. Runtime Python Windows (sans python.org)
1. `pip install py-rattler` puis `python build/mkenv.py` : résout `python 3.12.*`, `tk`, `pip` pour **win-64** sur
   conda-forge et installe le préfixe dans `build/winpy` (pas de scripts de lien exécutés).
2. Roues Windows dans le préfixe :
   ```bash
   pip install --no-compile --only-binary=:all: --platform win_amd64 --python-version 3.12 --implementation cp \
     --target build/winpy/Lib/site-packages \
     "pymupdf==1.26.*" tesserocr python-docx openpyxl pillow rapidfuzz \
     fastapi uvicorn starlette pydantic python-multipart argon2-cffi cryptography
   ```
   - `tesserocr` (roue win_amd64) **embarque Tesseract 5.5 et ses DLL** : rien d'autre à installer pour l'OCR.
   - **PyMuPDF épinglé `==1.26.*`** : la 2.x tire `onnxruntime` + `numpy` (+ des centaines de Mo) et **numpy plante
     sous Wine** (`ucrtbase.crealf` non implémenté). Éviter numpy dans tout le runtime.
   - Vérifier chaque nouvelle dépendance : roue `win_amd64` cp312 disponible ? import OK sous Wine ?
   - Si `pip --platform` refuse une dépendance pure-Python, ajouter `--no-deps` et l'installer séparément.
3. Allègement : supprimer `Lib/test`, `idlelib`, `ensurepip`, `lib2to3`, `turtledemo`, `tkinter/test`, `Tools`,
   `include`, `Scripts`, `conda-meta`, `pip`, `setuptools`, `*.lib`, `*.a`, `__pycache__` (≈ 290 Mo → ZIP ≈ 120 Mo).

## B3. Modèles Tesseract
`build/get_tessdata.sh` : `fra` et `ara` depuis `tessdata_best`, `eng` depuis `tessdata` (rapide, sert à la
2ᵉ lecture RIB et aux zones chiffrées), `osd` depuis `tessdata`. Les `.traineddata` sont indépendants de l'OS.

## B4. Lanceur `ControleDossiers.exe`
Source Go dans `build/launcher/` (aucune dépendance). Compilation croisée :
```bash
GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -ldflags "-H=windowsgui -s -w" -o ControleDossiers.exe .
```
Le lanceur actuel démarre `runtime\pythonw.exe app\main.py` sans console (variables `PYTHONHOME`, `PATH`,
`TCL_LIBRARY`, `TK_LIBRARY`, `PYTHONUTF8`) et affiche une boîte d'erreur si `runtime` est introuvable.
**À adapter** : attendre que le serveur réponde sur `127.0.0.1:<port>` puis ouvrir le navigateur
(`rundll32 url.dll,FileProtocolHandler <url>` ou `cmd /c start`), gérer l'instance unique.

## B5. Tests sous Wine
- Installation : `apt-get install -y wine64 wine xvfb xdotool imagemagick` ; toujours `export WINEDEBUG=-all` et
  lancer Wine **sans `TMPDIR`** (`env -u TMPDIR wine …`, voir B6).
- Moteur en ligne de commande : `wine runtime/python.exe app/main.py 'Z:\chemin\fichier.xlsx' 'Z:\chemin\source.zip'`.
- Interface web : lancer le serveur sous Wine (`wine runtime/python.exe app/main.py --serve`), il écoute
  `127.0.0.1` partagé avec Linux → piloter un **navigateur headless Linux** (Playwright/Chromium installé via pip)
  sur `http://127.0.0.1:<port>` pour les tests de bout en bout et les captures d'écran.
- Fenêtres natives / lanceur : `Xvfb :99 &`, `DISPLAY=:99`, `wine ControleDossiers.exe`, capture `import -window root x.png`,
  clics `xdotool`.
- `%LOCALAPPDATA%` sous Wine : `~/.wine/drive_c/users/<user>/AppData/Local`.

## B6. Pièges connus (rencontrés)
| Symptôme | Cause | Solution |
|---|---|---|
| `CopyFile2 unimplemented` | `shutil.copy2/copyfile` sous Wine | `shutil.copyfileobj` (fonctionne aussi sous Windows) |
| crash `ucrtbase.crealf` | numpy sous Wine | pas de numpy ; PyMuPDF 1.26 |
| accents illisibles en console Wine | affichage console uniquement | ignorer (les fichiers sont corrects) |
| `multiprocessing` depuis `pythonw` | spawn Windows | `freeze_support()` + garde `if __name__ == "__main__"` ; fonctionne |
| Excel ouvert par l'utilisateur | verrou `~$fichier.xlsx` | détecter et afficher « Fermez le fichier » |
| ZIP OneDrive à noms cp437 | drapeau UTF-8 absent | ré-encoder cp437 → utf-8 (déjà dans `engine.Source`) |
| Arabe inversé dans les mots OCR | ordre visuel | comparer le mot et son inverse (déjà dans le moteur) |
| `free(): invalid pointer` dès le moindre `wine cmd` (constaté le 23/11/2026, Wine 9.0 et 10.0 d'Ubuntu) | le Wine d'Ubuntu fait `free()` sur la valeur de `getenv("TMPDIR")` quand `TMPDIR` est définie (analyse gdb) | **lancer Wine sans `TMPDIR`** : `env -u TMPDIR wine …` (et `env -u TMPDIR wineboot -i` pour créer le préfixe) |
| `init_sys_streams: Invalid handle` en lançant Python sous Wine en arrière-plan | sortie redirigée vers un fichier Linux | rediriger par un tube : `wine python.exe x.py 2>&1 \| cat > log &` |
| `LOCALAPPDATA` ignorée sous Wine | Wine impose sa propre valeur | le cache est dans `~/.wine/drive_c/users/<user>/AppData/Local` |
| `free(): invalid pointer` (autre cause possible) | changement du noyau / du bac à sable de l'environnement (constaté après une longue pause, réinstallation sans effet) | essayer un environnement neuf ; sinon tester le même code sous Linux (Python identique, mêmes tests), le signaler explicitement à l'utilisateur et lui demander de tester le ZIP sur son PC avant de continuer |

## B7. Livraison
`ControleDossiers/` = `ControleDossiers.exe` + `runtime/` + `app/` + `tessdata/` + `referentiels/` +
`Guide_utilisation.pdf` → `zip -qr -9 ControleDossiers.zip ControleDossiers` → `unzip -tq` → test sous Wine
sur un jeu de données fictif → livraison. Windows SmartScreen avertira (exécutable non signé) : le guide l'explique.

## B9. Contrôle automatique sur un vrai Windows (D-112)
`.github/workflows/controle-windows.yml` refait à chaque envoi : fabrication du paquet (Linux), suite pytest sur
Windows depuis un dossier à accents, premier lancement du vrai `ControleDossiers.exe` et parcours complet, puis
vérification que le dossier du programme n'a pas été modifié. Préparer le runtime à la main revient à :
```bash
bash build/ci/preparer_runtime.sh      # build/winpy : Python 3.12 win-64 + roues figées (build/ci/requirements-runtime.txt)
python build/build_portable.py dist
```
Wine reste utile pour essayer vite en local ; le contrôle Windows fait foi avant une livraison.

## B10. Publication automatique d'une version (D-117)
Quand une demande de fusion est fusionnée dans la branche principale et que les 4 contrôles sont verts, le job
« Publication de la version » crée la version GitHub `v<VERSION>` (valeur de `app/server/paths.py`) avec le paquet
testé (`ControleDossiers-<VERSION>.zip`) et la section correspondante de `NOTES_DE_VERSION.md`
(`build/ci/notes_version.py`). Une version publiée n'est jamais remplacée. L'utilisateur télécharge le paquet depuis
la page « Releases » du dépôt, sans attendre un envoi.

Méthode (rappelée dans `CLAUDE.md`) : une seule branche de travail à la fois ; chaque livraison = VERSION augmentée,
section ajoutée en tête de `NOTES_DE_VERSION.md`, contrôle Windows vert, fusion par « Rebase and merge ».

## B11. Mise à jour en un clic (D-130)
- `build_portable.py` écrit `ControleDossiers/MANIFEST.json` (version, SHA-256 et taille de chaque fichier) avant le
  ZIP : c'est ce que l'application vérifie avant d'installer. Ne jamais modifier un fichier du paquet après coup sans
  réécrire le manifeste (`python build/ci/manifeste.py <dossier> <version>`).
- Le lanceur sert aussi d'installeur (`ControleDossiers.exe --installer …`, `build/launcher/install.go`).
- Essai réel : `python build/ci/manifeste.py --version-suivante ControleDossiers.zip 3.21.1 ControleDossiers-3.21.1.zip`
  (ajouter `--casse` pour une version qui ne démarre pas), déposer le ZIP dans Téléchargements, puis
  `python build/ci/essai_mise_a_jour.py <données> <programme> <Téléchargements> <mot de passe> reussite|echec
  --version <attendue> --zip <nom>`. Le contrôle Windows (B9) fait les deux essais après le parcours.
