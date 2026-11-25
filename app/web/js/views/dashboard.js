// Tableau de bord : indicateurs cliquables (→ grille filtrée), graphiques, priorités, export PDF.
import { api, h, put, toast, showError, getFilters, filterQuery, modal } from "../core.js";

let charts = [];
export function leave() { charts.forEach((c) => c.destroy()); charts = []; }

// palette proche de l'Excel (statuts) + couleurs neutres
const COL = { ok: "#63BE7B", ko: "#E06666", av: "#F4B183", bleu: "#5B9BD5", gris: "#A6A6A6", fonce: "#1F4E79" };
const SERIES = ["#1F4E79", "#5B9BD5", "#63BE7B", "#F4B183", "#E06666", "#8E7CC3", "#A6A6A6", "#FFD966"];

export function filterLabel(f = getFilters()) {
  const parts = [];
  if (f.departement) parts.push(`Département : ${f.departement}`);
  if (f.pole) parts.push(`Pôle : ${f.pole}`);
  if (f.periode) parts.push(`Période : ${f.periode === "courante" ? "en cours" : f.periode.replace(/^[AS]:/, "").replace(":", " – ")}`);
  if (f.status && f.status !== "actif") parts.push(f.status === "sorti" ? "Sortis du SI" : "Présents et sortis");
  if (f.segment && f.segment !== "vacataires") parts.push(f.segment === "permanents" ? "Permanents" : "Vacataires et permanents");
  return parts.join(" · ");
}

function kpiCard(key, k) {
  return h("button.kpi.clic", { type: "button", title: "Voir la liste de ces enseignants", "data-kpi": key,
    onclick: () => { location.hash = `#/enseignants?kpi=${key}`; } },
  h("b", String(k.value), k.pct !== undefined ? h("small", ` (${k.pct} %)`) : null), h("span", k.label));
}

function chartCard(title, cfg, note) {
  const canvas = h("canvas", { role: "img", "aria-label": title });
  const card = h("div.card.chart-card", h("h2", title), h("div.chart-box", canvas), note ? h("p.small.muted", note) : null);
  card._cfg = cfg; card._canvas = canvas; card._title = title;
  return card;
}

export async function render(main) {
  const f = getFilters();
  const d = await api("/dashboard?" + filterQuery(f));
  const lbl = filterLabel(f);
  const groups = {};
  for (const [key, k] of Object.entries(d.kpis)) (groups[k.group] ||= []).push(kpiCard(key, k));
  const hasData = d.total > 0;
  const cards = [];
  const c = d.charts;
  if (hasData) {
    cards.push(chartCard("Pièces manquantes les plus fréquentes", {
      type: "bar", data: { labels: c.pieces_manquantes.map((x) => x[0]), datasets: [{ label: "Dossiers", data: c.pieces_manquantes.map((x) => x[1]), backgroundColor: COL.ko }] },
      options: { indexAxis: "y", plugins: { legend: { display: false } }, scales: { x: { ticks: { precision: 0 } } } },
    }, c.pieces_manquantes.length ? null : "Aucune pièce manquante parmi les dossiers traités."));
    cards.push(chartCard("Avancement de la validation", {
      type: "doughnut", data: { labels: c.validation.map((x) => x[0]), datasets: [{ data: c.validation.map((x) => x[1]), backgroundColor: [COL.ok, COL.av, COL.gris] }] },
      options: { plugins: { legend: { position: "right" } } },
    }));
    cards.push(chartCard("Secteur d'origine (dossiers traités)", {
      type: "doughnut", data: { labels: c.secteur.map((x) => x[0]), datasets: [{ data: c.secteur.map((x) => x[1]), backgroundColor: SERIES }] },
      options: { plugins: { legend: { position: "right" } } },
    }));
    cards.push(chartCard("Score de fiabilité moyen par département", {
      type: "bar", data: { labels: c.score_departement.map((x) => x[0]), datasets: [{ label: "Score moyen (%)", data: c.score_departement.map((x) => x[1]),
        backgroundColor: c.score_departement.map((x) => (x[1] >= 80 ? COL.ok : x[1] >= 50 ? COL.av : COL.ko)) }] },
      options: { indexAxis: "y", plugins: { legend: { display: false } }, scales: { x: { min: 0, max: 100 } } },
    }, "Vert : 80 % et plus · orange : 50 à 79 % · rouge : moins de 50 %. 20 départements au plus."));
  }
  const ev = c.evolution;
  cards.push(chartCard("Évolution import après import (vacataires présents, sans filtre)", {
    type: "line", data: { labels: ev.map((e) => `${e.at.slice(8, 10)}/${e.at.slice(5, 7)} ${e.event === "Import SI" ? "(import)" : "(OCR)"}`),
      datasets: [
        { label: "Enseignants", data: ev.map((e) => e.actifs), borderColor: COL.fonce, backgroundColor: COL.fonce, yAxisID: "y" },
        { label: "Nouveaux", data: ev.map((e) => e.nouveaux), borderColor: COL.bleu, backgroundColor: COL.bleu, yAxisID: "y" },
        { label: "Sortis", data: ev.map((e) => e.sortis), borderColor: COL.ko, backgroundColor: COL.ko, yAxisID: "y" },
        { label: "Dossiers complets (%)", data: ev.map((e) => e.complets_pct), borderColor: COL.ok, backgroundColor: COL.ok, borderDash: [6, 4], yAxisID: "y2" }] },
    options: { scales: { y: { beginAtZero: true, ticks: { precision: 0 } }, y2: { position: "right", min: 0, max: 100, grid: { drawOnChartArea: false } } } },
  }, ev.length ? "Un point est ajouté à chaque import SI validé et à chaque fin de lecture OCR." : "La courbe apparaîtra après le prochain import SI ou la prochaine lecture OCR."));

  const prioBody = d.priorites.length ? h("table.simple",
    h("thead", h("tr", h("th", "Enseignant"), h("th", "Département"), h("th", "Raisons"))),
    h("tbody", d.priorites.map((p) => h("tr.clic", { tabindex: "0", onclick: () => { location.hash = `#/fiche?id=${p.id}`; },
      onkeydown: (e) => { if (e.key === "Enter") location.hash = `#/fiche?id=${p.id}`; } },
    h("td", `${p.nom || ""} ${p.prenom || ""}`), h("td", p.departement || ""), h("td", p.raisons.join(" · "))))))
    : h("p.muted", "Aucun dossier ne correspond aux critères de priorité.");

  put(main, h("div.toolbar", h("h1", "Tableau de bord"), h("span.spacer"),
    h("button", { onclick: () => exportPdf(cards, lbl) }, "Exporter en PDF")),
  h("p.small.muted", lbl ? `Filtre appliqué : ${lbl}. ` : "Tous les vacataires présents dans le SI. ",
    "Cliquez sur un indicateur pour ouvrir la liste exacte des enseignants comptés."),
  !hasData ? h("div.notice", h("p", "Aucun enseignant pour ce filtre : importez l'extrait SI (onglet Imports) ou changez le filtre.")) : null,
  ...Object.entries(groups).map(([g, items]) => h("section.kpi-group", h("h2", g), h("div.kpis", items))),
  h("div.grid2", cards),
  h("div.card", h("h2", `Priorités (${d.n_priorites})`, h("span.spacer"),
    h("button", { onclick: () => editCriteria(d.criteres) }, "Critères…")),
  h("p.small.muted", "Dossiers qui remplissent le plus de critères en premier (50 au plus). Critères : ",
    d.criteres.filter((x) => x.on).map((x) => x.label).join(", ") || "aucun", "."), prioBody));
  if (!window.Chart) return toast("Les graphiques n'ont pas pu être chargés.", "error");
  window.Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  window.Chart.defaults.animation = false;
  for (const card of cards) {
    charts.push(new window.Chart(card._canvas, { ...card._cfg, options: { responsive: true, maintainAspectRatio: false, ...card._cfg.options } }));
  }
}

export async function editCriteria(criteres) {
  const boxes = criteres.map((c) => h("label", h("input", { type: "checkbox", value: c.key, checked: c.on }), " ", c.label));
  const ok = await modal("Critères de priorité", h("div", h("p.small.muted", "Un dossier apparaît dans les priorités s'il remplit au moins un critère coché."),
    h("div.colchooser", boxes)), [{ label: "Annuler" }, { label: "Enregistrer", primary: true, value: true }]);
  if (!ok) return;
  try {
    await api("/dashboard/criteria", { method: "PUT", body: { criteria: boxes.map((b) => b.querySelector("input")).filter((i) => i.checked).map((i) => i.value) } });
    toast("Critères enregistrés.", "ok");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  } catch (e) { showError(e); }
}

async function exportPdf(cards, lbl) {
  try {
    toast("Préparation du PDF…");
    const imgs = cards.filter((c) => c._canvas.width > 0).map((c) => {
      // fond blanc (le canevas est transparent)
      const cv = document.createElement("canvas");
      cv.width = c._canvas.width; cv.height = c._canvas.height;
      const ctx = cv.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, cv.width, cv.height); ctx.drawImage(c._canvas, 0, 0);
      return { title: c._title, png: cv.toDataURL("image/png") };
    });
    const r = await api("/dashboard/pdf", { method: "POST", raw: true, body: { filters: getFilters(), filter_label: lbl, charts: imgs } });
    const blob = await r.blob();
    const cd = r.headers.get("content-disposition") || "";
    const m = cd.match(/filename="?([^";]+)"?/i);
    const a = h("a", { href: URL.createObjectURL(blob), download: m ? m[1] : "Tableau_de_bord.pdf" });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    toast("PDF téléchargé.", "ok");
  } catch (e) { showError(e); }
}
