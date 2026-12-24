// Page de partage en lecture seule (servie par le serveur de partage, sur le réseau local).
"use strict";
(function () {
  const root = document.getElementById("share");
  const base = location.pathname.replace(/\/+$/, "") + "/api/";
  const COL = { ok: "#63BE7B", ko: "#E06666", av: "#F4B183", bleu: "#5B9BD5", gris: "#A6A6A6", fonce: "#1F4E79" };
  const SERIES = ["#1F4E79", "#5B9BD5", "#63BE7B", "#F4B183", "#E06666", "#8E7CC3", "#A6A6A6", "#FFD966"];
  let charts = [];

  function h(tag, attrs, ...kids) {
    const [name, ...cls] = tag.split(".");
    const el = document.createElement(name);
    if (cls.length) el.className = cls.join(" ");
    if (attrs && (typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs))) { kids.unshift(attrs); attrs = null; }
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (v !== null && v !== undefined && v !== false) el.setAttribute(k, v === true ? "" : v);
    }
    const add = (c) => { if (Array.isArray(c)) c.forEach(add); else if (c !== null && c !== undefined && c !== false) el.append(c instanceof Node ? c : String(c)); };
    add(kids);
    return el;
  }
  const fill = (el, ...kids) => { el.replaceChildren(); kids.flat().forEach((k) => k && el.append(k)); };
  // statut en pastille, comme dans l'application (3.12, D-120)
  const GLYPH = { ok: "✓", ko: "✕", av: "!", absent: "✕", corrige: "✎" };
  const SR = { ok: "conforme", ko: "non conforme", av: "à vérifier", absent: "absent", corrige: "corrigé" };
  const pill = (st, text) => (st && GLYPH[st] ? h("span.pill.p-" + st, h("i", { "aria-hidden": "true" }, GLYPH[st]),
    h("span.sr-only", SR[st] + " : "), h("span.pill-t", text)) : text);
  async function get(path) {
    const r = await fetch(base + path, { credentials: "omit", cache: "no-store" });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || "Lien indisponible.");
    return d;
  }
  const dateFR = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "");

  let info, content;
  async function boot() {
    try { info = await get("info"); } catch (e) { fill(root, h("div.notice.error", h("p", e.message))); return; }
    const f = info.filters || {};
    const per = [f.departement && `département ${f.departement}`, f.pole && `pôle ${f.pole}`,
      f.periode && (f.periode === "courante" ? "actifs de la période en cours" : `période ${f.periode.replace(/^[AS]:/, "").replace(":", " ")}`)].filter(Boolean).join(", ");
    const tabs = h("nav.share-tabs", info.sections.filter((s) => s !== "fiches").map((s) =>
      h("button", { type: "button", "data-s": s, onclick: () => show(s) }, info.labels[s])));
    content = h("div");
    fill(root, h("h1", "Partage en lecture seule"),
      h("p.share-meta", `Destinataire : ${info.recipient}`, per ? ` · Périmètre : ${per}` : "",
        info.expires_at ? ` · Lien valable jusqu'au ${dateFR(info.expires_at)}` : "",
        info.show_cin ? "" : " · CIN masquées", info.show_rib ? "" : " · RIB masqués"), tabs, content);
    show(info.sections[0]);
  }

  async function show(section, arg) {
    charts.forEach((c) => c.destroy()); charts = [];
    root.querySelectorAll(".share-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.s === (section === "fiche" ? "liste" : section)));
    fill(content, h("p.muted", "Chargement…"));
    try {
      if (section === "tableau") await dashboard();
      else if (section === "liste") await list();
      else if (section === "fiche") await fiche(arg);
    } catch (e) { fill(content, h("div.notice.error", h("p", e.message))); }
  }

  async function dashboard() {
    const d = await get("dashboard");
    const groups = {};
    for (const k of Object.values(d.kpis)) (groups[k.group] ||= []).push(h("div.kpi", h("b", String(k.value), k.pct !== undefined ? ` (${k.pct} %)` : ""), h("span", k.label)));
    const c = d.charts;
    const defs = [
      ["Pièces manquantes les plus fréquentes", { type: "bar", data: { labels: c.pieces_manquantes.map((x) => x[0]), datasets: [{ data: c.pieces_manquantes.map((x) => x[1]), backgroundColor: COL.ko }] }, options: { indexAxis: "y", plugins: { legend: { display: false } } } }],
      ["Avancement de la validation", { type: "doughnut", data: { labels: c.validation.map((x) => x[0]), datasets: [{ data: c.validation.map((x) => x[1]), backgroundColor: [COL.ok, COL.av, COL.gris] }] }, options: { plugins: { legend: { position: "right" } } } }],
      ["Secteur d'origine", { type: "doughnut", data: { labels: c.secteur.map((x) => x[0]), datasets: [{ data: c.secteur.map((x) => x[1]), backgroundColor: SERIES }] }, options: { plugins: { legend: { position: "right" } } } }],
      ["Score moyen par département", { type: "bar", data: { labels: c.score_departement.map((x) => x[0]), datasets: [{ data: c.score_departement.map((x) => x[1]), backgroundColor: c.score_departement.map((x) => (x[1] >= 80 ? COL.ok : x[1] >= 50 ? COL.av : COL.ko)) }] }, options: { indexAxis: "y", plugins: { legend: { display: false } }, scales: { x: { min: 0, max: 100 } } } }],
    ];
    const cards = defs.map(([t, cfg]) => { const cv = h("canvas", { role: "img", "aria-label": t }); const card = h("div.card", h("h2", t), h("div.chart-box", cv)); card._cv = cv; card._cfg = cfg; return card; });
    fill(content, Object.entries(groups).map(([g, items]) => h("section.kpi-group", h("h2", g), h("div.kpis", items))), h("div.grid2", cards));
    if (window.Chart) {
      window.Chart.defaults.animation = false;
      cards.forEach((card) => charts.push(new window.Chart(card._cv, { ...card._cfg, options: { responsive: true, maintainAspectRatio: false, ...card._cfg.options } })));
    }
  }

  async function list() {
    const d = await get("list");
    const q = h("input", { type: "search", placeholder: "Rechercher…", "aria-label": "Rechercher" });
    const count = h("span.muted");
    const tbody = h("tbody");
    const canOpen = info.sections.includes("fiches");
    const fmt = (r, k) => { const v = r[k]; if (k === "badges") return (v || []).join(", "); if ((k === "score" || k === "rib_score") && v !== null && v !== "" && v !== undefined) return `${v} %`; return v === null || v === undefined ? "" : String(v); };
    const draw = () => {
      const t = q.value.trim().toLowerCase();
      const rows = d.rows.filter((r) => !t || JSON.stringify(r).toLowerCase().includes(t));
      fill(tbody, rows.map((r) => h("tr" + (r._row ? `.row-${r._row}` : "") + (canOpen ? ".clic" : ""), canOpen ? { tabindex: "0", onclick: () => show("fiche", r.id), onkeydown: (e) => { if (e.key === "Enter") show("fiche", r.id); } } : null,
        d.columns.map((c) => h("td", pill(r._st[c.field], fmt(r, c.field)))))));
      count.textContent = `${rows.length} enseignant(s) sur ${d.rows.length}`;
    };
    q.addEventListener("input", draw);
    fill(content, h("div.toolbar", q, count, canOpen ? h("span.small.muted", "Cliquez sur une ligne pour ouvrir la fiche.") : null),
      h("div.list-wrap", h("table.simple", h("thead", h("tr", d.columns.map((c) => h("th", c.title)))), tbody)),
      h("p.small.muted.legend", "Légende : ", pill("ok", "conforme / certain"), " ", pill("av", "à vérifier"), " ", pill("ko", "non conforme"), " ",
        pill("absent", "absent"), " ", pill("corrige", "corrigé"), " · ", h("span.mark.m-jaune", "score < 80 %"), " ", h("span.mark.m-bleu", "validé puis modifié")));
    draw();
  }

  async function fiche(tid) {
    const d = await get(`teacher/${tid}`);
    const v = d.values;
    const rows = d.fields.map((k) => h("tr", h("th", d.labels[k] || k), h("td", pill(d.status[k], v[k] === null || v[k] === undefined ? "" : String(v[k]) + ((k === "score" || k === "rib_score") && v[k] !== "" ? " %" : "")))));
    const docs = h("div");
    fill(content, h("button", { type: "button", onclick: () => show("liste") }, "← Retour à la liste"),
      h("h1", `${v.nom || ""} ${v.prenom || ""}`),
      h("p.share-meta", [v.departement, v.grade_si, (v.badges || []).join(", ")].filter(Boolean).join(" · ")),
      h("div.grid2", h("div.card", h("h2", "Contrôle des pièces"), h("table.simple", h("tbody", rows))),
        h("div.card", h("h2", "Autorisation et périodes"),
          h("p", h("b", "Autorisation (année en cours) : "), v.aut_verdict || "—"),
          h("p", h("b", "Années d'autorisation (pièces) : "), v.aut_annees || "—"),
          h("p", h("b", "Périodes d'activité : "), v.periodes || "—"),
          h("p", h("b", "Observations : "), v.obs || "—"),
          info.allow_pieces ? h("div", h("h2", "Pièces"), d.documents.length ? d.documents.map((doc) =>
            h("details", { ontoggle: (e) => loadPages(e.target, tid, doc) }, h("summary", `${doc.name} (${doc.pages || "?"} page(s))`))) : h("p.muted", "Aucune pièce."))
            : h("p.small.muted", "Les pièces ne sont pas consultables avec ce lien."))), docs);
  }

  function loadPages(det, tid, doc) {
    if (!det.open || det.dataset.loaded) return;
    det.dataset.loaded = "1";
    for (const n of doc.page_nos && doc.page_nos.length ? doc.page_nos : [1]) det.append(h("img.page-img", { src: `${base}teacher/${tid}/doc/${doc.id}/page/${n}`, alt: `Page ${n}`, loading: "lazy" }));
  }

  boot();
})();
