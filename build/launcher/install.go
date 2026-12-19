// Installeur de la mise à jour en un clic (D-130). Lancé par l'application (ancienne version) avec le lanceur de la
// NOUVELLE version, copié dans <données>\maj (hors du dossier du programme, qu'il faut pouvoir renommer) :
//
//		installeur.exe --installer --cible <dossier du programme> --nouveau <dossier extrait et vérifié>
//		               --ancienne-version X --version Y --base <app.db> --sauvegarde <copie de la base> --resultat <json>
//
//	 1. arrête l'application ouverte (/api/system/stop, identifiant d'instance de server.json) ;
//	 2. renomme le dossier du programme en « … (ancienne X) », puis le dossier extrait à sa place (mêmes raccourcis) ;
//	 3. démarre la nouvelle version et attend qu'elle réponde avec le bon numéro de version ;
//	 4. réussite : supprime l'ancienne version (choix de l'utilisateur) ; échec : remet l'ancienne version ET la base
//	    d'avant la mise à jour, puis la redémarre. Le résultat est écrit dans resultat.json (message à l'ouverture).
package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

type installOpts struct {
	target, staged, oldVersion, version, db, backup, result string
}

var instLog *os.File

func logf(format string, a ...any) {
	if instLog != nil {
		fmt.Fprintf(instLog, time.Now().Format("2006-01-02 15:04:05")+" "+format+"\n", a...)
	}
}

func parseInstall(args []string) installOpts {
	var o installOpts
	m := map[string]*string{"--cible": &o.target, "--nouveau": &o.staged, "--ancienne-version": &o.oldVersion,
		"--version": &o.version, "--base": &o.db, "--sauvegarde": &o.backup, "--resultat": &o.result}
	for i := 0; i+1 < len(args); i += 2 {
		if p, ok := m[args[i]]; ok {
			*p = args[i+1]
		}
	}
	return o
}

func writeResult(o installOpts, ok bool, message string, leftovers []string) {
	r := map[string]any{"ok": ok, "version": o.version, "ancienne": o.oldVersion, "message": message,
		"at": time.Now().Format("2006-01-02T15:04:05"), "a_supprimer": leftovers}
	b, _ := json.Marshal(r)
	tmp := o.result + ".tmp"
	if os.WriteFile(tmp, b, 0o600) == nil {
		_ = os.Rename(tmp, o.result)
	}
	logf("résultat : ok=%v %s", ok, message)
}

// Nom libre : « base », sinon « base 2 », « base 3 »…
func freeName(base string) string {
	p := base
	for i := 2; ; i++ {
		if _, err := os.Stat(p); os.IsNotExist(err) {
			return p
		}
		p = fmt.Sprintf("%s %d", base, i)
	}
}

// Renommage réessayé : un fichier du programme peut rester ouvert quelques secondes (arrêt, antivirus, OneDrive).
func renameRetry(from, to string, d time.Duration) error {
	deadline := time.Now().Add(d)
	for {
		err := os.Rename(from, to)
		if err == nil {
			logf("renommé : %s -> %s", from, to)
			return nil
		}
		if time.Now().After(deadline) {
			logf("renommage impossible : %s -> %s : %v", from, to, err)
			return err
		}
		time.Sleep(time.Second)
	}
}

func removeRetry(p string) bool {
	for i := 0; i < 10; i++ {
		if os.RemoveAll(p) == nil {
			if _, err := os.Stat(p); os.IsNotExist(err) {
				logf("supprimé : %s", p)
				return true
			}
		}
		time.Sleep(time.Second)
	}
	logf("suppression impossible (sera refaite au prochain démarrage) : %s", p)
	return false
}

func copyFile(src, dst string) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	tmp := dst + ".restauration"
	out, err := os.Create(tmp)
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		return err
	}
	if err := out.Close(); err != nil {
		return err
	}
	_ = os.Remove(dst)
	return os.Rename(tmp, dst)
}

// Démarre ControleDossiers.exe du dossier et attend une instance de cette version, lancée depuis ce dossier.
func startAndWait(dir, version string, wait time.Duration) bool {
	cmd := exec.Command(filepath.Join(dir, "ControleDossiers.exe"))
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "CD_PAR_INSTALLEUR=1")
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if err := cmd.Start(); err != nil {
		logf("démarrage impossible : %v", err)
		return false
	}
	exited := make(chan struct{})
	go func() { _ = cmd.Wait(); close(exited) }()
	deadline := time.Now().Add(wait)
	var gone time.Time
	for time.Now().Before(deadline) {
		if in := running(); in != nil && in.Version == version &&
			strings.EqualFold(filepath.Clean(in.AppDir), filepath.Clean(dir)) {
			logf("version %s démarrée", version)
			return true
		}
		select {
		case <-exited:
			if gone.IsZero() {
				gone = time.Now()
			}
			if time.Since(gone) > 10*time.Second { // lanceur terminé et aucune instance : échec du démarrage
				logf("la version %s ne répond pas (lanceur terminé)", version)
				return false
			}
		default:
		}
		time.Sleep(500 * time.Millisecond)
	}
	logf("la version %s ne répond pas après %s", version, wait)
	if cmd.Process != nil {
		_ = cmd.Process.Kill()
	}
	return false
}

func install(args []string) {
	o := parseInstall(args)
	if o.target == "" || o.staged == "" || o.version == "" || o.result == "" {
		msgBox("Installeur : paramètres incomplets.")
		return
	}
	if f, err := os.OpenFile(filepath.Join(filepath.Dir(o.result), "installeur.log"),
		os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600); err == nil {
		instLog = f
		defer f.Close()
	}
	logf("mise à jour %s -> %s", o.oldVersion, o.version)

	// 1. arrêt de l'application ouverte
	if in := running(); in != nil && !stopOther(in) {
		_ = os.RemoveAll(o.staged)
		writeResult(o, false, "L'application n'a pas pu être arrêtée : rien n'a été changé.", nil)
		msgBox("La mise à jour n'a pas pu arrêter l'application : rien n'a été changé.\n\n" +
			"Cliquez sur « Quitter l'application », puis recommencez la mise à jour.")
		return
	}

	// 2. échange des dossiers
	old := freeName(o.target + " (ancienne " + o.oldVersion + ")")
	if renameRetry(o.target, old, 60*time.Second) != nil {
		_ = os.RemoveAll(o.staged)
		writeResult(o, false, "Le dossier du programme est utilisé par un autre logiciel : rien n'a été changé.", nil)
		startAndWait(o.target, o.oldVersion, 120*time.Second)
		msgBox("La mise à jour n'a pas pu remplacer le programme (un fichier du dossier est ouvert dans un autre " +
			"logiciel, ou la synchronisation OneDrive est en cours) : rien n'a été changé.\n\nRéessayez dans un instant.")
		return
	}
	if renameRetry(o.staged, o.target, 20*time.Second) != nil {
		_ = renameRetry(old, o.target, 60*time.Second)
		_ = os.RemoveAll(o.staged)
		writeResult(o, false, "La nouvelle version n'a pas pu être mise en place : rien n'a été changé.", nil)
		startAndWait(o.target, o.oldVersion, 120*time.Second)
		msgBox("La nouvelle version n'a pas pu être mise en place : l'ancienne version a été gardée.")
		return
	}

	// 3. démarrage de la nouvelle version
	if startAndWait(o.target, o.version, 180*time.Second) {
		// résultat écrit AVANT la suppression (longue) : la page rechargée le montre tout de suite ; si la
		// suppression échoue, l'application la refait au prochain démarrage (chemin nommé dans le résultat)
		writeResult(o, true, "", []string{old})
		removeRetry(old)
		return
	}

	// 4. échec : retour à l'ancienne version et à la base d'avant la mise à jour
	if in := running(); in != nil {
		stopOther(in)
	}
	failed := freeName(o.target + " (échec " + o.version + ")")
	if renameRetry(o.target, failed, 60*time.Second) != nil || renameRetry(old, o.target, 60*time.Second) != nil {
		writeResult(o, false, "La nouvelle version n'a pas démarré et l'ancienne n'a pas pu être remise en place.", nil)
		msgBox("La nouvelle version n'a pas démarré.\n\nL'ancienne version se trouve dans le dossier :\n" + old +
			"\n\nRenommez-le « " + filepath.Base(o.target) + " » puis lancez ControleDossiers.exe.")
		return
	}
	restored := ""
	if o.backup != "" && o.db != "" {
		if err := copyFile(o.backup, o.db); err != nil {
			logf("restauration de la base impossible : %v", err)
			restored = " La base n'a pas pu être restaurée : utilisez Paramètres › Sauvegardes."
		} else {
			_ = os.Remove(o.db + "-wal")
			_ = os.Remove(o.db + "-shm")
			logf("base d'avant la mise à jour restaurée")
		}
	}
	writeResult(o, false, "La version "+o.version+" n'a pas démarré : la version "+o.oldVersion+
		" a été remise en place avec vos données d'avant la mise à jour."+restored, []string{failed})
	removeRetry(failed)
	startAndWait(o.target, o.oldVersion, 120*time.Second)
}
