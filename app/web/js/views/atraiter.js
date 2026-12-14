// Onglet À traiter : anomalies par type (gravité), marquer « traitée » / « ignorée » avec motif obligatoire.
import { api, h, fill, put, filterQuery, getFilters } from "../core.js";
import { setAnomaly } from "./fiche.js";
import { markShared, emptyState } from "../motion.js";

let sel = { type: "", state: "ouverte" };
let listCard, sumCard;

export async function render(main) {
  const t = new URLSearchParams(location.hash.split("?")[1] || "").get("type");   // lien depuis l'Accueil (3.5.1)
  if (t) sel = { type: t, state: "ouverte" };
  sumCard = h("div.card"); listCard = h("div.card");
  put(main, h("h1", "À traiter"), h("p.muted", "Anomalies calculées après chaque traitement, import ou correction. Le filtre global (département, pôle, période) s'applique."),
    sumCard, listCard);
  await refresh();
}

async function refresh() {
  const f0 = getFilters();
  const s = await api("/anomalies/summary?" + filterQuery({ departement: f0.departement, pole: f0.pole, periode: f0.periode }));
  const groups = { "bloquant": [], "à vérifier": [], "information": [] };
  Object.entries(s).forEach(([t, x]) => groups[x.severity].push([t, x]));
  fill(sumCard, h("h2", "Files d'anomalies"),
    Object.entries(groups).map(([sev, items]) => h("div", h("h3", { class: "sev-title sev-" + (sev === "bloquant" ? "ko" : sev === "à vérifier" ? "av" : "info") },
      { "bloquant": "✗ Bloquant", "à vérifier": "⚠ À vérifier", "information": "ℹ Information" }[sev]),
      h("div.kpis", items.map(([t, x]) => h("div.kpi.clic" + (sel.type === t ? ".actif" : ""), { role: "button", tabindex: 0, onclick: () => { sel.type = sel.type === t ? "" : t; refresh(); } },
        h("b", x.ouverte), h("span", x.label), x.traitée + x.ignorée ? h("span.small.muted", ` · ${x.traitée} traitée(s), ${x.ignorée} ignorée(s)`) : null))))));
  const f = getFilters();
  const q = filterQuery({ type: sel.type, state: sel.state, departement: f.departement, pole: f.pole, periode: f.periode });
  const rows = await api("/anomalies?" + q);
  const st = h("select", ["ouverte", "traitée", "ignorée", "résolue automatiquement", "toutes"].map((v) => h("option", { value: v, selected: v === sel.state }, v)));
  st.addEventListener("change", () => { sel.state = st.value; refresh(); });
  const search = h("input", { type: "search", placeholder: "Filtrer (nom, message)…", oninput: () => {
    const v = search.value.toLowerCase(); tbody.querySelectorAll("tr").forEach((tr) => tr.classList.toggle("hidden", !tr.textContent.toLowerCase().includes(v)));
  } });
  const tbody = h("tbody", rows.map((a) => h("tr",
    h("td", h("a", { href: `#/fiche?id=${a.teacher_id}`, onclick: (e) => markShared(e.currentTarget) }, `${a.nom} ${a.prenom}`), h("div.small.muted", a.departement || "")),
    h("td.sev-" + (a.severity === "bloquant" ? "ko" : a.severity === "à vérifier" ? "av" : "info"), a.type_label),
    h("td", a.message), h("td.small", a.state, a.reason ? h("div.muted", a.reason) : null),
    h("td.nowrap", a.state === "ouverte" ? [h("button.small", { onclick: () => setAnomaly(a, "traitée", refresh) }, "Traitée…"),
      h("button.small", { onclick: () => setAnomaly(a, "ignorée", refresh) }, "Ignorer…")]
      : a.state !== "résolue automatiquement" ? h("button.small", { onclick: () => setAnomaly(a, "ouverte", refresh) }, "Rouvrir") : null))));
  // ordre de navigation de la fiche (J / K) = cette liste
  try { sessionStorage.setItem("cd-ordre-grille", JSON.stringify([...new Set(rows.map((r) => r.teacher_id))])); } catch { /* ignoré */ }
  fill(listCard, h("div.row", h("h2", { style: "flex:1;margin:0" }, (sel.type ? s[sel.type].label : "Toutes les anomalies") + ` (${rows.length})`),
    h("label", "État ", st), search),
    rows.length ? h("div.scroll", { style: "max-height:65vh;margin-top:.5rem" }, h("table.simple",
      h("thead", h("tr", ["Enseignant", "Type", "Détail", "État", ""].map((x) => h("th", x)))), tbody))
      : sel.state === "ouverte" ? emptyState("done", "Rien à traiter", sel.type ? "Aucune anomalie ouverte dans cette file. Les autres files sont au-dessus."
        : "Aucune anomalie ouverte pour ce filtre. Elles sont recalculées après chaque import, traitement ou correction.")
        : h("p.muted", "Aucune anomalie pour ce choix."));
}
