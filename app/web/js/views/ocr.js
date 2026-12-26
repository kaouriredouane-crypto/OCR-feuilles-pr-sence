// Onglet Traitement OCR : proposition, file d'attente, progression en direct, pause / reprise / annulation, erreurs.
import { api, h, toast, showError, confirmBox, duration, dateTimeFR, fill, put, sizeFR } from "../core.js";
import { ocrLive, emptyState } from "../motion.js";

let es, panel, propCard, live;

export function leave() { if (es) { es.close(); es = null; } }

export async function render(main) {
  propCard = h("div.card");
  panel = h("div.card.job-card");
  live = ocrLive();                                   // A2 (3.7) : lecture en direct
  const legacyCard = h("div.card.hidden");
  put(main, h("h1", "Traitement OCR"), legacyCard, propCard, panel);
  panel.after(live.el);
  renderLegacy(legacyCard);
  await renderProposal();
  renderJob(await api("/jobs/current"));
  es = new EventSource("/api/events");
  es.onmessage = (ev) => { try { renderJob(JSON.parse(ev.data)); } catch { /* ignoré */ } };
}

async function renderProposal() {
  const p = await api("/jobs/proposal");
  const n = p.nouveaux + p.modifiés + p.incomplets;
  fill(propCard, h("h2", "Que faut-il traiter ?"),
    h("div.kpis", kpi(p.nouveaux, "nouveaux (jamais traités)"), kpi(p.modifiés, "modifiés (SI ou pièces)"),
      kpi(p.incomplets, "incomplets ou score < 80 %"), kpi(p.tout, "vacataires actifs au total")),
    h("div.row",
      h("button.primary", { disabled: !n, onclick: () => start("proposition") }, `Traiter les ${n} dossier(s) proposé(s)`),
      p.période ? h("button", { onclick: () => start("période") }, `Traiter les ${p.période} actif(s) de la période en cours`) : null,
      h("button", { disabled: !p.tout, onclick: async () => {
        if (await confirmBox("Tout relancer", `Les ${p.tout} dossiers seront analysés de nouveau. Les fichiers déjà lus ne sont ` +
          "pas relus (cache) : c'est rapide sauf pour les nouvelles pièces.", "Tout relancer")) start("tout");
      } }, "Tout relancer")),
    h("p.small.muted", "Les enseignants « Permanent » ne sont pas traités. Les corrections manuelles ne sont jamais écrasées ",
      "par une relance. Vous pouvez fermer le navigateur : le traitement continue tant que l'application est ouverte, et ",
      "reprend tout seul après un redémarrage du PC."));
}
const kpi = (n, l) => h("div.kpi", h("b", n), h("span", l));

async function start(scope) {
  try {
    const lg = await api("/legacy-cache");
    if (lg.present && lg.already < lg.count) {
      const choice = await (await import("../core.js")).modal("Lectures de la v1.8 pas encore reprises",
        h("p", `${lg.count - lg.already} lecture(s) de l'ancienne version ne sont pas encore reprises. Les reprendre d'abord ` +
          "évite de relire ces fichiers (gain de temps important)."),
        [{ label: "Annuler", value: null }, { label: "Traiter quand même", value: "skip" },
          { label: "Reprendre puis traiter", value: "import", primary: true }]);
      if (!choice) return;
      if (choice === "import") { toast("Reprise des lectures…"); await api("/legacy-cache/import", { method: "POST" }); }
    } await api("/jobs", { method: "POST", body: { scope } }); toast("Traitement lancé.", "ok"); renderJob(await api("/jobs/current")); }
  catch (e) { showError(e); }
}

let lastState = null;
function renderJob(j) {
  if (!panel) return;
  if (live) live.update(j && j.id ? j : null);
  panel.classList.toggle("beam", !!(j && j.state === "en cours"));      // S4 (3.7) : liseré actif tant que l'OCR travaille
  if (!j || !j.id) { fill(panel, h("h2", "File d'attente"), emptyState("queue", "Aucun traitement pour l'instant.", "Lancez la lecture des dossiers proposés ci-dessus ; vous pourrez fermer le navigateur, elle continue.")); return; }
  const active = ["en cours", "en pause", "en attente"].includes(j.state);
  const pcT = j.total ? Math.round(100 * j.done / j.total) : 0;
  const pcF = j.files_total ? Math.round(100 * j.files_done / j.files_total) : 100;
  fill(panel, h("h2", `Traitement n° ${j.id} – ${j.state}`),
    h("p", `Dossiers analysés : ${j.done} / ${j.total}`, j.errors ? ` (${j.errors} avec un fichier illisible ou une erreur)` : ""),
    h("div.progress", { role: "progressbar", "aria-label": "Avancement de la lecture", "aria-valuenow": pcT, "aria-valuemin": 0, "aria-valuemax": 100 }, h("div", { style: `width:${pcT}%` })),
    h("p.small", `Fichiers à lire : ${j.files_done} / ${j.files_total} (les autres sont déjà en cache)`),
    h("div.progress", h("div", { style: `width:${pcF}%` })),
    j.state === "en cours" ? h("p", "Temps restant estimé : ", h("b", duration(j.eta_seconds)), j.workers ? h("span.muted", ` – ${j.workers} lecture(s) en parallèle`) : null, j.awake ? h("span.muted", " – mise en veille du PC empêchée") : null) : null,
    j.current && j.current.length ? h("p.small.muted", "En cours : " + j.current.map((c) => `${c.nom} ${c.prenom}`).join(", ")) : null,
    h("p.small.muted", `Lancé le ${dateTimeFR(j.created_at)}`, j.finished_at ? ` – terminé le ${dateTimeFR(j.finished_at)}` : ""),
    active ? h("div.row",
      j.state === "en cours" ? h("button", { onclick: () => ctl(j.id, "pause") }, "Mettre en pause") : null,
      j.state === "en pause" ? h("button.primary", { onclick: () => ctl(j.id, "resume") }, "Reprendre") : null,
      h("button.danger", { onclick: async () => { if (await confirmBox("Annuler le traitement", "Les dossiers déjà analysés sont conservés.", "Annuler le traitement", true)) ctl(j.id, "cancel"); } }, "Annuler")) : null,
    j.errors ? h("button", { onclick: () => showErrors(j.id) }, "Voir le journal des erreurs") : null);
  if (lastState && lastState !== j.state && !active) { renderProposal(); if (j.state === "terminé") toast("Traitement terminé.", "ok"); }
  lastState = j.state;
}

async function ctl(id, action) {
  try { renderJob(await api(`/jobs/${id}/${action}`, { method: "POST" })); } catch (e) { showError(e); }
}

async function showErrors(id) {
  const rows = await api(`/jobs/${id}/errors`);
  const { modal } = await import("../core.js");
  modal("Journal des erreurs", h("div.scroll", h("table.simple", h("tbody", rows.map((r) =>
    h("tr", h("td", `${r.nom} ${r.prenom}`), h("td", r.error))))),
  h("p.small.muted", "Un fichier illisible (mot de passe, fichier abîmé) est signalé dans les observations du dossier ; les autres pièces sont analysées.")));
}

// ---- reprise des lectures de la v1.8 (aucune relecture OCR)
async function renderLegacy(card) {
  let st;
  try { st = await api("/legacy-cache"); } catch { return; }
  if (!st.present) { card.classList.add("hidden"); return; }
  card.classList.remove("hidden");
  const all = st.already >= st.count;
  fill(card, h("h2", "Lectures de l'ancienne version (v1.8)"),
    h("p", `L'ancienne version a laissé ${st.count} lecture(s) de pièces (${sizeFR(st.size)}) `, h("b", "non chiffrées"),
      " sur ce PC. Les reprendre évite de relire ces fichiers : le premier traitement sera beaucoup plus rapide."),
    all ? h("div.notice", `Les ${st.count} lectures ont été reprises et chiffrées.`) :
      h("p", `Déjà reprises : ${st.already} / ${st.count}.`),
    h("div.row",
      all ? null : h("button.primary", { onclick: async (e) => {
        e.target.disabled = true; e.target.textContent = "Reprise en cours…";
        try { const r = await api("/legacy-cache/import", { method: "POST" }); toast(`${r.imported} lecture(s) reprise(s).`, "ok"); }
        catch (err) { showError(err); }
        renderLegacy(card); renderProposal();
      } }, "Reprendre les lectures"),
      all ? h("button.danger", { onclick: async () => {
        if (!await confirmBox("Supprimer l'ancien dossier", "Les anciennes lectures non chiffrées vont être supprimées " +
          `(${st.path}). Elles sont déjà reprises et chiffrées dans l'application.`, "Supprimer", true)) return;
        try { await api("/legacy-cache/delete", { method: "POST" }); toast("Ancien dossier supprimé.", "ok"); renderLegacy(card); }
        catch (err) { showError(err); }
      } }, "Supprimer l'ancien dossier non chiffré") : null));
}
