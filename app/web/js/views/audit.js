// Journal d'audit : toutes les actions (lecture ; filtres et export complets en phase 2).
import { api, h, dateTimeFR, put } from "../core.js";

export async function render(main) {
  const rows = await api("/audit");
  put(main, h("h1", "Journal d'audit"),
    h("p.muted", "Toutes les actions enregistrées (les 500 dernières). CIN et RIB sont masqués."),
    h("div.card", h("div.scroll", { style: "max-height:70vh" }, h("table.simple",
      h("thead", h("tr", h("th", "Date"), h("th", "Action"), h("th", "Objet"), h("th", "Détails"))),
      h("tbody", rows.map((r) => h("tr", h("td", dateTimeFR(r.at)), h("td", r.action),
        h("td", r.object_type ? `${r.object_type} ${r.object_id || ""}` : ""),
        h("td.small", Object.entries(r.details || {}).map(([k, v]) => `${k} : ${v}`).join(" · ")))))))));
}
