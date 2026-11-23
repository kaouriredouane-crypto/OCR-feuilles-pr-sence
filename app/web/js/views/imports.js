// Onglet Imports : extrait SI (correspondance → récapitulatif → validation), ZIP de pièces, fichiers non attribués.
import { api, h, clear, toast, showError, confirmBox, dateTimeFR, sizeFR, fill, put } from "../core.js";

let root, ctx, pollTimer;
const cards = {};

export function leave() { clearTimeout(pollTimer); }

export async function render(main, context) {
  ctx = context;
  root = main;
  put(main, h("h1", "Imports"));
  const siCard = h("div.card"), zipCard = h("div.card");
  put(main, h("div.grid2", siCard, zipCard));
  const histCard = h("div.card"), dupCard = h("div.card"), unCard = h("div.card");
  Object.assign(cards, { hist: histCard, dup: dupCard, un: unCard });
  put(main, histCard, dupCard, unCard);
  renderSiStart(siCard);
  renderZip(zipCard);
  renderHistory(histCard);
  renderDuplicates(dupCard);
  renderUnassigned(unCard);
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
            await api(`/si-imports/${info.id}/mapping`, { method: "PUT", body: { mapping } });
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
      c.doublons ? kpi(c.doublons, "doublons probables") : null, c.ignorées ? kpi(c.ignorées, "lignes ignorées") : null),
    list("Nouveaux", pv.nouveaux, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`), h("td.muted", r.departement))),
    list("Modifiés", pv.modifiés, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`),
      h("td.small", r.changes.map((x) => h("div", h("b", x.field), ` : ${x.old || "(vide)"} → ${x.new || "(vide)"}`))))),
    list("Sortis (archivés, jamais supprimés)", pv.sortis, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`), h("td.muted", r.departement))),
    list("Doublons probables (à confirmer ensuite)", pv.doublons, (r) => h("tr", h("td", `${r.nom} ${r.prenom}`), h("td", r.reason),
      h("td.small.muted", r.details ? Object.entries(r.details).map(([k, v]) => `${k} : ${v}`).join(" · ") : ""))),
    list("Lignes ignorées", pv.ignorées, (r) => h("tr", h("td", `Ligne ${r.row}`), h("td", r.reason))),
    h("div.row", { style: "margin-top:.8rem" },
      h("button", { onclick: () => renderMapping(card, info) }, "Revenir à la correspondance"),
      h("button.danger", { onclick: async () => { await api(`/si-imports/${info.id}/cancel`, { method: "POST" }); renderSiStart(card); } }, "Abandonner"),
      h("button.primary", {
        onclick: async () => {
          try {
            await api(`/si-imports/${info.id}/commit`, { method: "POST" });
            toast("Import validé.", "ok");
            ctx.refreshFilters();
            renderSiStart(card);
            renderHistory(cards.hist);
            renderDuplicates(cards.dup);
            renderUnassigned(cards.un);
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
  put(card, h("p", "Ces fiches n'ont pas été fusionnées. Indiquez s'il s'agit de la même personne (la fusion des fiches sera proposée en phase 2)."),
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
async function renderZip(card) {
  const sug = await api("/bundles/suggestion");
  const path = h("input", { id: "zip-path", value: sug.path || "", placeholder: "C:\\Users\\…\\Downloads\\pieces.zip", style: "width:100%" });
  const up = h("input", { type: "file", accept: ".zip", id: "zip-up" });
  const status = h("div");
  fill(card, h("h2", "2. Pièces des enseignants (ZIP OneDrive)"),
    sug.path ? h("div.notice", "Dernier ZIP trouvé dans Téléchargements : ", h("b", sug.name), ` (${sizeFR(sug.size)}, ${dateTimeFR(new Date(sug.mtime * 1000).toISOString())})`) :
      h("p.muted", "Aucun ZIP trouvé dans le dossier Téléchargements."),
    h("label.field", { for: "zip-path" }, "Chemin du ZIP ou d'un dossier", h("small", "Les fichiers sont rattachés aux enseignants actifs d'après leur nom et prénom (nom du fichier ou du dossier)."), path),
    h("div.row", h("button.primary", { onclick: () => start({ path: path.value }) }, "Importer ce ZIP / dossier")),
    h("details", { style: "margin-top:.6rem" }, h("summary", "…ou envoyer un ZIP depuis un autre emplacement"),
      h("div.row", up, h("button", { onclick: () => up.files[0] ? start(null, up.files[0]) : toast("Choisissez un fichier .zip.", "error") }, "Envoyer"))),
    status);
  async function start(body, file) {
    try {
      let r;
      if (file) { const fd = new FormData(); fd.append("file", file); r = await api("/bundles/upload", { method: "POST", form: fd }); }
      else r = await api("/bundles", { method: "POST", body });
      poll(r.id, status, card);
    } catch (e) { showError(e); }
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
    toast("Pièces importées et rattachées.", "ok");
    renderUnassigned(cards.un);
    offerProcessing();
  }
}

// ------------------------------------------------------------------ fichiers non attribués
async function renderUnassigned(card) {
  const rows = await api("/documents/unassigned");
  fill(card, h("h2", `Fichiers non attribués (${rows.length})`));
  if (!rows.length) return put(card, h("p.muted", "Tous les fichiers sont rattachés à un enseignant."));
  const q = h("input", { type: "search", placeholder: "Filtrer les fichiers…", oninput: () => {
    const v = q.value.toLowerCase();
    tbody.querySelectorAll("tr").forEach((tr) => { tr.classList.toggle("hidden", !tr.dataset.p.includes(v)); });
  } });
  const tbody = h("tbody", rows.map((d) => {
    const pick = h("input", { list: "teachers-dl", placeholder: "Nom de l'enseignant…", "aria-label": `Enseignant pour ${d.rel_path}`,
      oninput: suggest });
    return h("tr", { "data-p": d.rel_path.toLowerCase() }, h("td", d.rel_path), h("td.small.muted", sizeFR(d.size)),
      h("td", pick), h("td", h("button", {
        onclick: async () => {
          const opt = [...document.querySelectorAll("#teachers-dl option")].find((o) => o.value === pick.value);
          if (!opt) return toast("Choisissez un enseignant dans la liste proposée.", "error");
          try { await api(`/documents/${d.id}/assign`, { method: "PUT", body: { teacher_id: Number(opt.dataset.id) } }); toast("Fichier rattaché.", "ok"); renderUnassigned(card); }
          catch (e) { showError(e); }
        },
      }, "Rattacher")));
  }));
  put(card, h("p", "Ces fichiers ne contiennent pas « nom ET prénom » d'un enseignant actif. Rattachez-les à la main si besoin."),
    q, h("datalist#teachers-dl"), h("div.scroll", h("table.simple", h("tbody", tbody))));
}

let sugTimer;
function suggest(e) {
  clearTimeout(sugTimer);
  const v = e.target.value;
  if (v.length < 2) return;
  sugTimer = setTimeout(async () => {
    const list = await api("/teachers/lookup?q=" + encodeURIComponent(v));
    const dl = document.getElementById("teachers-dl");
    fill(dl, ...list.map((t) => h("option", { value: `${t.nom} ${t.prenom}${t.departement ? " – " + t.departement : ""}${t.status === "sorti" ? " (sorti)" : ""}`, "data-id": t.id })));
  }, 250);
}
