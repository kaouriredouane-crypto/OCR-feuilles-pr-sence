// Vérification des sauvegardes et des pièces (3.32, D-145) : résultat du contrôle quotidien, contrôle d'un fichier .cdsave.
import { api, h, toast, showError, fill, dateTimeFR, putFile, sizeFR } from "../core.js";

const n = (v) => Number(v || 0).toLocaleString("fr-FR");
const content = (c) => `${n(c.teacher)} enseignant(s), ${n(c.override)} correction(s), ${n(c.validation)} validation(s), ${n(c.document)} fichier(s)`;

/** État de la vérification automatique ; refresh() redessine la rubrique. */
export function checkBox(k, refresh) {
  const b = k.backup, p = k.pieces;
  const run = async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true; btn.textContent = "Vérification…";
    try { await api("/backups/verify", { method: "POST", timeout: 600000 }); toast("Vérification terminée.", "ok"); } catch (e) { showError(e); }
    await refresh();
  };
  const seen = async () => { try { await api("/backups/verify/seen", { method: "POST" }); await refresh(); } catch (e) { showError(e); } };
  let state;
  if (!b.at) state = h("p.muted", "Première vérification quelques minutes après l'ouverture de l'application, puis une fois par jour.");
  else if (b.state === "ok") state = h("div.notice.ok-notice", h("b", "Sauvegarde vérifiée, restaurable"), ` · contrôle du ${dateTimeFR(b.at)}`,
    b.counts ? h("div.small", "Contenu : " + content(b.counts) + ".") : null);
  else state = h("div.notice.error", { role: "alert" }, h("b", b.state === "impossible" ? "Vérification impossible" : "Sauvegarde défectueuse"), ` : ${b.reason}.`,
    h("div.small", "Choisissez un autre dossier de sauvegarde plus bas, puis « Vérifier maintenant ». Exportez aussi une sauvegarde complète hors du PC."));
  const alert = b.alert ? h("div.notice.warn", { id: "bk-alert" }, `Le ${dateTimeFR(b.alert.at)}, une sauvegarde était défectueuse (${b.alert.reason}). `,
    "Une nouvelle a été faite et vérifiée ; l'ancienne reste dans la liste, marquée. Si cela se répète, changez de dossier de sauvegarde. ",
    h("button.small", { type: "button", onclick: seen }, "J'ai compris")) : null;
  const pieces = !p.at ? null : p.n_bad
    ? h("div.notice.error", { id: "bk-pieces-bad" }, h("b", `${n(p.n_bad)} pièce(s) absente(s) ou abîmée(s) sur ce PC`),
      h("p.small", "Réimportez le dossier ou le ZIP d'origine (Imports) : les pièces sont remises en état, sans doublon. Les lectures et les corrections ne changent pas."),
      h("details", h("summary", "Voir les pièces"), h("div.scroll", { tabindex: "0", role: "region", "aria-label": "Pièces à réimporter" },
        h("table.simple.small", h("thead", h("tr", ["Fichier", "Enseignant", "État"].map((t) => h("th", t)))),
          h("tbody", p.bad.map((x) => h("tr", h("td", x.file),
            h("td", x.teachers.length ? x.teachers.map((t) => h("a", { href: `#/fiche?id=${t.id}`, style: "display:block" }, t.name)) : "—"), h("td", x.state)))))),
      p.n_bad > p.bad.length ? h("p.small.muted", `… et ${n(p.n_bad - p.bad.length)} autre(s).`) : null))
    : h("p.small", `Pièces enregistrées sur ce PC : ${n(p.n)} présente(s) au contrôle du ${dateTimeFR(p.at)}. `,
      p.cycle_at ? `Toutes relues entièrement au ${dateTimeFR(p.cycle_at)}.` : `Leur contenu est relu peu à peu, en ${p.cycle} jours d'utilisation.`);
  return h("div", { id: "bk-check" }, h("h3", "Vérification automatique"), state, alert, pieces,
    h("div.row", h("button", { type: "button", id: "bk-verify", onclick: run }, "Vérifier maintenant")));
}

/** Une ligne sur ce qui a été contrôlé dans une sauvegarde complète. */
export function fullResult(c) {
  const ok = c.state === "ok";
  return h("div.bk-full-result.notice." + (ok ? "ok-notice" : "warn"),
    h("p", h("b", ok ? "Sauvegarde vérifiée, restaurable" : "Base restaurable, mais des pièces manquent"), c.created_at ? ` · faite le ${dateTimeFR(c.created_at)}` : ""),
    h("p.small", "Contenu : " + content(c.counts) + ". ", c.with_pieces ? `${n(c.pieces)} pièce(s) contrôlée(s) une par une.` : "Sans les pièces."),
    c.partial ? h("p.small", "Copie faite avant un effacement : elle ne contient que les pièces effacées.") : null,
    ok ? null : h("p.small", `${n(c.absentes)} pièce(s) absente(s), ${n(c.abimees)} abîmée(s). Réimportez-les sur ce PC (Imports), puis refaites une sauvegarde complète.`));
}

/** « Vérifier un fichier… » : contrôle d'une ancienne sauvegarde complète, sans rien restaurer. */
export function fileCheck() {
  const file = h("input", { type: "file", accept: ".cdsave", id: "bk-check-file" });
  const secret = h("input", { type: "password", id: "bk-check-secret", autocomplete: "off", style: "width:100%" });
  const out = h("div", { role: "status", "aria-live": "polite" });
  const btn = h("button", { type: "button", id: "bk-check-run", onclick: run }, "Vérifier le fichier");
  let sent = null;                                 // fichier déjà envoyé : pas de second envoi si le mot de passe était faux
  file.addEventListener("change", () => { sent = null; fill(out); });
  const bar = (text, pc) => fill(out, h("p.small", text), h("div.progress", h("div", { style: `width:${pc}%` })));
  async function run() {
    if (!file.files[0] || !secret.value) return toast("Choisissez le fichier et saisissez le mot de passe ou le code de secours.", "error");
    btn.disabled = true;
    try {
      if (!sent) sent = (await putFile("/backups/check/upload", file.files[0], (d, t) => bar(`Copie du fichier… ${sizeFR(d)} sur ${sizeFR(t)}`, Math.round((100 * d) / t)))).token;
      await api("/backups/check", { method: "POST", body: { token: sent, secret: secret.value } });
      let j;
      for (;;) {
        j = await api(`/backups/check/${sent}`);
        if (j.state !== "en cours") break;
        bar(j.total ? `Vérification… ${n(j.done)} / ${n(j.total)} pièce(s)` : "Vérification de la base…", j.total ? Math.round((100 * j.done) / j.total) : 3);
        await new Promise((r) => setTimeout(r, 700));
      }
      sent = null; secret.value = "";
      if (j.result) fill(out, fullResult(j.result)); else fill(out, h("div.notice.error", j.error));
    } catch (e) { fill(out, h("div.notice.error", e.message)); }
    btn.disabled = false;
  }
  return h("div", h("h3", "Vérifier une sauvegarde complète"),
    h("p.small", "Contrôle un ancien fichier .cdsave (clé USB, disque externe) avec le mot de passe valable à sa date. Rien n'est restauré ni modifié."),
    h("label.field", { for: "bk-check-file" }, "Fichier .cdsave à vérifier", file),
    h("label.field", { for: "bk-check-secret" }, "Mot de passe ou code de secours de ce fichier", secret), btn, out);
}
