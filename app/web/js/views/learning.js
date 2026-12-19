// Paramètres › Propositions (3.20, D-129) : ce que vos corrections suggèrent d'ajouter aux référentiels.
// Rien n'est appliqué sans « Accepter » ; l'effet sur les pages déjà lues est montré avant ; tout s'annule au journal.
import { api, h, fill, toast, showError, confirmBox, dateTimeFR, pill } from "../core.js";

const KIND_LABEL = { keywords: "Mot-clé de classement", filename_hints: "Indice du nom de fichier", banks: "Code banque" };

function evidence(p) {
  if (p.kind === "banks") {
    return [h("p", `Vous avez corrigé la banque en « ${p.name} » dans ${p.dossiers} dossiers dont le RIB commence par ${p.code}.`),
      h("p.small.muted", p.current ? `La table indique aujourd'hui « ${p.current} » pour ce code.` : "Ce code n'est pas dans la table des codes banques.")];
  }
  return [
    h("p", `${p.reclassees} page(s) reclassée(s) à la main en « ${p.type_label} » (${p.dossiers} dossiers), `,
      p.kind === "keywords" ? `contiennent « ${p.text} ».` : `dans des fichiers dont le nom contient « ${p.text} ».`),
    h("p.wl-effect", h("b", "Effet sur les pages déjà lues : "),
      pill("ok", `${p.fixed} page(s) reclassée(s) à la main auraient été bien classées`), " ",
      p.broken ? pill("av", `${p.broken} autre(s) page(s) changeraient de type`) : pill("ok", "aucune autre page ne change")),
    p.broken_examples && p.broken_examples.length ? h("ul.small", p.broken_examples.map((e) =>
      h("li", `${e.file} p.${e.page} (aujourd'hui « ${e.from} »)`))) : null,
    p.kind === "keywords" ? h("p.small.muted", `Poids proposé : ${p.weight} (même échelle que les mots-clés existants).`) : null,
  ];
}

function errorsText(errors) {
  return ["Erreurs de lecture fréquentes (corrections manuelles) :"].concat(errors.map((e) =>
    `- ${e.label} : ${e.n} correction(s)` +
    (e.subst.length ? ` ; caractères confondus : ${e.subst.map((x) => `${x.what} ×${x.n}`).join(", ")}` : "") +
    (e.pairs.length ? ` ; ${e.pairs.map((x) => `« ${x.read} » → « ${x.fixed} » ×${x.n}`).join(", ")}` : ""))).join("\n");
}

export async function renderLearning(body, refresh = false) {
  fill(body, h("div.card", h("p.muted", "Analyse de vos corrections et des pages déjà lues…")));
  let d;
  try { d = await api("/learning" + (refresh ? "?refresh=true" : ""), { timeout: 600000 }); } catch (e) { return showError(e); }
  const props = d.proposals.map((p) => h("div.card.wl-prop", { "data-id": p.id },
    h("div.row", h("span.badge.nouveau", KIND_LABEL[p.kind]), h("h3", { style: "margin:0;flex:1" }, p.title)),
    evidence(p),
    h("div.row",
      h("button.primary", { onclick: async (e) => {
        const btn = e.currentTarget;               // currentTarget n'existe plus après un await
        const ok = await confirmBox("Accepter la proposition", `« ${p.title} » sera ajouté au référentiel (nouvelle version, ` +
          "visible dans Paramètres › Référentiels). Vous pourrez l'annuler depuis le journal des opérations. Vos corrections " +
          "manuelles restent prioritaires.", "Accepter");
        if (!ok) return;
        btn.disabled = true;
        try {
          const r = await api("/learning/accept", { method: "POST", body: { id: p.id } });
          toast(`Accepté : ${r.comment}.`, "ok");
          await renderLearning(body);
          body.querySelector(".wl-after")?.replaceWith(recalcNotice());
        } catch (err) { showError(err); btn.disabled = false; }
      } }, "Accepter…"),
      h("button", { onclick: async () => {
        try { await api("/learning/dismiss", { method: "POST", body: { id: p.id } }); toast("Proposition écartée.", "ok"); await renderLearning(body); }
        catch (err) { showError(err); }
      } }, "Écarter"))));
  fill(body,
    h("div.card", h("h2", "Propositions tirées de vos corrections"),
      h("p.small.muted", `Quand vous corrigez la même chose dans au moins ${d.min} dossiers (type de page, banque), l'application `,
        "propose de l'ajouter aux référentiels pour que la lecture le fasse d'elle-même. Rien n'est appliqué sans votre accord ; ",
        "les règles du moteur ne changent pas, seules leurs listes."),
      h("div.row", h("span.small.muted", `Analysé le ${dateTimeFR(d.computed_at)} : ${d.pages} page(s) lue(s), dont ${d.reclassees} reclassée(s) à la main`,
        d.dismissed ? `, ${d.dismissed} proposition(s) écartée(s).` : "."),
      h("button.small", { onclick: () => renderLearning(body, true) }, "Analyser à nouveau"))),
    h("div.wl-after"),
    props.length ? props : h("div.card", h("p", pill("ok", "Aucune proposition pour l'instant.")),
      h("p.small.muted", "Les propositions apparaissent quand une même correction revient dans plusieurs dossiers.")),
    h("div.card", h("h2", "Erreurs de lecture fréquentes (information)"),
      h("p.small.muted", "Ce que vous corrigez le plus souvent : utile pour signaler au développeur ce que le moteur lit mal. ",
        "Aucun n° de CIN ni de RIB n'y figure, seulement les caractères confondus."),
      d.errors.length ? [h("table.simple.small", h("thead", h("tr", ["Champ", "Corrections", "Erreurs typiques"].map((x) => h("th", x)))),
        h("tbody", d.errors.map((e) => h("tr", h("td", e.label), h("td", e.n),
          h("td", e.subst.map((x) => h("span.wl-chip", `${x.what} ×${x.n}`)),
            e.pairs.map((x) => h("div", `« ${x.read} » → « ${x.fixed} » ×${x.n}`))))))),
      h("button.small", { onclick: async () => {
        const t = errorsText(d.errors);
        try { await navigator.clipboard.writeText(t); } catch { /* presse-papiers indisponible */ }
        toast("Liste copiée : collez-la dans votre message.", "ok");
      } }, "Copier la liste")]
        : h("p.muted", "Aucune correction de valeur lue pour l'instant.")));
}

function recalcNotice() {
  return h("div.notice.wl-after", h("b", "Référentiel mis à jour. "),
    "Les prochaines lectures en tiennent compte. Pour les dossiers déjà lus : ",
    h("button.small.primary", { onclick: async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      try { await api("/learning/recalc", { method: "POST" }); toast("Recalcul lancé (pièces déjà lues, sans OCR).", "ok"); location.hash = "#/traitement"; }
      catch (err) { showError(err); btn.disabled = false; }
    } }, "Recalculer les dossiers déjà lus"));
}
