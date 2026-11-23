// Lanceur de "Contrôle des dossiers vacataires" : démarre Python portable sans console.
package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unsafe"
)

func msgBox(text string) {
	user32 := syscall.NewLazyDLL("user32.dll")
	mb := user32.NewProc("MessageBoxW")
	t, _ := syscall.UTF16PtrFromString(text)
	c, _ := syscall.UTF16PtrFromString("Contrôle des dossiers vacataires")
	mb.Call(0, uintptr(unsafe.Pointer(t)), uintptr(unsafe.Pointer(c)), 0x10)
}

func main() {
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
	env := os.Environ()
	env = append(env,
		"PATH="+rt+";"+filepath.Join(rt, "Library", "bin")+";"+os.Getenv("PATH"),
		"TCL_LIBRARY="+filepath.Join(rt, "Library", "lib", "tcl8.6"),
		"TK_LIBRARY="+filepath.Join(rt, "Library", "lib", "tk8.6"),
		"PYTHONNOUSERSITE=1",
		"PYTHONHOME="+rt,
		"PYTHONUTF8=1",
	)
	args := append([]string{script}, os.Args[1:]...)
	cmd := exec.Command(py, args...)
	cmd.Dir = dir
	cmd.Env = env
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if err := cmd.Start(); err != nil {
		msgBox("Démarrage impossible : " + err.Error())
	}
}
