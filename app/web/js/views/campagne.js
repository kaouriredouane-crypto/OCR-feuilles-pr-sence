// Parcours de campagne de l'Accueil (3.37, D-155) : six étapes, ce qu'il reste à chacune et le bouton qui ouvre la bonne liste.
// Rien n'est bloquant. Le périmètre est celui du filtre global : la liste ouverte contient exactement les dossiers comptés.
import { api, h, fill, dateFR, icon, getFilters, setFilters } from "../core.js";

const QUESTIONS = ["non_attribues", "doublons", "profils", "reserve", "rattachements", "conflits"];
const pl = (n, one, many) => `${n} ${n > 1 ? many : one}`;

function build(c, todo) {
  const q = todo.filter((t) => QUESTIONS.includes(t.key) && t.n > 0);
  const nq = q.reduce((a, t) => a + t.n, 0);
  const i = c.importer, r = c.relancer;
  return [
    { t: "Importer", ok: !!(i.extrait && i.pieces), left: !i.extrait ? "Extrait SI à importer" : !i.pieces ? "Pièces à importer" : null,
      sub: [i.extrait && `Extrait SI du ${dateFR(i.extrait)}`, i.pieces && `pièces du ${dateFR(i.pieces)}`].filter(Boolean).join(", "),
      href: "#/imports", action: "Importer" },
    { t: "Régler les questions", n: nq, left: pl(nq, "question d'import", "questions d'import"), done: "Aucune question en attente",
      links: q.map((t) => [t.href, `${t.n} ${t.label}`]), href: q.length ? q[0].href : "#/imports", action: "Répondre" },
    { t: "Lire les pièces", n: c.lire.n, left: pl(c.lire.n, "dossier à lire", "dossiers à lire"), done: "Tout est lu",
      sub: c.lire.n > c.lire.jamais ? `dont ${c.lire.n - c.lire.jamais} avec de nouvelles pièces` : "", href: "#/traitement", action: "Lancer la lecture" },
    { t: "Vérifier et valider", n: c.verifier.n, left: pl(c.verifier.n, "dossier à vérifier", "dossiers à vérifier"), done: "Rien à vérifier",
      sub: c.verifier.bloquants ? `dont ${c.verifier.bloquants} avec une anomalie bloquante` : "", href: "#/enseignants?kpi=a_verifier", action: "Vérifier" },
    { t: "Relancer", n: r.n, left: pl(r.n, "dossier à relancer", "dossiers à relancer"), done: "Personne à relancer",
      sub: [r.attente && `${r.attente} en attente de réponse`, r.sans_reponse && `${r.sans_reponse} sans réponse`].filter(Boolean).join(", "),
      href: "#/relances?dest=scolarite&vue=afaire", action: "Préparer l'état" },
    { t: "Exporter pour paiement", final: true, ok: c.total > 0 && c.exporter.n === c.total,
      left: pl(c.exporter.n, "dossier prêt", "dossiers prêts") + ` sur ${c.total}`, sub: `${c.exporter.valides} validé(s)`, href: "#/exports", action: "Exporter" },
  ];
}

export function campaignSection(todo, onScope) {
  const box = h("section.home-section.camp", { "aria-label": "Parcours de campagne" }, h("p.muted", "Calcul du parcours…"));
  draw(box, todo, onScope);
  return box;
}

async function draw(box, todo, onScope) {
  let c, per;
  try { per = await api("/periods/settings"); } catch { per = { annees: [] }; }
  if (getFilters().periode === undefined && per.listes_annee_courante) setFilters({ ...getFilters(), periode: "courante" });   // comme le filtre global
  const f = getFilters();
  const q = new URLSearchParams();
  for (const k of ["departement", "pole", "periode"]) if (f[k]) q.set(k, f[k]);
  try { c = await api("/campaign?" + q); }
  catch (e) { fill(box, h("p.muted", "Parcours indisponible : " + e.message)); return; }
  const steps = build(c, todo);
  steps.forEach((s) => { if (s.ok === undefined) s.ok = !s.n && c.total > 0; });
  const cur = steps.findIndex((s) => !s.ok);                      // première étape où il reste quelque chose
  const opts = [["", "Toute la base"], ["courante", "Actifs de la période en cours"],
    ...per.annees.flatMap((y) => [[`A:${y}`, `Année ${y}`], [`S:${y}:S1`, `${y} – S1`], [`S:${y}:S2`, `${y} – S2`]])];
  const scope = h("select#camp-scope", { onchange: (e) => { setFilters({ ...getFilters(), periode: e.target.value }); if (onScope) onScope(); draw(box, todo, onScope); } },
    opts.map(([k, l]) => h("option", { value: k, selected: (f.periode || "") === k }, l)));
  const extra = [f.departement, f.pole].filter(Boolean).join(", ");
  fill(box, h("div.camp-head", h("h2.home-h2", "Votre campagne"),
    h("label.small", "Périmètre ", scope, extra ? h("span.muted", ` ${extra}`) : null)),
  h("ol.camp-steps", steps.map((s, i) => h("li.camp-step" + (s.ok ? ".ok" : i === cur ? ".cur" : ""), { "data-step": i + 1 },
    h("span.camp-num", { "aria-hidden": "true" }, s.ok ? icon("check") : String(i + 1)),
    h("h3", s.t, h("span.sr-only", s.ok ? " : à jour" : i === cur ? " : étape en cours" : "")),
    h("p.camp-left", s.ok && s.done ? s.done : s.left || "À jour"),
    s.sub ? h("p.small.muted", s.sub) : null,
    s.links && s.links.length > 1 ? h("ul.camp-links", s.links.map(([href, l]) => h("li", h("a", { href }, l)))) : null,
    h("a.btn" + (i === cur ? ".primary" : ""), { href: s.href, "aria-label": `${s.action} (étape ${i + 1})` }, s.ok ? "Ouvrir" : s.action)))));
}
