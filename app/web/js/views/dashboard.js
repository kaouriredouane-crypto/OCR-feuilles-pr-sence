// Tableau de bord (3.3, D-088) — conception inspirée des standards de reporting des cabinets (IBCS / ISO 24896) :
// message en tête (« Messages clés »), indicateurs phares avec écart et tendance, graphiques étiquetés sans axes inutiles,
// une couleur d'accent, la couleur réservée au sens (bon / à surveiller / problème), matrice des départements.
import { api, h, put, toast, showError, getFilters, setFilters, filterQuery, modal } from "../core.js";
import { markShared, springCount, showDelta } from "../motion.js";

let charts = [];
export function leave() { charts.forEach((c) => c.destroy()); charts = []; }

const css = (v, d) => (getComputedStyle(document.documentElement).getPropertyValue(v).trim() || d);
const TONE = { ok: "#2e7d4f", warn: "#c27c0e", ko: "#c0392b", info: "#3a5a7a" };
const fmtPct = (v) => (v === null || v === undefined ? "–" : `${v} %`);
// teinte claire d'une couleur (mélange avec le blanc) : les graphiques (canevas) n'interprètent pas color-mix()
function tint(hex, keep) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex).trim());
  if (!m) return hex;
  const n = parseInt(m[1], 16), k = keep / 100;
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => Math.round(v * k + 255 * (1 - k)));
  return `rgb(${c.join(",")})`;
}

export function filterLabel(f = getFilters()) {
  const parts = [];
  if (f.departement) parts.push(`Département : ${f.departement}`);
  if (f.pole) parts.push(`Pôle : ${f.pole}`);
  if (f.periode) parts.push(`Période : ${f.periode === "courante" ? "en cours" : f.periode.replace(/^[AS]:/, "").replace(":", " – ")}`);
  if (f.status && f.status !== "actif") parts.push(f.status === "sorti" ? "Sortis (anciens imports)" : "Actifs et sortis");
  if (f.segment && f.segment !== "vacataires") parts.push(f.segment === "permanents" ? "Permanents" : "Vacataires et permanents");
  return parts.join(" · ");
}
const frDate = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "");

// étiquettes de valeurs posées sur les graphiques (IBCS : intégrer les étiquettes plutôt que des axes)
const labelsPlugin = {
  id: "cdLabels",
  afterDatasetsDraw(chart, _a, opts) {
    if (!opts || !opts.display) return;
    const { ctx } = chart;
    const horizontal = chart.options.indexAxis === "y";
    ctx.save();
    ctx.font = `600 11.5px ${css("--font", "Segoe UI, system-ui, sans-serif")}`;
    chart.data.datasets.forEach((ds, di) => {
      const meta = chart.getDatasetMeta(di);
      if (meta.hidden || (opts.datasets && !opts.datasets.includes(di))) return;
      const type = ds.type || chart.config.type;
      meta.data.forEach((el, i) => {
        const v = ds.data[i];
        if (v === null || v === undefined) return;
        const txt = opts.fmt ? opts.fmt(v, i, ds, di) : String(v);
        if (!txt) return;
        if (type === "line") {
          if (i !== meta.data.length - 1) return;               // valeur finale seulement
          ctx.fillStyle = ds.borderColor; ctx.textAlign = "left"; ctx.textBaseline = "middle";
          ctx.fillText(txt, el.x + 6, el.y); return;
        }
        if (opts.stacked) {                                       // segments empilés : valeur au centre si la place suffit
          const w = horizontal ? Math.abs(el.x - el.base) : Math.abs(el.y - el.base);
          if (w < 30) return;
          ctx.fillStyle = typeof opts.inside === "function" ? opts.inside(di) : (opts.inside || "#fff"); ctx.textAlign = "center"; ctx.textBaseline = "middle";
          ctx.fillText(txt, horizontal ? (el.x + el.base) / 2 : el.x, horizontal ? el.y : (el.y + el.base) / 2); return;
        }
        ctx.fillStyle = opts.color || css("--text", "#172130");
        if (horizontal) { ctx.textAlign = "left"; ctx.textBaseline = "middle"; ctx.fillText(txt, (opts.atEnd ? chart.chartArea.right : el.x) + 6, el.y); }
        else { ctx.textAlign = "center"; ctx.textBaseline = "bottom"; ctx.fillText(txt, el.x, el.y - 4); }
      });
    });
    ctx.restore();
  },
};

function sparkline(values, color) {
  if (!values || values.length < 2) return null;
  const w = 96, hgt = 28, min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
  const pts = values.map((v, i) => [Math.round((i / (values.length - 1)) * (w - 6)) + 3, Math.round(hgt - 4 - ((v - min) / span) * (hgt - 8))]);
  const [lx, ly] = pts[pts.length - 1];
  // SVG créé par l'analyseur HTML (espace de noms implicite) : aucune URL dans le code de l'interface
  const t = document.createElement("template");
  t.innerHTML = `<svg class="spark" aria-hidden="true" viewBox="0 0 ${w} ${hgt}"><polyline fill="none" stroke-width="2" ` +
    `stroke-linecap="round" stroke-linejoin="round" points="${pts.map((p) => p.join(",")).join(" ")}"></polyline>` +
    `<circle cx="${lx}" cy="${ly}" r="3"></circle></svg>`;
  const svg = t.content.firstElementChild;
  svg.querySelector("polyline").setAttribute("stroke", color);
  svg.querySelector("circle").setAttribute("fill", color);
  return svg;
}

function heroCard(x) {
  const better = x.delta === null || x.delta === 0 ? null : (x.delta > 0) === (x.good === "up");
  const delta = x.delta === null ? h("span.delta.none", "première mesure") : x.delta === 0 ? h("span.delta.flat", "= stable")
    : h("span.delta." + (better ? "good" : "bad"), `${x.delta > 0 ? "▲" : "▼"} ${x.delta > 0 ? "+" : "−"}${Math.abs(x.delta)}${x.unit ? " pts" : ""}`);
  const pct = x.unit ? Math.max(0, Math.min(100, x.value)) : null;
  // S1 (3.7) : le chiffre monte avec un léger ressort, puis l'écart avec le calcul précédent apparaît
  const num = h("span.hk-num", "0");
  requestAnimationFrame(() => requestAnimationFrame(() => showDelta(delta, springCount(num, x.value))));
  return h("button.hero-kpi", { type: "button", "data-hero": x.kpi, title: "Voir la liste de ces enseignants",
    onclick: () => { location.hash = `#/enseignants?kpi=${x.kpi === "non_traites" ? "non_traites" : x.kpi}`; } },
  h("span.hk-label", x.label),
  h("span.hk-row", h("span.hk-value", num, x.unit ? h("span.hk-unit", " %") : null), sparkline(x.trend, css("--primary", "#1f4e79"))),
  h("span.hk-sub", x.den !== null ? `${x.num} sur ${x.den}` : x.hint),
  pct !== null ? h("span.hk-bar", h("i", { style: `width:${pct}%` })) : null,
  h("span.hk-foot", delta, x.delta_ref && x.delta !== null ? h("span.muted", { title: `par rapport au calcul du ${x.delta_ref}` }, `vs ${String(x.delta_ref).slice(0, 5)}`) : null));
}

function chartCard(title, subtitle, cfg, opts = {}) {
  const canvas = h("canvas", { role: "img", "aria-label": title });
  const card = h("div.card.chart-card" + (opts.wide ? ".wide" : ""), h("h2", title), subtitle ? h("p.chart-sub", subtitle) : null,
    h("div.chart-box", { style: opts.height ? `height:${opts.height}px` : null }, canvas), opts.note ? h("p.chart-note", opts.note) : null);
  card._cfg = cfg; card._canvas = canvas; card._title = title;
  return card;
}

function kpiCard(key, k) {
  return h("button.kpi.clic", { type: "button", title: "Voir la liste de ces enseignants", "data-kpi": key,
    onclick: () => { location.hash = `#/enseignants?kpi=${key}`; } },
  h("b", String(k.value), k.pct !== undefined ? h("small", ` (${k.pct} %)`) : null), h("span", k.label));
}

function heat(v) {                                   // fond proportionnel à la valeur (une seule teinte, texte lisible)
  const p = Math.max(6, Math.min(88, Math.round((v || 0) * 0.85)));
  return { style: `background:color-mix(in srgb, var(--primary) ${p}%, var(--surface));color:${p > 50 ? "#fff" : "var(--text)"}` };
}

export async function render(main, ctx = {}) {
  const f = getFilters();
  const d = await api("/dashboard?" + filterQuery(f));
  const lbl = filterLabel(f);
  const dark = document.documentElement.dataset.theme === "sombre";
  const NAVY = css("--primary", "#1f4e79"), GRAY = dark ? "#5d6b7c" : "#b9c3cf", LIGHT = dark ? "#2b333d" : "#e3e8ef";
  const c = d.charts, hasData = d.total > 0;
  const fr = d.fraicheur || {};
  const meta = [lbl || "Tous les vacataires présents dans le SI", fr.import_si ? `extrait SI du ${frDate(fr.import_si)}` : null,
    fr.ocr ? `lecture OCR du ${frDate(fr.ocr)}` : null].filter(Boolean).join(" · ");
  const cards = [];
  const thr = (v) => (v >= 80 ? NAVY : v >= 50 ? TONE.warn : TONE.ko);
  if (hasData) {
    cards.push(chartCard("Entonnoir de traitement", "Nombre de dossiers à chaque étape (part de l'effectif)", {
      type: "bar", data: { labels: c.funnel.map((x) => x[0]), datasets: [{ data: c.funnel.map((x) => x[1]),
        backgroundColor: c.funnel.map((_x, i) => (i === 4 ? NAVY : tint(NAVY, 88 - i * 13))), borderRadius: 4, barPercentage: .72 }] },
      options: { indexAxis: "y", layout: { padding: { right: 70 } }, scales: { x: { display: false, beginAtZero: true }, y: { grid: { display: false }, border: { display: false } } },
        plugins: { cdLabels: { display: true, fmt: (v) => `${v} (${d.total ? Math.round((100 * v) / d.total) : 0} %)` } } },
    }, { height: 250 }));
    cards.push(chartCard("Conformité par domaine", "Part des dossiers lus par l'OCR – vert foncé ≥ 80 %, orange 50 à 79 %, rouge < 50 %", {
      type: "bar", data: { labels: c.conformite.map((x) => x[0]), datasets: [{ data: c.conformite.map((x) => x[1]),
        backgroundColor: c.conformite.map((x) => thr(x[1])), borderRadius: 4, barPercentage: .62, grouped: false, order: 1 },
        { data: c.conformite.map(() => 100), backgroundColor: LIGHT, borderRadius: 4, barPercentage: .62, grouped: false, order: 2 }] },
      options: { indexAxis: "y", layout: { padding: { right: 86 } }, scales: { x: { display: false, min: 0, max: 100 }, y: { grid: { display: false }, border: { display: false } } },
        plugins: { cdLabels: { display: true, atEnd: true, datasets: [0], fmt: (v, i) => `${v} %  (${c.conformite[i][2]}/${c.conformite[i][3]})` } } },
    }, { height: 250 }));
    cards.push(chartCard("Pièces manquantes – analyse de Pareto", "Nombre de dossiers par pièce manquante et part cumulée", {
      type: "bar", data: { labels: c.pareto.map((x) => x[0]), datasets: [
        { data: c.pareto.map((x) => x[1]), backgroundColor: NAVY, borderRadius: 4, barPercentage: .66, order: 2 },
        { type: "line", data: c.pareto.map((x) => x[2]), borderColor: TONE.warn, backgroundColor: TONE.warn, yAxisID: "y2", pointRadius: 3, borderWidth: 2, order: 1 }] },
      options: { layout: { padding: { top: 18, right: 34 } }, scales: { y: { display: false, beginAtZero: true }, y2: { display: false, min: 0, max: 110 },
        x: { grid: { display: false }, border: { display: false }, ticks: { maxRotation: 30, autoSkip: false } } },
      plugins: { cdLabels: { display: true, fmt: (v, _i, _ds, di) => (di === 1 ? `${v} %` : String(v)) } } },
    }, { note: c.pareto.length ? null : "Aucune pièce manquante parmi les dossiers lus.", height: 250 }));
    const fb = (d.fiabilite || { champs: [] }).champs.filter((x) => x.pct !== null);
    cards.push(chartCard("Lecture correcte par champ", "Dossiers validés : la valeur lue par l'OCR était-elle la bonne ? "
      + "(non comptés : champs non lus, puis saisis à la main)", {
      type: "bar", data: { labels: fb.map((x) => x.label), datasets: [{ data: fb.map((x) => x.pct),
        backgroundColor: fb.map((x) => thr(x.pct)), borderRadius: 4, barPercentage: .62, grouped: false, order: 1 },
        { data: fb.map(() => 100), backgroundColor: LIGHT, borderRadius: 4, barPercentage: .62, grouped: false, order: 2 }] },
      options: { indexAxis: "y", layout: { padding: { right: 200 } }, scales: { x: { display: false, min: 0, max: 100 }, y: { grid: { display: false }, border: { display: false } } },
        plugins: { cdLabels: { display: true, atEnd: true, datasets: [0],
          fmt: (v, i) => `${v} %  (${fb[i].juste}/${fb[i].n})` + (fb[i].non_lu_pct ? ` · non lu ${fb[i].non_lu_pct} %` : "") } } },
    }, { wide: true, height: Math.max(120, 34 * fb.length + 30),
      note: fb.length ? null : `Mesure disponible quand au moins ${(d.fiabilite || {}).min || 10} dossiers validés ont une valeur lue pour un champ `
        + `(dossiers validés pour ce filtre : ${(d.fiabilite || {}).dossiers || 0}).` }));
    cards.push(chartCard("Fiabilité de la lecture", "Répartition des dossiers lus selon le score de fiabilité", {
      type: "bar", data: { labels: c.scores.map((x) => x[0]), datasets: [{ data: c.scores.map((x) => x[1]),
        backgroundColor: [TONE.ko, TONE.warn, tint(NAVY, 55), NAVY], borderRadius: 4, barPercentage: .6 }] },
      options: { layout: { padding: { top: 18 } }, scales: { y: { display: false, beginAtZero: true }, x: { grid: { display: false }, border: { display: false } } },
        plugins: { cdLabels: { display: true } } },
    }, { height: 250 }));
  }
  const ev = c.evolution || [];
  const evo = chartCard("Évolution import après import", "Vacataires présents dans le SI, sans filtre – un point par import SI ou fin de lecture", {
    type: "line", data: { labels: ev.map((e) => `${e.at.slice(8, 10)}/${e.at.slice(5, 7)}`),
      datasets: [
        { label: "Prêts pour paiement", data: ev.map((e) => e.prets_pct), borderColor: NAVY, backgroundColor: NAVY, borderWidth: 3, pointRadius: 2, spanGaps: true },
        { label: "Dossiers complets", data: ev.map((e) => e.complets_pct), borderColor: GRAY, backgroundColor: GRAY, borderWidth: 2, pointRadius: 2 },
        { label: "Dossiers validés", data: ev.map((e) => e.valides_pct), borderColor: TONE.ok, backgroundColor: TONE.ok, borderWidth: 2, pointRadius: 2, borderDash: [5, 4] }] },
    options: { layout: { padding: { right: 48, top: 8 } }, scales: { y: { min: 0, max: 100, ticks: { callback: (v) => `${v} %`, maxTicksLimit: 5 }, border: { display: false } },
      x: { grid: { display: false }, border: { display: false } } },
    plugins: { legend: { display: true, position: "bottom", labels: { boxWidth: 12, boxHeight: 3, usePointStyle: false } }, cdLabels: { display: true, fmt: (v) => `${v} %` } } },
  }, { note: ev.length ? null : "La courbe apparaîtra après le prochain import SI ou la prochaine lecture OCR.", height: 250 });
  cards.push(evo);
  const stack = (title, sub, items, colors) => chartCard(title, sub, {
    type: "bar", data: { labels: [""], datasets: items.map(([l, v], i) => ({ label: l, data: [v], backgroundColor: colors[i], barPercentage: 1, categoryPercentage: 1 })) },
    options: { indexAxis: "y", scales: { x: { stacked: true, display: false }, y: { stacked: true, display: false } },
      plugins: { legend: { display: true, position: "bottom", labels: { boxWidth: 12, boxHeight: 12 } },
        cdLabels: { display: true, stacked: true, inside: (di) => (di === 0 || dark ? "#fff" : "#172130"), fmt: (v) => (v ? String(v) : "") } } },
  }, { height: 92 });
  if (hasData) {
    cards.push(stack("Avancement de la validation", "Dossiers par statut", c.validation, [NAVY, GRAY, LIGHT]));
    cards.push(stack("Secteur d'origine", "Dossiers lus par l'OCR", c.secteur, [NAVY, tint(NAVY, 45), LIGHT, GRAY]));
  }
  // matrice des départements
  const mat = d.departements || [];
  const matrix = mat.length > 1 ? h("div.card.wide", h("h2", "Matrice des départements"),
    h("p.chart-sub", "Taux par département (couleur proportionnelle) – cliquez une ligne pour filtrer le tableau de bord sur ce département"),
    h("div.scroll.heat-scroll", h("table.simple.heatmap", h("thead", h("tr", ["Département", "Effectif", "Lus OCR", "Complets", "Contrats valides", "RIB certains", "Validés", "Prêts paiement", "Anomalies bloquantes"].map((t) => h("th", t)))),
      h("tbody", mat.slice(0, 40).map((m) => h("tr.clic", { tabindex: "0", title: `Filtrer sur « ${m.departement} »`,
        onclick: () => filterDept(m.departement, ctx), onkeydown: (e) => { if (e.key === "Enter") filterDept(m.departement, ctx); } },
      h("td", m.departement), h("td.num", String(m.effectif)),
      ...["traites", "complets", "contrats", "rib", "valides", "prets"].map((k) => h("td.num.heat", heat(m[k]), fmtPct(m[k]))),
      h("td.num" + (m.bloquants ? ".bad" : ""), String(m.bloquants)))))))) : null;
  // indicateurs détaillés (tous cliquables)
  const groups = {};
  for (const [key, k] of Object.entries(d.kpis)) (groups[k.group] ||= []).push(kpiCard(key, k));
  const prioBody = d.priorites.length ? h("table.simple",
    h("thead", h("tr", h("th", "Enseignant"), h("th", "Département"), h("th", "Raisons"))),
    h("tbody", d.priorites.map((p) => h("tr.clic", { tabindex: "0", onclick: (e) => { markShared(e.currentTarget.querySelector("td")); location.hash = `#/fiche?id=${p.id}`; },
      onkeydown: (e) => { if (e.key === "Enter") location.hash = `#/fiche?id=${p.id}`; } },
    h("td", `${p.nom || ""} ${p.prenom || ""}`), h("td", p.departement || ""), h("td", p.raisons.join(" · "))))))
    : h("p.muted", "Aucun dossier ne correspond aux critères de priorité.");
  const byTitle = (t) => cards.find((x) => x._title === t);
  put(main,
    h("div.dash-head", h("div", h("h1", "Tableau de bord"), h("p.dash-meta", meta)), h("span.spacer"),
      h("button", { onclick: () => editCriteria(d.criteres) }, "Critères de priorité…"),
      h("button.primary", { onclick: () => exportPdf(cards, lbl) }, "Exporter en PDF")),
    !hasData ? h("div.notice", h("p", "Aucun enseignant pour ce filtre : importez l'extrait SI (onglet Imports) ou changez le filtre.")) : null,
    hasData ? h("section.card.insights", h("h2", "Messages clés"), h("ul", d.insights.map((it) => h("li", h("span.tone", { style: `background:${TONE[it.tone] || TONE.info}` }), it.text)))) : null,
    hasData ? h("div.hero-grid", d.hero.map(heroCard)) : null,
    hasData ? h("div.dash-grid", byTitle("Entonnoir de traitement"), byTitle("Conformité par domaine")) : null,
    hasData ? h("div.dash-grid", byTitle("Pièces manquantes – analyse de Pareto"), byTitle("Fiabilité de la lecture")) : null,
    hasData ? byTitle("Lecture correcte par champ") : null,
    matrix,
    h("div.dash-grid", evo, hasData ? h("div.stack-col", byTitle("Avancement de la validation"), byTitle("Secteur d'origine")) : null),
    h("details.card.kpi-details", { open: true }, h("summary", h("b", "Indicateurs détaillés"), h("span.muted.small", " — cliquez un indicateur pour ouvrir la liste exacte des enseignants comptés")),
      Object.entries(groups).map(([g, items]) => h("section.kpi-group", h("h2", g), h("div.kpis", items)))),
    h("div.card", h("h2", `Priorités (${d.n_priorites})`, h("span.spacer"),
      h("button", { onclick: () => editCriteria(d.criteres) }, "Critères…")),
    h("p.small.muted", "Dossiers qui remplissent le plus de critères en premier (50 au plus). Critères : ",
      d.criteres.filter((x) => x.on).map((x) => x.label).join(", ") || "aucun", "."), prioBody));
  if (!window.Chart) return toast("Les graphiques n'ont pas pu être chargés.", "error");
  const Ch = window.Chart;
  Ch.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Ch.defaults.font.size = 12;
  Ch.defaults.color = css("--muted", "#566273");
  Ch.defaults.animation = false;
  Ch.defaults.plugins.legend.display = false;
  Ch.defaults.plugins.tooltip.backgroundColor = "#1d2939";
  Ch.defaults.plugins.tooltip.padding = 8;
  Ch.defaults.plugins.tooltip.cornerRadius = 8;
  Ch.defaults.scale.grid.color = "rgba(120,135,155,.15)";
  for (const card of cards) {
    if (!card.isConnected) continue;
    charts.push(new Ch(card._canvas, { ...card._cfg, plugins: [labelsPlugin], options: { responsive: true, maintainAspectRatio: false, ...card._cfg.options } }));
  }
}

function filterDept(dep, ctx) {
  setFilters({ ...getFilters(), departement: dep === "(sans département)" ? "" : dep });
  if (ctx.refreshFilters) ctx.refreshFilters();
  window.dispatchEvent(new HashChangeEvent("hashchange"));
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
    const imgs = cards.filter((c) => c.isConnected && c._canvas.width > 0).map((c) => {
      const cv = document.createElement("canvas");                 // fond blanc (le canevas est transparent)
      cv.width = c._canvas.width; cv.height = c._canvas.height;
      const ctx = cv.getContext("2d"); ctx.fillStyle = document.documentElement.dataset.theme === "sombre" ? css("--surface", "#1c2128") : "#fff"; ctx.fillRect(0, 0, cv.width, cv.height); ctx.drawImage(c._canvas, 0, 0);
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
