// Fiches en double (3.35, D-153) : carte de l'onglet Imports et bandeau de la fiche. Toutes les fiches sont comparées en
// permanence ; rien n'est réuni sans réponse, et chaque réponse s'annule depuis le journal des opérations.
import { api, h, fill, put, toast, showError, confirmBox } from "../core.js";

const couple = (p) => [p.a.id, p.b.id];

/** Envoie la même réponse pour des paires. Renvoie le résultat, ou null. */
export async function decidePairs(list, state) {
  const same = state === "même personne";
  if (same && !await confirmBox("Réunir les fiches", `${list.length} paire(s) : les deux fiches deviennent une seule, avec le numéro du dernier extrait, ` +
    "toutes les pièces et vos corrections. Le dossier réuni est ensuite relu. Une seule opération, annulable dans « Opérations ».", "Réunir")) return null;
  try {
    const r = await api("/duplicates/decide", { method: "POST", body: { pairs: list.map(couple), state, read: same } });
    toast(same ? `${r.merged} personne(s) réunie(s) en une seule fiche.` : state === "à confirmer" ? "Paire de nouveau à confirmer." : `${r.n} réponse(s) enregistrée(s).`, "ok");
    if (r.reading && r.reading.message) toast(`Dossiers à relire ensuite dans l'onglet OCR : ${r.reading.message}`, "error");
    return r;
  } catch (e) { showError(e); return null; }
}

const person = (t) => h("div", h("a", { href: `#/fiche?id=${t.id}` }, h("b", `${t.nom} ${t.prenom}`)),
  h("div.small.muted", [t.departement, t.cin ? `CIN ${t.cin}` : "sans CIN"].filter(Boolean).join(" · ")),
  h("div.small", `${t.marks.join(", ")} · ${t.pieces} pièce(s)`));

let listTurn = 0;
export async function renderDuplicates(card) {
  const turn = ++listTurn;                     // seule la dernière demande s'affiche
  let d, all;
  try { [d, all] = await Promise.all([api("/duplicate-pairs"), api("/duplicates")]); } catch (e) { return showError(e); }
  if (turn !== listTurn) return;
  const open = all.filter((x) => x.state === "à confirmer");
  const lost = open.filter((x) => x.todo === "écarté"), renamed = open.filter((x) => x.todo === "renommé");
  const changed = (r) => { if (r) document.dispatchEvent(new CustomEvent("doublons-decides")); };
  fill(card, h("h2", `Fiches en double probables (${d.pairs.length})`),
    lost.length ? h("div.notice.warn#dup-lost", h("b", `${lost.length} personne(s) du dernier extrait n'ont pas été importées. `),
      "Leur numéro est aussi celui d'une autre personne. ", h("b", "Importez de nouveau le même fichier"), " (carte 1, « Choisir le fichier ») : elles auront chacune leur fiche.",
      h("ul.small", lost.map((x) => h("li", `${x.nom} ${x.prenom}`)))) : null,
    renamed.length ? h("div.notice#dup-renamed", h("b", `${renamed.length} fiche(s) ont changé complètement de nom lors d'un import. `),
      "Ouvrez-les et vérifiez que les pièces et vos corrections sont bien celles de la personne affichée.",
      h("ul.small", renamed.map((x) => h("li", h("a", { href: `#/fiche?id=${x.teacher_a}` }, `${x.a_nom} ${x.a_prenom}`),
        x.details ? ` : ${x.details.ancien} → ${x.details.nouveau} ` : " ",
        h("button.small", { onclick: async () => {
          try { await api(`/duplicates/${x.id}`, { method: "PATCH", body: { state: "personnes différentes" } }); renderDuplicates(card); } catch (e) { showError(e); }
        } }, "Vérifié"))))) : null);
  if (d.pairs.length) put(card, table(d.pairs, changed));
  else put(card, h("p.muted", "Aucune fiche en double repérée. Toutes les fiches sont comparées en permanence."));
  if (d.different.length) put(card, h("details", { style: "margin-top:.8rem" }, h("summary", `Déclarées « personnes différentes » (${d.different.length})`),
    h("ul.small", d.different.map((p) => h("li", { "data-key": couple(p).join("-") }, `${p.a.nom} ${p.a.prenom} / ${p.b.nom} ${p.b.prenom} `,
      h("button.small", { onclick: async () => changed(await decidePairs([p], "à confirmer")) }, "Revoir"))))));
}

function table(pairs, changed) {
  const boxes = pairs.map((p) => h("input", { type: "checkbox", "aria-label": `Choisir ${p.b.nom} ${p.b.prenom}` }));
  const all = h("input#dup-all", { type: "checkbox", onchange: (e) => boxes.forEach((b, i) => { b.checked = e.target.checked && pairs[i].probable; }) });
  const send = async (state) => {
    const list = pairs.filter((_p, i) => boxes[i].checked);
    if (!list.length) return toast("Cochez d'abord les personnes concernées.", "error");
    changed(await decidePairs(list, state));
  };
  return h("div", h("p", "Chaque ligne montre deux fiches qui semblent désigner la même personne. Vérifiez, cochez, puis répondez. « Tout » ne coche que les cas les plus sûrs ; ",
    "les lignes « à vérifier » (homonymes ou noms seulement proches) se cochent une par une."),
  h("div.scroll.dup-list", h("table.simple",
    h("thead", h("tr", h("th", h("label", all, " Tout")), ["Fiche gardée", "Fiche à réunir", "Pourquoi"].map((t) => h("th", t)))),
    h("tbody", pairs.map((p, i) => h("tr", { "data-key": couple(p).join("-") }, h("td", boxes[i]), h("td", person(p.b)), h("td", person(p.a)),
      h("td.small", h("div", p.reason), p.differs.map((x) => h("div.sx-diff", x)), p.probable ? null : h("div", h("b", "à vérifier")))))))),
  h("div.row", { style: "margin-top:.6rem" },
    h("button.primary#dup-same", { onclick: () => send("même personne") }, "Même personne : réunir les cochés"),
    h("button#dup-diff", { onclick: () => send("personnes différentes") }, "Personnes différentes")));
}

/** Bandeau de la fiche : autre(s) fiche(s) de la même personne. go(id) ouvre la fiche gardée. */
export function twinBanner(pairs, tid, go) {
  if (!pairs || !pairs.length) return null;
  return h("div.notice.warn#twin-banner", h("b", pairs.some((p) => p.probable) ? "Cette personne a probablement une autre fiche" : "Une autre fiche porte un nom semblable"),
    pairs.map((p) => {
      const o = p.a.id === tid ? p.b : p.a;
      const answer = async (state) => { const r = await decidePairs([p], state); if (r) go(r.kept[0] || tid); };
      return h("div", { style: "margin-top:.4rem" }, person(o), h("div.small", [p.reason, ...p.differs].join(" · ")),
        h("div.row", { style: "margin-top:.3rem" }, h("button.small.primary", { onclick: () => answer("même personne") }, "Réunir les deux fiches"),
          h("button.small", { onclick: () => answer("personnes différentes") }, "Personnes différentes")));
    }));
}
