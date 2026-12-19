// Onglet Relances (3.18, D-127) : dossiers non validés auxquels il manque des pièces (ou dont une pièce n'est pas conforme),
// lettres PDF / Word en français, arabe ou anglais (au choix à chaque relance), courriel prérempli, suivi à 8 jours.
// Chaque relance est tracée (journal des opérations, annulable) ; elle ne modifie aucune valeur du dossier.
import { api, h, fill, put, toast, showError, filterQuery, getFilters, modal, download, icon } from "../core.js";
import { markShared, emptyState } from "../motion.js";

let data = null;
let langs = null;          // langues choisies pour cette séance
let show = "tous";         // tous | jamais | retard
const picked = new Set();
let listCard, toolCard;

const STATE_CLASS = { "en retard": "ko", "en attente": "av", "complète": "ok" };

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

export const stateCell = (x) => x.state
  ? h("span", h("span.rl-state." + STATE_CLASS[x.state], x.state === "en retard" ? "En retard" : x.state === "complète" ? "Complète" : "En attente"),
    h("div.small.muted", `Relancé le ${x.last}, échéance ${x.due}`))
  : h("span.muted", "Jamais relancé");

export async function render(main) {
  toolCard = h("div.card"); listCard = h("div.card");
  put(main, h("h1", "Relances"),
    h("p.muted", "Les dossiers non validés auxquels il manque une pièce, ou dont une pièce n'est pas conforme. Une lettre ou un ",
      "courriel par enseignant, dans la ou les langues choisies ; l'échéance est fixée au délai réglé dans Paramètres. ",
      "Une relance ne modifie jamais les valeurs du dossier. Le filtre global s'applique."),
    toolCard, listCard);
  await refresh();
}

async function refresh() {
  const f = getFilters();
  try { data = await api("/relances?" + filterQuery({ departement: f.departement, pole: f.pole, periode: f.periode })); }
  catch (e) { return showError(e); }
  if (!langs) langs = [...data.settings.langs];
  const ids = new Set(data.items.map((x) => x.teacher_id));
  [...picked].forEach((id) => { if (!ids.has(id)) picked.delete(id); });
  const n = { tous: data.items.length, jamais: data.items.filter((x) => !x.state).length,
    retard: data.items.filter((x) => x.state === "en retard").length };
  fill(toolCard, h("h2", "Dossiers à relancer"),
    h("div.kpis", [["tous", "Pièces à fournir"], ["jamais", "Jamais relancés"], ["retard", "Relances en retard"]].map(([k, label]) =>
      h("div.kpi.clic" + (show === k ? ".actif" : ""), { role: "button", tabindex: 0, "data-show": k,
        onclick: () => { show = k; refresh(); }, onkeydown: (e) => { if (e.key === "Enter") { show = k; refresh(); } } },
      h("b", n[k]), h("span", label)))),
    langPicker(data.langs, langs));
  drawList();
}

function drawList() {
  const rows = data.items.filter((x) => show === "tous" || (show === "jamais" ? !x.state : x.state === "en retard"));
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
      h("td", h("ul.rl-items", x.items.map((c) => h("li", data.labels[c] || c)))),
      h("td", stateCell(x)),
      h("td.nowrap",
        h("button.small", { title: x.email ? `Courriel à ${x.email}` : "Aucune adresse dans le fichier SI : à saisir",
          onclick: async () => { if (await mail(x.teacher_id, langs)) refresh(); } }, icon("mail"), " Courriel"),
        h("button.small", { onclick: () => letters([x.teacher_id], langs, "pdf").then((ok) => ok && refresh()) }, "Lettre")));
  }));
  sync();
  fill(listCard,
    h("div.row", h("h2", { style: "flex:1;margin:0" }, { tous: "Pièces à fournir", jamais: "Jamais relancés", retard: "Relances en retard" }[show] + ` (${rows.length})`),
      count,
      h("button.primary", { onclick: () => act("pdf") }, icon("down"), " Lettres PDF"),
      h("button", { onclick: () => act("docx") }, icon("down"), " Lettres Word")),
    rows.length ? h("div.scroll", { style: "max-height:65vh;margin-top:.5rem" }, h("table.simple.rl-table",
      h("thead", h("tr", h("th", all), ["Enseignant", "À fournir", "Suivi", ""].map((t) => h("th", t)))), tbody))
      : emptyState("done", "Personne à relancer", show === "tous"
        ? "Aucun dossier non validé n'a de pièce manquante ou non conforme pour ce filtre."
        : "Aucun dossier dans cette catégorie."));
}
