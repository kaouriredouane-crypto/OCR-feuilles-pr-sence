// Journal d'audit : toutes les actions, filtrable et exportable (CIN et RIB masqués).
import { api, h, fill, put, dateTimeFR } from "../core.js";

let card;
const F = { action: "", q: "", du: "", au: "" };

export async function render(main) {
  card = h("div.card");
  put(main, h("h1", "Journal d'audit"), card);
  await refresh();
}

async function refresh() {
  const p = new URLSearchParams(Object.entries(F).filter(([, v]) => v));
  const r = await api("/audit?" + p.toString());
  const act = h("select", h("option", { value: "" }, "Toutes les actions"), r.actions.map((a) => h("option", { value: a, selected: a === F.action }, a)));
  const q = h("input", { type: "search", value: F.q, placeholder: "Texte…" });
  const du = h("input", { type: "date", value: F.du }), au = h("input", { type: "date", value: F.au });
  const apply = () => { Object.assign(F, { action: act.value, q: q.value, du: du.value, au: au.value }); refresh(); };
  [act, du, au].forEach((x) => x.addEventListener("change", apply));
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") apply(); });
  fill(card, h("div.filters", h("label", "Action", act), h("label", "Texte", q), h("label", "Du", du), h("label", "Au", au),
    h("button", { onclick: apply }, "Filtrer"),
    h("a.btn", { href: "/api/audit/export?" + p.toString(), download: "" }, "Exporter (Excel)")),
    h("p.small.muted", `${r.rows.length} action(s) affichée(s) (1 000 au plus ; l'export contient tout). CIN et RIB sont masqués.`),
    h("div.scroll", { style: "max-height:65vh" }, h("table.simple",
      h("thead", h("tr", h("th", "Date"), h("th", "Action"), h("th", "Objet"), h("th", "Détails"))),
      h("tbody", r.rows.map((x) => h("tr", h("td.nowrap", dateTimeFR(x.at)), h("td", x.action),
        h("td", x.object_type ? `${x.object_type} ${x.object_id || ""}` : ""),
        h("td.small", Object.entries(x.details || {}).map(([k, v]) => `${k} : ${v}`).join(" · "))))))));
}
