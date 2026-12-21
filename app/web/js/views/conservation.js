// Durées de conservation et effacement contrôlé (3.27, D-136) — Paramètres › Conservation.
// Proposition + confirmation : la liste montre ce qui est arrivé à échéance ; l'utilisateur peut exclure un dossier
// (motif), puis confirme en tapant EFFACER. Copie de sécurité gardée 30 jours ; procès-verbal PDF sans donnée personnelle.
import { api, h, fill, toast, showError, modal, confirmBox, dateFR, download } from "../core.js";
import { refreshEcheancesBadge } from "./echeances.js";

async function askMotif(it) {
  const inp = h("input", { id: "cv-motif", maxlength: 300, placeholder: "Ex. contentieux en cours, demande du service RH" });
  setTimeout(() => inp.focus(), 50);
  const ok = await modal(`Garder le dossier ${it.nom} ${it.prenom}`, h("div",
    h("p", "Le dossier ne sera pas effacé tant que l'exclusion n'est pas retirée. Le motif est noté au journal."),
    h("label.field", { for: "cv-motif" }, "Motif", inp)),
  [{ label: "Annuler", value: false }, { label: "Exclure de l'effacement", value: true, primary: true }]);
  return ok ? inp.value.trim() || null : null;
}

export async function renderConservation(body) {
  const d = await api("/conservation");
  const reload = () => renderConservation(body);
  const s = d.settings;
  const yP = h("input", { id: "cv-pieces", type: "number", min: 1, max: 50, value: s.pieces_years, style: "width:6rem" });
  const yA = h("input", { id: "cv-archives", type: "number", min: 1, max: 50, value: s.archive_years, style: "width:6rem" });
  const word = h("input", { id: "cv-confirm", autocomplete: "off", spellcheck: false, placeholder: d.mot, style: "width:10rem" });

  const rows = d.items.map((it) => h("tr", { "data-id": it.teacher_id, class: it.exclu ? "cv-excl" : "" },
    h("td", h("b", `${it.nom} ${it.prenom}`), h("div.small.muted", [it.grade_si, it.departement].filter(Boolean).join(" · "))),
    h("td.small", `${it.annee_ref} (${it.source})`),
    h("td.nowrap", it.echeance_fr),
    h("td.small", String(it.pieces)),
    h("td", it.exclu ? [h("span.rl-state.ok", "Gardé"), h("div.small.muted", it.motif)] : h("span.rl-state.av", "À effacer")),
    h("td.nowrap", it.exclu
      ? h("button.small", { onclick: async () => {
        try { await api(`/conservation/exclusions/${it.teacher_id}`, { method: "POST", body: { exclu: false } }); toast("Exclusion retirée.", "ok"); reload(); } catch (e) { showError(e); }
      } }, "Réintégrer")
      : h("button.small", { onclick: async () => {
        const motif = await askMotif(it);
        if (!motif) return;
        try { await api(`/conservation/exclusions/${it.teacher_id}`, { method: "POST", body: { motif } }); toast("Dossier gardé (exclu de l'effacement).", "ok"); reload(); } catch (e) { showError(e); }
      } }, "Garder…"))));

  const arch = d.archives.map((a) => h("li", `Archive de l'année ${a.annee} (clôturée le ${dateFR(a.closed_at)}, échéance ${a.echeance_fr})`));
  const total = d.a_effacer + d.archives.length;

  const erase = async (ev) => {
    ev.preventDefault();
    if (word.value.trim() !== d.mot) return toast(`Tapez ${d.mot} (en majuscules) pour confirmer.`, "error");
    if (!(await confirmBox("Effacer définitivement",
      `${d.a_effacer} dossier(s) seront anonymisés et leurs pièces effacées, ${d.archives.length} archive(s) d'année supprimée(s). `
      + `Une copie de sécurité chiffrée est gardée ${d.copie_jours} jours puis détruite. Continuer ?`, "Effacer", true))) return;
    try {
      const r = await api("/conservation/effacer", { method: "POST", body: { confirmation: word.value.trim() }, timeout: 600000 });
      toast(`Effacement fait (${r.numero}) : ${r.dossiers} dossier(s) anonymisé(s).`, "ok");
      refreshEcheancesBadge();
      await renderConservation(body);
      try { await download(`/conservation/pv/${encodeURIComponent(r.numero)}`); } catch (e) { showError(e); }
    } catch (e) { showError(e); }
  };

  fill(body,
    h("div.card",
      h("h2", "À effacer (durée de conservation atteinte)"),
      h("p.small.muted", "Dossiers de vacataires sans activité depuis la durée réglée plus bas (dernière année d'une liste d'activité ; à défaut, ",
        "dernier extrait SI qui les contenait). Les dossiers encore présents dans l'extrait SI actuel ne sont jamais proposés. ",
        "À l'effacement : nom, prénom, CIN, RIB, date de naissance, courriel… sont remplacés par un code (ANON-…), les pièces numérisées ",
        "et leur lecture OCR sont effacées ; grade, département, heures et statuts sont gardés pour les statistiques."),
      rows.length ? h("div.scroll", h("table.simple.cv-table",
        h("thead", h("tr", ["Dossier", "Dernière année", "Échéance", "Pièces", "État", ""].map((x) => h("th", x)))), h("tbody", rows)))
        : h("p.muted", "Aucun dossier n'est arrivé au terme de sa durée de conservation."),
      arch.length ? [h("h3", "Archives d'année"), h("ul.cv-arch", arch)] : null,
      total ? h("form.cv-erase", { onsubmit: erase },
        h("p", h("b", `${d.a_effacer} dossier(s) et ${d.archives.length} archive(s) seront effacés`), d.exclus ? ` (${d.exclus} gardé(s) sur exclusion).` : "."),
        h("p.small.muted", `Avant d'effacer, l'application fait une copie de sécurité chiffrée gardée ${d.copie_jours} jours (dossier des sauvegardes › effacements), `,
          "puis détruite automatiquement. Le journal des opérations et le journal d'audit sont anonymisés : ces opérations ne s'annulent plus. ",
          "Un procès-verbal PDF sans donnée personnelle est produit."),
        h("label.field", { for: "cv-confirm" }, `Pour confirmer, tapez ${d.mot}`, word),
        h("button.danger", { type: "submit" }, "Effacer définitivement")) : null),
    h("form.card", { onsubmit: async (ev) => {
      ev.preventDefault();
      try {
        await api("/conservation/reglages", { method: "PUT", body: { pieces_years: Number(yP.value), archive_years: Number(yA.value) } });
        toast("Durées de conservation enregistrées.", "ok"); refreshEcheancesBadge(); reload();
      } catch (e) { showError(e); }
    } },
      h("h2", "Durées de conservation"),
      h("p.small.muted", "Propositions techniques : à faire valider par le service juridique de l'université (loi 09-08, déclaration à la CNDP)."),
      h("label.field", { for: "cv-pieces" }, "Dossiers et pièces : … ans après la dernière année d'activité", yP),
      h("label.field", { for: "cv-archives" }, "Archives d'année : … ans après la clôture", yA),
      h("button.primary", { type: "submit" }, "Enregistrer")),
    h("div.card",
      h("h2", "Procès-verbaux d'effacement"),
      d.historique.length ? h("div.scroll", h("table.simple",
        h("thead", h("tr", ["N°", "Date", "Dossiers", "Pièces", "Archives", "Copie de sécurité", ""].map((x) => h("th", x)))),
        h("tbody", d.historique.map((r) => h("tr",
          h("td.nowrap", r.numero), h("td.nowrap", dateFR(r.at)), h("td", String(r.dossiers)), h("td", String(r.pieces)),
          h("td", (r.archives || []).join(", ") || "—"),
          h("td.small", r.copie_detruite ? `Détruite le ${dateFR(r.copie_detruite)}` : `Gardée jusqu'au ${dateFR(r.copie_expire)}`),
          h("td", h("button.small", { onclick: async () => { try { await download(`/conservation/pv/${encodeURIComponent(r.numero)}`); } catch (e) { showError(e); } } }, "Procès-verbal (PDF)")))))))
        : h("p.muted", "Aucun effacement pour l'instant.")));
}
