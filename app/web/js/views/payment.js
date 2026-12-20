// Export « prêt pour paiement » (3.22, D-131) : réglages (taux horaires par grade, cadres de signature) et carte de l'onglet Exports.
import { api, h, toast, showError, download, getFilters, fill, dateTimeFR } from "../core.js";

const fmtMoney = (x) => (x ?? 0).toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtNum = (x) => (x ?? 0).toLocaleString("fr-FR", { maximumFractionDigits: 2 });

// ------------------------------------------------------------------ Paramètres › Paiement
export async function renderPaymentSettings(body) {
  const r = await api("/payment/settings");
  const s = r.settings;
  const rate = (g) => {
    const k = Object.keys(s.taux).find((x) => x.trim().toLowerCase() === g.trim().toLowerCase());
    return k === undefined ? "" : String(s.taux[k]).replace(".", ",");
  };
  const inputs = r.grades.map((g) => ({ g: g.grade, el: h("input.rate", { inputmode: "decimal", value: rate(g.grade), placeholder: "—", "aria-label": `Taux horaire – ${g.grade}`, style: "width:8rem;text-align:right" }), in_table: g.in_table }));
  const titre = h("input", { id: "pay-titre", value: s.titre, maxlength: 120 });
  const sigs = [0, 1, 2, 3].map((i) => h("input", { value: s.signatures[i] || "", maxlength: 60, placeholder: i < 3 ? "" : "(facultatif)", "aria-label": `Cadre de signature ${i + 1}` }));
  fill(body, h("div.card",
    h("h2", "Taux horaires par grade"),
    h("p", "Montant brut d'un enseignant = total des heures × taux horaire de son grade (colonne Grade du SI, jamais modifiée). ",
      "Un grade sans taux : ses dossiers restent hors de l'état de paiement, dans la liste « À compléter »."),
    h("table.grid.rates", h("thead", h("tr", h("th", "Grade"), h("th", `Taux horaire (${s.devise})`))),
      h("tbody", inputs.map((x) => h("tr", h("td", x.g, x.in_table ? "" : h("span.small.muted", " (grade du SI absent de la table des grades)")), h("td", x.el))))),
    h("h3", "État PDF"),
    h("label.field", { for: "pay-titre" }, "Titre de l'état", titre),
    h("p.small.muted", "Cadres de signature (de gauche à droite) :"),
    h("div.row", sigs),
    h("div.row", { style: "margin-top:.8rem" }, h("button.primary#pay-save", {
      onclick: async () => {
        const taux = {};
        for (const x of inputs) if (x.el.value.trim()) taux[x.g] = x.el.value.trim();
        try {
          await api("/payment/settings", { method: "PUT", body: { taux, titre: titre.value, signatures: sigs.map((i) => i.value) } });
          toast("Réglages du paiement enregistrés (annulables dans le Journal des opérations).", "ok");
        } catch (e) { showError(e); }
      },
    }, "Enregistrer"))));
}

// ------------------------------------------------------------------ Exports › Prêt pour paiement
export async function renderPaymentCard(box) {
  const f = getFilters();
  const q = new URLSearchParams();
  for (const k of ["departement", "pole", "periode"]) if (f[k]) q.set(k, f[k]);
  const p = await api("/payment/preview?" + q.toString());
  const t = p.totals;
  const go = (fmt) => async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      toast(fmt === "pdf" ? "Préparation de l'état PDF…" : "Préparation du fichier Excel…");
      const name = await download("/payment/export", { format: fmt, departement: f.departement || null, pole: f.pole || null, periode: f.periode || null });
      toast(`Fichier « ${name} » téléchargé (dossier Téléchargements).`, "ok");
      await renderPaymentCard(box);
    } catch (err) { showError(err); btn.disabled = false; }
  };
  const scope = [f.departement ? `département « ${f.departement} »` : "tous départements", f.pole ? `pôle « ${f.pole} »` : null,
    f.periode === "courante" ? "période en cours" : f.periode ? `période ${f.periode.slice(2).replace(":", " ")}` : null].filter(Boolean).join(", ");
  fill(box, h("div.card#pay-card",
    h("h2", "Prêt pour paiement"),
    h("p", "Vacataires actifs (", scope, ") dont le dossier est ", h("b", "validé"), " et ", h("b", "prêt pour paiement"),
      " (contrat signé et légalisé, RIB certain, autorisation de l'année). Montant = heures × taux horaire du grade (Paramètres › Paiement)."),
    h("div.kpis",
      h("div.kpi", h("b", String(t.n)), h("span", "enseignant(s) à payer")),
      h("div.kpi", h("b", fmtNum(t.heures)), h("span", "heures")),
      h("div.kpi", h("b", fmtMoney(t.montant)), h("span", `montant brut (${p.devise})`)),
      h("div.kpi", h("b", String(t.exclus)), h("span", "dossier(s) à compléter"))),
    p.grades_sans_taux.length ? h("p.notice.warn", "Grades sans taux horaire : ", p.grades_sans_taux.join(", "), ". ",
      h("a", { href: "#/parametres?onglet=paiement" }, "Saisir les taux")) : "",
    p.raisons.length ? h("details", h("summary", "Pourquoi certains dossiers ne figurent pas sur l'état"),
      h("ul", p.raisons.map((x) => h("li", `${x.raison} : ${x.n}`))),
      h("p.small.muted", "La liste nominative est dans le fichier Excel, feuille « À compléter ».")) : "",
    h("div.row", { style: "margin-top:.8rem" },
      h("button.primary#pay-xlsx", { disabled: !t.n, onclick: go("xlsx") }, "Télécharger l’état de paiement (Excel)"),
      h("button#pay-pdf", { disabled: !t.n, onclick: go("pdf") }, "Télécharger l’état à signer (PDF)")),
    h("p.small.muted", `Empreinte de cet état : ${p.fingerprint} (imprimée sur l'Excel et sur le PDF : elle prouve qu'ils portent sur les mêmes lignes). `,
      "L'Excel contient CIN et RIB complets pour le virement ; le PDF les masque."),
    p.historique.length ? h("details", h("summary", `États déjà édités (${p.historique.length})`),
      h("table.grid", h("thead", h("tr", h("th", "N°"), h("th", "Édité le"), h("th", "Périmètre"), h("th", "Enseignants"), h("th", "Montant"), h("th", "Empreinte"))),
        h("tbody", p.historique.map((x) => h("tr", h("td", x.numero), h("td", dateTimeFR(x.at)), h("td", x.perimetre), h("td", String(x.n)),
          h("td", fmtMoney(x.montant)), h("td.small", x.empreinte)))))) : ""));
}
