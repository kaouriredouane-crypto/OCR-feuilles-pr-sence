// Onglet Imports : extrait SI (correspondance → récapitulatif → validation), ZIP de pièces, fichiers non attribués.
import { api, h, clear, toast, showError, confirmBox, modal, dateTimeFR, sizeFR, fill, put, putFile, teacherPicker } from "../core.js";
import { emptyState } from "../motion.js";
import { openPreview, closePreview, previewRefresh } from "../preview.js";

let root, ctx, pollTimer;
const cards = {};

export function leave() { clearTimeout(pollTimer); clearTimeout(resTimer); closePreview(); }

export async function render(main, context) {
  ctx = context;
  root = main;
  put(main, h("h1", "Imports"));
  const siCard = h("div.card"), zipCard = h("div.card");
  put(main, h("div.grid2", siCard, zipCard));
  const histCard = h("div.card"), dupCard = h("div.card"), unCard = h("div.card"), migCard = h("div.card"), qCard = h("div.card");
  const resCard = h("div.card");
  Object.assign(cards, { hist: histCard, dup: dupCard, un: unCard, zip: zipCard, mig: migCard, q: qCard, res: resCard });
  put(main, histCard, qCard, dupCard, unCard, resCard, migCard);
  renderSiStart(siCard);
  renderZip(zipCard);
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
  fill(card, h("h2", "1. Extrait du SI"),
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
  const list = (title, items, fmt) => items.length ? h("details", h("summary", `${title} (${items.length})`),
    h("div.scroll", h("table.simple", h("tbody", items.map(fmt))))) : null;
  fill(card, h("h2", pv.first_import ? "Récapitulatif du premier import" : "Écarts avec l'import précédent"),
    h("div.kpis",
      kpi(c.nouveaux + c.réintégrés, "nouveaux" + (c.réintégrés ? ` (dont ${c.réintégrés} réintégré(s))` : "")),
      kpi(c.modifiés, "modifiés"), kpi(c.sortis, "sortis"), kpi(c.inchangés, "inchangés"),
      c.doublons ? kpi(c.doublons, "doublons probables") : null, c.ignorées ? kpi(c.ignorées, "lignes ignorées") : null,
      c.suspectes ? kpi(c.suspectes, "lignes suspectes") : null),
    pv.n_exclues ? h("div.notice", `${pv.n_exclues} ligne(s) exclue(s) définitivement lors d'un import précédent : ignorée(s) automatiquement.`) : null,
    list("Nouveaux", pv.nouveaux, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`), h("td.muted", r.departement))),
    list("Modifiés", pv.modifiés, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`),
      h("td.small", r.changes.map((x) => h("div", h("b", x.field), ` : ${x.old || "(vide)"} → ${x.new || "(vide)"}`))))),
    list("Sortis (archivés, jamais supprimés)", pv.sortis, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`), h("td.muted", r.departement))),
    list("Doublons probables (à confirmer ensuite)", pv.doublons, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`), h("td", r.reason),
      h("td.small.muted", r.details ? Object.entries(r.details).map(([k, v]) => `${k} : ${v}`).join(" · ") : ""))),
    list("Lignes ignorées", pv.ignorées, (r) => h("tr", h("td", `Ligne ${r.row}`), h("td", r.reason))),
    list("Lignes suspectes (à décider après validation : carte « Qualité de l'extrait SI »)", pv.suspectes || [],
      (r) => h("tr", h("td", `Ligne ${r.row} : « ${r.nom} ${r.prenom} »`), h("td.small", r.raisons.join(" ; ")))),
    h("div.row", { style: "margin-top:.8rem" },
      h("button", { onclick: () => renderMapping(card, info) }, "Revenir à la correspondance"),
      h("button.danger", { onclick: async () => { await api(`/si-imports/${info.id}/cancel`, { method: "POST" }); renderSiStart(card); } }, "Abandonner"),
      h("button.primary", {
        onclick: async () => {
          try {
            const imp = await api(`/si-imports/${info.id}/commit`, { method: "POST" });
            toast("Import validé.", "ok");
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
            renderZip(cards.zip);
            offerProcessing();
          } catch (e) { showError(e); }
        },
      }, "Valider l'import")));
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
      h("thead", h("tr", ["Date", "Fichier", "Lignes", "Nouveaux", "Modifiés", "Sortis", "Inchangés", "État", ""].map((t) => h("th", t)))),
      h("tbody", rows.map((r) => h("tr", h("td", dateTimeFR(r.committed_at || r.imported_at)), h("td", r.filename),
        h("td", r.n_rows), h("td", r.n_new), h("td", r.n_modified), h("td", r.n_exited), h("td", r.n_unchanged),
        h("td", r.state === "annulé" ? "Annulé" : "Validé"),
        h("td", lastValid && r.id === lastValid.id && !r.processing_started ? h("button.danger", {
          onclick: async () => {
            if (!await confirmBox("Annuler cet import", "Les données reviennent à l'état de l'import précédent. " +
              "Les enseignants créés par cet import sont retirés.", "Annuler l'import", true)) return;
            try { await api(`/si-imports/${r.id}/cancel`, { method: "POST" }); toast("Import annulé.", "ok"); ctx.refreshFilters(); renderHistory(card); }
            catch (e) { showError(e); }
          },
        }, "Annuler") : null)))))) : h("p.muted", "Aucun import pour l'instant."));
}

async function renderDuplicates(card) {
  const rows = (await api("/duplicates")).filter((d) => d.state === "à confirmer");
  fill(card, h("h2", "Doublons probables à confirmer"));
  if (!rows.length) return put(card, h("p.muted", "Aucun doublon à confirmer."));
  put(card, h("p", "Ces fiches n'ont pas été fusionnées automatiquement. « Même personne » fusionne les deux fiches (pièces, périodes, corrections et validation sont regroupées sur la fiche présente dans le SI ; l'autre est archivée)."),
    h("div.scroll", h("table.simple", h("tbody", rows.map((d) => h("tr",
      h("td", d.reason), h("td", [d.a_nom, d.a_prenom].filter(Boolean).join(" ")), h("td", [d.b_nom, d.b_prenom].filter(Boolean).join(" ")),
      h("td.small.muted", d.details ? Object.entries(d.details).map(([k, v]) => `${k} : ${v}`).join(" · ") : ""),
      h("td", h("div.row",
        h("button", { onclick: () => decide(d.id, "même personne") }, "Même personne"),
        h("button", { onclick: () => decide(d.id, "personnes différentes") }, "Personnes différentes")))))))));
  async function decide(id, state) {
    try { await api(`/duplicates/${id}`, { method: "PATCH", body: { state } }); renderDuplicates(card); }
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
    b.state === "terminé" ? `terminé – ${b.n_files} fichier(s) lu(s), dont ${b.n_new_files} nouveau(x) ; ${b.n_ignored} ignoré(s) (format non pris en charge).` :
      `erreur : ${b.error}`), h("div.progress", h("div", { style: `width:${b.state === "terminé" ? 100 : pc}%` })));
  if (b.state === "en cours") { pollTimer = setTimeout(() => poll(id, status, card), 1000); return; }
  if (b.state === "terminé") {
    const un = (await api("/documents/unassigned")).length;
    toast(un ? `Pièces importées. ${un} fichier(s) non attribué(s) au total : voir la liste en bas de page.`
      : "Pièces importées et toutes rattachées.", "ok");
    renderUnassigned(cards.un);
    offerProcessing();
  }
}

// ------------------------------------------------------------------ fichiers non attribués (3.4 : aperçu, réserve,
// sélection ; la ligne traitée disparaît sans recharger la liste : on reste à la même position)
const tLabel = (t) => `${t.nom} ${t.prenom}${t.departement ? " – " + t.departement : ""}`;
const base = (p) => p.split("/").pop();

async function renderUnassigned(card) {
  closePreview();
  const items = await api("/documents/unassigned");
  const rows = new Map();                       // id → { tr, pick, box }
  const title = h("h2");
  const selInfo = h("span.small.muted");
  const setTitle = () => { title.textContent = `Fichiers non attribués (${items.length})`; };
  setTitle();
  fill(card, title);
  if (!items.length) return put(card, emptyState("done", "Tous les fichiers sont rattachés.", "Chaque fichier importé est rattaché à un enseignant ou mis en réserve."));
  const selected = () => [...rows.entries()].filter(([, r]) => r.box.checked && !r.tr.classList.contains("hidden")).map(([id]) => id);
  const updSel = () => { const n = selected().length; selInfo.textContent = n ? `${n} fichier(s) coché(s)` : ""; bulk.disabled = !n; };
  function remove(id) {
    const r = rows.get(id);
    if (r) { r.tr.remove(); rows.delete(id); }
    const at = items.findIndex((x) => x.id === id);
    if (at >= 0) items.splice(at, 1);
    setTitle(); updSel(); previewRefresh();
    if (!items.length) { wrap.remove(); toolbar.remove(); put(card, emptyState("done", "Tous les fichiers sont rattachés.", "Chaque fichier importé est rattaché à un enseignant ou mis en réserve.")); }
  }
  async function attach(it, pick, after) {
    const tid = pick.id();
    if (!tid) return toast("Choisissez un enseignant dans la liste proposée.", "error");
    try {
      await api(`/documents/${it.id}/assign`, { method: "PUT", body: { teacher_id: tid } });
      toast("Fichier rattaché.", "ok");
      remove(it.id); if (after) after();
    } catch (e) { showError(e); }
  }
  async function reserve(ids, motif = "", after) {
    try {
      const r = await api("/reserve", { method: "POST", body: { doc_ids: ids, motif } });
      toast(ids.length > 1 ? `${r.reserved} fichier(s) mis en réserve.` : "Fichier mis en réserve.", "ok");
      if (r.auto) toast(`${r.auto} fichier(s) rattaché(s) aussitôt : n° de CIN reconnu dans le contenu.`, "ok");
      ids.forEach(remove); if (after) after();
      renderReserve(cards.res);
    } catch (e) { showError(e); }
  }
  const suggest = (it, pick) => (it.suggestions || []).length ? h("div.sugg",
    it.suggestions.map((t) => h("button.chip", { type: "button", title: "Nom proche trouvé dans le nom du fichier : cliquez pour le choisir",
      onclick: () => pick.set(t) }, "↳ " + tLabel(t)))) : null;
  function preview(it) {
    const idx = items.indexOf(it);
    openPreview({
      items, index: idx < 0 ? 0 : idx, label: "Aperçu d'un fichier non attribué",
      onShow: (x) => { rows.forEach((r) => r.tr.classList.remove("previewing")); const r = rows.get(x.id); if (r) { r.tr.classList.add("previewing"); r.tr.scrollIntoView({ block: "nearest" }); } },
      onClose: () => rows.forEach((r) => r.tr.classList.remove("previewing")),
      actions: (x) => {
        const pick = teacherPicker({ "aria-label": `Enseignant pour ${x.rel_path}`, id: "pv-pick" });
        return [h("div.pv-attach", pick.el, h("button.primary", { id: "pv-attach", onclick: () => attach(x, pick) }, "Rattacher"),
          h("button", { id: "pv-reserve", title: "Enseignant absent de l'extrait SI : le fichier est gardé et surveillé aux prochains imports",
            onclick: () => reserve([x.id], "") }, "Mettre en réserve")), suggest(x, pick)];
      },
    });
  }
  const tbody = h("tbody", items.map((it) => {
    const pick = teacherPicker({ "aria-label": `Enseignant pour ${it.rel_path}` });
    const box = h("input", { type: "checkbox", "aria-label": `Choisir ${it.rel_path}`, onchange: updSel });
    const tr = h("tr", { "data-p": it.rel_path.toLowerCase(), "data-id": it.id },
      h("td", box),
      h("td", h("button.linklike", { onclick: () => preview(it), title: "Afficher le fichier" }, it.rel_path), suggest(it, pick)),
      h("td.small.muted", sizeFR(it.size)),
      h("td", pick.el),
      h("td.nowrap", h("button", { onclick: () => preview(it), title: "Afficher le fichier pour trancher" }, "Aperçu"), " ",
        h("button", { onclick: () => attach(it, pick) }, "Rattacher"), " ",
        h("button", { onclick: () => reserve([it.id]), title: "Enseignant absent de l'extrait SI : le fichier est gardé et surveillé aux prochains imports" }, "Réserve")));
    rows.set(it.id, { tr, pick, box });
    return tr;
  }));
  const q = h("input", { type: "search", placeholder: "Filtrer les fichiers…", oninput: () => {
    const v = q.value.toLowerCase();
    rows.forEach((r) => r.tr.classList.toggle("hidden", !r.tr.dataset.p.includes(v)));
    updSel();
  } });
  const all = h("input", { type: "checkbox", "aria-label": "Cocher tous les fichiers affichés", onchange: () => {
    rows.forEach((r) => { if (!r.tr.classList.contains("hidden")) r.box.checked = all.checked; }); updSel();
  } });
  const bulk = h("button", { disabled: true, onclick: async () => {
    const ids = selected();
    const motif = h("input", { type: "text", id: "reserve-motif", maxlength: 300, placeholder: "ex. : absents de l'extrait SI de novembre" });
    const ok = await modal("Mettre en réserve", h("div", h("p", `${ids.length} fichier(s) quitteront la liste des fichiers non attribués. `,
      "Ils seront lus en arrière-plan, puis comparés aux enseignants à chaque import de l'extrait SI : rattachés automatiquement si la ",
      "correspondance est certaine, proposés sinon."), h("label.field", { for: "reserve-motif" }, "Motif (facultatif)", motif)),
    [{ label: "Annuler", value: false }, { label: "Mettre en réserve", value: true, primary: true }]);
    if (ok) { await reserve(ids, motif.value); all.checked = false; }
  } }, "Mettre en réserve la sélection…");
  const hist = await api("/si-imports");
  const noSi = !hist.some((r) => r.state === "validé");
  const toolbar = h("div.row.un-toolbar", q, bulk, selInfo);
  const wrap = h("div.scroll.un-scroll", { style: "margin-top:.5rem" }, h("table.simple",
    h("thead", h("tr", h("th", all), h("th", "Fichier"), h("th", "Taille"), h("th", "Enseignant"), h("th", ""))), tbody));
  put(card, noSi ? h("div.notice.warn", "Aucun extrait SI n'est encore importé : ces fichiers seront rattachés automatiquement ",
    "quand vous validerez l'extrait (étape 1).") :
    h("p", "Ces fichiers ne contiennent pas « nom ET prénom » d'un enseignant actif. « Aperçu » pour trancher, puis rattachez-les ",
      "à la main, ou mettez en ", h("b", "réserve"), " ceux dont l'enseignant n'existe pas dans l'extrait SI."),
  toolbar, wrap);
}

// ------------------------------------------------------------------ réserve (3.4, D-090)
let resTimer;
async function renderReserve(card) {
  clearTimeout(resTimer);
  let data;
  try { data = await api("/reserve"); } catch (e) { return showError(e); }
  const items = data.rows.slice().sort((a, b) => (b.proposals.length > 0) - (a.proposals.length > 0));
  const rows = new Map();
  const title = h("h2");
  const setTitle = () => { title.textContent = `Réserve (${items.length})`; };
  setTitle();
  const status = h("p.small.res-status");
  const showStatus = (d) => {
    fill(status, d.total ? `Contenu lu par l'OCR : ${d.read} / ${d.total} fichier(s)` + (d.to_read ? " — lecture en arrière-plan, quand aucun traitement OCR n'est en cours." : ".") : "",
      d.proposals ? h("b", ` ${d.proposals} correspondance(s) possible(s) à vérifier.`) : null);
  };
  showStatus(data);
  fill(card, title, h("p", "Fichiers dont l'enseignant n'existe pas (encore) dans l'extrait SI. Ils sont lus une fois par l'OCR, puis comparés aux ",
    "enseignants à chaque import SI et après chaque lecture : ", h("b", "rattachés automatiquement"), " si la correspondance est certaine ",
    "(nom ET prénom dans le nom du fichier, ou n° de CIN de l'extrait trouvé dans le contenu), ", h("b", "proposés"), " sinon (nom proche, nom et prénom trouvés dans le contenu)."),
  h("div.row", status, h("span.spacer"),
    h("button", { onclick: async () => {
      try { const r = await api("/reserve/scan", { method: "POST" }); toast(`Recherche terminée : ${r.auto} fichier(s) rattaché(s), ${r.proposals} nouvelle(s) proposition(s).`, "ok"); renderReserve(card); renderUnassigned(cards.un); }
      catch (e) { showError(e); }
    } }, "Rechercher les correspondances maintenant"),
    h("button", { onclick: () => renderReserve(card) }, "Actualiser")));
  if (data.recent.length) {
    put(card, h("details.res-recent", h("summary", `Rattachés depuis la réserve (${data.recent.length}${data.recent.length >= 50 ? " derniers" : ""})`),
      h("table.simple", h("thead", h("tr", h("th", "Date"), h("th", "Fichier"), h("th", "Enseignant"), h("th", "Raison"))),
        h("tbody", data.recent.map((r) => h("tr", h("td.nowrap", dateTimeFR(r.decided_at)), h("td", r.rel_path), h("td", `${r.nom} ${r.prenom}`), h("td.small", r.reason)))))));
  }
  if (!items.length) {
    put(card, h("p.muted", "La réserve est vide. Depuis « Fichiers non attribués », bouton « Réserve » pour y placer un fichier."));
  } else {
    const selected = () => [...rows.entries()].filter(([, r]) => r.box.checked && !r.tr.classList.contains("hidden")).map(([id]) => id);
    function remove(id) {
      const r = rows.get(id);
      if (r) { r.tr.remove(); rows.delete(id); }
      const at = items.findIndex((x) => x.id === id);
      if (at >= 0) items.splice(at, 1);
      setTitle(); previewRefresh();
    }
    async function release(ids, after) {
      try {
        await api("/reserve/release", { method: "POST", body: { doc_ids: ids } });
        toast(ids.length > 1 ? `${ids.length} fichier(s) remis dans les fichiers non attribués.` : "Fichier remis dans les fichiers non attribués.", "ok");
        ids.forEach(remove); if (after) after();
        renderUnassigned(cards.un);
      } catch (e) { showError(e); }
    }
    async function decide(it, p, accept, after) {
      try {
        await api(`/reserve/matches/${p.id}`, { method: "POST", body: { accept } });
        if (accept) { toast(`Fichier rattaché à ${p.nom} ${p.prenom}.`, "ok"); remove(it.id); if (after) after(); }
        else { toast("Proposition rejetée : elle ne sera plus proposée.", "ok"); it.proposals = it.proposals.filter((x) => x.id !== p.id); redrawProps(it); }
      } catch (e) { showError(e); }
    }
    async function attach(it, pick, after) {
      const tid = pick.id();
      if (!tid) return toast("Choisissez un enseignant dans la liste proposée.", "error");
      try { await api(`/documents/${it.id}/assign`, { method: "PUT", body: { teacher_id: tid } }); toast("Fichier rattaché.", "ok"); remove(it.id); if (after) after(); }
      catch (e) { showError(e); }
    }
    const propsBox = (it, after) => it.proposals.length ? h("div.proposals", it.proposals.map((p) => h("div.proposal",
      h("span", "Correspondance possible : ", h("b", tLabel(p)), h("span.small.muted", ` (${p.reason})`)),
      h("button.small.primary", { onclick: () => decide(it, p, true, after) }, "Confirmer"),
      h("button.small", { onclick: () => decide(it, p, false) }, "Rejeter")))) : null;
    function redrawProps(it) {
      const r = rows.get(it.id);
      if (r) fill(r.props, propsBox(it));
      previewRefresh();
    }
    const READ = { "lu": "lu", "à lire": "à lire", "illisible": "illisible" };
    function preview(it) {
      const idx = items.indexOf(it);
      openPreview({
        items, index: idx < 0 ? 0 : idx, label: "Aperçu d'un fichier en réserve",
        onShow: (x) => { rows.forEach((r) => r.tr.classList.remove("previewing")); const r = rows.get(x.id); if (r) { r.tr.classList.add("previewing"); r.tr.scrollIntoView({ block: "nearest" }); } },
        onClose: () => rows.forEach((r) => r.tr.classList.remove("previewing")),
        actions: (x) => {
          const pick = teacherPicker({ "aria-label": `Enseignant pour ${x.rel_path}` });
          return [propsBox(x), h("div.pv-attach", pick.el, h("button.primary", { onclick: () => attach(x, pick) }, "Rattacher"),
            h("button", { onclick: () => release([x.id]) }, "Remettre à traiter")),
          x.motif ? h("p.small.muted", `Motif : ${x.motif}`) : null];
        },
      });
    }
    const tbody = h("tbody", items.map((it) => {
      const box = h("input", { type: "checkbox", "aria-label": `Choisir ${it.rel_path}` });
      const props = h("div", propsBox(it));
      const tr = h("tr", { "data-p": it.rel_path.toLowerCase(), "data-id": it.id },
        h("td", box),
        h("td", h("button.linklike", { onclick: () => preview(it), title: "Afficher le fichier" }, it.rel_path), props),
        h("td.small", it.motif || ""),
        h("td.small.nowrap", dateTimeFR(it.reserved_at)),
        h("td.small", { title: it.error || "" }, READ[it.read] || it.read),
        h("td.nowrap", h("button", { onclick: () => preview(it) }, "Aperçu"), " ",
          h("button", { onclick: () => release([it.id]) }, "Remettre à traiter")));
      rows.set(it.id, { tr, box, props });
      return tr;
    }));
    const q = h("input", { type: "search", placeholder: "Filtrer la réserve…", oninput: () => {
      const v = q.value.toLowerCase();
      rows.forEach((r) => r.tr.classList.toggle("hidden", !r.tr.dataset.p.includes(v)));
    } });
    const all = h("input", { type: "checkbox", "aria-label": "Cocher tous les fichiers affichés", onchange: () => {
      rows.forEach((r) => { if (!r.tr.classList.contains("hidden")) r.box.checked = all.checked; });
    } });
    put(card, h("div.row.un-toolbar", q, h("button", { onclick: () => { const ids = selected(); if (!ids.length) return toast("Cochez d'abord des fichiers.", "error"); release(ids); all.checked = false; } }, "Remettre à traiter la sélection")),
      h("div.scroll.un-scroll", { style: "margin-top:.5rem" }, h("table.simple",
        h("thead", h("tr", h("th", all), h("th", "Fichier"), h("th", "Motif"), h("th", "En réserve depuis"), h("th", "Contenu"), h("th", ""))), tbody)));
  }
  // avancement de la lecture de fond : seul le texte d'état est mis à jour (la liste ne bouge pas)
  if (data.to_read) {
    const tick = async () => {
      if (!document.body.contains(card)) return;
      try { const d = await api("/reserve"); showStatus(d); if (d.to_read) resTimer = setTimeout(tick, 15000); } catch { /* réessai plus tard */ }
    };
    resTimer = setTimeout(tick, 15000);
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
  const boxes = d.proposals.map((p) => h("input", { type: "checkbox", checked: true, "data-i": p.index }));
  const withVal = h("input", { type: "checkbox", checked: true });
  fill(card, h("h2", "Reprise du fichier v1.8 – à confirmer"),
    h("div.kpis", kpi(d.rows, "lignes"), kpi(d.n_proposals, "valeurs différentes"), kpi(d.n_validations, "validations (NOTE)"), kpi(d.n_unknown, "enseignants non reconnus")),
    d.n_unknown ? h("details", h("summary", "Non reconnus"), h("p.small", d.unknown.join(", "))) : null,
    d.proposals.length ? h("div.scroll", h("table.simple", h("thead", h("tr", h("th", h("input", { type: "checkbox", checked: true, onchange: (e) => boxes.forEach((b) => { b.checked = e.target.checked; }) })),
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
    const lvl = { "identité invalide": "st-ko", "ligne de test probable": "st-av", "fiche incomplète": "" };
    put(card, h("p", "Lignes du SI qui ne ressemblent pas à un vrai vacataire. ", h("b", "« Exclure définitivement »"),
      " retire la fiche partout et ignorera automatiquement cette ligne dans tous les prochains extraits SI (réversible ci-dessous)."),
    h("div.scroll", h("table.simple", h("thead", h("tr", h("th", h("input", { type: "checkbox", onchange: (e) => boxes.forEach((b) => { b.checked = e.target.checked; }) })),
      ["Fiche", "Niveau", "Raisons", ""].map((t) => h("th", t)))),
    h("tbody", rows.map((r) => {
      const b = h("input", { type: "checkbox", "data-id": r.id, checked: r.niveau === "identité invalide" });
      boxes.push(b);
      return h("tr", h("td", b), h("td", h("a", { href: `#/fiche?id=${r.id}` }, `« ${r.nom || ""} ${r.prenom || ""} »`), h("div.small.muted", r.departement || "")),
        h("td." + (lvl[r.niveau] || "x"), r.niveau), h("td.small", r.raisons.join(" ; ")),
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
