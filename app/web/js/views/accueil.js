// Rubrique Accueil (3.5, D-098) : la situation en un coup d'œil, façon page produit — message principal, anneaux de
// progression animés, « À faire maintenant » (liens directs), traitement en cours, raccourcis, activité récente.
import { api, h, put, dateFR, dateTimeFR, duration, countUp } from "../core.js";

let timer;
export function leave() { clearTimeout(timer); }

const DAYS = ["dimanche", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi"];
const MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];

function hello() {
  const d = new Date();
  const g = d.getHours() < 18 ? "Bonjour" : "Bonsoir";
  const day = DAYS[d.getDay()];
  return { greet: g, date: `${day[0].toUpperCase()}${day.slice(1)} ${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}` };
}

function ago(iso) {
  if (!iso) return null;
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 90) return "à l'instant";
  if (s < 3600) return `il y a ${Math.round(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.round(s / 3600)} h`;
  return `le ${dateFR(iso)}`;
}

function ring(x, i) {
  const r = 52, c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(100, x.value || 0));
  const t = document.createElement("template");
  t.innerHTML = `<svg viewBox="0 0 120 120" class="ring-svg" aria-hidden="true"><circle class="ring-track" cx="60" cy="60" r="${r}"></circle>` +
    `<circle class="ring-val" cx="60" cy="60" r="${r}" stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${c.toFixed(1)}"></circle></svg>`;
  const svg = t.content.firstElementChild;
  const num = h("b.ring-num", "0");
  const el = h("a.home-ring", { href: `#/enseignants?kpi=${x.kpi}`, style: `--i:${i}`, title: "Voir la liste exacte des enseignants" },
    h("div.ring-wrap", svg, h("div.ring-center", num, h("span", "%"))),
    h("div.ring-label", x.label), h("div.ring-sub", x.den !== null ? `${x.num} sur ${x.den}` : ""));
  requestAnimationFrame(() => requestAnimationFrame(() => {
    svg.querySelector(".ring-val").style.strokeDashoffset = (c * (1 - v / 100)).toFixed(1);
    countUp(num, v);
  }));
  return el;
}

const SHORTCUTS = [
  ["#/imports", "⇪", "Importer", "Extrait SI, pièces (ZIP ou dossier), fichiers non attribués et réserve"],
  ["#/traitement", "⚙", "Lecture OCR", "Lire les pièces, suivre l'avancement, reprendre après un arrêt"],
  ["#/enseignants", "☰", "Enseignants", "La grille complète, les filtres, la validation groupée"],
  ["#/tableau-de-bord", "▦", "Tableau de bord", "Indicateurs, analyses et note PDF de synthèse"],
  ["#/exports", "⇩", "Exports", "Format modèle OCR, exports personnalisés, modèles enregistrés"],
  ["#/operations", "↶", "Journal des opérations", "Annuler, rétablir ou modifier une action"],
];

export async function render(main) {
  let d;
  try { d = await api("/home"); } catch (e) { put(main, h("div.card", h("p", e.message))); return; }
  const hi = hello();
  const hero = Object.fromEntries(d.hero.map((x) => [x.kpi, x]));
  const prets = hero.prets_paiement;
  const todo = d.todo.filter((t) => t.n > 0);
  const first = todo[0];
  const title = !d.total ? "Bienvenue. Commençons par l'extrait SI."
    : prets && prets.value >= 100 ? "Tous les dossiers sont prêts pour paiement."
      : prets ? h("span", h("span.grad", `${prets.value} %`), " des dossiers sont prêts pour paiement.") : "Votre situation du jour.";
  const facts = [d.total ? `${d.total} vacataire(s) suivi(s)` : null, d.last_si ? `extrait SI du ${dateFR(d.last_si)}` : null,
    d.last_backup && d.last_backup.at ? `sauvegarde ${ago(d.last_backup.at)}` : null].filter(Boolean).join(" · ");

  const heroEl = h("section.home-hero",
    h("div.home-orbs", h("i"), h("i"), h("i")),
    h("p.home-eyebrow", `${hi.greet} · ${hi.date}`),
    h("h1.home-title", title),
    h("p.home-sub", facts || "Tout reste sur ce PC, chiffré, et chaque action peut être annulée."),
    h("div.home-cta",
      first ? h("a.btn.primary.lg", { href: first.href }, `${first.action} →`) : h("a.btn.primary.lg", { href: d.total ? "#/tableau-de-bord" : "#/imports" },
        d.total ? "Voir le tableau de bord →" : "Importer l'extrait SI →"),
      d.total ? h("a.btn.ghost.lg", { href: "#/tableau-de-bord" }, "Tableau de bord") : null));

  const live = h("div");
  const drawJob = (j) => {
    if (!j) { live.replaceChildren(); return; }
    const pc = j.files_total ? Math.round((100 * (j.files_done || 0)) / j.files_total) : (j.total ? Math.round((100 * (j.done || 0)) / j.total) : 0);
    live.replaceChildren(h("a.home-live", { href: "#/traitement" },
      h("span.live-dot"), h("b", j.state === "en pause" ? "Lecture OCR en pause" : "Lecture OCR en cours"),
      h("span.muted", ` · ${j.done || 0} / ${j.total || 0} dossier(s)${j.eta_seconds ? " · reste " + duration(j.eta_seconds) : ""}`),
      h("div.live-bar", h("i", { style: `width:${pc}%` }))));
  };
  drawJob(d.job);

  const rings = d.total ? h("section.home-rings",
    ["non_traites", "complets", "valides", "prets_paiement"].map((k, i) => hero[k] && ring(hero[k], i)).filter(Boolean)) : null;

  const todoEl = h("section.home-section",
    h("h2.home-h2", "À faire maintenant"),
    todo.length ? h("div.home-todo", todo.map((t, i) => h("a.todo-card." + t.key, { href: t.href, style: `--i:${i}` },
      h("b.todo-n", String(t.n)), h("span.todo-label", t.label), h("span.todo-action", `${t.action} →`))))
      : h("div.home-done", h("span.done-check", "✓"), h("div", h("b", "Tout est à jour."), h("p.muted", d.total ? "Aucune action en attente." : "Importez l'extrait SI pour commencer."))));

  const insightsEl = d.insights.length ? h("section.home-section",
    h("h2.home-h2", "Messages clés"),
    h("ul.home-insights", d.insights.map((x, i) => h("li", { style: `--i:${i}` }, h("i.tone." + x.tone), x.text)))) : null;

  const shortcuts = h("section.home-section",
    h("h2.home-h2", "Aller à"),
    h("div.home-tiles", SHORTCUTS.map(([href, ico, t, s], i) => h("a.home-tile", { href, style: `--i:${i}` },
      h("span.tile-ico", ico), h("b", t), h("span.muted", s)))));

  const recent = d.recent.length ? h("section.home-section",
    h("h2.home-h2", "Activité récente"),
    h("ol.home-timeline", d.recent.map((o) => h("li" + (o.state !== "active" ? ".undone" : ""),
      h("span.tl-when", dateTimeFR(o.at)), h("span.tl-kind", o.kind), h("span.tl-label", o.label)))),
    h("a.home-more", { href: "#/operations" }, "Tout le journal des opérations →")) : null;

  put(main, h("div.home", heroEl, live, rings, todoEl, h("div.home-split", insightsEl, recent), shortcuts,
    h("p.home-foot", h("span", "100 % local"), h("span", "chiffré"), h("span", "réversible"))));

  // suivi en direct du traitement OCR (texte seulement : la page ne bouge pas)
  const tick = async () => {
    if (!document.body.contains(live)) return;
    try { const r = await api("/home"); drawJob(r.job); if (r.job) timer = setTimeout(tick, 4000); } catch { /* plus tard */ }
  };
  if (d.job) timer = setTimeout(tick, 4000);
}
