// Clôture d'année (3.23, D-132) : carte de l'onglet Périodes (aperçu, clôture, années clôturées) et heures à confirmer.
import { api, h, fill, toast, showError, modal, download, dateTimeFR } from "../core.js";

const HOURS = [["total_h", "Total des heures"], ["h_sem", "Heures / semaine"], ["semaines", "Semaines"], ["annee", "Année"], ["date", "Date"]];

export async function renderCloture(card, onDone) {
  const c = await api("/cloture");
  const confirm = async (e) => {
    const btn = e.currentTarget;
    const typed = h("input#clo-annee", { placeholder: c.annee, autocomplete: "off", "aria-label": "Année à clôturer" });
    const ok = await modal(`Clôturer l'année ${c.annee}`, h("div",
      h("p", "La clôture :"),
      h("ul",
        h("li", "fait une sauvegarde de vos données (« avant-cloture-", c.annee, " ») ;"),
        h("li", `fige l'année ${c.annee} dans une archive en lecture seule, et produit un fichier d'archive chiffré ;`),
        h("li", `passe l'application à l'année ${c.nouvelle}. Tout ce qui a été fourni reste valable, sauf l'autorisation, `,
          `à présenter pour ${c.nouvelle}. Les validations sont gardées ; les nouvelles heures seront à confirmer.`)),
      c.avertissements.length ? h("div.notice.warn", c.avertissements.map((w) => h("p", w))) : null,
      h("label.field", { for: "clo-annee" }, `Pour confirmer, tapez l'année à clôturer (${c.annee})`, typed),
      h("p.small.muted", "La clôture s'annule depuis le journal des opérations tant que rien n'a été fait dans la nouvelle année.")),
    [{ label: "Annuler" }, { label: `Clôturer ${c.annee}`, value: true, danger: true }]);
    if (!ok) return;
    btn.disabled = true;
    try {
      toast("Clôture en cours (sauvegarde, archive, fichier chiffré)…");
      const r = await api("/cloture", { method: "POST", body: { annee: typed.value }, timeout: 600000 });
      toast(`Année ${r.annee} clôturée : l'application est passée à ${r.nouvelle}. Archive « ${r.fichier} » créée.`, "ok");
      if (onDone) await onDone(); else await renderCloture(card);
    } catch (err) { showError(err); btn.disabled = false; }
  };
  fill(card, h("h2", `Clôture de l'année ${c.annee}`),
    h("p", `Quand l'année ${c.annee} est terminée (états de paiement édités), clôturez-la pour passer à ${c.nouvelle}. `,
      "L'année clôturée reste consultable ici, en lecture seule."),
    h("div.kpis",
      h("div.kpi", h("b", String(c.actifs)), h("span", "vacataires actifs")),
      h("div.kpi", h("b", String(c.valides)), h("span", "dossiers validés")),
      h("div.kpi", h("b", String(c.prets)), h("span", "validés et prêts pour paiement")),
      h("div.kpi", h("b", String(c.etats)), h("span", "état(s) de paiement depuis la dernière clôture"))),
    c.avertissements.map((w) => h("p.notice.warn", w)),
    c.occupe ? h("p.notice.warn", c.occupe.replace("installer la mise à jour", "clôturer l'année")) : null,
    c.heures_a_confirmer ? h("p.notice", `${c.heures_a_confirmer} dossier(s) validé(s) ont reçu l'autorisation ${c.annee} : `,
      h("a", { href: "#/revue" }, "heures à confirmer (onglet Revue)"), ".") : null,
    h("div.row", h("button.danger#clo-go", { disabled: !!c.occupe || c.deja_cloturee, onclick: confirm }, `Clôturer l'année ${c.annee}…`)),
    c.archives.length ? [h("h3", "Années clôturées"), h("table.simple", h("thead", h("tr", h("th", "Année"), h("th", "Clôturée le"),
      h("th", "Enseignants"), h("th", "Validés"), h("th", "États de paiement"), h("th", ""))),
    h("tbody", c.archives.map((a) => h("tr", h("td", h("b", a.annee)), h("td", dateTimeFR(a.closed_at)), h("td", String(a.enseignants)),
      h("td", String(a.valides)), h("td", String(a.etats)),
      h("td.row", h("button", { onclick: () => openArchive(a.annee) }, "Consulter"),
        h("button", { onclick: dl("/cloture/archives/excel", a.annee) }, "Excel"),
        h("button", { onclick: dl("/cloture/archives/fichier", a.annee), title: "Fichier chiffré (même mot de passe que l'application)" }, "Fichier d'archive"))))))] : null);
}

const dl = (path, annee) => async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  try { const n = await download(path, { annee }); toast(`Fichier « ${n} » téléchargé (dossier Téléchargements).`, "ok"); }
  catch (err) { showError(err); } finally { btn.disabled = false; }
};

async function openArchive(annee) {
  const body = h("div");
  const q = h("input", { type: "search", placeholder: "Nom, département, grade…", "aria-label": "Rechercher dans l'archive" });
  const draw = async () => {
    const r = await api(`/cloture/archives/${encodeURIComponent(annee)}?q=${encodeURIComponent(q.value)}`);
    fill(body, h("p.small.muted", `${r.n} / ${r.total} enseignant(s) – valeurs figées à la clôture ; CIN et RIB masqués.`),
      h("div.scroll", { style: "max-height:55vh" }, h("table.simple", h("thead", h("tr", ["Nom", "Prénom", "Département", "Grade (SI)", "Contrat", "RIB",
        "Total des heures", `Autorisation`, "Validé le", "Prêt pour paiement"].map((t) => h("th", t)))),
      h("tbody", r.rows.map((x) => h("tr", h("td", x.nom), h("td", x.prenom), h("td", x.departement || ""), h("td", x.grade_si || ""),
        h("td", x.contrat || ""), h("td", x.rib || ""), h("td", x.total_h || ""), h("td", x.aut_verdict || ""),
        h("td", x.valide_le ? dateTimeFR(x.valide_le) : ""), h("td", x.pret_paiement ? "Oui" : "Non")))))),
      r.etats.length ? h("p.small", "États de paiement de l'année : ", r.etats.map((e) => `${e.numero} (${e.n} enseignant(s))`).join(", ")) : null);
  };
  q.addEventListener("input", () => { clearTimeout(q._t); q._t = setTimeout(draw, 250); });
  await draw();
  await modal(`Année ${annee} (archive, lecture seule)`, h("div.archive-view", q, body));
}

// ------------------------------------------------------------------ heures à confirmer (onglet Revue)
export async function renderHoursCard(card) {
  const r = await api("/cloture/heures");
  if (!r.items.length) { fill(card); card.hidden = true; return; }
  card.hidden = false;
  const boxes = new Map();
  const confirm = async (ids, btn) => {
    btn.disabled = true;
    try {
      const x = await api("/cloture/heures", { method: "POST", body: { teacher_ids: ids } });
      toast(`Heures confirmées pour ${x.confirmes} dossier(s) (annulable dans le journal des opérations).`, "ok");
      await renderHoursCard(card);
    } catch (err) { showError(err); btn.disabled = false; }
  };
  fill(card, h("h2", `Heures à confirmer – nouvelle année (${r.items.length})`),
    h("p", "Ces dossiers étaient validés avant la clôture ; l'autorisation de la nouvelle année a apporté de nouvelles heures. ",
      "Relisez-les (ouvrez la fiche pour voir la pièce), puis confirmez : le dossier redevient « Validé » et peut figurer sur l'état de paiement."),
    h("div.scroll", h("table.simple#heures-table", h("thead", h("tr", h("th", ""), h("th", "Enseignant"), h("th", "Département"),
      h("th", "Ce qui a changé"), h("th", ""))),
    h("tbody", r.items.map((x) => {
      const cb = h("input", { type: "checkbox", "aria-label": `Sélectionner ${x.nom} ${x.prenom}` });
      boxes.set(x.teacher_id, cb);
      return h("tr", h("td", cb), h("td", `${x.nom} ${x.prenom}`), h("td", x.departement || ""),
        h("td", HOURS.filter(([k]) => k in x.maintenant).map(([k, l]) => h("div", `${l} : ${x.avant[k] || "vide"} → `, h("b", x.maintenant[k] || "vide")))),
        h("td.row", h("a.button", { href: `#/fiche?id=${x.teacher_id}` }, "Fiche"),
          h("button.primary", { onclick: (e) => confirm([x.teacher_id], e.currentTarget) }, "Confirmer")));
    })))),
    h("div.row", { style: "margin-top:.6rem" }, h("button", {
      onclick: (e) => { const ids = [...boxes].filter(([, b]) => b.checked).map(([i]) => i); if (ids.length) confirm(ids, e.currentTarget); else toast("Cochez au moins un dossier."); },
    }, "Confirmer la sélection")));
}
