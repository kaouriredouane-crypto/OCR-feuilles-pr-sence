// Onglet Exports (phase 1) : export « Format modèle OCR » avec colonnes SI au choix.
import { api, h, toast, showError, download, getFilters, put } from "../core.js";

export async function render(main) {
  const o = await api("/exports/ocr-template/options");
  const saved = new Set(o.saved || []);
  const boxes = o.si_columns.map((c) => h("label", h("input", { type: "checkbox", value: c.title, checked: saved.has(c.title) }), " ",
    c.title, c.sensitive ? h("span.muted", " 🔒 sensible") : ""));
  const f = getFilters();
  const desc = [f.departement ? `département « ${f.departement} »` : "tous départements", f.pole ? `pôle « ${f.pole} »` : null,
    { actif: "actifs", sorti: "sortis", tous: "actifs et sortis" }[f.status || "actif"],
    { vacataires: "vacataires", permanents: "permanents", tous: "vacataires et permanents" }[f.segment || "vacataires"],
    f.periode === "courante" ? "actifs de la période en cours" : f.periode ? `période ${f.periode.slice(2).replace(":", " ")}` : null].filter(Boolean).join(", ");
  put(main, h("h1", "Exports"),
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
      h("p.small.muted", "Votre choix de colonnes est mémorisé. Exports personnalisables (champs, ordre, CSV, PDF, modèles) : phase 3.")));
}
