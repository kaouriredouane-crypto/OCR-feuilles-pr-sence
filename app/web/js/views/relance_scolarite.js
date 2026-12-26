// Relance de la scolarité (3.37, D-155) : état numéroté des enseignants à qui il manque des pièces, états déjà transmis et
// réponses reçues. Rien n'est envoyé : l'état est un fichier à joindre au courriel préparé.
import { api, h, toast, showError, modal, download, icon } from "../core.js";

let org = null;            // organisation choisie pour cette séance

const orgPicker = (data) => {
  org = org || data.settings.organisation;
  return h("select.rl-org", { "aria-label": "Organisation de l'état", onchange: (e) => { org = e.target.value; } },
    Object.entries(data.organisations).map(([k, l]) => h("option", { value: k, selected: k === org }, l)));
};
const scopeOf = (filters, picked) => ({ departement: filters.departement || null, pole: filters.pole || null,
  periode: filters.periode || null, teacher_ids: picked.size ? [...picked] : null });

async function file(path, body) {
  try { toast(`Fichier « ${await download(path, body)} » téléchargé.`, "ok"); } catch (e) { showError(e); }
}

/** Bouton principal : résumé de ce que contiendra l'état, aperçu, puis enregistrement. */
export function etatTools({ data, filters, picked, done }) {
  const prepare = async () => {
    const scope = scopeOf(filters, picked);
    let s;
    try { s = await api("/relances/scolarite/resume", { method: "POST", body: scope }); } catch (e) { return showError(e); }
    const later = [s.non_lus ? `${s.non_lus} dossier(s) ont reçu des pièces qui ne sont pas encore lues` : null,
      s.jamais_lus ? `${s.jamais_lus} dossier(s) n'ont jamais été lus` : null].filter(Boolean);
    const warn = later.length ? h("div.notice.warn", h("p", later.join(" et "), " : ils ne figurent pas dans l'état. ",
      h("a", { href: "#/traitement", onclick: () => document.querySelector(".modal-bg")?.remove() }, "Lancer la lecture d'abord"))) : null;
    if (!s.n) {
      await modal("État pour la scolarité", h("div", h("p", "Aucune pièce manquante à signaler dans ce périmètre."), warn));
      return;
    }
    const ok = await modal("État pour la scolarité", h("div.rl-etat",
      h("p", h("b", `${s.n} enseignant(s), ${s.pieces} pièce(s) à fournir`)),
      h("p", s.perimetre),
      h("p", s.deja ? `${s.nouveaux} nouveau(x), ${s.deja} déjà signalé(s) à la scolarité et toujours incomplet(s).` : "Première demande pour tous."),
      warn,
      h("label.field", "Organisation", orgPicker(data)),
      h("button", { type: "button", onclick: () => file("/relances/scolarite/apercu", { ...scope, format: "pdf", organisation: org }) },
        "Aperçu PDF (rien n'est enregistré)"),
      h("p.small.muted", "« Enregistrer l'état » lui donne un numéro et démarre le suivi : la date limite est fixée au délai réglé dans ",
        "Paramètres. Annulable depuis le journal des opérations.")),
    [{ label: "Annuler", value: false }, { label: "Enregistrer l'état", value: true, primary: true }]);
    if (!ok) return;
    try {
      const r = await api("/relances/scolarite", { method: "POST", body: scope });
      toast(`État ${r.numero} enregistré : téléchargez-le, puis envoyez-le à la scolarité.`, "ok");
      await done();
      document.querySelector("#rl-etats")?.scrollIntoView({ block: "nearest" });
    } catch (e) { showError(e); }
  };
  return h("div.row.rl-tools", h("button.primary#rl-prepare", { type: "button", onclick: prepare }, "Préparer l'état pour la scolarité"),
    h("span.small.muted", "Tous les enseignants du périmètre à qui il manque des pièces, ou seulement ceux que vous cochez."));
}

/** Courriel d'accompagnement : le fichier est à joindre à la main (une messagerie ne l'accepte pas depuis un lien). */
async function mail(numero) {
  let m;
  try { m = await api(`/relances/scolarite/${encodeURIComponent(numero)}/courriel`); } catch (e) { return showError(e); }
  const to = h("input", { value: m.to, placeholder: "adresse@exemple.ma", "aria-label": "Destinataire" });
  const subj = h("input", { value: m.subject, "aria-label": "Objet" });
  const body = h("textarea.rl-body", { rows: 12, "aria-label": "Texte du courriel" }, m.body);
  const copy = async () => {
    try { await navigator.clipboard.writeText(`${subj.value}\n\n${body.value}`); } catch { body.select(); document.execCommand("copy"); }
    toast("Texte copié : collez-le dans votre messagerie.", "ok");
  };
  const v = await modal(`Courriel pour l'état ${numero}`, h("div.rl-mail",
    h("div.notice.warn", h("p", "Pensez à joindre le fichier de l'état (Excel ou PDF) avant d'envoyer.")),
    h("label", "À ", to), h("label", "Objet ", subj), body,
    h("button", { type: "button", onclick: copy }, "Copier le texte")),
  [{ label: "Fermer", value: false }, { label: "Ouvrir la messagerie", value: true, primary: true }]);
  if (!v) return;
  const a = h("a", { href: `mailto:${encodeURIComponent(to.value.trim())}?subject=${encodeURIComponent(subj.value)}&body=${encodeURIComponent(body.value)}` });
  document.body.append(a); a.click(); a.remove();
}

/** États transmis : où en sont les réponses, fichiers à retélécharger à l'identique. */
export async function etatsCard(data) {
  let list;
  try { list = (await api("/relances/scolarite")).etats; } catch (e) { showError(e); return null; }
  if (!list.length) return null;
  const get = (e, format) => file(`/relances/scolarite/${encodeURIComponent(e.numero)}/fichier`, { format, organisation: org });
  const row = (e) => h("tr", { "data-etat": e.numero },
    h("td", h("b", e.numero), h("div.small.muted", `le ${e.le}`)),
    h("td", e.perimetre, h("div.small.muted", `${e.n} enseignant(s), ${e.pieces} pièce(s)`)),
    h("td", h("span.rl-state." + (!e.restantes ? "ok" : e.retard ? "ko" : "av"),
      !e.restantes ? "Tout est réglé" : e.retard ? "En retard" : "En attente"),
    h("div.small.muted", `${e.complets} réglé(s), ${e.partiels} partiel(s), ${e.attente} sans réponse · échéance ${e.due}`)),
    h("td.nowrap", h("button.small", { onclick: () => get(e, "xlsx") }, icon("down"), " Excel"),
      h("button.small", { onclick: () => get(e, "pdf") }, icon("down"), " PDF"),
      h("button.small", { onclick: () => mail(e.numero) }, icon("mail"), " Courriel")));
  const table = (rows) => h("table.simple.rl-etats", h("thead", h("tr", ["État", "Contenu", "Réponses", "Fichiers"].map((t) => h("th", t)))), h("tbody", rows.map(row)));
  return h("div.card#rl-etats", h("div.row", h("h2", { style: "flex:1;margin:0" }, "États transmis à la scolarité"),
    h("label.small", "Organisation des fichiers ", orgPicker(data))),
  h("div.scroll", table(list.slice(0, 3))),
  list.length > 3 ? h("details", h("summary", `États plus anciens (${list.length - 3})`), h("div.scroll", table(list.slice(3)))) : null);
}
