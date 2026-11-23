// Paramètres (phase 1 : compte et traitement ; référentiels et apparence en phase 4).
import { api, h, toast, showError, put } from "../core.js";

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
        h("p.small.muted", "Table des grades, codes banques, seuils, apparence et sauvegardes : phases 2 et 4."))));
}
