// Démarrage : création du compte / connexion, puis interface à onglets.
import { snapshot, restorePlace } from "./scrollkeep.js";
import { S, api, h, clear, toast, showError, modal, getFilters, setFilters, confirmBox, fill, applyAppearance, icon, restoreLook, installErrorCapture } from "./core.js";
import * as imports from "./views/imports.js";
import * as ocr from "./views/ocr.js";
import * as teachers from "./views/teachers.js";
import * as exportsView from "./views/exports.js";
import * as settings from "./views/settings.js";
import * as audit from "./views/audit.js";
import * as periodes from "./views/periodes.js";
import * as fiche from "./views/fiche.js";
import * as atraiter from "./views/atraiter.js";
import * as recherche from "./views/recherche.js";
import * as revue from "./views/revue.js";
import * as relances from "./views/relances.js";
import { startBadge, stopBadge } from "./views/watch.js";
import { startEcheancesBadge, stopEcheancesBadge } from "./views/echeances.js";
import { startUpdateBadge, stopUpdateBadge, showUpdateNotice } from "./views/update.js";
import * as dashboard from "./views/dashboard.js";
import * as partages from "./views/partages.js";
import * as operations from "./views/operations.js";
import * as accueil from "./views/accueil.js";
import { viewTransition, commandPalette } from "./motion.js";

// onglets regroupés par étape du travail (lecture plus rapide de la navigation)
const TABS = [
  { id: "accueil", label: "Accueil", short: "Accueil", ico: "home", view: accueil, group: "Pilotage" },
  { id: "tableau-de-bord", label: "Tableau de bord", short: "Tableau", ico: "chart", view: dashboard, group: "Pilotage" },
  { id: "imports", label: "Imports", short: "Imports", ico: "upload", view: imports, group: "Préparer" },
  { id: "traitement", label: "Traitement OCR", short: "OCR", ico: "scan", view: ocr, group: "Préparer" },
  { id: "periodes", label: "Périodes et autorisations", short: "Périodes", ico: "cal", view: periodes, group: "Préparer" },
  { id: "enseignants", label: "Enseignants", short: "Enseignants", ico: "users", view: teachers, group: "Contrôler" },
  { id: "fiche", label: "Fiche enseignant", short: "Fiche", ico: "file", view: fiche, group: "Contrôler" },
  { id: "a-traiter", label: "À traiter", short: "À traiter", ico: "flag", view: atraiter, group: "Contrôler" },
  { id: "revue", label: "Revue rapide", short: "Revue", ico: "check", view: revue, group: "Contrôler" },
  { id: "recherche", label: "Recherche dans les pièces", short: "Recherche", ico: "search", view: recherche, group: "Contrôler" },
  { id: "relances", label: "Relances", short: "Relances", ico: "mail", view: relances, group: "Contrôler" },
  { id: "exports", label: "Exports", short: "Exports", ico: "down", view: exportsView, group: "Diffuser" },
  { id: "partages", label: "Partages", short: "Partages", ico: "share", view: partages, group: "Diffuser" },
  { id: "parametres", label: "Paramètres", short: "Réglages", ico: "gear", view: settings, group: "Administrer" },
  { id: "operations", label: "Journal des opérations", short: "Opérations", ico: "undo", view: operations, group: "Administrer" },
  { id: "journal", label: "Journal d'audit", short: "Audit", ico: "audit", view: audit, group: "Administrer" },
];
const BRAND = "Contrôle des dossiers vacataires";

restoreLook();
const palette = commandPalette(TABS, recherche.ask);
const app = document.getElementById("app");
S.onAuthLost = () => { if (S.csrf) { S.csrf = null; toast("Session expirée : reconnectez-vous.", "error"); boot(); } };

async function boot() {
  try { S.session = await api("/session"); } catch (e) {
    fill(app, h("p.boot", e.message));
    if (e.code === "moving") setTimeout(boot, 3000);       // déplacement du dossier des données : on attend la fin
    return;
  }
  if (!S.session.initialized) return renderSetup();
  if (!S.session.authenticated) return renderLogin();
  S.csrf = S.session.csrf;
  renderShell();
}

// ------------------------------------------------------------------ première connexion
function renderSetup() {
  const pw = h("input", { type: "password", autocomplete: "new-password", required: true, id: "pw1" });
  const pw2 = h("input", { type: "password", autocomplete: "new-password", required: true, id: "pw2" });
  const form = h("form.card", {
    onsubmit: async (e) => {
      e.preventDefault();
      try {
        const r = await api("/auth/setup", { method: "POST", body: { password: pw.value, confirm: pw2.value } });
        S.csrf = r.csrf;
        await showRecoveryCode(r.recovery_code, true);
        boot();
      } catch (err) { showError(err); }
    },
  },
    h("h1", "Bienvenue"),
    h("p", "Choisissez le mot de passe qui protégera vos données. Elles sont chiffrées sur ce PC : sans ce mot de passe ",
      "(ou le code de secours qui va s'afficher), personne ne peut les lire."),
    h("label.field", { for: "pw1" }, "Mot de passe", h("small", `Au moins ${S.session.min_password} caractères. Une phrase est idéale (ex. « mon café du matin à 8h »).`), pw),
    h("label.field", { for: "pw2" }, "Confirmez le mot de passe", pw2),
    h("button.primary", { type: "submit" }, "Créer mon compte"));
  fill(app, authShell(form));
  pw.focus();
}

// page d'accueil (avant connexion) : présentation de l'application à gauche, formulaire à droite (empilés sur mobile)
function authShell(content) {
  const feat = (ico, title, text) => h("li", h("span.auth-ico", icon(ico)), h("div", h("b", title), h("span", text)));
  return h("div.auth",
    h("aside.auth-hero",
      h("div.auth-brand", h("span.brand-mark", { "aria-hidden": "true" }, icon("check")), h("span", BRAND)),
      h("div.auth-pitch",
        h("h2", "Des dossiers de vacataires contrôlés pièce par pièce."),
        h("p", "L'application lit les pièces (contrats, CIN, RIB, diplômes, autorisations), les compare à l'extrait du SI et vous montre ce qui manque ou ne concorde pas."),
        h("ul.auth-features",
          feat("scan", "Lecture automatique", "Signatures, légalisations, RIB et grades vérifiés, zone par zone."),
          feat("lock", "Vos données restent ici", "Chiffrées sur ce PC, sans aucune connexion à Internet."),
          feat("undo", "Chaque action est réversible", "Le journal des opérations permet d'annuler ou de modifier."))),
      h("p.auth-foot", `Version ${S.session ? S.session.version : ""} · 100 % local`)),
    h("main.auth-main", content));
}

export async function showRecoveryCode(code, first) {
  const body = h("div",
    h("p", first ? "Votre compte est créé. Voici votre " : "Voici votre nouveau ", h("b", "code de secours"),
      ". Il est affiché ", h("b", "une seule fois"), "."),
    h("div.code-box", code),
    h("div.notice.warn",
      h("p", h("b", "Imprimez-le ou recopiez-le, et rangez-le en lieu sûr (pas sur ce PC)."), " Il permet de choisir un nouveau ",
        "mot de passe si vous l'oubliez."),
      h("p", "Si vous perdez à la fois le mot de passe ET ce code, vos données sont irrécupérables (les pièces pourront être ",
        "relues par l'OCR, mais vos corrections et validations seront perdues).")),
    h("button", { onclick: () => window.print() }, "Imprimer"));
  await modal("Code de secours", body, [{ label: "J'ai noté mon code", primary: true }]);
}

// ------------------------------------------------------------------ connexion
function renderLogin(mode = "login") {
  if (mode === "recover") return renderRecover();
  const pw = h("input", { type: "password", autocomplete: "current-password", id: "pw" });
  const caps = h("div.small.caps.hidden", "⚠ La touche Verr. Maj est activée.");
  pw.addEventListener("keyup", (e) => caps.classList.toggle("hidden", !(e.getModifierState && e.getModifierState("CapsLock"))));
  const eye = h("button.icon", { type: "button", title: "Afficher / masquer le mot de passe", "aria-label": "Afficher le mot de passe",
    onclick: () => { pw.type = pw.type === "password" ? "text" : "password"; eye.textContent = pw.type === "password" ? "👁" : "🙈"; pw.focus(); } }, "👁");
  const form = h("form.card", {
    onsubmit: async (e) => {
      e.preventDefault();
      try { const r = await api("/auth/login", { method: "POST", body: { password: pw.value } }); S.csrf = r.csrf; boot(); }
      catch (err) { showError(err); pw.select(); }
    },
  },
    h("h1", "Connexion"),
    h("p.muted", "Saisissez votre mot de passe pour ouvrir vos données."),
    h("label.field", { for: "pw" }, "Mot de passe", h("div.pw-row", pw, eye), caps),
    h("div.row", h("button.primary", { type: "submit" }, "Se connecter"),
      h("a", { href: "#", onclick: (e) => { e.preventDefault(); renderRecover(); } }, "Mot de passe oublié ?")),
    h("p.small.muted", `Par sécurité, la session se ferme après ${S.session.idle_minutes} minutes d'inactivité ; `,
      "les traitements en cours continuent."));
  fill(app, authShell(form));
  pw.focus();
}

function renderRecover() {
  const code = h("input", { id: "rc", autocomplete: "off", placeholder: "XXXX-XXXX-XXXX-XXXX-XXXX-XXXX" });
  const pw = h("input", { type: "password", id: "np1", autocomplete: "new-password" });
  const pw2 = h("input", { type: "password", id: "np2", autocomplete: "new-password" });
  const form = h("form.card", {
    onsubmit: async (e) => {
      e.preventDefault();
      try {
        const r = await api("/auth/recover", { method: "POST", body: { code: code.value, password: pw.value, confirm: pw2.value } });
        S.csrf = r.csrf;
        await showRecoveryCode(r.recovery_code, false);
        boot();
      } catch (err) { showError(err); }
    },
  },
    h("h1", "Mot de passe oublié"),
    h("p", "Saisissez votre code de secours, puis choisissez un nouveau mot de passe. Un nouveau code de secours sera créé."),
    h("label.field", { for: "rc" }, "Code de secours", code),
    h("label.field", { for: "np1" }, "Nouveau mot de passe", h("small", `Au moins ${S.session.min_password} caractères.`), pw),
    h("label.field", { for: "np2" }, "Confirmez", pw2),
    h("div.row", h("button.primary", { type: "submit" }, "Valider"),
      h("a", { href: "#", onclick: (e) => { e.preventDefault(); renderLogin(); } }, "Retour")));
  fill(app, authShell(form));
  code.focus();
}

// ------------------------------------------------------------------ interface à onglets
let main, filtersBar;
function renderShell() {
  main = h("main#main", { tabindex: "-1" });
  filtersBar = h("div.filters", { role: "search", "aria-label": "Filtre global" });
  const groups = [];
  for (const t of TABS) {
    let g = groups.find((x) => x.name === t.group);
    if (!g) groups.push(g = { name: t.group, tabs: [] });
    g.tabs.push(t);
  }
  const nav = h("nav.nav#nav", { "aria-label": "Onglets" },
    h("a.rail-mark", { href: "#/accueil", title: BRAND, "aria-label": "Accueil" }, icon("check")),
    groups.map((g) => h("div.nav-group", h("div.nav-title", g.name), g.tabs.map((t) =>
      h("a", { href: "#/" + t.id, "data-tab": t.id, onclick: closeNav, title: t.label }, h("span.ico", icon(t.ico)), h("span.nav-label", t.label),
        h("span.nav-short", { "aria-hidden": "true" }, t.short),
        t.view.phase ? h("span.soon", `phase ${t.view.phase}`) : null)))),
    h("div.nav-mobile-actions",
      h("button", { onclick: logout }, "Se déconnecter"),
      h("button", { onclick: quitApp }, "Quitter l'application")));
  const menuBtn = h("button.icon.menu-btn", { type: "button", "aria-label": "Ouvrir le menu", "aria-controls": "nav", "aria-expanded": "false",
    onclick: () => toggleNav() }, icon("menu"));
  const layout = h("div.layout",
    h("header.topbar", menuBtn,
      h("span.brand-mark", { "aria-hidden": "true" }, icon("check")), h("img.logo.hidden#brand-logo", { alt: "Logo" }),
      h("span.brand", h("span.brand-name", BRAND), h("span#brand-title")), h("span.spacer"),
      h("button.top-action.top-search", { onclick: () => palette.open(), title: "Recherche rapide : fiche ou écran (Ctrl K)", "aria-keyshortcuts": "Control+K" },
        icon("search"), h("span", "Rechercher"), h("kbd", "Ctrl K")),
      h("button.top-action", { onclick: logout, title: "Fermer la session" }, icon("logout"), h("span", "Se déconnecter")),
      h("button.top-action", { onclick: quitApp, title: "Arrêter l'application (les traitements en cours reprendront au prochain lancement)" },
        icon("power"), h("span", "Quitter l'application"))),
    nav, h("div.nav-backdrop", { onclick: closeNav }), h("div.content", filtersBar, main),
    h("footer.footer", h("span", `Version ${S.session.version}`), h("span", "100 % local – aucune donnée ne quitte ce PC"),
      h("a", { href: "/guide", target: "_blank", rel: "noopener" }, "Guide d'utilisation (PDF)")));
  fill(app, layout);
  api("/appearance").then(applyAppearance).catch(() => { /* apparence par défaut */ });
  startBadge();                                   // 3.19 : changements du dossier Drive surveillé
  startUpdateBadge();                             // 3.21 : nouvelle version dans Téléchargements
  startEcheancesBadge();                          // 3.26 : échéances proches ou dépassées
  showUpdateNotice();                             // 3.21 : résultat de la mise à jour qui vient d'être faite
  window.onhashchange = route;
  renderFilters();
  route();
}

// menu latéral escamotable sur petit écran
function toggleNav(open) {
  const show = open ?? !document.body.classList.contains("nav-open");
  document.body.classList.toggle("nav-open", show);
  const b = document.querySelector(".menu-btn");
  if (b) { b.setAttribute("aria-expanded", String(show)); b.setAttribute("aria-label", show ? "Fermer le menu" : "Ouvrir le menu"); }
}
function closeNav() { toggleNav(false); }

async function renderFilters() {
  const f = getFilters();
  let opts = { departements: [], poles: [] };
  let per = { annees: [], listes_annee_courante: false, annee_courante: "" };
  try { [opts, per] = await Promise.all([api("/filters"), api("/periods/settings")]); } catch (e) { /* listes vides */ }
  // une liste d'activité existe pour l'année en cours : par défaut, on montre les actifs de la période en cours
  if (f.periode === undefined && per.listes_annee_courante) { f.periode = "courante"; setFilters(f); }
  const sel = (key, label, options) => h("label", label, h("select", {
    onchange: (e) => { setFilters({ ...getFilters(), [key]: e.target.value }); route(); },
  }, options.map(([v, l]) => h("option", { value: v, selected: (f[key] || "") === v }, l))));
  const n = ["departement", "pole", "periode", "since"].filter((k) => f[k]).length + (f.status && f.status !== "actif" ? 1 : 0) +
    (f.segment && f.segment !== "vacataires" ? 1 : 0);
  // sur mobile, le filtre se replie derrière un bouton (il occupait tout l'écran)
  const toggle = h("button.filters-toggle", { type: "button", "aria-expanded": "false", onclick: () => {
    const open = filtersBar.classList.toggle("open"); toggle.setAttribute("aria-expanded", String(open)); } },
  h("span", "Filtre global"), n ? h("span.badge.nouveau", `${n} actif${n > 1 ? "s" : ""}`) : h("span.muted.small", "aucun"), h("span.chev", { "aria-hidden": "true" }, "▾"));
  fill(filtersBar, toggle, h("div.filters-body",
    sel("departement", "Département d'attache", [["", "Tous"], ...opts.departements.map((d) => [d, d])]),
    sel("pole", "Pôle", [["", "Tous"], ...opts.poles.map((d) => [d, d])]),
    sel("periode", "Période (listes d'activité)", [["", "Toutes"], ["courante", "Actifs de la période en cours"],
      ...per.annees.flatMap((y) => [[`A:${y}`, `Année ${y}`], [`S:${y}:S1`, `${y} – S1`], [`S:${y}:S2`, `${y} – S2`]])]),
    sel("status", "Statut SI", [["actif", "Actifs"], ["sorti", "Sortis (anciens imports)"], ["tous", "Tous"]]),
    sel("segment", "Population", [["vacataires", "Vacataires"], ["permanents", "Permanents"], ["tous", "Tous"]]),
    h("label", "Nouveaux depuis le", h("input", { type: "date", value: f.since || "",
      onchange: (e) => { setFilters({ ...getFilters(), since: e.target.value, new_only: e.target.value ? "1" : "" }); route(); } })),
    h("button", { onclick: () => { setFilters({ periode: "" }); renderFilters(); route(); } }, "Réinitialiser")));
}
export const refreshFilters = () => renderFilters();

let current = null, place = null, lastHash = "";
async function route() {
  const id = (location.hash.replace(/^#\//, "") || "accueil").split("?")[0];
  const tab = TABS.find((t) => t.id === id) || TABS[0];
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.tab === tab.id));
  document.title = `${tab.label} – Contrôle des dossiers vacataires`;
  closeNav();
  if (filtersBar) filtersBar.classList.toggle("hidden", tab.id === "accueil");   // l'accueil n'est pas filtré
  const from = document.body.dataset.view;
  // liste → fiche → liste : on retrouve la même ligne (3.34.4, D-152)
  if (tab.id === "fiche" && from && from !== "fiche") place = { hash: lastHash, snap: snapshot(main) };
  const back = from === "fiche" && place && place.hash === location.hash ? place.snap : null;
  lastHash = location.hash;
  if (current && current.leave) current.leave();
  current = tab.view;
  // A1 (3.7) : liste → fiche et dossier suivant / précédent animés par les View Transitions du navigateur
  const kind = tab.id === "fiche" && ["enseignants", "a-traiter", "tableau-de-bord", "fiche"].includes(from) ? (from === "fiche" ? null : "open") : null;
  await viewTransition(async () => {
    document.body.dataset.view = tab.id;
    clear(main);
    window.scrollTo(0, 0);
    try { await tab.view.render(main, { refreshFilters, back: !!back }); } catch (e) { showError(e); }
    if (back && tab.view === current) restorePlace(main, back);
  }, kind);
}

async function logout() {
  stopBadge();
  stopUpdateBadge();
  stopEcheancesBadge();
  try { await api("/auth/logout", { method: "POST" }); } catch { /* ignoré */ }
  recherche.forget(); place = null;
  S.csrf = null; boot();
}

async function quitApp() {
  if (!await confirmBox("Quitter l'application", "L'application va s'arrêter. Un traitement en cours reprendra là où il " +
    "s'est arrêté au prochain lancement. Vous pourrez fermer cet onglet du navigateur.", "Quitter")) return;
  try { await api("/system/quit", { method: "POST" }); } catch { /* le serveur s'arrête */ }
  S.csrf = null;
  fill(app, authShell(h("div.card", h("h1", "Application arrêtée"),
    h("p", "Vous pouvez fermer cet onglet. Pour la relancer : double-cliquez sur ControleDossiers.exe."))));
}

// 3.40.2 (D-161) : signe de vie de l'onglet ; quand tous les onglets sont fermés depuis 3 minutes, l'application
// s'arrête d'elle-même (sauf pendant une lecture OCR, qu'elle termine d'abord)
function alive() { fetch("/api/system/alive", { cache: "no-store" }).then((r) => r.text()).catch(() => { /* serveur arrêté */ }); }
alive();
setInterval(alive, 20000);

installErrorCapture();
boot();
