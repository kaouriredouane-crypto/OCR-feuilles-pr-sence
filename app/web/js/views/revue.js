// Onglet Revue rapide (3.17, D-126) : un champ à la fois, pour tous les dossiers où sa valeur est « à vérifier ».
// Entrée = enregistrer la valeur affichée (acceptée ou corrigée) ; ↓ / J = passer ; ↑ / K = revenir ; C = corriger ;
// F = ouvrir la fiche ; 1 à 9 = choisir dans la liste. Chaque enregistrement est une correction annulable (journal).
import { renderHoursCard } from "./cloture.js";
import { api, h, fill, put, toast, showError, filterQuery, getFilters, pill } from "../core.js";
import { emptyState } from "../motion.js";

let field = "";            // champ revu
let items = [];            // file du champ
let pos = 0;               // dossier affiché
let choices = null;
let label = "";
let keyHandler = null;
let sumCard, workCard;
let done = 0;              // enregistrés pendant cette séance

export function leave() { if (keyHandler) document.removeEventListener("keydown", keyHandler); keyHandler = null; }

const fq = () => { const f = getFilters(); return filterQuery({ departement: f.departement, pole: f.pole, periode: f.periode }); };

export async function render(main) {
  const p = new URLSearchParams(location.hash.split("?")[1] || "");
  if (p.get("champ")) field = p.get("champ");
  sumCard = h("div.card"); workCard = h("div.card.revue");
  const hoursCard = h("div.card#heures-card", { hidden: true });
  put(main, h("h1", "Revue rapide"),
    h("p.muted", "Les valeurs « à vérifier » d'un même champ, dossier après dossier, avec l'extrait de la pièce. Les dossiers les plus ",
      "proches d'être complets passent d'abord ; les dossiers déjà validés ne sont pas proposés. Le filtre global s'applique."),
    hoursCard, sumCard, workCard);
  renderHoursCard(hoursCard).catch(showError);
  leave();
  keyHandler = onKey;
  document.addEventListener("keydown", keyHandler);
  await refreshSummary();
  if (field) await openField(field);
  else fill(workCard, h("p.muted", "Choisissez un champ ci-dessus pour commencer."));
}

async function refreshSummary() {
  const s = await api("/review/summary?" + fq());
  fill(sumCard, h("h2", "Valeurs à vérifier par champ"),
    s.length ? h("div.kpis", s.map((x) => h("div.kpi.clic" + (x.field === field ? ".actif" : ""),
      { role: "button", tabindex: 0, "data-field": x.field, onclick: () => openField(x.field),
        onkeydown: (e) => { if (e.key === "Enter") { e.stopPropagation(); openField(x.field); } } },
      h("b", x.count), h("span", x.label))))
      : emptyState("done", "Rien à vérifier", "Aucune valeur « à vérifier » dans les dossiers non validés pour ce filtre."));
  return s;
}

async function openField(f) {
  field = f; pos = 0; done = 0;
  history.replaceState(null, "", `#/revue?champ=${encodeURIComponent(f)}`);
  let q;
  try { q = await api(`/review/${encodeURIComponent(f)}?` + fq()); } catch (e) { return showError(e); }
  items = q.items; choices = q.choices; label = q.label;
  sumCard.querySelectorAll(".kpi").forEach((k) => k.classList.toggle("actif", k.dataset.field === f));
  show();
}

function finished() {
  fill(workCard, emptyState("done", `${label} : tout est revu`,
    `${done} valeur(s) enregistrée(s) pendant cette séance. Chaque enregistrement s'annule depuis le journal des opérations.`,
    h("button", { onclick: () => refreshSummary() }, "Voir les autres champs")));
}

async function show() {
  if (!items.length) { await refreshSummary(); return finished(); }
  pos = Math.max(0, Math.min(pos, items.length - 1));
  const it = items[pos];
  // verdicts (contrat, grade) : jamais de choix présélectionné — Entrée n'enregistre qu'un verdict choisi
  const editor = choices
    ? h("select#rv-value", { "aria-label": label },
      h("option", { value: "", selected: true }, "— choisissez après vérification —"),
      choices.map((c, i) => h("option", { value: c }, (i < 9 ? `${i + 1}. ` : "") + c)))
    : h("input#rv-value", { value: it.value || "", "aria-label": label, autocomplete: "off", spellcheck: "false" });
  editor.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); save(); }
    else if (e.key === "Escape") { editor.blur(); }
  });
  const zone = h("div.rv-zone", h("p.muted.small", "Recherche de la pièce…"));
  fill(workCard,
    h("div.rv-head",
      h("div", h("h2", { style: "margin:0" }, label, h("span.muted", ` · ${pos + 1} / ${items.length}`)),
        h("p.small.muted", { style: "margin:.2rem 0 0" }, done ? `${done} enregistrée(s) pendant cette séance` : "")),
      h("div.rv-who", h("a", { href: `#/fiche?id=${it.teacher_id}` }, `${it.nom || ""} ${it.prenom || ""}`),
        h("div.small.muted", [it.departement, it.grade_si].filter(Boolean).join(" · ")))),
    h("div.rv-body", zone, h("div.rv-side",
      h("div.rv-edit", h("label", { for: "rv-value" }, choices ? "Verdict" : "Valeur lue ", pill("av", choices ? `lu : ${it.value}` : "à vérifier")), editor),
      h("div.row.rv-actions",
        h("button.primary#rv-save", { onclick: save }, "✓ Enregistrer (Entrée)"),
        h("button#rv-skip", { onclick: () => move(1) }, "Passer (↓)"),
        h("button", { onclick: () => move(-1), disabled: pos === 0 }, "Précédent (↑)"),
        h("a.btn", { href: `#/fiche?id=${it.teacher_id}` }, "Ouvrir la fiche (F)")),
      h("p.small.muted", "Raccourcis : Entrée enregistre la valeur affichée · C pour la modifier · ↓ ou J passe · ↑ ou K revient",
        choices && choices.length <= 9 ? " · 1 à " + choices.length + " choisit dans la liste" : choices ? " · 1 à 9 choisit dans la liste" : "", "."))));
  loadZone(it, zone);
  prefetch(items[pos + 1]);
}

const zoneCache = new Map();
async function sourceOf(it) {
  const k = `${field}|${it.teacher_id}`;
  if (!zoneCache.has(k)) zoneCache.set(k, api(`/review/${encodeURIComponent(field)}/source/${it.teacher_id}`).catch(() => null));
  return zoneCache.get(k);
}
function zoneUrl(it, src) {
  const p = new URLSearchParams({ did: src.document_id, page: src.page, value: it.value || "" });
  return `/api/review/${encodeURIComponent(field)}/zone/${it.teacher_id}?${p}`;
}
async function prefetch(it) {
  if (!it) return;
  const src = await sourceOf(it);
  if (src) { const im = new Image(); im.src = zoneUrl(it, src); }
}
async function loadZone(it, zone) {
  const src = await sourceOf(it);
  if (items[pos] !== it) return;                         // on a déjà changé de dossier
  if (!src) {
    fill(zone, h("div.notice.warn", "Aucune pièce de ce type n'est rattachée à ce dossier : vérifiez sur la fiche (F)."));
    return;
  }
  const img = h("img", { alt: `Extrait de la pièce pour « ${label} »`, src: zoneUrl(it, src) });
  img.addEventListener("error", () => fill(zone, h("div.notice.warn", "Extrait indisponible pour cette pièce : ouvrez la fiche (F).")));
  fill(zone, img, h("p.small.muted", `Page ${src.page} de la pièce. Si la zone n'est pas repérée, la page entière est affichée.`));
}

function move(d) {
  if (!items.length) return;
  const n = pos + d;
  if (n < 0 || n >= items.length) { if (d > 0) toast("C'était le dernier dossier de la file.", ""); return; }
  pos = n; show();
}

async function save() {
  const it = items[pos];
  const ed = document.getElementById("rv-value");
  if (!it || !ed) return;
  const value = ed.value;
  if (choices && !value) { toast(`Choisissez le verdict dans la liste (1 à ${Math.min(9, choices.length)}) après avoir regardé la pièce.`, "error"); ed.focus(); return; }
  const btn = document.getElementById("rv-save");
  if (btn) btn.disabled = true;
  try {
    await api("/review", { method: "POST", body: { teacher_id: it.teacher_id, field, value, changed: value !== (it.value || "") } });
  } catch (e) { if (btn) btn.disabled = false; return showError(e); }
  done += 1;
  items.splice(pos, 1);
  toast(value !== (it.value || "") ? "Valeur corrigée." : "Valeur vérifiée.", "ok");
  const k = sumCard.querySelector(`.kpi[data-field="${field}"] b`);
  if (k) k.textContent = String(items.length);
  show();
}

function onKey(e) {
  const tag = document.activeElement && document.activeElement.tagName;
  if (["INPUT", "TEXTAREA", "SELECT"].includes(tag) || document.querySelector(".modal")) return;
  if (!items.length || !document.getElementById("rv-value")) return;
  const ed = document.getElementById("rv-value");
  if (e.key === "Enter" && !e.ctrlKey && document.activeElement.tagName !== "BUTTON" && document.activeElement.tagName !== "A") {
    e.preventDefault(); save();
  } else if (e.key === "ArrowDown" || e.key === "j" || e.key === "J") { e.preventDefault(); move(1); }
  else if (e.key === "ArrowUp" || e.key === "k" || e.key === "K") { e.preventDefault(); move(-1); }
  else if (e.key === "c" || e.key === "C") { e.preventDefault(); ed.focus(); if (ed.select) ed.select(); }
  else if (e.key === "f" || e.key === "F") { e.preventDefault(); location.hash = `#/fiche?id=${items[pos].teacher_id}`; }
  else if (choices && /^[1-9]$/.test(e.key) && Number(e.key) <= choices.length) {
    e.preventDefault(); ed.value = choices[Number(e.key) - 1];
  }
}
