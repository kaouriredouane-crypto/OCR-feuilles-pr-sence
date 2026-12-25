// Outils communs : appels API (avec jeton CSRF), création d'éléments, messages, fenêtres, formats français.
import { keepPlace } from "./scrollkeep.js";

export const S = { csrf: null, session: null, onAuthLost: null };

export async function api(path, opts = {}) {
  const o = { method: opts.method || "GET", headers: { ...(opts.headers || {}) }, credentials: "same-origin" };
  if (o.method !== "GET") {
    if (S.csrf) o.headers["X-CSRF-Token"] = S.csrf;
    o.headers["X-Requested-With"] = "cd";
  }
  if (opts.form) o.body = opts.form;
  else if (opts.body !== undefined) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(opts.body); }
  // délai maximal (phase 2, D-113) : plus aucun bouton ne tourne sans fin. 5 min par défaut ; aucun pour les envois
  // de fichiers (leur durée dépend de la taille) ; opts.timeout en millisecondes pour un appel particulier.
  const limit = opts.timeout !== undefined ? opts.timeout : (opts.form ? 0 : 300000);
  const ctl = limit ? new AbortController() : null;
  const timer = ctl ? setTimeout(() => ctl.abort(), limit) : null;
  if (ctl) o.signal = ctl.signal;
  let r;
  try { r = await fetch("/api" + path, o); }
  catch (e) {
    if (ctl && ctl.signal.aborted) {
      const m = Math.round(limit / 60000);
      const err = new Error(`Le serveur n'a pas répondu en ${m >= 1 ? m + " min" : Math.round(limit / 1000) + " s"}. `
        + "L'opération continue peut-être en arrière-plan : patientez puis actualisez la page (F5). "
        + "Si cela se répète : Paramètres › Diagnostic.");
      err.code = "timeout";
      throw err;
    }
    throw new Error("Le serveur ne répond pas. L'application est-elle toujours ouverte ?");
  } finally { if (timer) clearTimeout(timer); }
  if (opts.raw) {
    if (!r.ok) throw new Error((await safeJson(r)).detail || `Erreur ${r.status}`);
    return r;
  }
  const data = await safeJson(r);
  if (r.status === 401 && data.code === "auth" && S.onAuthLost) { S.onAuthLost(); }
  if (!r.ok) { const e = new Error(data.detail || `Erreur ${r.status}`); e.status = r.status; e.code = data.code; throw e; }
  return data;
}
async function safeJson(r) { try { return await r.json(); } catch { return {}; } }

// ---- erreurs de l'écran (phase 2, D-113) : enregistrées dans le journal technique du serveur (masquées) et signalées
// une fois, au lieu d'un écran qui reste figé sans explication.
let lastErrorToast = 0;
export function reportClientError(kind, message, extra = {}) {
  const view = (location.hash.replace(/^#\//, "") || "accueil").split("?")[0];
  const body = { kind, message: String(message || "").slice(0, 500), view, ...extra };
  try {
    fetch("/api/client-error", { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-Requested-With": "cd" }, body: JSON.stringify(body) }).catch(() => {});
  } catch { /* jamais bloquant */ }
  if (Date.now() - lastErrorToast > 10000 && document.getElementById("toasts")) {
    lastErrorToast = Date.now();
    toast("Une erreur inattendue s'est produite dans l'écran (elle est enregistrée). Actualisez la page (F5) ; si cela se répète : Paramètres › Diagnostic › Rapport d'incident.", "error");
  }
}
export function installErrorCapture() {
  window.addEventListener("error", (e) => {
    if (!e.error && !e.message) return;                   // ressource introuvable (image…) : pas une erreur de code
    if (/^ResizeObserver loop/.test(e.message || "")) return;   // avertissement bénin du navigateur, pas une erreur
    reportClientError("fenêtre", e.message, { source: e.filename, line: e.lineno, col: e.colno,
      stack: e.error && e.error.stack ? String(e.error.stack).slice(0, 2000) : undefined });
  });
  window.addEventListener("unhandledrejection", (e) => {
    const r = e.reason;
    reportClientError("promesse", r && r.message ? r.message : String(r),
      { stack: r && r.stack ? String(r.stack).slice(0, 2000) : undefined });
  });
}

// h("div.card#id", {attr}, enfants…)
export function h(sel, attrs, ...kids) {
  const m = sel.match(/^([a-z0-9]+)?((?:[.#][\w-]+)*)$/i);
  const el = document.createElement((m && m[1]) || "div");
  if (m && m[2]) for (const p of m[2].match(/[.#][\w-]+/g)) p[0] === "." ? el.classList.add(p.slice(1)) : (el.id = p.slice(1));
  if (attrs !== null && attrs !== undefined && (typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs))) { kids.unshift(attrs); attrs = null; }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "text") el.textContent = v;
    else if (k === "value") el.value = v;
    else if (k === "checked" || k === "disabled" || k === "selected") el[k] = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(Infinity)) if (c !== null && c !== undefined && c !== false) el.append(c instanceof Node ? c : String(c));
  // accessibilité (phase 5) : colonne d'actions sans titre → titre lu par le lecteur d'écran seulement ;
  // zone à défilement → atteignable au clavier (flèches pour la faire défiler)
  if (el.tagName === "TH" && !el.firstChild) el.append(h("span.sr-only", "Actions"));
  if (el.classList.contains("scroll") && !el.hasAttribute("tabindex")) el.tabIndex = 0;
  return el;
}
export const clear = (el) => { while (el.firstChild) el.firstChild.remove(); return el; };
// ajoute des enfants en ignorant null / undefined / false (append natif écrirait « null »)
export function put(el, ...kids) {
  for (const c of kids.flat(Infinity)) if (c !== null && c !== undefined && c !== false) el.append(c instanceof Node ? c : String(c));
  return el;
}
// redessine une zone en gardant la place de l'utilisateur dans la page et dans les listes (3.34.4, D-152)
export const fill = (el, ...kids) => { keepPlace(el); return put(clear(el), ...kids); };

export function toast(msg, kind = "") {
  const t = h("div.toast" + (kind ? "." + kind : ""), msg);
  const box = document.getElementById("toasts");
  box.append(t);
  while (box.children.length > 3) box.firstElementChild.remove();      // pas d'empilement sur les fenêtres
  setTimeout(() => t.remove(), kind === "error" ? 9000 : 5000);
}
export function showError(e) { toast(e.message || String(e), "error"); }

export function modal(title, body, actions = [{ label: "Fermer" }]) {
  return new Promise((resolve) => {
    const bg = h("div.modal-bg");
    const close = (v) => { bg.remove(); resolve(v); };
    const box = h("div.modal", { role: "dialog", "aria-modal": "true", "aria-label": title },
      h("h2", title), body,
      h("div.actions", actions.map((a) => h("button" + (a.primary ? ".primary" : "") + (a.danger ? ".danger" : ""),
        { onclick: () => close(a.value) }, a.label))));
    bg.append(box);
    bg.addEventListener("keydown", (e) => { if (e.key === "Escape") close(undefined); });
    document.body.append(bg);
    const b = box.querySelector("button.primary") || box.querySelector("button");
    if (b) b.focus();
  });
}
export const confirmBox = (title, text, okLabel = "Confirmer", danger = false) =>
  modal(title, h("p", text), [{ label: "Annuler", value: false }, { label: okLabel, value: true, primary: !danger, danger }]);

// ---- formats français
export function dateFR(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return d.toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit", year: "numeric" });
}
export function dateTimeFR(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return dateFR(iso) + " " + d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}
export const pct = (v) => (v === null || v === undefined || v === "") ? "" : `${v} %`;
export function sizeFR(b) {
  if (!b && b !== 0) return "";
  const u = ["o", "Ko", "Mo", "Go"]; let i = 0; let v = b;
  while (v >= 1024 && i < 3) { v /= 1024; i++; }
  return `${v.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} ${u[i]}`;
}
export function duration(s) {
  if (s === null || s === undefined) return "calcul en cours…";
  if (s < 60) return "moins d'une minute";
  const m = Math.round(s / 60);
  return m < 60 ? `environ ${m} min` : `environ ${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
}

// téléchargement d'un fichier renvoyé par l'API (export)
export async function download(path, body) {
  const r = await api(path, { method: "POST", body, raw: true });
  const cd = r.headers.get("content-disposition") || "";
  const m = cd.match(/filename\*=utf-8''([^;]+)|filename="?([^";]+)"?/i);
  const name = m ? decodeURIComponent(m[1] || m[2]) : "export.xlsx";
  const blob = await r.blob();
  const a = h("a", { href: URL.createObjectURL(blob), download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  return name;
}

// ---- filtre global (conservé d'un onglet à l'autre)
const FKEY = "cd-filtres";
export function getFilters() {
  try { return { status: "actif", segment: "vacataires", ...JSON.parse(sessionStorage.getItem(FKEY) || "{}") }; }
  catch { return { status: "actif", segment: "vacataires" }; }
}
export function setFilters(f) { try { sessionStorage.setItem(FKEY, JSON.stringify(f)); } catch { /* ignoré */ } }
export function filterQuery(f = getFilters()) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v) p.set(k, v);
  return p.toString();
}

export const STATUS_ICON = { ok: "✓", ko: "✗", av: "⚠", absent: "✗", corrige: "✎" };
// 3.12 (D-120) : statut de contrôle en pastille (icône dans une pastille + texte ; jamais la couleur seule)
const PILL_GLYPH = { ok: "✓", ko: "✕", av: "!", absent: "✕", corrige: "✎" };
const PILL_SR = { ok: "conforme", ko: "non conforme", av: "à vérifier", absent: "absent", corrige: "corrigé" };
export function pill(st, text) {
  if (!st || !PILL_GLYPH[st]) return h("span", text);
  return h("span.pill.p-" + st, h("i", { "aria-hidden": "true" }, PILL_GLYPH[st]), h("span.sr-only", PILL_SR[st] + " : "), h("span.pill-t", text));
}
export function scoreBar(v) {
  const n = Number(v);
  if (v === null || v === undefined || v === "" || Number.isNaN(n)) return h("span", v === null || v === undefined ? "" : String(v));
  const c = n >= 80 ? "hi" : n >= 50 ? "mid" : "lo";
  return h("span.score-cell", h("span.score-bar." + c, { "aria-hidden": "true" }, h("i", { style: `width:${Math.max(0, Math.min(100, n))}%` })), `${n} %`);
}
export const BADGE_CLASS = { "Nouveau": "nouveau", "Modifié SI": "modifie", "Sorti": "sorti", "Validé": "valide", "Corrigé": "corrige",
  "Validé puis modifié": "valide-modifie", "Validé – heures à confirmer": "valide-modifie", "Actif période en cours": "periode", "Ajouté à la main": "manuel", "Doublon probable": "doublon" };
export const badge = (b) => h("span.badge." + (BADGE_CLASS[b] || "sorti"), b);

// envoi d'un fichier en flux (PUT, corps brut) avec suivi de progression
export function putFile(path, blob, onProgress) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("PUT", "/api" + path);
    if (S.csrf) x.setRequestHeader("X-CSRF-Token", S.csrf);
    x.setRequestHeader("X-Requested-With", "cd");
    x.setRequestHeader("Content-Type", "application/octet-stream");
    if (onProgress) x.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded, e.total); };
    x.onload = () => {
      let d = {};
      try { d = JSON.parse(x.responseText); } catch { /* vide */ }
      if (x.status === 401 && S.onAuthLost) S.onAuthLost();
      x.status < 300 ? resolve(d) : reject(new Error(d.detail || `Erreur ${x.status}`));
    };
    x.onerror = () => reject(new Error("Envoi interrompu. L'application est-elle toujours ouverte ?"));
    x.send(blob);
  });
}

// ---- apparence (Paramètres) : couleur principale, thème, logo, nom affiché
function shade(hex, f) {
  const n = parseInt(hex.slice(1), 16);
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => Math.round(f < 0 ? v * (1 + f) : v + (255 - v) * f));
  return "#" + c.map((v) => v.toString(16).padStart(2, "0")).join("");
}
// icône du jeu SVG embarqué dans index.html (trait 1,6 px, couleur du texte) ; remplace les caractères Unicode
// dont la taille et la graisse variaient selon la police Windows (D-109)
export function icon(name, cls = "") {
  const t = document.createElement("template");
  t.innerHTML = `<svg class="i ${cls}" aria-hidden="true" focusable="false"><use href="#i-${name}"></use></svg>`;
  return t.content.firstElementChild;
}

// thèmes au choix (D-109) : Majorelle, Merzouga, Tadelakt ; chacun en clair ou en sombre. La couleur principale vient du
// thème, sauf si l'utilisateur en a choisi une (primary_custom) : elle remplace alors l'accent et le bandeau de l'Accueil.
export const SKINS = [
  { id: "majorelle", label: "Majorelle", desc: "Bleu Majorelle profond, motif à huit branches.", sw: ["#2c2c9c", "#f2f1f6", "#16152b", "#0e0e1a"] },
  { id: "merzouga", label: "Merzouga", desc: "Sable chaud et prune profonde, dunes en filigrane.", sw: ["#5a2450", "#f6f1ea", "#2a1a24", "#17111a"] },
  { id: "tadelakt", label: "Tadelakt", desc: "Enduit de chaux et brun espresso, arcades en filigrane.", sw: ["#4b3a32", "#eeeae4", "#2b2420", "#141110"] },
];
// avant connexion, l'apparence n'est pas lisible (données chiffrées) : on reprend le dernier thème vu sur ce PC
export function restoreLook() {
  try {
    const l = JSON.parse(localStorage.getItem("cd-look") || "null");
    if (!l) return;
    if (SKINS.some((s) => s.id === l.skin)) document.documentElement.dataset.skin = l.skin;
    if (l.theme === "sombre") document.documentElement.dataset.theme = "sombre";
  } catch { /* ignoré */ }
}
export function applyAppearance(a) {
  if (!a) return;
  const root = document.documentElement;
  root.dataset.skin = SKINS.some((s) => s.id === a.skin) ? a.skin : "majorelle";
  root.dataset.bg = a.background === "uni" ? "uni" : "image";            // fond d'écran (3.5.3)
  if (a.theme === "sombre") root.dataset.theme = "sombre"; else delete root.dataset.theme;
  const custom = a.primary_custom && /^#[0-9a-f]{6}$/i.test(a.primary || "");
  for (const k of ["--primary", "--primary-dark", "--primary-light", "--hero"]) root.style.removeProperty(k);
  if (custom) {
    root.style.setProperty("--primary", a.primary);
    root.style.setProperty("--primary-dark", shade(a.primary, -0.25));
    root.style.setProperty("--hero", a.primary);
    if (a.theme !== "sombre") root.style.setProperty("--primary-light", shade(a.primary, 0.9));
  }
  try { localStorage.setItem("cd-look", JSON.stringify({ skin: root.dataset.skin, theme: a.theme === "sombre" ? "sombre" : "clair" })); }
  catch { /* stockage indisponible : la page de connexion prendra Majorelle clair */ }
  const logo = document.getElementById("brand-logo");
  if (logo) { if (a.logo) { logo.src = a.logo; logo.classList.remove("hidden"); } else { logo.removeAttribute("src"); logo.classList.add("hidden"); } }
  const t = document.getElementById("brand-title");
  if (t) t.textContent = a.title ? ` · ${a.title}` : "";
}


// ---- choix d'un enseignant (saisie + suggestions) : liste propre à chaque champ, libellés retenus (corrige le rattachement
// qui échouait quand le choix d'une suggestion relançait la recherche avec le libellé complet et vidait la liste)
export function teacherPicker(attrs = {}) {
  const listId = "tp-" + Math.random().toString(36).slice(2, 10);
  const dl = h("datalist", { id: listId });
  const known = new Map();                        // libellé affiché → identifiant
  const input = h("input", { list: listId, autocomplete: "off", placeholder: "Nom de l'enseignant…", ...attrs });
  const label = (t) => `${t.nom} ${t.prenom}${t.departement ? " – " + t.departement : ""}${t.status === "sorti" ? " (sorti)" : ""}`;
  let timer;
  input.addEventListener("input", () => {
    const v = input.value;
    if (known.has(v)) { input.dataset.id = known.get(v); return; }
    delete input.dataset.id;
    clearTimeout(timer);
    const q = v.split(" – ")[0].trim();
    if (q.length < 2) return;
    timer = setTimeout(async () => {
      try {
        const list = await api("/teachers/lookup?q=" + encodeURIComponent(q));
        list.forEach((t) => known.set(label(t), t.id));
        fill(dl, list.map((t) => h("option", { value: label(t) })));
        if (known.has(input.value)) input.dataset.id = known.get(input.value);
      } catch { /* suggestions indisponibles */ }
    }, 200);
  });
  // choisir un enseignant donné (suggestion cliquée) : libellé affiché + identifiant retenu
  const set = (t) => { const l = label(t); known.set(l, t.id); input.value = l; input.dataset.id = t.id; };
  return { el: h("span.tpicker", input, dl), input, set, id: () => Number(input.dataset.id || known.get(input.value) || 0) || null };
}

// ---- compteur animé (3.5) : les chiffres « montent » jusqu'à leur valeur ; immédiat si le mouvement réduit est demandé
export const reducedMotion = () => { try { return matchMedia("(prefers-reduced-motion: reduce)").matches; } catch { return false; } };
export function countUp(el, to, ms = 900) {
  const n = Number(to);
  if (reducedMotion() || !Number.isFinite(n) || n === 0) { el.textContent = String(to); return; }
  const t0 = performance.now();
  const step = (t) => {
    const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    el.textContent = String(Math.round(n * e));
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
