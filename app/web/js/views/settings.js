// Paramètres (phase 1 : compte et traitement ; référentiels et apparence en phase 4).
import { api, h, toast, showError, put, fill, confirmBox, dateTimeFR, sizeFR, download, S as SESSION } from "../core.js";

export async function render(main) {
  const s = await api("/settings");
  const old = h("input", { type: "password", id: "op", autocomplete: "current-password" });
  const n1 = h("input", { type: "password", id: "n1", autocomplete: "new-password" });
  const n2 = h("input", { type: "password", id: "n2", autocomplete: "new-password" });
  const workers = h("input", { type: "number", id: "wk", min: 1, max: 16, value: s.ocr_workers });
  put(main, h("h1", "Paramètres"),
    h("div.grid2",
      h("form.card", {
        onsubmit: async (e) => {
          e.preventDefault();
          try {
            await api("/auth/password", { method: "POST", body: { old: old.value, new: n1.value, confirm: n2.value } });
            toast("Mot de passe modifié.", "ok"); old.value = n1.value = n2.value = "";
          } catch (err) { showError(err); }
        },
      }, h("h2", "Mot de passe"),
        h("label.field", { for: "op" }, "Mot de passe actuel", old),
        h("label.field", { for: "n1" }, "Nouveau mot de passe", h("small", `Au moins ${s.min_password} caractères.`), n1),
        h("label.field", { for: "n2" }, "Confirmez", n2),
        h("button.primary", { type: "submit" }, "Changer le mot de passe"),
        h("p.small.muted", "Votre code de secours reste valable.")),
      h("form.card", {
        onsubmit: async (e) => {
          e.preventDefault();
          try { await api("/settings", { method: "PUT", body: { ocr_workers: Number(workers.value) } }); toast("Enregistré. Pris en compte au prochain lancement.", "ok"); }
          catch (err) { showError(err); }
        },
      }, h("h2", "Traitement OCR"),
        h("label.field", { for: "wk" }, "Lectures en parallèle",
          h("small", `Ce PC a ${s.cpu_count} cœurs ; conseillé : ${s.default_workers}. Plus = plus rapide mais PC plus chargé.`), workers),
        h("button.primary", { type: "submit" }, "Enregistrer")),
      h("div.card", h("h2", "Données"),
        h("dl.kv", h("dt", "Dossier des données"), h("dd", s.data_dir),
          h("dt", "Version"), h("dd", s.version),
          h("dt", "Moteur OCR"), h("dd", s.engine_version)),
        h("p.small.muted", "Table des grades, codes banques, seuils et apparence : phase 4."))),
    backupsCard);
  renderBackups();
}

const backupsCard = h("div.card");
async function renderBackups() {
  const b = await api("/backups");
  const withPieces = h("input", { type: "checkbox", id: "bk-pieces" });
  const file = h("input", { type: "file", accept: ".cdsave", id: "bk-file" });
  const secret = h("input", { type: "password", id: "bk-secret", placeholder: "Mot de passe ou code de secours de la sauvegarde", style: "width:100%" });
  const dir = h("input", { id: "bk-dir", value: b.custom_dir || "", placeholder: b.dir, style: "width:100%" });
  fill(backupsCard, h("h2", "Sauvegardes"),
    h("p", `Automatiques toutes les ${b.interval_minutes} minutes, seulement si des données ont changé. On garde les 48 dernières, une par jour sur 30 jours et une par semaine sur 6 mois.`),
    h("p.small.muted", b.last ? `Dernière sauvegarde : ${dateTimeFR(b.last.at)}.` : "Aucune sauvegarde pour l'instant.", b.pending_changes ? " Des modifications attendent la prochaine sauvegarde." : ""),
    h("div.row", h("button", { onclick: async () => { try { await api("/backups/now", { method: "POST" }); toast("Sauvegarde faite.", "ok"); renderBackups(); } catch (e) { showError(e); } } }, "Sauvegarder maintenant")),
    h("details", { style: "margin:.6rem 0" }, h("summary", `Sauvegardes automatiques (${b.auto.length})`),
      h("div.scroll", h("table.simple", h("tbody", b.auto.map((a) => h("tr", h("td", dateTimeFR(a.at)), h("td.small.muted", sizeFR(a.size)), h("td.small", a.tag),
        h("td", h("button.small", { onclick: () => restoreAuto(a) }, "Restaurer")))))))),
    h("h3", "Sauvegarde complète (à garder hors du PC)"),
    h("p.small", "Un fichier .cdsave, chiffré, restaurable avec votre mot de passe ou votre code de secours, y compris sur un autre PC."),
    h("label", withPieces, " Inclure les pièces (fichier plus gros, mais indispensable sur un autre PC)"),
    h("div.row", { style: "margin-top:.4rem" }, h("button.primary", { onclick: async () => {
      try { toast("Préparation de la sauvegarde complète…"); const n = await download("/backups/export", { with_pieces: withPieces.checked }); toast(`« ${n} » téléchargé. Rangez-le hors du PC.`, "ok"); }
      catch (e) { showError(e); }
    } }, "Exporter une sauvegarde complète")),
    h("h3", "Restaurer une sauvegarde complète"),
    h("div.notice.warn.small", "L'état actuel est d'abord sauvegardé automatiquement. Ensuite, reconnectez-vous avec le mot de passe valable à la date de la sauvegarde."),
    h("label.field", { for: "bk-file" }, "Fichier .cdsave", file), h("label.field", { for: "bk-secret" }, "Mot de passe ou code de secours", secret),
    h("button.danger", { onclick: restoreFull }, "Restaurer"),
    h("h3", "Dossier des sauvegardes automatiques"),
    h("label.field", { for: "bk-dir" }, "Dossier", h("small", "Laissez vide pour le dossier par défaut. Un disque externe ou un dossier réseau est conseillé."), dir),
    h("button", { onclick: async () => { try { await api("/backups/settings", { method: "PUT", body: { dir: dir.value } }); toast("Dossier enregistré.", "ok"); renderBackups(); } catch (e) { showError(e); } } }, "Enregistrer le dossier"));

  async function restoreAuto(a) {
    if (!await confirmBox("Restaurer cette sauvegarde", `Les données reviennent à l'état du ${dateTimeFR(a.at)}. L'état actuel est sauvegardé d'abord. Vous devrez vous reconnecter.`, "Restaurer", true)) return;
    try { await api("/backups/restore-auto", { method: "POST", body: { name: a.name } }); location.reload(); } catch (e) { showError(e); }
  }
  async function restoreFull() {
    if (!file.files[0] || !secret.value) return toast("Choisissez le fichier et saisissez le mot de passe ou le code de secours.", "error");
    if (!await confirmBox("Restaurer la sauvegarde complète", "Toutes les données actuelles seront remplacées par celles de la sauvegarde (l'état actuel est sauvegardé d'abord).", "Restaurer", true)) return;
    const fd = new FormData(); fd.append("file", file.files[0]); fd.append("secret", secret.value);
    try { await api("/backups/restore-full", { method: "POST", form: fd }); SESSION.csrf = null; toast("Sauvegarde restaurée : reconnectez-vous.", "ok"); setTimeout(() => location.reload(), 1200); }
    catch (e) { showError(e); }
  }
}
