// Onglet Enseignants : grille (défilement virtuel), colonnes au choix, tri, filtres, recherche, couleurs de l'Excel.
import { profileForm } from "./profile_form.js";
import { api, h, toast, showError, modal, getFilters, filterQuery, download, badge, dateFR, put, pill, scoreBar } from "../core.js";
import { markShared } from "../motion.js";

const COLS_KEY = "cd-colonnes";
const DEFAULT_VISIBLE = ["nom", "prenom", "departement", "grade_si", "badges", "grade_check", "contrat", "cin", "rib_score",
  "banque", "score", "obs"];
let table, searchEl;
let reloadGrid = async () => { /* grille pas encore affichée */ };
let place = null;                    // retour depuis une fiche (3.34.4, D-152) : filtres, tri et ligne du haut

function remember() {
  const box = table.element.querySelector(".tabulator-tableholder"), top = box.getBoundingClientRect().top;
  const row = [...box.querySelectorAll(".tabulator-row")].find((r) => r.getBoundingClientRect().bottom > top + 4);
  const r = row && table.getRows("active").find((x) => x.getElement() === row);
  place = { q: searchEl.value, filters: table.getHeaderFilters().map((f) => [f.field, f.value]),
    sort: table.getSorters().map((s) => ({ column: s.field, dir: s.dir })), id: box.scrollTop > 0 && r ? r.getData().id : null, left: box.scrollLeft };
}
export function leave() { if (table) { try { remember(); } catch { place = null; } table.destroy(); table = null; } }

function visibleSet(cols) {
  try { const v = JSON.parse(localStorage.getItem(COLS_KEY)); if (Array.isArray(v)) return new Set(v); } catch { /* défaut */ }
  return new Set(DEFAULT_VISIBLE.filter((f) => cols.some((c) => c.field === f)));
}

function fmtCell(cell) {
  const row = cell.getRow().getData();
  const f = cell.getField();
  const v = cell.getValue();
  const st = (row._st || {})[f];
  const el = cell.getElement();
  el.classList.remove("st-ok", "st-ko", "st-av", "st-absent", "st-corrige");
  if (f === "badges") return (v || []).map((b) => badge(b).outerHTML).join("");
  let txt = v === null || v === undefined ? "" : String(v);
  if ((f === "score" || f === "rib_score") && st) txt = txt === "" ? "" : `${txt} %`;
  if (f === "traite_le") txt = dateFR(v);
  if ((f === "score" || f === "rib_score") && !st) return scoreBar(v);
  return st ? pill(st, txt) : txt;
}

export async function render(main, ctx = {}) {
  const was = ctx.back ? place : null;
  const cols = await api("/teachers/columns");
  const vis = visibleSet(cols);
  const search = h("input", { type: "search", placeholder: "Rechercher (nom, observation, établissement…)", "aria-label": "Recherche plein texte", value: was ? was.q : "" });
  searchEl = search;
  const count = h("span.muted");
  const gridEl = h("div#grid");
  put(main, h("h1", "Enseignants"),
    h("div.toolbar", search, h("button.primary", { id: "add-teacher", onclick: addTeacher, title: "Créer un profil d'enseignant absent de l'extrait SI" }, "+ Ajouter un enseignant"),
      h("button", { onclick: () => chooseColumns(cols) }, "Colonnes…"),
      h("button", { onclick: exportSelection }, "Exporter la sélection (format modèle OCR)"),
      h("button", { onclick: reprocessSelection }, "Relancer l'OCR de la sélection"),
      h("button", { onclick: validateSelection }, "Valider la sélection"), count),
    h("p.small.muted.legend", "Légende : ", pill("ok", "conforme / certain"), " ", pill("av", "à vérifier"), " ", pill("ko", "non conforme"), " ",
      pill("absent", "absent"), " ", pill("corrige", "corrigé"), " · ", h("span.mark.m-jaune", "score < 80 %"), " ", h("span.mark.m-bleu", "validé puis modifié")),
    h("p.small.muted", "Cliquez sur une ligne pour ouvrir la fiche ; Ctrl/Maj + clic pour une sélection multiple."),
    gridEl);
  const kpi = new URLSearchParams(location.hash.split("?")[1] || "").get("kpi");
  if (kpi) {
    const labels = await api("/dashboard/kpis");
    gridEl.before(h("div.notice.kpi-banner", h("span", "Liste filtrée par l'indicateur du tableau de bord : ", h("b", labels[kpi] || kpi)),
      h("button", { onclick: () => { location.hash = "#/enseignants"; } }, "Retirer ce filtre")));
  }
  const data = await api("/teachers?" + filterQuery({ ...getFilters(), kpi }));
  const height = Math.max(320, window.innerHeight - gridEl.getBoundingClientRect().top - 70);
  table = new window.Tabulator(gridEl, {
    data, height, layout: "fitData", index: "id", selectableRows: true, selectableRowsRangeMode: "click",
    placeholder: "Aucun enseignant : importez d'abord l'extrait SI (onglet Imports).",
    columns: cols.map((c) => ({
      title: c.title + (c.sensitive ? " 🔒" : ""), field: c.field, visible: vis.has(c.field), headerFilter: c.field === "badges" ? false : "input",
      headerFilterPlaceholder: "filtrer…", formatter: fmtCell, maxWidth: c.field === "obs" ? 520 : 340,
      sorter: ["score", "rib_score", "n_files"].includes(c.field) ? "number" : "string", tooltip: true,
      headerFilterFunc: c.field === "badges" ? undefined : "like",
      headerFilterParams: c.field === "badges" ? undefined : { elementAttributes: { "aria-label": `Filtrer : ${c.title}` } },
    })),
    rowFormatter: (row) => { const r = row.getData()._row; row.getElement().tabIndex = 0; row.getElement().classList.toggle("row-jaune", r === "jaune"); row.getElement().classList.toggle("row-bleu", r === "bleu"); },
    initialSort: was && was.sort.length ? was.sort : [{ column: "nom", dir: "asc" }],
    initialHeaderFilter: was ? was.filters.map(([field, value]) => ({ field, value })) : [],
  });
  const upd = () => { count.textContent = `${table.getDataCount("active")} enseignant(s) affiché(s) sur ${data.length}`; };
  table.on("dataFiltered", upd); table.on("tableBuilt", upd);
  const saveOrder = () => { try { sessionStorage.setItem("cd-ordre-grille", JSON.stringify(table.getData("active").map((d) => d.id))); } catch { /* ignoré */ } };
  table.on("dataFiltered", saveOrder); table.on("dataSorted", saveOrder); table.on("tableBuilt", () => setTimeout(saveOrder, 0));
  const openRow = (row) => { saveOrder();
    const c = row.getCell("nom"); markShared(c ? c.getElement() : row.getElement()); location.hash = `#/fiche?id=${row.getData().id}`; };
  table.on("rowClick", (e, row) => { if (!e.ctrlKey && !e.shiftKey && !e.metaKey) openRow(row); });
  // clavier (phase 5) : Tab atteint chaque ligne, Entrée ouvre la fiche, flèches haut / bas passent d'une ligne à l'autre
  gridEl.addEventListener("keydown", (e) => {
    const el = e.target.closest && e.target.closest(".tabulator-row");
    if (!el || e.target !== el) return;
    if (e.key === "Enter") { const row = table.getRows("active").find((r) => r.getElement() === el); if (row) { e.preventDefault(); openRow(row); } }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      const sib = e.key === "ArrowDown" ? el.nextElementSibling : el.previousElementSibling;
      if (sib && sib.classList.contains("tabulator-row")) { e.preventDefault(); sib.focus(); }
    }
  });
  let t;
  const applySearch = () => {
    const q = search.value.trim().toLowerCase();
    if (!q) return table.clearFilter();
    table.setFilter((d) => JSON.stringify(d).toLowerCase().includes(q));
  };
  search.addEventListener("input", () => { clearTimeout(t); t = setTimeout(applySearch, 200); });
  reloadGrid = async () => {
    const rows = await api("/teachers?" + filterQuery({ ...getFilters(), kpi }));
    if (table) { await table.replaceData(rows); saveOrder(); }          // garde le défilement, le tri et les filtres
  };
  if (was) table.on("tableBuilt", () => {
    if (was.q) applySearch();
    if (was.id !== null) table.scrollToRow(was.id, "top", true).then(() => { if (table) table.element.querySelector(".tabulator-tableholder").scrollLeft = was.left; }).catch(() => { /* la personne n'est plus dans la liste */ });
  });
}

function chooseColumns(cols) {
  const current = new Set(table.getColumns().filter((c) => c.isVisible()).map((c) => c.getField()));
  const boxes = cols.map((c) => h("label", h("input", { type: "checkbox", value: c.field, checked: current.has(c.field) }), " ",
    c.title, c.sensitive ? " 🔒" : ""));
  modal("Colonnes affichées", h("div", h("p.small.muted", "🔒 = donnée sensible. Les colonnes « SI – … » viennent de l'extrait SI."),
    h("div.colchooser", boxes)), [{ label: "Annuler" }, { label: "Appliquer", primary: true, value: true }]).then((ok) => {
    if (!ok) return;
    const vis = boxes.map((b) => b.querySelector("input")).filter((i) => i.checked).map((i) => i.value);
    try { localStorage.setItem(COLS_KEY, JSON.stringify(vis)); } catch { /* ignoré */ }
    table.getColumns().forEach((c) => (vis.includes(c.getField()) ? c.show() : c.hide()));
  });
}

function selectedIds() {
  const sel = table.getSelectedData().map((d) => d.id);
  return sel.length ? sel : null;
}

async function exportSelection() {
  const ids = selectedIds() || table.getData("active").map((d) => d.id);
  if (!ids.length) return toast("Aucun enseignant à exporter.", "error");
  try {
    const opts = await api("/exports/ocr-template/options");
    toast("Préparation du fichier Excel…");
    const name = await download("/exports/ocr-template", { teacher_ids: ids, si_columns: opts.saved || [], remember: false });
    toast(`Fichier « ${name} » téléchargé.`, "ok");
  } catch (e) { showError(e); }
}

async function validateSelection() {
  const ids = selectedIds();
  if (!ids) return toast("Sélectionnez d'abord des lignes (Ctrl + clic).", "error");
  const c = h("input", { placeholder: "Commentaire (facultatif)", style: "width:100%" });
  if (!await modal(`Valider ${ids.length} dossier(s)`, h("div", h("p", "Les valeurs actuelles seront figées pour ces dossiers."), c),
    [{ label: "Annuler", value: false }, { label: "Valider", value: true, primary: true }])) return;
  try { await api("/teachers/actions", { method: "POST", body: { action: "valider", ids, comment: c.value } }); toast(`${ids.length} dossier(s) validé(s).`, "ok"); await reloadGrid(); }
  catch (e) { showError(e); }
}

async function reprocessSelection() {
  const ids = selectedIds();
  if (!ids) return toast("Sélectionnez d'abord des lignes (Ctrl + clic).", "error");
  try { await api("/jobs", { method: "POST", body: { scope: "sélection", teacher_ids: ids } }); toast(`${ids.length} dossier(s) envoyés au traitement.`, "ok"); }
  catch (e) { showError(e); }
}


// ---- profil ajouté à la main (3.5, D-095)
async function addTeacher() {
  await profileForm("Ajouter un enseignant", {}, async (body, confirmed) => {
    const r = await api("/teachers", { method: "POST", body: { ...body, confirm_homonym: confirmed } });
    if (r.homonyms) return r.homonyms;
    toast("Profil créé.", "ok");
    location.hash = `#/fiche?id=${r.id}`;
    return null;
  });
}
