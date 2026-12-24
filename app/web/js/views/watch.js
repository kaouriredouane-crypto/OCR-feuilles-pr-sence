// Surveillance du dossier Drive (3.19, D-128) : carte de l'onglet Imports et pastille de la navigation.
// Vérification légère toutes les 15 minutes (noms, tailles, dates) ; rien n'est importé sans « Importer et lire ».
import { api, h, fill, toast, showError, dateTimeFR, sizeFR, pill } from "../core.js";

let card = null;
let badgeTimer = null;
let waitTimer = null;
let lastBid = null;                               // dernier import connu (null : pas encore lu)
let shown = "";                                  // vérification affichée dans la carte
const stateOf = (w) => `${w.result ? w.result.checked_at : ""}|${w.updating}`;

const total = (f) => (f ? f.n_new + f.n_modified + f.n_removed : 0);

/** Pastille sur l'onglet Imports + bandeau discret : interrogée chaque minute (résultat déjà calculé côté serveur). */
export function startBadge() {
  clearInterval(badgeTimer);
  const tick = async () => {
    let w;
    try { w = await api("/watch", { timeout: 20000 }); } catch { return; }
    setBadge(w.pending);
    // carte affichée : la liste suit les vérifications faites en arrière-plan (sauf pendant une saisie dans la carte)
    if (card && card.isConnected && !card.contains(document.activeElement) && shown !== stateOf(w)) refresh();
  };
  tick();
  badgeTimer = setInterval(tick, 60000);
}
export function stopBadge() { clearInterval(badgeTimer); badgeTimer = null; }

function setBadge(n) {
  const a = document.querySelector(".nav a[data-tab=imports]");
  if (!a) return;
  let b = a.querySelector(".nav-count");
  if (!n) { if (b) b.remove(); return; }
  if (!b) { b = h("span.nav-count"); a.append(b); }
  b.textContent = n > 99 ? "99+" : String(n);
  b.title = `${n} changement(s) dans le dossier Drive, nouveau(x) ZIP ou nouvel extrait SI : voir Imports`;
  b.setAttribute("aria-label", b.title);
}

/** Fichiers nouveaux ou modifiés, du plus récent au plus ancien, avec leurs deux dates (3.28.2, D-139). */
function datedList(title, items, n, dates) {
  if (!n) return null;
  const arrived = (d) => (!d.arrived_at ? h("span.muted", { title: "Fichier déjà présent à la première vérification du dossier" }, "non connu")
    : d.exact ? dateTimeFR(d.arrived_at) : ["repéré le ", dateTimeFR(d.arrived_at)]);
  return h("details.wt-list", { open: true }, h("summary", `${title} (${n})`),
    h("div.wt-scroll", { tabindex: "0", role: "region", "aria-label": title }, h("table.simple.small",
      h("thead", h("tr", ["Fichier", "Date du fichier", "Arrivé sur ce PC"].map((t) => h("th", t)))),
      h("tbody", items.map((x) => {
        const d = dates[x] || {};
        return h("tr", h("td", x), h("td.nowrap", dateTimeFR(d.file_date)), h("td.nowrap", arrived(d)));
      })))),
    n > items.length ? h("p.small.muted", `… et ${n - items.length} autre(s).`) : null);
}

function list(title, items, n) {
  if (!n) return null;
  return h("details.wt-list", h("summary", `${title} (${n})`),
    h("ul.small", items.map((x) => h("li", x))),
    n > items.length ? h("p.small.muted", `… et ${n - items.length} autre(s).`) : null);
}

async function startImport(what, path) {
  try { await api("/watch/import", { method: "POST", body: { what, path } }); } catch (e) { return showError(e); }
  toast("Import lancé : la lecture des dossiers touchés suivra automatiquement.", "ok");
  await refresh();                             // « Import en cours », puis la nouvelle liste dès qu'elle est refaite (D-142)
}

/** Carte « Dossier Drive surveillé » (onglet Imports). */
export async function renderWatch(el) {
  card = el;
  await refresh();
}

async function refresh(force = false) {
  if (!card) return;
  let w, sugg = [];
  try {
    w = await api(force ? "/watch/check" : "/watch", force ? { method: "POST" } : {});
    sugg = await api("/watch/suggestions");
  } catch (e) { return showError(e); }
  setBadge(w.pending);
  if (!card) return;
  if (!w.updating) {                            // import terminé depuis le dernier affichage : les autres cartes suivent
    const bid = w.last_import ? w.last_import.bundle_id : 0;
    if (lastBid !== null && bid !== lastBid) document.dispatchEvent(new CustomEvent("pieces-importees", { detail: bid }));
    lastBid = bid;
  }
  shown = stateOf(w);
  clearTimeout(waitTimer);
  if (w.updating) waitTimer = setTimeout(refresh, 2000);
  const s = w.settings, r = w.updating ? {} : w.result || {}, f = r.folder;
  const folder = h("input#wt-folder", { value: s.folder, placeholder: "ex. C:\\Users\\vous\\Google Drive\\Pièces vacataires",
    list: "wt-sugg", autocomplete: "off", spellcheck: "false" });
  const dl = h("input#wt-dl", { type: "checkbox", checked: s.downloads });
  const every = h("select#wt-every", [5, 15, 30, 60, 120].map((m) => h("option", { value: m, selected: m === s.interval }, `${m} min`)));
  const save = async (e) => {
    e.preventDefault();
    try {
      await api("/watch/settings", { method: "PUT", body: { folder: folder.value, downloads: dl.checked, interval: Number(every.value) } });
      toast("Surveillance enregistrée.", "ok");
      await refresh();
    } catch (err) { showError(err); }
  };
  const n = total(f);
  const li = w.last_import;
  fill(card, h("h2", "Dossier Drive surveillé"),
    h("p.small.muted", `Vérifié toutes les ${s.interval} minutes tant que l'application est ouverte : seuls les noms, tailles et `,
      "dates des fichiers sont regardés, et les titres de colonnes des tableaux récents de « Téléchargements » (rien n'est importé). Un changement vous est signalé ; ",
      h("b", "Importer et lire"), " importe les seuls fichiers changés puis relit les dossiers touchés."),
    h("form.wt-form", { onsubmit: save },
      h("label.field", { for: "wt-folder" }, "Dossier synchronisé (Google Drive pour ordinateur, OneDrive…)",
        h("small", "Dans l'Explorateur : clic droit sur le dossier › « Copier en tant que chemin d'accès », puis collez ici. Vide : pas de dossier surveillé."),
        folder, h("datalist#wt-sugg", sugg.map((p) => h("option", { value: p })))),
      h("label.rl-lang", dl, " Repérer aussi les nouveaux ZIP et le dernier extrait des professeurs dans « Téléchargements »"),
      h("label", "Fréquence ", every),
      h("div.row", h("button.primary", { type: "submit" }, "Enregistrer"),
        h("button", { type: "button", onclick: () => refresh(true) }, "Vérifier maintenant"),
        r.checked_at ? h("span.small.muted", `Dernière vérification : ${dateTimeFR(r.checked_at)}`) : null)),
    w.updating ? h("div.notice#wt-busy", { role: "status" }, "Import en cours : la liste des changements sera mise à jour à la fin.") : null,
    w.error ? h("div.notice.warn", "Vérification impossible : ", w.error) : null,
    f ? (f.error ? h("div.notice.warn", f.error)
      : h("div.wt-result",
        n ? [h("p", h("b", `${n} changement(s)`), ` dans le dossier (${f.n_files} fichier(s) au total).`),
          datedList("Nouveaux", f.new, f.n_new, f.dates), datedList("Modifiés", f.modified, f.n_modified, f.dates),
          f.n_new + f.n_modified ? h("p.small.muted", h("b", "Date du fichier"), " : dernière modification, telle que le Drive la donne (souvent l'heure du dépôt, ",
            "parfois plus ancienne). ", h("b", "Arrivé sur ce PC"), " : quand la synchronisation l'a amené ici ; « repéré le » = heure de la vérification qui l'a vu.") : null,
          list("Disparus (seront signalés, jamais retirés)", f.removed, f.n_removed),
          h("button.primary#wt-import", { onclick: (e) => { e.currentTarget.disabled = true; startImport("folder"); } },
            `Importer et lire (${f.n_new + f.n_modified} fichier(s))`)]
          : h("p", pill("ok", `À jour : ${f.n_files} fichier(s), rien de nouveau depuis le dernier import.`))))
      : null,
    r.extract ? h("div.notice", "Nouvel extrait des professeurs dans « Téléchargements » : ", h("b", r.extract.name), " — voir la carte « 1. Extrait du SI » en haut de page.") : null,
    (r.zips || []).length ? h("div.wt-zips", h("h3", "Nouveaux ZIP dans « Téléchargements »"),
      h("table.simple.small", h("tbody", r.zips.map((z) => h("tr",
        h("td", h("b", z.name)), h("td", sizeFR(z.size)), h("td", dateTimeFR(z.mtime)),
        h("td.nowrap", h("button.small.primary", { onclick: (e) => { e.currentTarget.disabled = true; startImport("zip", z.path); } }, "Importer et lire"),
          h("button.small", { onclick: async () => {
            try { await api("/watch/ignore", { method: "POST", body: { name: z.name, size: z.size } }); await refresh(); } catch (err) { showError(err); }
          } }, "Écarter"))))))) : null,
    li && !w.updating && (li.message || li.job_id) ? h("div.notice" + (li.job_id ? "" : ".warn"), li.job_id
      ? [`Dernier import : lecture de ${li.teachers} dossier(s) lancée — `, h("a", { href: "#/traitement" }, "voir Traitement OCR"),
        " ; ", h("a", { href: `#/imports?compte-rendu=${li.bundle_id}` }, "voir le compte rendu"), "."]
      : li.message) : null);
}

export function leaveWatch() { card = null; clearTimeout(waitTimer); }
