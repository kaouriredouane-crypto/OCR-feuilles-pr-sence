// Lanceur de "Contrôle des dossiers vacataires" (sans console, aucune dépendance).
//
//  1. Si une instance tourne déjà (server.json + /api/health) : ouvre simplement le navigateur.
//  2. Sinon démarre runtime\pythonw.exe app\main.py, attend que le serveur réponde, puis ouvre le navigateur
//     par défaut sur http://127.0.0.1:<port>.
package main

import (
	"encoding/json"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"syscall"
	"time"
	"unsafe"
)

const appName = "ControleDossiers"

func msgBox(text string) {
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

// URL de l'instance qui répond, ou "".
func runningURL() string {
	b, err := os.ReadFile(filepath.Join(dataDir(), "server.json"))
	if err != nil {
		return ""
	}
	var info struct {
		Port int `json:"port"`
	}
	if json.Unmarshal(b, &info) != nil || info.Port == 0 {
		return ""
	}
	url := "http://127.0.0.1:" + strconv.Itoa(info.Port)
	client := http.Client{Timeout: 2 * time.Second}
	resp, err := client.Get(url + "/api/health")
	if err != nil {
		return ""
	}
	defer resp.Body.Close()
	var h struct {
		App string `json:"app"`
	}
	if json.NewDecoder(resp.Body).Decode(&h) != nil || h.App != appName {
		return ""
	}
	return url
}

func openBrowser(url string) {
	cmd := exec.Command("rundll32", "url.dll,FileProtocolHandler", url)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	_ = cmd.Start()
}

func main() {
	if url := runningURL(); url != "" { // instance unique
		openBrowser(url)
		return
	}
	exe, err := os.Executable()
	if err != nil {
		msgBox("Impossible de localiser le programme.")
		return
	}
	dir := filepath.Dir(exe)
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
