// Onglet Imports : extrait SI (correspondance → récapitulatif → validation), ZIP de pièces, fichiers non attribués.
import { api, h, toast, showError, confirmBox, modal, dateTimeFR, sizeFR, fill, put, putFile, pill } from "../core.js";
import { closePreview } from "../preview.js";
import { cards, renderUnassigned, renderReserve, stopReserveTimer } from "./imports_files.js";
import { renderWatch, leaveWatch } from "./watch.js";
import { renderImportReport } from "./import_report.js";
import { renderNewProfiles } from "./new_profiles.js";
import { extractNotice, questionsBox, sharedBox, renderSiReport } from "./si_extract.js";

let ctx, pollTimer;

// import du dossier surveillé terminé pendant que l'onglet est ouvert : les listes suivent (3.31)
document.addEventListener("pieces-importees", (e) => {
  if (!cards.np || !cards.np.isConnected) return;
  renderNewProfiles(cards.np); renderUnassigned(cards.un); renderImportReport(cards.rep, e.detail);
});

// fiches en double réunies depuis le compte rendu (3.34.2) : les autres cartes suivent
document.addEventListener("doublons-decides", () => {
  if (!cards.dup || !cards.dup.isConnected) return;
  renderDuplicates(cards.dup); renderUnassigned(cards.un); renderNewProfiles(cards.np); ctx.refreshFilters();
});

export function leave() { clearTimeout(pollTimer); stopReserveTimer(); closePreview(); leaveWatch(); }

export async function render(main, context) {
  ctx = context;
  put(main, h("h1", "Imports"));
  const siCard = h("div.card"), zipCard = h("div.card");
  const watchCard = h("div.card#watch-card"), repCard = h("div.card#import-report");
  const srCard = h("div.card#si-report", { hidden: true });
  const npCard = h("div.card#new-profiles", { hidden: true });
  put(main, h("div.grid2", siCard, zipCard), watchCard, srCard, repCard, npCard);
  const histCard = h("div.card"), dupCard = h("div.card"), unCard = h("div.card"), migCard = h("div.card"), qCard = h("div.card");
  const resCard = h("div.card");
  Object.assign(cards, { rep: repCard, hist: histCard, dup: dupCard, un: unCard, zip: zipCard, mig: migCard, q: qCard, res: resCard, np: npCard, sr: srCard, watch: watchCard });
  put(main, histCard, qCard, dupCard, unCard, resCard, migCard);
  renderSiStart(siCard);
  renderZip(zipCard);
  renderWatch(watchCard);
  const params = new URLSearchParams(location.hash.split("?")[1] || "");
  const want = params.get("compte-rendu");
  renderNewProfiles(npCard).then(() => { if (params.get("profils") && !npCard.hidden) npCard.scrollIntoView({ block: "start" }); });
  renderImportReport(repCard, want).then(() => { if (want) repCard.scrollIntoView({ block: "start" }); });
  const wantSi = params.get("compte-rendu-si");
  renderSiReport(srCard, wantSi).then(() => { if (wantSi) srCard.scrollIntoView({ block: "start" }); });
  renderHistory(histCard);
  renderQuality(qCard);
  renderDuplicates(dupCard);
  renderUnassigned(unCard);
  renderReserve(resCard);
  renderMigration(migCard);
}

// ------------------------------------------------------------------ extrait SI
function renderSiStart(card) {
  const file = h("input", { type: "file", accept: ".xlsx,.xlsm,.csv,.txt", id: "si-file" });
  const found = h("div");
  fill(card, h("h2", "1. Extrait du SI"), found,
    h("p", "Fichier Excel (.xlsx) ou CSV exporté du système d'information, avec toutes ses colonnes."),
    h("label.field", { for: "si-file" }, "Choisir le fichier", file),
    h("button.primary", {
      onclick: async () => {
        if (!file.files[0]) return toast("Choisissez d'abord un fichier.", "error");
        const fd = new FormData(); fd.append("file", file.files[0]);
        try { const info = await api("/si-imports", { method: "POST", form: fd }); renderMapping(card, info); }
        catch (e) { showError(e); }
      },
    }, "Lire le fichier"));
  // extrait repéré : colonnes inchangées depuis le dernier import → directement les écarts
  extractNotice(found, async (info) => {
    if (!info.ready) return renderMapping(card, info);
    try { renderPreview(card, info, await api(`/si-imports/${info.id}/preview`)); } catch (e) { showError(e); }
  });
}

function renderMapping(card, info) {
  const used = () => new Set([...card.querySelectorAll("select[data-h]")].map((s) => s.value).filter(Boolean));
  const rows = info.headers.map((hd) => {
    const sel = h("select", { "data-h": hd, "aria-label": `Champ pour la colonne ${hd}` },
      h("option", { value: "" }, "— conservée telle quelle —"),
      info.fields.map((f) => h("option", { value: f.field, selected: info.mapping[hd] === f.field }, f.label)));
    const ex = info.sample.map((r) => r[hd]).filter(Boolean)[0] || "";
    return h("tr", h("td", h("b", hd)), h("td", sel), h("td.small.muted", ex ? "ex. « " + String(ex).slice(0, 40) + " »" : ""));
  });
  fill(card, h("h2", "Correspondance des colonnes"),
    h("p", `Fichier « ${info.filename} » : ${info.n_rows} ligne(s). Vérifiez à quel champ correspond chaque colonne. `,
      "Les colonnes non associées sont ", h("b", "conservées"), " et consultables partout. Votre choix est mémorisé pour les prochains imports."),
    h("div.notice.warn.small", "Les exemples affichés viennent de votre fichier : ils ne sont visibles que sur ce PC."),
    info.encoding_issues && info.encoding_issues.count ? h("div.notice.warn",
      h("p", h("b", `${info.encoding_issues.count} valeur(s) ont des accents abîmés dans le fichier lui-même`),
        " (souvent un export d'un autre logiciel). Exemples :"),
      h("ul.small", info.encoding_issues.examples.map(([a, b]) => h("li", `« ${a} » → « ${b} »`))),
      h("label", h("input#repair-enc", { type: "checkbox", checked: info.repair_encoding }), " ",
        h("b", "Corriger ces accents à l'import"), h("span.muted", " (votre fichier n'est pas modifié ; votre choix est noté dans le journal)"))) : null,
    h("div.scroll", h("table.simple", h("thead", h("tr", h("th", "Colonne du fichier"), h("th", "Champ"), h("th", "Exemple"))),
      h("tbody", rows))),
    h("div.row", { style: "margin-top:.8rem" },
      h("button", { onclick: () => renderSiStart(card) }, "Annuler"),
      h("button.primary", {
        onclick: async () => {
          const mapping = {};
          card.querySelectorAll("select[data-h]").forEach((s) => { mapping[s.dataset.h] = s.value || null; });
          const vals = Object.values(mapping).filter(Boolean);
          if (vals.length !== used().size) return toast("Un même champ est choisi pour deux colonnes.", "error");
          try {
            const rep = card.querySelector("#repair-enc");
            await api(`/si-imports/${info.id}/mapping`, { method: "PUT", body: { mapping, repair_encoding: rep ? rep.checked : null } });
            renderPreview(card, info, await api(`/si-imports/${info.id}/preview`));
          } catch (e) { showError(e); }
        },
      }, "Continuer : voir les écarts")));
}

function renderPreview(card, info, pv) {
  const c = pv.counts;
  const same = questionsBox(pv.questions || []);
  const list = (title, items, fmt) => items.length ? h("details", h("summary", `${title} (${items.length})`),
    h("div.scroll", h("table.simple", h("tbody", items.map(fmt))))) : null;
  fill(card, h("h2", pv.first_import ? "Récapitulatif du premier import" : "Écarts avec l'import précédent"),
    h("div.kpis",
      kpi(c.nouveaux + c.réintégrés, "nouveaux" + (c.réintégrés ? ` (dont ${c.réintégrés} réintégré(s))` : "")),
      kpi(c.modifiés, "modifiés"), kpi(c.absents, "absents de l'extrait"), kpi(c.inchangés, "inchangés"),
      c.doublons ? kpi(c.doublons, "doublons probables") : null, c.ignorées ? kpi(c.ignorées, "lignes ignorées") : null,
      c.suspectes ? kpi(c.suspectes, "lignes suspectes") : null),
    pv.alerte_absents ? h("div.notice.warn#si-alert", h("b", `${c.absents} enseignants sur ${pv.n_actifs} sont absents de cet extrait. `),
      "Il est peut-être incomplet (filtre dans le SI, un seul département…). Ils restent actifs dans l'application, mais les autres informations de l'extrait méritent une vérification.") : null,
    same.el,
    sharedBox(pv.partagés, true),
    list("Profils créés à la main, reconnus dans l'extrait", pv.reliés || [], (r) => h("tr", h("td", `${r.nom} ${r.prenom}`), h("td.muted", `profil « ${r.profil} »`))),
    pv.n_exclues ? h("div.notice", `${pv.n_exclues} ligne(s) exclue(s) définitivement lors d'un import précédent : ignorée(s) automatiquement.`) : null,
    list("Nouveaux", pv.nouveaux, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`), h("td.muted", r.departement))),
    list("Modifiés", pv.modifiés, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`),
      h("td.small", r.changes.map((x) => h("div", h("b", x.field), ` : ${x.old || "(vide)"} → ${x.new || "(vide)"}`))))),
    list("Absents de cet extrait (ils restent actifs)", pv.absents, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`), h("td.muted", r.departement))),
    list("Doublons probables (à confirmer ensuite)", pv.doublons, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`), h("td", r.reason),
      h("td.small.muted", r.details ? Object.entries(r.details).map(([k, v]) => `${k} : ${v}`).join(" · ") : ""))),
    list("Lignes ignorées", pv.ignorées, (r) => h("tr", h("td", `Ligne ${r.row}`), h("td", r.reason))),
    list("Lignes suspectes (à décider après validation : carte « Qualité de l'extrait SI »)", pv.suspectes || [],
      (r) => h("tr", h("td", `Ligne ${r.row} : « ${r.nom} ${r.prenom} »`), h("td.small", r.raisons.join(" ; ")))),
    h("div.row", { style: "margin-top:.8rem" },
      h("button", { onclick: () => renderMapping(card, info) }, "Revenir à la correspondance"),
      h("button.danger", { onclick: async () => { await api(`/si-imports/${info.id}/cancel`, { method: "POST" }); renderSiStart(card); } }, "Abandonner"),
      h("button.primary#si-commit", {
        onclick: async () => {
          const later = same.missing();
          if (later && !await confirmBox("Réponses manquantes", `${later} personne(s) ressemblent à un profil existant et vous n'avez pas répondu. ` +
            "Une nouvelle fiche sera créée pour chacune, à confirmer ensuite dans « Doublons probables ».", "Importer quand même")) return;
          const btn = card.querySelector("#si-commit");
          btn.disabled = true;
          try {
            if (same.el) await api(`/si-imports/${info.id}/decisions`, { method: "PUT", body: { decisions: same.read() } });
            const imp = await api(`/si-imports/${info.id}/commit${info.downloaded_at ? "?read=true" : ""}`, { method: "POST", timeout: 300000 });
            toast("Import validé.", "ok");
            if (imp.files) toast(`${imp.files} fichier(s) déjà reçu(s) rattaché(s) à leur enseignant.`, "ok");
            renderSiReport(cards.sr, imp.id).then(() => { if (!pv.first_import) cards.sr.scrollIntoView({ block: "start" }); });
            const rs = imp.reserve || {};
            if (rs.auto || rs.proposals) {
              toast(`Réserve : ${rs.auto || 0} fichier(s) rattaché(s) automatiquement, ${rs.proposals || 0} correspondance(s) possible(s) à vérifier (carte « Réserve »).`, "ok");
            }
            renderReserve(cards.res);
            ctx.refreshFilters();
            renderSiStart(card);
            renderHistory(cards.hist);
            renderDuplicates(cards.dup);
            renderQuality(cards.q);
            renderUnassigned(cards.un);
            renderNewProfiles(cards.np);
            renderImportReport(cards.rep);
            renderWatch(cards.watch);
            renderZip(cards.zip);
            if (!(imp.reading && imp.reading.job_id)) offerProcessing();
          } catch (e) { btn.disabled = false; showError(e); }
        },
      }, info.downloaded_at ? "Importer et lire" : "Valider l'import")));
}

async function offerProcessing() {
  try {
    const p = await api("/jobs/proposal");
    const n = p.nouveaux + p.modifiés + p.incomplets;
    if (n && await confirmBox("Lancer le traitement ?", `${p.nouveaux} nouveau(x), ${p.modifiés} modifié(s) et ` +
      `${p.incomplets} dossier(s) incomplet(s) peuvent être traités maintenant (si les pièces sont importées).`, "Aller au traitement")) {
      location.hash = "#/traitement";
    }
  } catch { /* rien */ }
}

const kpi = (n, label) => h("div.kpi", h("b", n), h("span", label));

async function renderHistory(card) {
  const rows = await api("/si-imports");
  const lastValid = rows.find((r) => r.state === "validé");
  fill(card, h("h2", "Historique des imports SI"),
    rows.length ? h("div.scroll", h("table.simple",
      h("thead", h("tr", ["Date", "Fichier", "Lignes", "Nouveaux", "Modifiés", "Absents", "Inchangés", "État", ""].map((t) => h("th", t)))),
      h("tbody", rows.map((r) => h("tr", h("td", dateTimeFR(r.committed_at || r.imported_at)), h("td", r.filename),
        h("td", r.n_rows), h("td", r.n_new), h("td", r.n_modified), h("td", r.n_exited), h("td", r.n_unchanged),
        h("td", r.state === "annulé" ? "Annulé" : "Validé"),
        h("td", lastValid && r.id === lastValid.id && !r.processing_started ? h("button.danger", {
          onclick: async () => {
            if (!await confirmBox("Annuler cet import", "Les données reviennent à l'état de l'import précédent. " +
              "Les enseignants créés par cet import sont retirés.", "Annuler l'import", true)) return;
            try { await api(`/si-imports/${r.id}/cancel`, { method: "POST" }); toast("Import annulé.", "ok"); ctx.refreshFilters(); renderHistory(card); renderSiReport(cards.sr); }
            catch (e) { showError(e); }
          },
        }, "Annuler") : null)))))) : h("p.muted", "Aucun import pour l'instant."));
}

async function renderDuplicates(card) {
  const all = (await api("/duplicates")).filter((d) => d.state === "à confirmer");
  const rows = all.filter((d) => d.todo === "fusion"), lost = all.filter((d) => d.todo === "écarté"), renamed = all.filter((d) => d.todo === "renommé");
  fill(card, h("h2", "Doublons probables à confirmer"),
    lost.length ? h("div.notice.warn#dup-lost", h("b", `${lost.length} personne(s) du dernier extrait n'ont pas été importées. `),
      "Leur numéro est aussi celui d'une autre personne. ", h("b", "Importez de nouveau le même fichier"), " (carte 1, « Choisir le fichier ») : elles auront chacune leur fiche.",
      h("ul.small", lost.map((d) => h("li", `${d.nom} ${d.prenom}`)))) : null,
    renamed.length ? h("div.notice#dup-renamed", h("b", `${renamed.length} fiche(s) ont changé complètement de nom lors d'un import. `),
      "Ouvrez-les et vérifiez que les pièces et vos corrections sont bien celles de la personne affichée.",
      h("ul.small", renamed.map((d) => h("li", h("a", { href: `#/fiche?id=${d.teacher_a}` }, `${d.a_nom} ${d.a_prenom}`),
        d.details ? ` : ${d.details.ancien} → ${d.details.nouveau} ` : " ",
        h("button.small", { onclick: () => decide(d.id, "personnes différentes") }, "Vérifié"))))) : null);
  if (!rows.length) return put(card, h("p.muted", "Aucun doublon à confirmer."));
  put(card, h("p", "Ces fiches n'ont pas été fusionnées automatiquement. « Même personne » fusionne les deux fiches (pièces, périodes, corrections et validation sont regroupées sur la fiche présente dans le SI ; l'autre est archivée)."),
    h("div.scroll", h("table.simple", h("tbody", rows.map((d) => h("tr",
      h("td", d.reason), h("td", [d.a_nom, d.a_prenom].filter(Boolean).join(" ")), h("td", [d.b_nom, d.b_prenom].filter(Boolean).join(" ")),
      h("td.small.muted", d.details ? Object.entries(d.details).map(([k, v]) => `${k} : ${v}`).join(" · ") : ""),
      h("td", h("div.row",
        h("button", { onclick: () => decide(d.id, "même personne") }, "Même personne"),
        h("button", { onclick: () => decide(d.id, "personnes différentes") }, "Personnes différentes")))))))));
  async function decide(id, state) {
    try { await api(`/duplicates/${id}`, { method: "PATCH", body: { state } }); renderDuplicates(card); renderSiReport(cards.sr); }
    catch (e) { showError(e); }
  }
}

// ------------------------------------------------------------------ ZIP de pièces
const SUPPORTED = [".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp", ".docx"];

async function renderZip(card) {
  const [sug, hist] = await Promise.all([api("/bundles/suggestion"), api("/si-imports")]);
  const noSi = !hist.some((r) => r.state === "validé");
  const zipIn = h("input.hidden", { type: "file", accept: ".zip,application/zip", id: "zip-up" });
  const dirIn = h("input.hidden", { type: "file", id: "dir-up", webkitdirectory: true, multiple: true });
  const path = h("input", { id: "zip-path", value: sug.path || "", placeholder: "C:\\Users\\…\\Downloads\\pieces.zip", style: "width:100%" });
  const status = h("div");
  zipIn.addEventListener("change", () => { if (zipIn.files[0]) sendZip(zipIn.files[0]); zipIn.value = ""; });
  dirIn.addEventListener("change", () => { if (dirIn.files.length) sendFolder([...dirIn.files]); dirIn.value = ""; });
  fill(card, h("h2", "2. Pièces des enseignants (ZIP OneDrive ou dossier)"),
    noSi ? h("div.notice.warn", h("b", "Importez d'abord l'extrait SI (étape 1)."), " Les fichiers ne sont rattachés qu'aux ",
      "enseignants de l'extrait (nom ET prénom dans le nom du fichier ou du dossier). Si vous importez les pièces avant, ",
      "elles seront rattachées automatiquement dès la validation de l'extrait.") : null,
    sug.path ? h("div.notice", "Dernier ZIP trouvé dans Téléchargements : ", h("b", sug.name),
      ` (${sizeFR(sug.size)}, ${dateTimeFR(new Date(sug.mtime * 1000).toISOString())})`,
      h("div", { style: "margin-top:.5rem" }, h("button.primary", { onclick: () => start({ path: sug.path }) }, "Importer ce ZIP"))) :
      h("p.muted", "Aucun ZIP trouvé dans le dossier Téléchargements."),
    h("div.row", zipIn, dirIn,
      h("button" + (sug.path ? "" : ".primary"), { onclick: () => zipIn.click() }, "Choisir un fichier ZIP…"),
      h("button", { onclick: () => dirIn.click() }, "Choisir un dossier…")),
    h("details", { style: "margin-top:.6rem" }, h("summary", "…ou indiquer le chemin d'un ZIP ou d'un dossier"),
      h("label.field", { for: "zip-path" }, "Chemin", path),
      h("button", { onclick: () => path.value.trim() ? start({ path: path.value }) : toast("Indiquez un chemin.", "error") }, "Importer")),
    h("p.small.muted", "Tous les sous-dossiers sont lus. Formats : PDF, images (JPG, PNG, TIFF…), Word (.docx). ",
      "Les pièces sont copiées chiffrées dans l'application : vous pouvez ensuite déplacer ou supprimer le ZIP."),
    status);

  async function start(body) {
    try { poll((await api("/bundles", { method: "POST", body })).id, status, card); } catch (e) { showError(e); }
  }
  function sending(label, done, total, unit) {
    const pc = total ? Math.round(100 * done / total) : 0;
    fill(status, h("p", `${label} : ${unit === "o" ? sizeFR(done) + " / " + sizeFR(total) : done + " / " + total + " fichiers"}…`),
      h("div.progress", h("div", { style: `width:${pc}%` })));
  }
  async function sendZip(file) {
    try {
      const r = await putFile("/bundles/upload?name=" + encodeURIComponent(file.name), file,
        (d, t) => sending(`Envoi de « ${file.name} »`, d, t, "o"));
      poll(r.id, status, card);
    } catch (e) { showError(e); fill(status); }
  }
  async function sendFolder(files) {
    const keep = files.filter((f) => SUPPORTED.some((x) => f.name.toLowerCase().endsWith(x)) && !f.name.startsWith("~$") && !f.name.startsWith("."));
    const name = (files[0].webkitRelativePath || "dossier").split("/")[0];
    if (!keep.length) return toast("Aucun fichier PDF, image ou Word dans ce dossier.", "error");
    try {
      const { token } = await api("/bundles/folder", { method: "POST" });
      let done = 0;
      const queue = [...keep];
      const worker = async () => {
        while (queue.length) {
          const f = queue.shift();
          const rel = (f.webkitRelativePath || f.name).split("/").slice(1).join("/") || f.name;   // sans le dossier choisi
          await putFile(`/bundles/folder/${token}?path=` + encodeURIComponent(rel), f);
          sending(`Envoi du dossier « ${name} »`, ++done, keep.length);
        }
      };
      await Promise.all([worker(), worker(), worker(), worker()]);
      const r = await api(`/bundles/folder/${token}/finish`, { method: "POST", body: { name } });
      if (files.length > keep.length) toast(`${files.length - keep.length} fichier(s) d'un autre format ignoré(s).`);
      poll(r.id, status, card);
    } catch (e) { showError(e); fill(status); }
  }
  const running = (await api("/bundles")).find((b) => b.state === "en cours");
  if (running) poll(running.id, status, card);
}

async function poll(id, status, card) {
  clearTimeout(pollTimer);
  let b;
  try { b = await api(`/bundles/${id}`); } catch (e) { return showError(e); }
  const pc = b.total ? Math.round(100 * b.progress / b.total) : 0;
  fill(status, h("p", `Import de « ${b.filename} » : `, b.state === "en cours" ? `${b.progress} / ${b.total || "?"} fichiers…` :
    b.state === "terminé" ? `terminé – ${b.n_files} fichier(s) lu(s), dont ${b.n_new_files} nouveau(x)${b.n_moved ? `, ${b.n_moved} déplacé(s) ou renommé(s) (reconnu(s), pas relu(s))` : ""}${b.n_absent ? `, ${b.n_absent} absent(s) du dossier (signalé(s) dans « À traiter »)` : ""} ; ${b.n_ignored} ignoré(s) (format non pris en charge).` :
      `erreur : ${b.error}`), h("div.progress", h("div", { style: `width:${b.state === "terminé" ? 100 : pc}%` })));
  if (b.state === "en cours") { pollTimer = setTimeout(() => poll(id, status, card), 1000); return; }
  if (b.state === "terminé") {
    const un = (await api("/documents/unassigned")).length;
    toast(un ? `Pièces importées. ${un} fichier(s) non attribué(s) au total : voir la liste en bas de page.`
      : "Pièces importées et toutes rattachées.", "ok");
    renderUnassigned(cards.un);
    renderNewProfiles(cards.np);
    renderImportReport(cards.rep, b.id);
    offerProcessing();
  }
}



// ------------------------------------------------------------------ reprise du fichier v1.8
async function renderMigration(card) {
  const draft = await api("/migration");
  if (draft && draft.filename) return renderMigrationPreview(card, draft);
  const file = h("input", { type: "file", accept: ".xlsx", id: "mig-file" });
  fill(card, h("h2", "Reprise de votre fichier de l'ancienne version (v1.8)"),
    h("p", "Choisissez le fichier Excel rempli par l'ancienne version. Les valeurs qui diffèrent de celles de l'application vous sont ",
      h("b", "proposées comme corrections à confirmer"), " ; les notes de la colonne NOTE / VALIDATION deviennent des validations. Le fichier n'est pas modifié."),
    h("label.field", { for: "mig-file" }, "Fichier v1.8", file),
    h("button", { onclick: async () => {
      if (!file.files[0]) return toast("Choisissez d'abord le fichier.", "error");
      const fd = new FormData(); fd.append("file", file.files[0]);
      try { renderMigrationPreview(card, await api("/migration", { method: "POST", form: fd })); } catch (e) { showError(e); }
    } }, "Analyser le fichier"));
}

function renderMigrationPreview(card, d) {
  const boxes = d.proposals.map((p) => h("input", { type: "checkbox", checked: true, "data-i": p.index, "aria-label": "Reprendre cette valeur" }));
  const withVal = h("input", { type: "checkbox", checked: true });
  fill(card, h("h2", "Reprise du fichier v1.8 – à confirmer"),
    h("div.kpis", kpi(d.rows, "lignes"), kpi(d.n_proposals, "valeurs différentes"), kpi(d.n_validations, "validations (NOTE)"), kpi(d.n_unknown, "enseignants non reconnus")),
    d.n_unknown ? h("details", h("summary", "Non reconnus"), h("p.small", d.unknown.join(", "))) : null,
    d.proposals.length ? h("div.scroll", h("table.simple", h("thead", h("tr", h("th", h("input", { type: "checkbox", checked: true, "aria-label": "Tout cocher", onchange: (e) => boxes.forEach((b) => { b.checked = e.target.checked; }) })),
      h("th", "Enseignant"), h("th", "Champ"), h("th", "Application"), h("th", "Fichier v1.8"))),
      h("tbody", d.proposals.map((p, i) => h("tr", h("td", boxes[i]), h("td", p.nom), h("td", p.label), h("td.small", p.current || "—"), h("td.small", h("b", p.excel))))))) : h("p.muted", "Aucune valeur différente."),
    h("label", { style: "display:block;margin-top:.5rem" }, withVal, ` Reprendre les ${d.n_validations} validation(s)`),
    h("p.small.muted", "Chaque valeur reprise passe les mêmes contrôles qu'une saisie (ex. clé du RIB) : celles qui échouent sont listées et non reprises."),
    h("div.row", { style: "margin-top:.6rem" },
      h("button", { onclick: async () => { await api("/migration", { method: "DELETE" }); renderMigration(card); } }, "Abandonner"),
      h("button.primary", { onclick: async () => {
        const idx = boxes.filter((b) => b.checked).map((b) => Number(b.dataset.i));
        try {
          const r = await api("/migration/apply", { method: "POST", body: { indexes: idx, with_validations: withVal.checked } });
          fill(card, h("h2", "Reprise terminée"), h("p", `${r.corrections} correction(s) reprise(s), ${r.validations} validation(s).`),
            r.refusees.length ? h("div.notice.warn", h("p", `${r.refusees.length} valeur(s) non reprise(s) :`),
              h("ul.small", r.refusees.slice(0, 50).map((x) => h("li", `${x.nom} – ${x.champ} « ${x.valeur} » : ${x.raison}`)))) : null,
            h("button", { onclick: () => renderMigration(card) }, "Fermer"));
        } catch (e) { showError(e); }
      } }, "Appliquer la sélection")));
}

// ------------------------------------------------------------------ qualité de l'extrait SI (D-067)
async function renderQuality(card) {
  const [rows, excl] = await Promise.all([api("/si-quality/suspects"), api("/si-quality/exclusions")]);
  fill(card, h("h2", `Qualité de l'extrait SI : fiches suspectes (${rows.length})`));
  const boxes = [];
  if (rows.length) {
    const lvl = { "identité invalide": "ko", "ligne de test probable": "av", "fiche incomplète": "" };
    put(card, h("p", "Lignes du SI qui ne ressemblent pas à un vrai vacataire. ", h("b", "« Exclure définitivement »"),
      " retire la fiche partout et ignorera automatiquement cette ligne dans tous les prochains extraits SI (réversible ci-dessous)."),
    h("div.scroll", h("table.simple", h("thead", h("tr", h("th", h("input", { type: "checkbox", "aria-label": "Tout cocher", onchange: (e) => boxes.forEach((b) => { b.checked = e.target.checked; }) })),
      ["Fiche", "Niveau", "Raisons", ""].map((t) => h("th", t)))),
    h("tbody", rows.map((r) => {
      const b = h("input", { type: "checkbox", "data-id": r.id, "aria-label": "Choisir cette ligne", checked: r.niveau === "identité invalide" });
      boxes.push(b);
      return h("tr", h("td", b), h("td", h("a", { href: `#/fiche?id=${r.id}` }, `« ${r.nom || ""} ${r.prenom || ""} »`), h("div.small.muted", r.departement || "")),
        h("td", pill(lvl[r.niveau], r.niveau)), h("td.small", r.raisons.join(" ; ")),
        h("td.nowrap", h("button.small", { onclick: async () => { await api(`/si-quality/${r.id}/keep`, { method: "POST" }); toast("Fiche confirmée : elle ne sera plus proposée.", "ok"); renderQuality(card); } }, "C'est un vrai vacataire")));
    })))),
    h("div.row", { style: "margin-top:.6rem" }, h("button.danger", { onclick: async () => {
      const ids = boxes.filter((b) => b.checked).map((b) => Number(b.dataset.id));
      if (!ids.length) return toast("Cochez d'abord les fiches à exclure.", "error");
      const m = h("input", { value: "Ligne invalide ou de test dans l'extrait SI", style: "width:100%" });
      if (!await modal(`Exclure définitivement ${ids.length} fiche(s)`, h("div", h("p", "Ces fiches disparaîtront de toute l'application et leurs lignes seront ignorées dans les prochains extraits SI. Motif :"), m),
        [{ label: "Annuler", value: false }, { label: "Exclure définitivement", value: true, danger: true }])) return;
      try { await api("/si-quality/exclude", { method: "POST", body: { ids, reason: m.value } }); toast(`${ids.length} fiche(s) exclue(s).`, "ok"); renderQuality(card); ctx.refreshFilters(); }
      catch (e) { showError(e); }
    } }, "Exclure définitivement la sélection")));
  } else put(card, h("p.muted", "Aucune fiche suspecte."));
  if (excl.length) put(card, h("details", { style: "margin-top:.6rem" }, h("summary", `Exclusions mémorisées (${excl.length})`),
    h("table.simple.small", h("tbody", excl.map((x) => h("tr", h("td", x.label), h("td", x.reason), h("td", dateTimeFR(x.created_at)), h("td.muted", x.cles),
      h("td", h("button.small", { onclick: async () => { if (!await confirmBox("Réintégrer", `« ${x.label} » réapparaîtra dans l'application et ne sera plus ignorée aux prochains imports.`, "Réintégrer")) return;
        await api(`/si-quality/${x.teacher_id}/reintegrate`, { method: "POST" }); renderQuality(card); } }, "Réintégrer"))))))));
}
