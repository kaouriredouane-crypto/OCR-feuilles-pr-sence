// Échéances et rappels (3.26, D-135) : carte de l'Accueil, pastille de l'onglet Accueil, Paramètres › Échéances.
// Sources : calendrier de campagne (saisi ici), échéances des relances, sauvegarde externe. Rien n'est envoyé.
import { api, h, fill, toast, showError, modal, confirmBox, dateFR } from "../core.js";

let badgeTimer = null;
const isoFR = (s) => (s ? `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}` : "");   // aaaa-mm-jj, sans fuseau
const localToday = () => { const n = new Date(); return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}-${String(n.getDate()).padStart(2, "0")}`; };

/** Pastille sur l'onglet Accueil : échéances proches ou dépassées (rouge si au moins une est dépassée). */
export function startEcheancesBadge() {
  clearInterval(badgeTimer);
  refreshEcheancesBadge();
  badgeTimer = setInterval(refreshEcheancesBadge, 10 * 60000);
}
export function stopEcheancesBadge() { clearInterval(badgeTimer); badgeTimer = null; }

export async function refreshEcheancesBadge() {
  let r;
  try { r = await api("/echeances/rappels", { timeout: 30000 }); } catch { return; }
  const a = document.querySelector(".nav a[data-tab=accueil]");
  if (!a) return;
  let b = a.querySelector(".nav-count.ech");
  if (!r.n) { if (b) b.remove(); return; }
  if (!b) { b = h("span.nav-count.ech"); a.append(b); }
  b.classList.toggle("late", r.ko > 0);
  b.textContent = r.n > 99 ? "99+" : String(r.n);
  b.title = r.ko ? `${r.ko} échéance(s) dépassée(s), ${r.n - r.ko} proche(s) : voir l'Accueil` : `${r.n} échéance(s) proche(s) : voir l'Accueil`;
}

/** Nouvelle date (report) : renvoie aaaa-mm-jj ou null. */
async function askDate(title, current) {
  const d = h("input", { type: "date", id: "ech-new-date", value: current, "aria-label": "Nouvelle date" });
  const v = await modal(title, h("div", h("label.field", { for: "ech-new-date" }, "Nouvelle date", d),
    h("p.small.muted", "Le report est noté au journal des opérations (et s'annule depuis le journal).")),
  [{ label: "Annuler", value: false }, { label: "Reporter", value: true, primary: true }]);
  return v && d.value ? d.value : null;
}

async function markDone(id, done = true) {
  try { await api(`/echeances/${id}/fait`, { method: "POST", body: { done } }); toast(done ? "Échéance marquée « faite »." : "Échéance de nouveau à faire.", "ok"); return true; }
  catch (e) { showError(e); return false; }
}

async function postpone(e) {
  const d = await askDate(`Reporter « ${e.title} »`, e.date);
  if (!d) return false;
  try { await api(`/echeances/${e.id}`, { method: "PUT", body: { date: d } }); toast(`Échéance reportée au ${isoFR(d)}.`, "ok"); return true; }
  catch (err) { showError(err); return false; }
}

/** Carte « Échéances » de l'Accueil (rien si aucune échéance proche ou dépassée). */
export function homeCard(items, reload) {
  if (!items || !items.length) return null;
  const after = async (ok) => { if (ok) { await reload(); refreshEcheancesBadge(); } };
  const KIND = { calendrier: "Calendrier", relance: "Relances", sauvegarde: "Sauvegarde", conservation: "Conservation" };
  return h("section.home-section.home-deadlines",
    h("div.row", h("h2.home-h2", { style: "flex:1;margin:0" }, "Échéances"),
      h("a.home-more", { href: "#/parametres?onglet=echeances" }, "Calendrier de campagne →")),
    h("ul.ech-list", items.map((x, i) => h("li.ech-item." + x.level, { style: `--i:${i}`, "data-kind": x.kind },
      h("div.ech-date", h("b", x.date_fr), h("span", x.when)),
      h("div.ech-body", h("span.ech-kind", KIND[x.kind] || x.kind), h("a.ech-title", { href: x.href }, x.title),
        x.detail ? h("span.small.muted", x.detail) : null),
      h("div.ech-actions",
        x.kind === "calendrier" ? [
          h("button.small", { onclick: async () => after(await markDone(x.id)) }, "Fait"),
          h("button.small", { onclick: async () => after(await postpone(x)) }, "Reporter…")]
          : x.kind === "sauvegarde" ? [
            h("button.small", { onclick: () => { location.hash = "#/parametres?onglet=sauvegardes"; } }, "Préparer"),
            h("button.small", { title: "La sauvegarde complète est sur une clé USB, un disque externe ou un partage", onclick: async () => {
              try { await api("/echeances/sauvegarde-copiee", { method: "POST" }); toast("Noté : sauvegarde copiée hors du PC.", "ok"); after(true); } catch (e) { showError(e); }
            } }, "Copiée hors du PC")]
            : h("button.small", { onclick: () => { location.hash = x.href; } }, "Voir"))))));
}

/** Paramètres › Échéances : calendrier de campagne et réglages des rappels. */
export async function renderEcheancesSettings(body) {
  const d = await api("/echeances");
  const reload = () => renderEcheancesSettings(body);
  const title = h("input", { id: "ech-title", placeholder: "Ex. Transmission de l'état de paiement S1", maxlength: 120 });
  const date = h("input", { id: "ech-date", type: "date" });
  const lead = h("input", { id: "ech-lead", type: "number", min: 0, max: 365, placeholder: String(d.settings.lead), style: "width:6rem" });
  const note = h("input", { id: "ech-note", placeholder: "Facultatif", maxlength: 500 });
  const gLead = h("input", { id: "rp-lead", type: "number", min: 0, max: 90, value: d.settings.lead, style: "width:6rem" });
  const gBk = h("input", { id: "rp-backup", type: "number", min: 1, max: 365, value: d.settings.backup_days, style: "width:6rem" });
  const today = localToday();
  const rows = d.items.map((e) => {
    const late = !e.done_at && e.date < today;
    return h("tr", { "data-id": e.id, class: e.done_at ? "ech-done" : late ? "ech-late" : "" },
      h("td.nowrap", isoFR(e.date)), h("td", h("b", e.title), e.note ? h("div.small.muted", e.note) : null),
      h("td.small", e.lead == null ? `${d.settings.lead} j (réglage général)` : `${e.lead} j`),
      h("td", e.done_at ? h("span.rl-state.ok", `Faite le ${dateFR(e.done_at)}`) : late ? h("span.rl-state.ko", "Dépassée") : h("span.rl-state.av", "À venir")),
      h("td.nowrap",
        e.done_at ? h("button.small", { onclick: async () => (await markDone(e.id, false)) && reload() }, "À refaire")
          : h("button.small", { onclick: async () => (await markDone(e.id)) && reload() }, "Fait"),
        h("button.small", { onclick: async () => (await postpone(e)) && reload() }, "Reporter…"),
        h("button.small.danger", { onclick: async () => {
          if (!(await confirmBox("Supprimer l'échéance", `« ${e.title} » sera retirée du calendrier (annulable depuis le journal des opérations).`, "Supprimer", true))) return;
          try { await api(`/echeances/${e.id}`, { method: "DELETE" }); toast("Échéance supprimée.", "ok"); reload(); } catch (err) { showError(err); }
        } }, "Supprimer")));
  });
  const bk = d.sauvegarde;
  fill(body,
    h("form.card", { onsubmit: async (ev) => {
      ev.preventDefault();
      if (!date.value) return toast("Choisissez la date de l'échéance.", "error");
      try {
        await api("/echeances", { method: "POST", body: { title: title.value, date: date.value, lead: lead.value === "" ? null : Number(lead.value), note: note.value } });
        toast("Échéance ajoutée au calendrier.", "ok"); refreshEcheancesBadge(); reload();
      } catch (err) { showError(err); }
    } },
    h("h2", "Calendrier de campagne"),
    h("p.small.muted", "Les dates clés de l'année (dépôt des dossiers, commission, transmission de l'état de paiement…). Chaque échéance apparaît sur l'Accueil ",
      "quelques jours avant ; une échéance dépassée reste en rouge tant qu'elle n'est pas marquée « faite » ou reportée. Tout est noté au journal des opérations."),
    h("div.ech-form",
      h("label.field", { for: "ech-title" }, "Intitulé", title),
      h("label.field", { for: "ech-date" }, "Date", date),
      h("label.field", { for: "ech-lead" }, "Prévenir … jours avant", h("small", "Vide : réglage général."), lead),
      h("label.field", { for: "ech-note" }, "Note", note)),
    h("button.primary", { type: "submit" }, "Ajouter l'échéance"),
    rows.length ? h("div.scroll", { style: "margin-top:1rem" }, h("table.simple.ech-table",
      h("thead", h("tr", ["Date", "Échéance", "Prévenir", "État", ""].map((x) => h("th", x)))), h("tbody", rows)))
      : h("p.muted", { style: "margin-top:1rem" }, "Aucune échéance pour l'instant.")),
    h("form.card", { onsubmit: async (ev) => {
      ev.preventDefault();
      try {
        await api("/echeances-reglages", { method: "PUT", body: { lead: Number(gLead.value), backup_days: Number(gBk.value) } });
        toast("Réglages des rappels enregistrés.", "ok"); refreshEcheancesBadge(); reload();
      } catch (err) { showError(err); }
    } },
    h("h2", "Rappels"),
    h("label.field", { for: "rp-lead" }, "Prévenir … jours avant", h("small", "Pour le calendrier (sauf réglage propre à une échéance), les échéances des relances et la sauvegarde externe."), gLead),
    h("label.field", { for: "rp-backup" }, "Sauvegarde externe tous les … jours",
      h("small", "Compté depuis la dernière sauvegarde complète exportée (Paramètres › Sauvegardes) ou la dernière copie hors du PC confirmée sur l'Accueil."), gBk),
    h("p.small.muted", bk.last ? `Dernière sauvegarde externe : ${dateFR(bk.last)} ; prochaine avant le ${isoFR(bk.due)}.` : "Aucune sauvegarde complète exportée pour l'instant."),
    h("button.primary", { type: "submit" }, "Enregistrer")));
}
