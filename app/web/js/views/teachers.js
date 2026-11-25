// Onglet Enseignants : grille (défilement virtuel), colonnes au choix, tri, filtres, recherche, couleurs de l'Excel.
import { api, h, clear, toast, showError, modal, getFilters, filterQuery, download, STATUS_ICON, badge, dateFR, put } from "../core.js";

const COLS_KEY = "cd-colonnes";
const DEFAULT_VISIBLE = ["nom", "prenom", "departement", "grade_si", "badges", "grade_check", "contrat", "cin", "rib_score",
  "banque", "score", "obs"];
let table;

export function leave() { if (table) { table.destroy(); table = null; } }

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
  if (st) el.classList.add("st-" + st);
  if (f === "badges") return (v || []).map((b) => badge(b).outerHTML).join("");
  let txt = v === null || v === undefined ? "" : String(v);
  if (f === "score" || f === "rib_score") txt = txt === "" ? "" : `${txt} %`;
  if (f === "traite_le") txt = dateFR(v);
  const span = document.createElement("span");
  if (st && STATUS_ICON[st]) span.append(Object.assign(document.createElement("span"), { className: "ico-st", textContent: STATUS_ICON[st], ariaHidden: "true" }));
  span.append(txt);
  return span;
}

export async function render(main) {
  const cols = await api("/teachers/columns");
  const vis = visibleSet(cols);
  const search = h("input", { type: "search", placeholder: "Rechercher (nom, observation, établissement…)", "aria-label": "Recherche plein texte" });
  const count = h("span.muted");
  const gridEl = h("div#grid");
  put(main, h("h1", "Enseignants"),
    h("div.toolbar", search, h("button", { onclick: () => chooseColumns(cols) }, "Colonnes…"),
      h("button", { onclick: exportSelection }, "Exporter la sélection (format modèle OCR)"),
      h("button", { onclick: reprocessSelection }, "Relancer l'OCR de la sélection"), count),
    h("p.small.muted", "Légende : ✓ vert = conforme / certain · ⚠ orange = à vérifier · ✗ rouge = non conforme ou absent · ",
      "ligne jaune = score < 80 %. Cliquez sur une ligne pour le détail ; Ctrl/Maj + clic pour une sélection multiple."),
    gridEl);
  const data = await api("/teachers?" + filterQuery(getFilters()));
  const height = Math.max(320, window.innerHeight - gridEl.getBoundingClientRect().top - 70);
  table = new window.Tabulator(gridEl, {
    data, height, layout: "fitData", index: "id", selectableRows: true, selectableRowsRangeMode: "click",
    placeholder: "Aucun enseignant : importez d'abord l'extrait SI (onglet Imports).",
    columns: cols.map((c) => ({
      title: c.title + (c.sensitive ? " 🔒" : ""), field: c.field, visible: vis.has(c.field), headerFilter: c.field === "badges" ? false : "input",
      headerFilterPlaceholder: "filtrer…", formatter: fmtCell, maxWidth: c.field === "obs" ? 520 : 340,
      sorter: ["score", "rib_score", "n_files"].includes(c.field) ? "number" : "string", tooltip: true,
      headerFilterFunc: c.field === "badges" ? undefined : "like",
    })),
    rowFormatter: (row) => { row.getElement().classList.toggle("row-jaune", row.getData()._row === "jaune"); },
    initialSort: [{ column: "nom", dir: "asc" }],
  });
  const upd = () => { count.textContent = `${table.getDataCount("active")} enseignant(s) affiché(s) sur ${data.length}`; };
  table.on("dataFiltered", upd); table.on("tableBuilt", upd);
  table.on("rowDblClick", (_e, row) => openDetail(row.getData().id));
  table.on("rowClick", (e, row) => { if (!e.ctrlKey && !e.shiftKey && !e.metaKey) openDetail(row.getData().id); });
  let t;
  search.addEventListener("input", () => {
    clearTimeout(t);
    t = setTimeout(() => {
      const q = search.value.trim().toLowerCase();
      if (!q) return table.clearFilter();
      table.setFilter((d) => JSON.stringify(d).toLowerCase().includes(q));
    }, 200);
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

async function reprocessSelection() {
  const ids = selectedIds();
  if (!ids) return toast("Sélectionnez d'abord des lignes (Ctrl + clic).", "error");
  try { await api("/jobs", { method: "POST", body: { scope: "sélection", teacher_ids: ids } }); toast(`${ids.length} dossier(s) envoyés au traitement.`, "ok"); }
  catch (e) { showError(e); }
}

// ---- détail (la fiche complète avec visionneuse arrive en phase 2)
async function openDetail(id) {
  let d;
  try { d = await api(`/teachers/${id}`); } catch (e) { return showError(e); }
  document.querySelector(".drawer")?.remove();
  const t = d.teacher;
  const kv = (obj, labels, status) => h("dl.kv", Object.entries(obj).flatMap(([k, v]) => {
    const st = status ? status[k] : null;
    return [h("dt", labels ? (labels[k] || k) : k), h("dd" + (st ? ".st-" + st : ""), st && STATUS_ICON[st] ? STATUS_ICON[st] + " " : "",
      v === "" || v === null ? "—" : String(v) + (["score", "rib_score"].includes(k) ? " %" : ""))];
  }));
  const close = () => drawer.remove();
  const drawer = h("aside.drawer", { role: "dialog", "aria-label": `Détail ${t.nom} ${t.prenom}` },
    h("header", h("h2", `${t.nom} ${t.prenom}`), h("button", { onclick: close }, "Fermer")),
    h("div.body",
      h("p", t.departement || "", t.status === "sorti" ? " – sorti" : "", d.computed_at ? h("span.muted", ` · traité le ${dateFR(d.computed_at)}`) : h("span.muted", " · pas encore traité")),
      h("h3", "Observations du moteur"),
      d.notes.length ? h("ul", d.notes.map((n) => h("li", n))) : h("p.muted", "Aucune."),
      h("h3", "Valeurs lues dans les pièces"), kv(d.values, d.labels, d.status),
      h("h3", `Autorisation ${d.autorisations.annee_courante}`),
      d.autorisations.verdict ? h("p" + (d.autorisations.etat ? ".st-" + d.autorisations.etat : ""), { style: "padding:.3rem .5rem" },
        (STATUS_ICON[d.autorisations.etat] || "") + " " + d.autorisations.verdict) : h("p.muted", "Dossier pas encore traité."),
      d.autorisations.historique.length ? h("table.simple.small", h("thead", h("tr", ["Année", "Date", "Heures", "Pièce"].map((x) => h("th", x)))),
        h("tbody", d.autorisations.historique.map((a) => h("tr", h("td", (a.annee || "illisible") + (a.annee_source === "à vérifier" ? " (déduite, à vérifier)" : "")),
          h("td", a.date ? dateFR(a.date) : ""), h("td", a.encadrement ? "encadrement" : (a.total_h ? `${a.total_h} h` : "")), h("td", `${a.file} p.${a.page}`))))) : null,
      h("h3", "Périodes d'activité (listes)"),
      d.activite.length ? h("ul.small", d.activite.map((a) => h("li", `${a.annee} ${a.semestre || "(année)"}`, a.pole ? ` – ${a.pole}` : "",
        a.active ? "" : " (retiré par une liste plus récente)"))) : h("p.muted", "Aucune liste ne le mentionne."),
      h("h3", `Fichiers rattachés (${d.documents.length})`),
      d.documents.length ? h("ul.small", d.documents.map((f) => h("li", f.rel_path))) : h("p.muted", "Aucun."),
      d.possible.length ? h("div.notice.warn.small", "Fichiers possibles (nom sans prénom) : " + d.possible.join(", ")) : null,
      h("h3", "Données SI"), kv(d.si),
      d.changes.length ? [h("h3", "Historique SI"), h("ul.small", d.changes.map((c) => h("li", `${dateFR(c.committed_at)} – ${c.kind}`,
        c.field ? ` : ${c.field} (${c.old_value || "vide"} → ${c.new_value || "vide"})` : "")))] : null));
  drawer.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  document.body.append(drawer);
  drawer.querySelector("button").focus();
}
