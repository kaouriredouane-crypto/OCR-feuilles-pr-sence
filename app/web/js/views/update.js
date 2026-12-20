// Mise à jour en un clic (3.21, D-130) : Paramètres › Mise à jour, pastille « Réglages », message après redémarrage.
// Aucun accès à Internet : l'utilisateur télécharge le ZIP ; l'application le vérifie, sauvegarde, remplace le
// programme (même dossier) et redémarre ; si la nouvelle version ne démarre pas, l'ancienne est remise en place.
import { api, h, fill, toast, showError, confirmBox, sizeFR, dateTimeFR, putFile, modal } from "../core.js";

let badgeTimer = null;
const FLAG = "cd-maj-lancee";

/** Pastille sur « Réglages » quand un ZIP plus récent est dans Téléchargements (vérifié toutes les 30 min). */
export function startUpdateBadge() {
  clearInterval(badgeTimer);
  const tick = async () => {
    let u;
    try { u = await api("/update", { timeout: 30000 }); } catch { return; }
    setBadge(u.candidates[0]?.version);
  };
  tick();
  badgeTimer = setInterval(tick, 30 * 60000);
}

export function stopUpdateBadge() { clearInterval(badgeTimer); badgeTimer = null; }

function setBadge(version) {
  const a = document.querySelector(".nav a[data-tab=parametres]");
  if (!a) return;
  let b = a.querySelector(".nav-count.maj");
  if (!version) { if (b) b.remove(); return; }
  if (!b) { b = h("span.nav-count.maj"); a.append(b); }
  b.textContent = "1";
  b.title = `Nouvelle version ${version} prête à installer : Paramètres › Mise à jour`;
  b.setAttribute("aria-label", b.title);
}

/** Résultat de la dernière mise à jour, montré une seule fois après le redémarrage. */
export async function showUpdateNotice() {
  let waiting = false;                           // page qui a lancé la mise à jour : le résultat peut arriver un peu après
  try { waiting = Date.now() - Number(sessionStorage.getItem(FLAG) || 0) < 120000; } catch { /* ignoré */ }
  let r = null;
  for (let i = 0; i < (waiting ? 15 : 1); i++) {
    try { r = (await api("/update/notice", { method: "POST" })).notice; } catch { return; }
    if (r) break;
    await new Promise((ok) => setTimeout(ok, 2000));
  }
  try { sessionStorage.removeItem(FLAG); } catch { /* ignoré */ }
  if (!r) return;
  if (r.ok) toast(`Mise à jour installée : version ${r.version}. Vos données sont conservées.`, "ok");
  else modal("Mise à jour non installée", h("p", r.message || "La mise à jour n'a pas abouti : rien n'a été changé."));
}

export async function renderUpdate(body) {
  const u = await api("/update");
  const fileIn = h("input.hidden", { type: "file", accept: ".zip,application/zip", id: "maj-up" });
  const status = h("div#maj-status");
  fileIn.addEventListener("change", () => { if (fileIn.files[0]) send(fileIn.files[0]); fileIn.value = ""; });
  const blocked = u.busy || (!u.can_install && "La mise à jour en un clic se fait depuis le programme Windows (ControleDossiers.exe).");
  const last = u.last && u.last.version ? h("p.small.muted", `Dernière mise à jour : version ${u.last.version}, `,
    u.last.ok ? "installée" : "non installée (ancienne version gardée)", u.last.at ? ` le ${dateTimeFR(u.last.at)}.` : ".") : null;
  const cand = u.candidates[0];
  fill(body,
    h("div.card", h("h2", "Mise à jour du programme"),
      h("p", "Version installée : ", h("b", u.version), h("span.muted", ` — dossier : ${u.app_dir}`)),
      h("p.muted", "1) Téléchargez le fichier « ControleDossiers-<version>.zip » de la nouvelle version (il arrive dans ",
        "Téléchargements). 2) Cliquez sur « Installer… ». L'application vérifie chaque fichier du ZIP, fait une sauvegarde, ",
        "remplace le programme au même endroit et redémarre ; si la nouvelle version ne démarre pas, l'ancienne est remise en ",
        "place avec vos données. Vos données (base, pièces, réglages) ne sont jamais déplacées."),
      blocked ? h("div.notice.warn", blocked) : null,
      cand ? h("div.notice", h("b", `Nouvelle version ${cand.version}`), ` trouvée dans Téléchargements : ${cand.name} (${sizeFR(cand.size)}).`,
        h("div", { style: "margin-top:.5rem" }, h("button.primary", { disabled: !!blocked, onclick: () => install(cand.version, () => api("/update/install", { method: "POST", body: { path: cand.path } })) },
          `Installer la version ${cand.version}…`)))
        : h("p.muted", "Aucune version plus récente dans le dossier Téléchargements."),
      h("div.row", fileIn, h("button", { disabled: !!blocked, onclick: () => fileIn.click() }, "Choisir le fichier…")),
      last, status));
  if (u.job && u.job.state === "en cours") follow(status, await instanceId());

  async function install(version, run) {
    const ok = await confirmBox("Installer la mise à jour",
      `La version ${version || "du fichier choisi"} va remplacer la version ${u.version}. L'application va s'arrêter puis redémarrer ` +
      "toute seule (environ une minute) : vous devrez saisir à nouveau votre mot de passe. Les traitements doivent être terminés.",
      "Installer et redémarrer");
    if (!ok) return;
    const first = await instanceId();            // instance actuelle : la page attendra la suivante
    try { await run(); follow(status, first); } catch (e) { showError(e); }
  }
  async function send(file) {
    await install(null, async () => {
      fill(status, h("p", `Envoi de « ${file.name} »…`), h("div.progress", h("div", { style: "width:0%" })));
      await putFile("/update/upload?name=" + encodeURIComponent(file.name), file, (d, t) => {
        const bar = status.querySelector(".progress > div");
        if (bar) bar.style.width = `${Math.round(100 * d / (t || 1))}%`;
      });
    });
  }
}

const PHASES = { "vérification": "Vérification du ZIP", "vérification et extraction": "Vérification de chaque fichier et préparation",
  sauvegarde: "Sauvegarde de vos données", "redémarrage": "Remplacement du programme et redémarrage" };

async function instanceId() {
  try { return (await (await fetch("/api/health", { cache: "no-store" })).json()).instance; } catch { return null; }
}

async function follow(status, first) {
  let j;
  try {                                          // fetch direct : arrêt en cours ou nouvelle instance (non connecté)
    const r = await fetch("/api/update/job", { cache: "no-store", credentials: "same-origin" });
    if (!r.ok) return waitRestart(status, first);
    j = await r.json();
  } catch { return waitRestart(status, first); }
  if (j.state === "erreur") {
    fill(status, h("div.notice.warn", h("b", "Mise à jour non installée : "), j.error));
    return;
  }
  const pc = j.total ? Math.min(100, Math.round(100 * j.done / j.total)) : 0;
  fill(status, h("p", h("b", PHASES[j.phase] || j.phase || "Préparation"), "…"), h("div.progress", h("div", { style: `width:${j.phase === "redémarrage" ? 100 : pc}%` })));
  if (j.state === "en cours") { setTimeout(() => follow(status, first), 800); return; }
  waitRestart(status, first);
}

/** Attend l'arrêt de l'application puis la nouvelle instance, et recharge la page (écran de connexion). */
function waitRestart(status, first) {
  fill(status, h("div.notice", h("b", "L'application redémarre…"), " Cette page se rechargera d'elle-même. Ne fermez pas le navigateur."));
  const t0 = Date.now();
  const tick = async () => {
    try {
      const hl = await (await fetch("/api/health", { cache: "no-store" })).json();
      if (hl.instance && hl.instance !== first) {
        try { sessionStorage.setItem(FLAG, String(Date.now())); } catch { /* ignoré */ }
        location.href = "/";
        return;
      }
    } catch { /* arrêt en cours */ }
    if (Date.now() - t0 > 5 * 60000) {
      fill(status, h("div.notice.warn", "Le redémarrage prend plus de temps que prévu. Double-cliquez sur ControleDossiers.exe ",
        "(dans le même dossier qu'avant) pour ouvrir l'application."));
      return;
    }
    setTimeout(tick, 1500);
  };
  setTimeout(tick, 1500);
}
