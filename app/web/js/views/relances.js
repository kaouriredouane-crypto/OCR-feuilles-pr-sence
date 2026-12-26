// Onglet Relances (3.18, D-127) : dossiers non validés auxquels il manque des pièces (ou dont une pièce n'est pas conforme),
// lettres PDF / Word en français, arabe ou anglais (au choix à chaque relance), courriel prérempli, suivi à 8 jours.
// Chaque relance est tracée (journal des opérations, annulable) ; elle ne modifie aucune valeur du dossier.
// 3.25 (D-134) : boucle relance → réception → re-vérification (réponses à revoir, relance n° 2, sans réponse).
// 3.37 (D-155) : destinataire au choix — la scolarité (état des pièces manquantes, relance_scolarite.js) ou les enseignants.
import { api, h, fill, put, toast, showError, filterQuery, getFilters, setFilters, modal, download, icon } from "../core.js";
import { markShared, emptyState } from "../motion.js";
import { etatTools, etatsCard } from "./relance_scolarite.js";

const DEST = [["scolarite", "La scolarité", "Un état des pièces manquantes ; elle relance les enseignants"],
  ["enseignants", "Les enseignants, directement", "Une lettre ou un courriel par enseignant"]];
let dest = "scolarite";
let periods = [];
let refreshBar = null;     // met à jour le filtre global affiché en haut
let data = null;
let langs = null;          // langues choisies pour cette séance
let show = "tous";         // tous | afaire | jamais | reponses | suivante | sans
const picked = new Set();
let listCard, toolCard, etats;

const STATE_CLASS = { "en retard": "ko", "en attente": "av", "complète": "ok" };
const STAGE_CLASS = { reponse: "ok", a_lire: "av", partielle: "av", retard: "ko", attente: "av", sans_reponse: "ko" };
const VIEWS = [["tous", "Pièces à fournir"], ["afaire", "À relancer maintenant"], ["jamais", "Jamais relancés"], ["reponses", "Réponses reçues – à revoir"],
  ["suivante", "À relancer de nouveau"], ["sans", "Sans réponse"]];
const inView = (x, v) => v === "tous" ? x.items.length > 0
  : v === "afaire" ? x.items.length > 0 && !x.non_lu && (!x.stage || ["partielle", "retard"].includes(x.stage)) : v === "jamais" ? !x.stage && x.items.length > 0
  : v === "reponses" ? ["reponse", "a_lire"].includes(x.stage)
    : v === "suivante" ? ["partielle", "retard"].includes(x.stage) : x.stage === "sans_reponse";

/** Cases à cocher des langues (au moins une). */
export function langPicker(all, chosen, onChange) {
  return h("div.rl-langs", { role: "group", "aria-label": "Langues de la relance" }, h("span.muted", "Langue(s) : "),
    Object.entries(all).map(([k, label]) => {
      const cb = h("input", { type: "checkbox", value: k, checked: chosen.includes(k) });
      cb.addEventListener("change", () => {
        const next = Object.keys(all).filter((x) => (x === k ? cb.checked : chosen.includes(x)));
        if (!next.length) { cb.checked = true; return toast("Choisissez au moins une langue.", "error"); }
        chosen.splice(0, chosen.length, ...next); onChange && onChange(chosen);
      });
      return h("label.rl-lang", cb, " ", label);
    }));
}

/** Lettres PDF ou Word pour une liste d'enseignants (la relance est enregistrée). */
export async function letters(ids, lgs, format) {
  try {
    const name = await download("/relances/letters", { teacher_ids: ids, langs: lgs, format, record: true });
    toast(`${name} : relance enregistrée (échéance dans le délai réglé).`, "ok");
    return true;
  } catch (e) { showError(e); return false; }
}

/** Courriel prérempli : texte à relire, ouverture de la messagerie de l'ordinateur, trace de l'envoi. */
export async function mail(tid, lgs) {
  let m;
  try { m = await api(`/relances/mail/${tid}?langs=${encodeURIComponent(lgs.join(","))}`); } catch (e) { return showError(e); }
  const to = h("input", { value: m.to || "", placeholder: "adresse@exemple.ma", "aria-label": "Destinataire" });
  const subj = h("input", { value: m.subject, "aria-label": "Objet" });
  const body = h("textarea.rl-body", { rows: 14, "aria-label": "Texte du courriel" }, m.body);
  const copy = async () => {
    const txt = `${subj.value}\n\n${body.value}`;
    try { await navigator.clipboard.writeText(txt); } catch { body.select(); document.execCommand("copy"); }
    toast("Texte copié : collez-le dans votre messagerie.", "ok");
  };
  const v = await modal("Relance par courriel", h("div.rl-mail",
    h("label", "À ", to), h("label", "Objet ", subj), body,
    h("p.small.muted", "La relance n'est enregistrée que si vous choisissez « Ouvrir la messagerie » ou « Copié, c'est envoyé ». ",
      "Si le texte n'apparaît pas en entier dans la messagerie, copiez-le."),
    h("button", { type: "button", onclick: copy }, "Copier le texte")),
  [{ label: "Annuler", value: false }, { label: "Copié, c'est envoyé", value: "copie" },
    { label: "Ouvrir la messagerie", value: "ouvrir", primary: true }]);
  if (!v) return false;
  if (v === "ouvrir") {
    const href = `mailto:${encodeURIComponent(to.value.trim())}?subject=${encodeURIComponent(subj.value)}&body=${encodeURIComponent(body.value)}`;
    const a = h("a", { href }); document.body.append(a); a.click(); a.remove();
  }
  try {
    const r = await api(`/relances/mail/${tid}`, { method: "POST", body: { langs: lgs } });
    toast(`Relance enregistrée : échéance le ${r.due.split("-").reverse().join("/")}.`, "ok");
    return true;
  } catch (e) { showError(e); return false; }
}

export const stateCell = (x) => x.stage
  ? h("span", h("span.rl-state." + STAGE_CLASS[x.stage], x.stage_label),
    h("div.small.muted", (x.canal === "scolarite" ? `Signalé à la scolarité le ${x.last} (état ${x.etat})` : `Relancé le ${x.last}`)
      + (x.rang > 1 ? `, relance n° ${x.rang} (1re le ${x.premiere})` : "") + `, échéance ${x.due}`),
    x.non_lu && x.stage !== "a_lire" ? h("div.small.muted", "Pièces reçues, pas encore lues") : null,
    x.received ? h("div.small.muted", `${x.received} pièce(s) reçue(s) depuis`) : null)
  : x.state
    ? h("span", h("span.rl-state." + STATE_CLASS[x.state], x.state), h("div.small.muted", `Relancé le ${x.last}, échéance ${x.due}`))
    : h("span.muted", x.non_lu ? "Pièces reçues, pas encore lues" : "Jamais relancé");

export async function render(main, ctx = {}) {
  const q = new URLSearchParams(location.hash.split("?")[1] || "");
  const v = q.get("vue"), d = q.get("dest");                                       // liens depuis l'Accueil (3.25, 3.37)
  if (v && VIEWS.some(([k]) => k === v)) show = v;
  if (d && DEST.some(([k]) => k === d)) dest = d;
  refreshBar = ctx.refreshFilters || null;
  try { periods = (await api("/periods/settings")).annees; } catch { periods = []; }
  toolCard = h("div.card"); listCard = h("div.card"); etats = h("div");
  put(main, h("h1", "Relances"),
    h("p.muted", "Les dossiers non validés auxquels il manque une pièce, ou dont une pièce n'est pas conforme. Les pièces reçues des ",
      "dossiers relancés sont lues en premier ; le suivi indique ensuite si la réponse est complète, partielle ou absente. ",
      "Une relance ne modifie jamais les valeurs du dossier."),
    toolCard, etats, listCard);
  await refresh();
}

async function refresh() {
  const f = getFilters();
  try { data = await api("/relances?" + filterQuery({ departement: f.departement, pole: f.pole, periode: f.periode })); }
  catch (e) { return showError(e); }
  if (!langs) langs = [...data.settings.langs];
  const ids = new Set(data.items.map((x) => x.teacher_id));
  [...picked].forEach((id) => { if (!ids.has(id)) picked.delete(id); });
  const n = Object.fromEntries(VIEWS.map(([k]) => [k, data.items.filter((x) => inView(x, k)).length]));
  const scope = h("select#rl-scope", { onchange: async (e) => {
    setFilters({ ...getFilters(), periode: e.target.value }); picked.clear(); if (refreshBar) refreshBar(); await refresh(); } },
  [["", "Toute la base"], ["courante", "Actifs de la période en cours"], ...periods.flatMap((y) =>
    [[`A:${y}`, `Actifs de l'année ${y}`], [`S:${y}:S1`, `Actifs de ${y} – S1`], [`S:${y}:S2`, `Actifs de ${y} – S2`]])]
    .map(([k, l]) => h("option", { value: k, selected: (f.periode || "") === k }, l)));
  const extra = [f.departement && `département « ${f.departement} »`, f.pole && `pôle « ${f.pole} »`].filter(Boolean).join(", ");
  fill(toolCard, h("div.rl-dest", { role: "radiogroup", "aria-label": "Qui relancer" }, h("h2", "Qui relancer ?"),
    h("div.rl-dests", DEST.map(([k, t, sub]) => h("label.rl-destopt" + (dest === k ? ".on" : ""),
      h("input", { type: "radio", name: "rl-dest", value: k, checked: dest === k, onchange: () => { dest = k; refresh(); } }),
      h("span", h("b", t), h("span.small.muted", sub)))))),
    h("label.field.rl-scope", { for: "rl-scope" }, "Périmètre", scope, extra ? h("small", `Filtre global : ${extra}`) : null),
    h("div.kpis", VIEWS.map(([k, label]) =>
      h("div.kpi.clic" + (show === k ? ".actif" : ""), { role: "button", tabindex: 0, "data-show": k,
        onclick: () => { show = k; refresh(); }, onkeydown: (e) => { if (e.key === "Enter") { show = k; refresh(); } } },
      h("b", n[k]), h("span", label)))),
    dest === "scolarite" ? etatTools({ data, filters: f, picked, done: async () => { picked.clear(); await refresh(); } })
      : langPicker(data.langs, langs));
  fill(etats, dest === "scolarite" ? h("p.muted", "Chargement des états transmis…") : null);
  drawList();
  if (dest === "scolarite") fill(etats, await etatsCard(data));
}

function drawList() {
  const rows = data.items.filter((x) => inView(x, show));
  const review = show === "reponses";
  const scol = dest === "scolarite";
  const count = h("span.muted");
  const sync = () => { count.textContent = picked.size ? `${picked.size} sélectionné(s)` : "Aucun sélectionné"; };
  const all = h("input", { type: "checkbox", "aria-label": "Tout sélectionner",
    checked: rows.length > 0 && rows.every((x) => picked.has(x.teacher_id)) });
  all.addEventListener("change", () => {
    rows.forEach((x) => (all.checked ? picked.add(x.teacher_id) : picked.delete(x.teacher_id)));
    tbody.querySelectorAll("input[type=checkbox]").forEach((c) => { c.checked = all.checked; }); sync();
  });
  const act = async (fmt) => {
    if (!picked.size) return toast("Cochez au moins un enseignant.", "error");
    if (await letters([...picked], langs, fmt)) { picked.clear(); refresh(); }
  };
  const tbody = h("tbody", rows.map((x) => {
    const cb = h("input", { type: "checkbox", checked: picked.has(x.teacher_id), "aria-label": `Choisir ${x.nom} ${x.prenom}` });
    cb.addEventListener("change", () => { cb.checked ? picked.add(x.teacher_id) : picked.delete(x.teacher_id); sync(); });
    return h("tr", { "data-id": x.teacher_id },
      h("td", cb),
      h("td", h("a", { href: `#/fiche?id=${x.teacher_id}`, onclick: (e) => markShared(e.currentTarget) }, `${x.nom} ${x.prenom}`),
        h("div.small.muted", x.departement || "")),
      h("td", x.items.length ? h("ul.rl-items", x.items.map((c) => h("li", (scol ? data.labels_scolarite : data.labels)[c] || c)))
        : h("span.rl-state.ok", "Plus rien à fournir")),
      h("td", stateCell(x)),
      review || !x.items.length ? h("td.nowrap", h("button.small", { onclick: () => { location.hash = `#/fiche?id=${x.teacher_id}`; } },
        x.stage === "a_lire" ? "Voir la fiche" : "Revoir et valider")) : scol ? h("td") : h("td.nowrap",
        h("button.small", { title: x.email ? `Courriel à ${x.email}` : "Aucune adresse dans le fichier SI : à saisir",
          onclick: async () => { if (await mail(x.teacher_id, langs)) refresh(); } }, icon("mail"), " Courriel"),
        h("button.small", { onclick: () => letters([x.teacher_id], langs, "pdf").then((ok) => ok && refresh()) },
          x.rang_direct ? `Lettre (relance n° ${x.rang_direct + 1})` : "Lettre")));
  }));
  sync();
  fill(listCard,
    h("div.row", h("h2", { style: "flex:1;margin:0" }, Object.fromEntries(VIEWS)[show] + ` (${rows.length})`),
      review ? null : [count, scol ? h("span.small.muted", "Cochez pour limiter l'état à quelques enseignants.") : null, scol ? null :
        h("button.primary", { onclick: () => act("pdf") }, icon("down"), " Lettres PDF"),
        scol ? null : h("button", { onclick: () => act("docx") }, icon("down"), " Lettres Word")]),
    review ? h("p.small.muted", "Toutes les pièces demandées sont arrivées et ont été lues (ou sont en cours de lecture). Ouvrez la fiche, ",
      "vérifiez les pièces, puis validez le dossier : il sort alors de cette liste. Rien n'est validé automatiquement.") : null,
    show === "sans" ? h("p.small.muted", "Ces dossiers ont reçu le nombre de relances réglé dans Paramètres › Relances sans réponse complète, ",
      "et l'échéance de la dernière est dépassée. Une anomalie « Relances sans réponse » est ouverte dans À traiter : à régler autrement ",
      "(appel, chef de département…).") : null,
    rows.length ? h("div.scroll", { style: "max-height:65vh;margin-top:.5rem" }, h("table.simple.rl-table",
      h("thead", h("tr", h("th", all), ["Enseignant", review ? "Encore à fournir" : "À fournir", "Suivi", ""].map((t) => h("th", t)))), tbody))
      : emptyState("done", review ? "Aucune réponse à revoir" : "Personne à relancer", show === "tous"
        ? "Aucun dossier non validé n'a de pièce manquante ou non conforme pour ce filtre."
        : "Aucun dossier dans cette catégorie."));
}
