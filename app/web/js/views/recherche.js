// Onglet Recherche (3.30) : retrouver une pièce par les mots ou les numéros écrits dessus. L'aperçu s'ouvre à la bonne page,
// passage surligné. La demande n'est jamais mise dans l'adresse (elle peut contenir un nom ou un numéro).
import { api, h, fill, put, showError, dateFR } from "../core.js";
import { emptyState } from "../motion.js";
import { openPreview, closePreview } from "../preview.js";

const memo = { q: "", scope: "" };                  // gardé tant que l'application reste ouverte (retour depuis une fiche)
let timer, seq = 0;

export function ask(q) { memo.q = q; }              // depuis la recherche rapide (Ctrl K)
export function forget() { memo.q = ""; memo.scope = ""; }
export function leave() { clearTimeout(timer); seq++; closePreview(); }

const SCOPES = [["", "Toutes les pièces lues"], ["dossiers", "Pièces des enseignants"], ["libres", "Non attribuées et réserve"]];
const nf = (n) => Number(n).toLocaleString("fr-FR");

export async function render(main) {
  const input = h("input#srch-q", { type: "search", value: memo.q, maxlength: 200, autocomplete: "off", spellcheck: "false",
    placeholder: "Mot, établissement, spécialité, n° de CIN, RIB…", "aria-label": "Rechercher dans le texte des pièces" });
  const scope = h("select#srch-scope", { "aria-label": "Pièces concernées", onchange: () => { memo.scope = scope.value; if (input.value.trim()) run(); } },
    SCOPES.map(([v, l]) => h("option", { value: v, selected: v === memo.scope }, l)));
  const state = h("p.small.muted#srch-state");
  const out = h("div#srch-out", { "aria-live": "polite" });
  const form = h("form.row.srch-form", { role: "search", onsubmit: (e) => { e.preventDefault(); run(); } },
    input, scope, h("button.primary", { type: "submit", id: "srch-go" }, "Rechercher"));
  put(main, h("h1", "Recherche dans les pièces"),
    h("div.card", form,
      h("p.small.muted", "Tous les mots doivent être sur la même page ; le début d'un mot suffit. Mettez une expression entre guillemets pour ",
        "la chercher telle quelle : « \"faculté de médecine\" ». Accents, majuscules et formes des lettres arabes sont ignorés."),
      state), out);
  const showState = (s) => {
    state.textContent = s.en_attente ? `Préparation de la recherche en cours : encore ${nf(s.en_attente)} pièce(s) à ajouter. Les résultats peuvent être incomplets.`
      : `${nf(s.indexees)} pièce(s) lue(s), ${nf(s.pages_indexees)} page(s) consultables.`;
  };
  async function refresh() {
    clearTimeout(timer);
    try {
      const s = await api("/search/status");
      if (!state.isConnected) return;
      showState(s);
      timer = setTimeout(refresh, s.en_attente ? 3000 : 20000);
    } catch { /* l'écran reste utilisable */ }
  }
  async function run() {
    const q = input.value.trim(), my = ++seq;
    memo.q = q;
    closePreview();
    if (!q) return fill(out);
    fill(out, h("p.muted", "Recherche…"));
    try {
      const r = await api("/search", { method: "POST", body: { q, scope: scope.value } });
      if (my !== seq) return;
      showState(r);
      results(out, r, q);
    } catch (e) { if (my === seq) { fill(out); showError(e); } }
  }
  refresh();
  if (memo.q) await run();
  else input.focus();
}

const owner = (r) => r.enseignants.length ? r.enseignants.map((t, i) => [i ? ", " : "", h("a", { href: `#/fiche?id=${t.id}` }, `${t.nom} ${t.prenom}`),
  t.departement ? h("span.muted", ` – ${t.departement}`) : null, t.status === "sorti" ? h("span.muted", " (sorti du SI)") : null])
  : h("span.badge.sorti", r.reserve ? "En réserve" : "Non attribuée");

function results(out, r, q) {
  if (!r.rows.length) return fill(out, h("div.card", emptyState("link", "Aucune pièce trouvée.",
    r.en_attente ? "La préparation de la recherche n'est pas terminée : réessayez dans quelques minutes."
      : "Essayez un seul mot, ou le début du mot. Les pièces pas encore lues par l'OCR ne sont pas cherchées.")));
  const items = r.rows.map((x) => ({ ...x, hl: q }));
  const cards = [];
  function open(i) {
    openPreview({
      items: items.slice(), index: i, label: "Aperçu de la pièce trouvée",
      onShow: (x) => cards.forEach((c, k) => { c.classList.toggle("previewing", items[k].id === x.id); if (items[k].id === x.id) c.scrollIntoView({ block: "nearest" }); }),
      onClose: () => cards.forEach((c) => c.classList.remove("previewing")),
      actions: (x) => h("div.row", x.enseignants.length
        ? x.enseignants.map((t) => h("button", { onclick: () => { location.hash = `#/fiche?id=${t.id}`; } }, `Ouvrir la fiche de ${t.nom} ${t.prenom}`))
        : h("button", { onclick: () => { location.hash = "#/imports"; } }, "Rattacher depuis l'onglet Imports")),
    });
  }
  const line = (x, i) => {
    const others = x.pages.filter((p) => p !== x.page);
    const el = h("li.srch-hit", { "data-id": x.id },
      h("div.srch-top", h("button.linklike.srch-open", { onclick: () => open(i), title: "Afficher la page trouvée" }, h("b", x.type || "Pièce"), ` · page ${x.page}`),
        x.approchant ? h("span.badge.modifie", { title: "Un mot de la page ressemble à votre recherche (faute de lecture possible)" }, "Approchant") : null,
        h("span.srch-owner", owner(x))),
      h("p.srch-text", { dir: "auto" }, x.extrait.map((s) => s.hit ? h("mark", s.t) : s.t)),
      h("p.small.muted", x.rel_path, others.length ? ` · aussi page ${others.slice(0, 8).join(", ")}${others.length > 8 ? "…" : ""}` : "",
        ` · reçue le ${dateFR(x.created_at)}`));
    cards.push(el);
    return el;
  };
  const title = r.exacts ? `${nf(r.exacts)} pièce(s) trouvée(s)` : "Aucune pièce avec ces mots exacts";
  fill(out, h("div.card", h("h2", title), r.approchants ? h("p.small", `${nf(r.approchants)} pièce(s) contiennent un mot très proche (faute de lecture possible) : elles sont marquées « Approchant ».`) : null,
    r.total > r.rows.length ? h("p.small.muted", `Les ${r.rows.length} plus pertinentes sont affichées : ajoutez un mot pour préciser.`) : null,
    h("ol.srch-list", items.map(line)),
    h("p.small.muted", "Dans les extraits, les CIN, RIB et autres longs numéros sont masqués, sauf les 4 derniers caractères.")));
}
