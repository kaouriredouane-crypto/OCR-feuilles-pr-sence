// Lanceur de "Contrôle des dossiers vacataires" (sans console, aucune dépendance).
//
//  1. Si une instance tourne déjà (server.json + /api/health) : ouvre simplement le navigateur.
//  2. Sinon démarre runtime\pythonw.exe app\main.py, attend que le serveur réponde, puis ouvre le navigateur
//     par défaut sur http://127.0.0.1:<port>.
//  3. Avec --installer (mise à jour en un clic, D-130) : voir install.go.
package main

import (
	"encoding/json"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

const appName = "ControleDossiers"

func msgBox(text string) {
	if byInstaller {
		return
	}
	user32 := syscall.NewLazyDLL("user32.dll")
	mb := user32.NewProc("MessageBoxW")
	t, _ := syscall.UTF16PtrFromString(text)
	c, _ := syscall.UTF16PtrFromString("Contrôle des dossiers vacataires")
	mb.Call(0, uintptr(unsafe.Pointer(t)), uintptr(unsafe.Pointer(c)), 0x10)
}

func dataDir() string {
	base := os.Getenv("LOCALAPPDATA")
	if base == "" {
		base = filepath.Join(os.Getenv("USERPROFILE"), "AppData", "Local")
	}
	return filepath.Join(base, appName)
}

type instance struct {
	URL, ID, AppDir, Version string
}

// Instance qui répond (server.json + /api/health), ou nil.
func running() *instance {
	b, err := os.ReadFile(filepath.Join(dataDir(), "server.json"))
	if err != nil {
		return nil
	}
	var info struct {
		Port     int    `json:"port"`
		Instance string `json:"instance"`
	}
	if json.Unmarshal(b, &info) != nil || info.Port == 0 {
		return nil
	}
	url := "http://127.0.0.1:" + strconv.Itoa(info.Port)
	client := http.Client{Timeout: 2 * time.Second}
	resp, err := client.Get(url + "/api/health")
	if err != nil {
		return nil
	}
	defer resp.Body.Close()
	var h struct {
		App     string `json:"app"`
		AppDir  string `json:"app_dir"`
		Version string `json:"version"`
	}
	if json.NewDecoder(resp.Body).Decode(&h) != nil || h.App != appName {
		return nil
	}
	return &instance{URL: url, ID: info.Instance, AppDir: h.AppDir, Version: h.Version}
}

func runningURL() string {
	if in := running(); in != nil {
		return in.URL
	}
	return ""
}

// Arrête une instance lancée depuis un autre dossier (ancienne version). Renvoie false si impossible.
func stopOther(in *instance) bool {
	body := strings.NewReader(`{"instance":"` + in.ID + `"}`)
	req, _ := http.NewRequest("POST", in.URL+"/api/system/stop", body)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Requested-With", "cd")
	client := http.Client{Timeout: 5 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return false
	}
	resp.Body.Close()
	if resp.StatusCode != 200 {
		return false
	}
	for i := 0; i < 60; i++ { // attend l'arrêt (30 s maximum)
		time.Sleep(500 * time.Millisecond)
		if running() == nil {
			return true
		}
	}
	return false
}

func openBrowser(url string) {
	if byInstaller {
		return
	}
	cmd := exec.Command("rundll32", "url.dll,FileProtocolHandler", url)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	_ = cmd.Start()
}

// Lancé par l'installeur (mise à jour) : ni navigateur (la page ouverte se recharge seule) ni fenêtre de message.
var byInstaller = os.Getenv("CD_PAR_INSTALLEUR") == "1"

func main() {
	if len(os.Args) > 1 && os.Args[1] == "--installer" {
		install(os.Args[2:])
		return
	}
	exe, err := os.Executable()
	if err != nil {
		msgBox("Impossible de localiser le programme.")
		return
	}
	dir := filepath.Dir(exe)
	if in := running(); in != nil {
		if strings.EqualFold(filepath.Clean(in.AppDir), filepath.Clean(dir)) { // instance unique : déjà ouverte
			openBrowser(in.URL)
			return
		}
		// une autre copie (souvent l'ancienne version) est ouverte : elle est remplacée par celle-ci
		if !stopOther(in) {
			msgBox("Une autre version de l'application est encore ouverte.\n\nDans le navigateur, cliquez sur " +
				"« Quitter l'application » (en haut à droite), puis double-cliquez de nouveau sur ControleDossiers.exe.")
			openBrowser(in.URL)
			return
		}
	}
	rt := filepath.Join(dir, "runtime")
	py := filepath.Join(rt, "pythonw.exe")
	script := filepath.Join(dir, "app", "main.py")
	if _, err := os.Stat(py); err != nil {
		msgBox("Le dossier 'runtime' est introuvable.\nGardez ControleDossiers.exe dans son dossier d'origine (ne le déplacez pas seul).")
		return
	}
	_ = os.Remove(filepath.Join(dataDir(), "server.json"))
	env := append(os.Environ(),
		"PATH="+rt+";"+filepath.Join(rt, "Library", "bin")+";"+os.Getenv("PATH"),
		"PYTHONNOUSERSITE=1",
		"PYTHONHOME="+rt,
		"PYTHONUTF8=1",
		"OTEL_SDK_DISABLED=true",
		"PYTHONDONTWRITEBYTECODE=1",
		"OMP_THREAD_LIMIT=1",
	)
	args := append([]string{script, "--serve"}, os.Args[1:]...)
	cmd := exec.Command(py, args...)
	cmd.Dir = dir
	cmd.Env = env
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if err := cmd.Start(); err != nil {
		msgBox("Démarrage impossible : " + err.Error())
		return
	}
	exited := make(chan struct{})
	go func() { _ = cmd.Wait(); close(exited) }()
	deadline := time.Now().Add(90 * time.Second)
	for time.Now().Before(deadline) {
		if url := runningURL(); url != "" {
			openBrowser(url)
			return
		}
		select {
		case <-exited:
			if url := runningURL(); url != "" { // une autre instance a pris la main
				openBrowser(url)
				return
			}
			msgBox("L'application s'est arrêtée au démarrage.\nDétail dans le journal :\n" +
				filepath.Join(dataDir(), "journaux"))
			return
		case <-time.After(500 * time.Millisecond):
		}
	}
	msgBox("L'application met trop de temps à démarrer.\nRéessayez dans un instant ; si le problème persiste, consultez :\n" +
		filepath.Join(dataDir(), "journaux"))
}
