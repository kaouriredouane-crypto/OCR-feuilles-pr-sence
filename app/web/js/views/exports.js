// Onglet Exports : exports personnalisables + modèles (phase 3) ; export « Format modèle OCR » (phase 1).
import { api, h, toast, showError, download, getFilters, put, fill, confirmBox } from "../core.js";
import { filterLabel } from "./dashboard.js";
import { renderPaymentCard } from "./payment.js";

export async function render(main) {
  const custom = h("div");
  put(main, h("h1", "Exports"), custom);
  await renderCustom(custom);
  const payCard = h("div");
  put(main, payCard);
  try { await renderPaymentCard(payCard); } catch (e) { showError(e); }
  const ocrCard = h("div");
  put(main, ocrCard);
  await renderOcr(ocrCard);
}

async function renderOcr(main) {
  const o = await api("/exports/ocr-template/options");
  const saved = new Set(o.saved || []);
  const boxes = o.si_columns.map((c) => h("label", h("input", { type: "checkbox", value: c.title, checked: saved.has(c.title) }), " ",
    c.title, c.sensitive ? h("span.muted", " 🔒 sensible") : ""));
  const f = getFilters();
  const desc = [f.departement ? `département « ${f.departement} »` : "tous départements", f.pole ? `pôle « ${f.pole} »` : null,
    { actif: "actifs", sorti: "sortis", tous: "actifs et sortis" }[f.status || "actif"],
    { vacataires: "vacataires", permanents: "permanents", tous: "vacataires et permanents" }[f.segment || "vacataires"],
    f.periode === "courante" ? "actifs de la période en cours" : f.periode ? `période ${f.periode.slice(2).replace(":", " ")}` : null].filter(Boolean).join(", ");
  put(main,
    h("div.card", h("h2", "Format modèle OCR (Excel)"),
      h("p", "Produit le fichier Excel au format exact de votre fichier de travail : mêmes colonnes (Département d'attache avant ",
        "Grade), mêmes couleurs, légende et feuille « Détail fichiers ». Les valeurs incluent vos corrections manuelles."),
      h("p", "Enseignants exportés (filtre global en haut de page) : ", h("b", desc), "."),
      h("h3", "Colonnes supplémentaires de l'extrait SI (ajoutées à droite)"),
      o.si_columns.length ? h("div.colchooser", boxes) : h("p.muted", "Importez d'abord un extrait SI."),
      h("div.row", { style: "margin-top:.8rem" },
        h("button", { onclick: () => boxes.forEach((b) => { b.querySelector("input").checked = false; }) }, "Aucune"),
        h("button.primary", {
          onclick: async () => {
            const cols = boxes.map((b) => b.querySelector("input")).filter((i) => i.checked).map((i) => i.value);
            try {
              toast("Préparation du fichier Excel…");
              const name = await download("/exports/ocr-template", { status: f.status || "actif", segment: f.segment || "vacataires",
                departement: f.departement || null, pole: f.pole || null, periode: f.periode || null, si_columns: cols, remember: true });
              toast(`Fichier « ${name} » téléchargé (dossier Téléchargements).`, "ok");
            } catch (e) { showError(e); }
          },
        }, "Télécharger le fichier Excel")),
      h("p.small.muted", "Votre choix de colonnes est mémorisé.")));
}

// ------------------------------------------------------------------ export personnalisé
const FORMATS = [["xlsx", "Excel (couleurs)"], ["csv", "CSV (point-virgule, UTF-8)"], ["pdf", "PDF (liste)"]];

async function renderCustom(box, selectId) {
  const [cat, kpis] = await Promise.all([api("/exports/custom/catalog"), api("/dashboard/kpis")]);
  const byField = Object.fromEntries(cat.fields.map((f) => [f.field, f]));
  const tpl = cat.templates.find((t) => String(t.id) === String(selectId)) || null;
  let chosen = (tpl ? tpl.fields : ["nom", "prenom", "departement", "grade_check", "contrat", "rib_score", "score"]).filter((f) => byField[f]);
  const name = h("input", { id: "exp-name", value: tpl ? tpl.name : "", placeholder: "ex. Liste pour la paie", maxlength: 80 });
  const fmt = h("select", { id: "exp-format" }, FORMATS.map(([v, l]) => h("option", { value: v, selected: (tpl ? tpl.format : "xlsx") === v }, l)));
  const mask = h("input", { type: "checkbox", id: "exp-mask", checked: tpl ? tpl.mask : true });
  const kpi = h("select", { id: "exp-kpi" }, h("option", { value: "" }, "Aucun (tous les enseignants du filtre)"),
    Object.entries(kpis).map(([k, l]) => h("option", { value: k, selected: tpl && tpl.filters.kpi === k }, l)));
  const tplSel = h("select", { id: "exp-tpl", onchange: () => renderCustom(box, tplSel.value) },
    h("option", { value: "" }, "— Nouvel export —"), cat.templates.map((t) => h("option", { value: t.id, selected: tpl && t.id === tpl.id }, t.name)));
  const missing = tpl ? tpl.fields.filter((f) => !byField[f]) : [];
  const list = h("ol.exp-chosen");
  const avail = h("div.exp-avail");
  const drawChosen = () => {
    fill(list, chosen.map((f, i) => h("li", h("span.muted.num", `${i + 1}.`), h("span", byField[f].title, byField[f].sensitive ? " 🔒" : ""), h("span.spacer"),
      h("button.icon", { type: "button", title: "Monter", disabled: i === 0, onclick: () => { [chosen[i - 1], chosen[i]] = [chosen[i], chosen[i - 1]]; drawChosen(); } }, "↑"),
      h("button.icon", { type: "button", title: "Descendre", disabled: i === chosen.length - 1, onclick: () => { [chosen[i + 1], chosen[i]] = [chosen[i], chosen[i + 1]]; drawChosen(); } }, "↓"),
      h("button.icon", { type: "button", title: "Retirer", onclick: () => { chosen = chosen.filter((x) => x !== f); drawChosen(); drawAvail(); } }, "✕"))));
    if (!chosen.length) list.append(h("li.muted", "Cochez des champs à gauche."));
  };
  const drawAvail = () => {
    const groups = {};
    for (const f of cat.fields) (groups[f.group] ||= []).push(f);
    fill(avail, Object.entries(groups).map(([g, fs]) => h("details", { open: g !== "Extrait SI" },
      h("summary", `${g} (${fs.length})`),
      h("div.colchooser", fs.map((f) => h("label", h("input", { type: "checkbox", value: f.field, checked: chosen.includes(f.field),
        onchange: (e) => { chosen = e.target.checked ? [...chosen, f.field] : chosen.filter((x) => x !== f.field); drawChosen(); } }),
      " ", f.title, f.sensitive ? " 🔒" : ""))))));
  };
  drawChosen(); drawAvail();
  const spec = () => {
    const f = getFilters();
    return { name: name.value.trim() || "Export", fields: chosen, format: fmt.value, mask: mask.checked,
      filters: { status: f.status, segment: f.segment, departement: f.departement, pole: f.pole, periode: f.periode, kpi: kpi.value },
      filter_label: [filterLabel(f), kpi.value ? `Indicateur : ${kpis[kpi.value]}` : ""].filter(Boolean).join(" · ") };
  };
  const saveTpl = async (asNew) => {
    const s = spec();
    if (!name.value.trim()) return toast("Donnez un nom au modèle.", "error");
    const body = { name: s.name, fields: s.fields, format: s.format, mask: s.mask, filters: { kpi: s.filters.kpi } };
    try {
      const r = tpl && !asNew ? await api(`/exports/custom/templates/${tpl.id}`, { method: "PUT", body })
        : await api("/exports/custom/templates", { method: "POST", body });
      toast(`Modèle « ${s.name} » enregistré.`, "ok");
      renderCustom(box, r.id);
    } catch (e) { showError(e); }
  };
  const lbl = filterLabel();
  fill(box, h("div.card", h("h2", "Export personnalisé"),
    h("p", "Cochez les champs, rangez-les dans l'ordre voulu, choisissez le format. Les enseignants exportés sont ceux du ",
      h("b", "filtre global"), " en haut de page", lbl ? ` (${lbl})` : " (tous les vacataires présents dans le SI)",
      ", éventuellement restreints à un indicateur du tableau de bord. Les valeurs incluent vos corrections manuelles."),
    h("div.row.wrap", h("label.field", "Modèle enregistré", tplSel), h("label.field", "Nom de l'export / du modèle", name),
      h("label.field", "Format", fmt), h("label.field", "Restreindre à l'indicateur", kpi)),
    missing.length ? h("div.notice.warn", h("p", `${missing.length} champ(s) de ce modèle n'existent plus dans l'extrait SI actuel et seront ignorés.`)) : null,
    h("div.exp-grid", h("div", h("h3", "Champs disponibles"), avail), h("div", h("h3", "Colonnes exportées, dans l'ordre"), list)),
    h("label.check", mask, " Masquer la CIN, le RIB et les autres données sensibles 🔒 (4 derniers caractères visibles)"),
    h("p.small.muted", "Conseil : laissez cette case cochée pour tout fichier envoyé par messagerie ou remis à un tiers."),
    h("div.row", { style: "margin-top:.8rem" },
      h("button.primary", { id: "exp-go", onclick: async () => {
        if (!chosen.length) return toast("Choisissez au moins un champ.", "error");
        try { toast("Préparation du fichier…"); const n = await download("/exports/custom", spec()); toast(`Fichier « ${n} » téléchargé.`, "ok"); }
        catch (e) { showError(e); }
      } }, "Télécharger"),
      h("button", { onclick: () => saveTpl(false) }, tpl ? "Enregistrer les modifications du modèle" : "Enregistrer comme modèle"),
      tpl ? h("button", { onclick: () => saveTpl(true) }, "Enregistrer comme nouveau modèle") : null,
      tpl ? h("button.danger", { onclick: async () => {
        if (!await confirmBox("Supprimer le modèle", `Le modèle « ${tpl.name} » sera supprimé (les fichiers déjà exportés ne sont pas touchés).`, "Supprimer", true)) return;
        try { await api(`/exports/custom/templates/${tpl.id}`, { method: "DELETE" }); toast("Modèle supprimé.", "ok"); renderCustom(box); }
        catch (e) { showError(e); }
      } }, "Supprimer le modèle") : null)));
}
