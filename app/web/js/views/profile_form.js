// Formulaire « profil enseignant » (3.5, D-095 ; 3.31, D-144) : seuls le nom et le prénom sont obligatoires. Les autres
// champs proposent les valeurs déjà utilisées ; on peut en taper une nouvelle (sauf le grade : table des grades).
import { api, h, modal, showError } from "../core.js";

const who = (t) => `${t.nom} ${t.prenom}${t.departement ? " – " + t.departement : ""}${t.status === "sorti" ? " (sorti)" : ""}`;

/** Un profil à ce nom existe déjà : demande s'il s'agit d'une autre personne. */
export function confirmHomonyms(list) {
  return modal("Un profil à ce nom existe déjà", h("div",
    h("ul", list.map((t) => h("li", h("a", { href: `#/fiche?id=${t.id}`, target: "_blank" }, who(t))))),
    h("p", "S'il s'agit de la même personne, ne créez pas de second profil : rattachez-lui plutôt les fichiers.")),
  [{ label: "Annuler", value: false, primary: true }, { label: "C'est une autre personne : créer", value: true }]);
}

/** Affiche le formulaire ; send(valeurs, homonymeConfirmé) crée le profil et renvoie les homonymes éventuels.
 *  En cas d'erreur, le formulaire revient avec la saisie. Renvoie true si le profil est créé. */
export async function profileForm(title, initial, send, intro, { edit = false } = {}) {
  let opt = { departements: [], poles: [], specialites: [], grades: [] };
  try { opt = await api("/profile-options"); } catch { /* listes indisponibles : saisie libre */ }
  const f = {};
  const field = (k, label, values) => {
    f[k] = h("input", { id: `nt-${k}`, maxlength: 120, value: initial[k] || "", autocomplete: "off", list: values ? `nt-l-${k}` : null });
    return h("label.field", { for: `nt-${k}` }, label, f[k],
      values ? h("datalist", { id: `nt-l-${k}` }, values.map((v) => h("option", { value: v }))) : null);
  };
  f.grade_si = h("select", { id: "nt-grade_si" }, h("option", { value: "" }, "—"), opt.grades.map((g) => h("option", { value: g }, g)));
  f.statut_si = h("select", { id: "nt-statut_si" }, ["Vacataire", "Permanent"].map((x) => h("option", { value: x }, x)));
  if (initial.grade_si && !opt.grades.includes(initial.grade_si)) f.grade_si.append(h("option", { value: initial.grade_si }, initial.grade_si));
  f.grade_si.value = initial.grade_si || "";
  if (initial.statut_si) f.statut_si.value = initial.statut_si;
  const body = h("div.form-grid",
    intro ? h("div.span2", intro) : null,
    field("nom", "Nom *"), field("prenom", "Prénom *"), field("cin", "N° de CIN"), field("matricule", "Matricule"),
    field("departement", "Département d'attache", opt.departements), field("pole", "Pôle", opt.poles),
    edit ? null : field("specialite", "Spécialité", opt.specialites),
    h("label.field", { for: "nt-grade_si" }, "Grade (table des grades)", f.grade_si),
    h("label.field", { for: "nt-statut_si" }, "Statut", f.statut_si),
    h("p.small.muted.span2", `Seuls le nom et le prénom sont obligatoires. Département, pôle${edit ? "" : ", spécialité"} : choisissez dans la liste ou `,
      "tapez une nouvelle valeur. Dès qu'un extrait SI contient la même personne (même identifiant, ou mêmes nom et prénom), ",
      "ce profil devient celui du SI."));
  let confirmed = false;
  for (;;) {
    if (!confirmed && !await modal(title, body, [{ label: "Annuler" }, { label: edit ? "Enregistrer" : "Créer le profil", primary: true, value: true }])) return false;
    try {
      const homonyms = await send(Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value])), confirmed);
      if (!homonyms) return true;
      if (!await confirmHomonyms(homonyms)) continue;
      confirmed = true;
    } catch (e) { showError(e); confirmed = false; }
  }
}
