// Compte rendu d'import (3.28.1, D-138) : enseignants concernés, pièces reçues, effet de la lecture.
import { api, h, fill, showError, dateTimeFR, pill } from "../core.js";

const FILTERS = [
  ["tous", "Tous"], ["devenu_complet", "Devenus complets"], ["incomplet", "Encore incomplets"],
  ["recul", "En recul"], ["en_attente", "Lecture en attente"],
];
const ETAT = {
  devenu_complet: ["ok", "Devenu complet"], complet: ["ok", "Complet"], incomplet: ["av", "Incomplet"],
  en_attente: [null, "Lecture en attente"],
};
let current = { bid: null, filter: "tous" };

function keep(r, f) {
  if (f === "tous") return true;
  if (f === "recul") return r.recul;
  return r.etat === f;
}

/** « fichier du … · arrivé le … » (3.28.2) ; vide pour les imports antérieurs. */
function dates(p) {
  return [p.file_date ? `fichier du ${dateTimeFR(p.file_date)}` : "", p.arrived_at ? `arrivé sur ce PC le ${dateTimeFR(p.arrived_at)}` : ""]
    .filter(Boolean).join(" · ");
}

function pieceLine(p) {
  const what = p.types.length ? p.types.join(", ") : "à lire";
  return h("li", h("b", what), ` – ${p.kind}`, h("span.small.muted", ` (${p.file})`),
    dates(p) ? h("div.small.muted.ir-dates", dates(p)) : null);
}

function effects(r) {
  if (r.etat === "en_attente") return h("span.muted", "la lecture de ces pièces n'est pas encore faite");
  if (!r.effets.length) return h("span.muted", "aucun changement visible");
  return h("ul.ir-eff", r.effets.map((e) => h("li" + (e.sens > 0 ? ".ir-up" : e.sens < 0 ? ".ir-down" : ""),
    h("span", { "aria-hidden": "true" }, e.sens > 0 ? "▲ " : e.sens < 0 ? "▼ " : "• "),
    h("span.sr-only", e.sens > 0 ? "amélioration : " : e.sens < 0 ? "recul : " : ""), e.texte)));
}

export async function renderImportReport(card, bid) {
  let list;
  try { list = await api("/import-reports"); } catch (e) { return showError(e); }
  if (!list.length) {
    return fill(card, h("h2", "Compte rendu d'import"), h("p.muted", "Aucun import de pièces terminé pour l'instant."));
  }
  if (bid) current = { bid: Number(bid), filter: "tous" };
  if (!current.bid || !list.some((b) => b.id === current.bid)) current = { bid: list[0].id, filter: "tous" };
  let rep;
  try { rep = await api(`/import-reports/${current.bid}`); } catch (e) { return showError(e); }
  const sel = h("select#ir-bundle", { "aria-label": "Import", onchange: (e) => { current = { bid: Number(e.target.value), filter: "tous" }; renderImportReport(card); } },
    list.map((b) => h("option", { value: b.id, selected: b.id === current.bid },
      `${dateTimeFR(b.imported_at)} – ${b.filename} (${b.n_new_files} nouveau(x))`)));
  const c = rep.counts;
  const n = (k) => (k === "tous" ? rep.teachers.length : c[k] || 0);
  const chips = h("div.row.ir-filters", { role: "group", "aria-label": "Filtrer les enseignants" },
    FILTERS.map(([k, lab]) => h("button.chip" + (current.filter === k ? ".active" : ""), {
      "aria-pressed": String(current.filter === k), "data-f": k,
      onclick: () => { current.filter = k; renderImportReport(card); },
    }, `${lab} (${n(k)})`)));
  const rows = rep.teachers.filter((r) => keep(r, current.filter));
  const table = rows.length ? h("div.scroll", h("table.simple.ir-table",
    h("thead", h("tr", ["Enseignant", "Pièces reçues", "Effet de la lecture", "État du dossier"].map((t) => h("th", t)))),
    h("tbody", rows.map((r) => {
      const [st, lab] = ETAT[r.etat] || [null, r.etat];
      return h("tr", { "data-tid": r.teacher_id },
        h("td", h("a", { href: `#/fiche?id=${r.teacher_id}` }, `${r.nom} ${r.prenom}`), h("div.small.muted", r.departement)),
        h("td", h("ul.ir-pieces", r.pieces.map(pieceLine))),
        h("td", effects(r)),
        h("td", pill(st, lab), r.recul ? h("div", pill("ko", "en recul")) : null,
          r.manquantes.length ? h("div.small", "Manquantes : ", r.manquantes.join(", ")) : null,
          r.anomalies ? h("div.small", h("a", { href: `#/fiche?id=${r.teacher_id}` },
            `${r.anomalies} anomalie(s) ouverte(s)${r.bloquantes ? `, dont ${r.bloquantes} bloquante(s)` : ""}`)) : null));
    })))) : h("p.muted", "Aucun enseignant pour ce filtre.");
  const others = [...rep.unassigned.map((d) => [d.file, "non attribué", dates(d)]), ...rep.reserved.map((d) => [d.file, "en réserve", dates(d)])];
  fill(card, h("h2", "Compte rendu d'import"),
    h("p.small.muted", "Pour chaque import de pièces : les enseignants concernés, les pièces reçues et ce que la lecture a changé ",
      "dans leur dossier (comparé à leur état juste avant l'import). Aucun numéro de CIN ni de RIB n'y figure."),
    h("div.row", h("label", { for: "ir-bundle" }, "Import "), sel,
      h("a.btn", { href: `/api/import-reports/${current.bid}/excel`, download: "" }, "Exporter (Excel)")),
    h("p", h("b", `${rep.teachers.length} enseignant(s) concerné(s)`),
      `${rep.n_gone ? ` · ${rep.n_gone} pièce(s) disparue(s) du dossier` : ""}` +
      `${others.length ? ` · ${others.length} fichier(s) sans enseignant` : ""}`,
      c.en_attente ? h("span", " · ", h("a", { href: "#/traitement" }, `lecture en attente pour ${c.en_attente}`)) : null),
    rep.n_new_profiles ? h("div.notice.ir-new", { role: "status" }, h("b", `${rep.n_new_profiles} enseignant(s) sans profil`),
      " dans cet import : l'application peut les créer à partir du nom des fichiers. ",
      h("a", { href: "#/imports?profils=1", onclick: (e) => {
        const c2 = document.getElementById("new-profiles");
        if (c2 && !c2.hidden) { e.preventDefault(); c2.scrollIntoView({ block: "start" }); }
      } }, "Voir les profils à créer")) : null,
    chips, table,
    others.length ? h("details.ir-others", h("summary", `Fichiers sans enseignant (${others.length})`),
      h("p.small", "À rattacher dans « Fichiers non attribués » plus bas, ou déjà mis en réserve."),
      h("ul.small", others.map(([f, s, d]) => h("li", f, h("span.muted", ` – ${s}${d ? ` – ${d}` : ""}`))))) : null);
}
