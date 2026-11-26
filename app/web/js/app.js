// Démarrage : création du compte / connexion, puis interface à onglets.
import { S, api, h, clear, toast, showError, modal, getFilters, setFilters, confirmBox, fill, applyAppearance } from "./core.js";
import * as imports from "./views/imports.js";
import * as ocr from "./views/ocr.js";
import * as teachers from "./views/teachers.js";
import * as exportsView from "./views/exports.js";
import * as settings from "./views/settings.js";
import * as audit from "./views/audit.js";
import * as periodes from "./views/periodes.js";
import * as fiche from "./views/fiche.js";
import * as atraiter from "./views/atraiter.js";
import * as dashboard from "./views/dashboard.js";
import * as partages from "./views/partages.js";
import * as operations from "./views/operations.js";

const TABS = [
  { id: "tableau-de-bord", label: "Tableau de bord", ico: "▦", view: dashboard },
  { id: "imports", label: "Imports", ico: "⇪", view: imports },
  { id: "traitement", label: "Traitement OCR", ico: "⚙", view: ocr },
  { id: "enseignants", label: "Enseignants", ico: "☰", view: teachers },
  { id: "periodes", label: "Périodes et autorisations", ico: "◷", view: periodes },
  { id: "fiche", label: "Fiche enseignant", ico: "🗎", view: fiche },
  { id: "a-traiter", label: "À traiter", ico: "⚑", view: atraiter },
  { id: "exports", label: "Exports", ico: "⇩", view: exportsView },
  { id: "partages", label: "Partages", ico: "⇄", view: partages },
  { id: "parametres", label: "Paramètres", ico: "⚒", view: settings },
  { id: "operations", label: "Journal des opérations", ico: "↶", view: operations },
  { id: "journal", label: "Journal d'audit", ico: "≡", view: audit },
];

const app = document.getElementById("app");
S.onAuthLost = () => { if (S.csrf) { S.csrf = null; toast("Session expirée : reconnectez-vous.", "error"); boot(); } };

async function boot() {
  try { S.session = await api("/session"); } catch (e) { fill(app, h("p.boot", e.message)); return; }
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
  fill(app, h("div.auth", form));
  pw.focus();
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
    h("h1", "Contrôle des dossiers vacataires"),
    h("label.field", { for: "pw" }, "Mot de passe", h("div.pw-row", pw, eye), caps),
    h("div.row", h("button.primary", { type: "submit" }, "Se connecter"),
      h("a", { href: "#", onclick: (e) => { e.preventDefault(); renderRecover(); } }, "Mot de passe oublié ?")),
    h("p.small.muted", `Par sécurité, la session se ferme après ${S.session.idle_minutes} minutes d'inactivité ; `,
      "les traitements en cours continuent."));
  fill(app, h("div.auth", form));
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
  fill(app, h("div.auth", form));
  code.focus();
}

// ------------------------------------------------------------------ interface à onglets
let main, filtersBar;
function renderShell() {
  main = h("main#main", { tabindex: "-1" });
  filtersBar = h("div.filters", { role: "search", "aria-label": "Filtre global" });
  const nav = h("nav.nav", { "aria-label": "Onglets" }, TABS.map((t) =>
    h("a", { href: "#/" + t.id, "data-tab": t.id }, h("span.ico", { "aria-hidden": "true" }, t.ico), t.label,
      t.view.phase ? h("span.soon", `phase ${t.view.phase}`) : null)));
  const layout = h("div.layout",
    h("header.topbar", h("img.logo.hidden#brand-logo", { alt: "Logo" }), h("span.brand", "Contrôle des dossiers vacataires", h("span#brand-title")), h("span.spacer"),
      h("button", { onclick: logout, title: "Fermer la session" }, "Se déconnecter"),
      h("button", { onclick: quitApp, title: "Arrêter l'application (les traitements en cours reprendront au prochain lancement)" },
        "Quitter l'application")),
    nav, h("div", filtersBar, main),
    h("footer.footer", h("span", `Version ${S.session.version}`), h("span", "100 % local – aucune donnée ne quitte ce PC"),
      h("a", { href: "/guide", target: "_blank", rel: "noopener" }, "Guide d'utilisation (PDF)")));
  fill(app, layout);
  api("/appearance").then(applyAppearance).catch(() => { /* apparence par défaut */ });
  window.onhashchange = route;
  renderFilters();
  route();
}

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
  fill(filtersBar, 
    sel("departement", "Département d'attache", [["", "Tous"], ...opts.departements.map((d) => [d, d])]),
    sel("pole", "Pôle", [["", "Tous"], ...opts.poles.map((d) => [d, d])]),
    sel("periode", "Période (listes d'activité)", [["", "Toutes"], ["courante", "Actifs de la période en cours"],
      ...per.annees.flatMap((y) => [[`A:${y}`, `Année ${y}`], [`S:${y}:S1`, `${y} – S1`], [`S:${y}:S2`, `${y} – S2`]])]),
    sel("status", "Statut SI", [["actif", "Présents dans le SI"], ["sorti", "Sortis du SI"], ["tous", "Tous"]]),
    sel("segment", "Population", [["vacataires", "Vacataires"], ["permanents", "Permanents"], ["tous", "Tous"]]),
    h("label", "Nouveaux depuis le", h("input", { type: "date", value: f.since || "",
      onchange: (e) => { setFilters({ ...getFilters(), since: e.target.value, new_only: e.target.value ? "1" : "" }); route(); } })),
    h("button", { onclick: () => { setFilters({ periode: "" }); renderFilters(); route(); } }, "Réinitialiser"));
}
export const refreshFilters = () => renderFilters();

let current = null;
async function route() {
  const id = (location.hash.replace(/^#\//, "") || "tableau-de-bord").split("?")[0];
  const tab = TABS.find((t) => t.id === id) || TABS[1];
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.tab === tab.id));
  if (current && current.leave) current.leave();
  current = tab.view;
  document.title = `${tab.label} – Contrôle des dossiers vacataires`;
  clear(main);
  try { await tab.view.render(main, { refreshFilters }); } catch (e) { showError(e); }
}

async function logout() {
  try { await api("/auth/logout", { method: "POST" }); } catch { /* ignoré */ }
  S.csrf = null; boot();
}

async function quitApp() {
  if (!await confirmBox("Quitter l'application", "L'application va s'arrêter. Un traitement en cours reprendra là où il " +
    "s'est arrêté au prochain lancement. Vous pourrez fermer cet onglet du navigateur.", "Quitter")) return;
  try { await api("/system/quit", { method: "POST" }); } catch { /* le serveur s'arrête */ }
  S.csrf = null;
  fill(app, h("div.auth", h("div.card", h("h1", "Application arrêtée"),
    h("p", "Vous pouvez fermer cet onglet. Pour la relancer : double-cliquez sur ControleDossiers.exe."))));
}

boot();
