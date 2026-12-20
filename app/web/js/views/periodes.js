// Onglet Périodes et autorisations : année en cours et semestres, listes d'activité, suivi par période,
// contrôle des autorisations par année universitaire.
import { renderCloture } from "./cloture.js";
import { api, h, fill, put, toast, showError, confirmBox, dateTimeFR, setFilters, getFilters, pill, teacherPicker } from "../core.js";

let S, ctx;
const cards = {};

export async function render(main, context) {
  ctx = context;
  S = await api("/periods/settings");
  for (const k of ["params", "imp", "hist", "unm", "suivi", "aut", "conf", "clo"]) cards[k] = h("div.card");
  put(main, h("h1", "Périodes et autorisations"),
    h("p.muted", "Les listes d'activité sont facultatives : si vous n'en importez pas, l'application fonctionne comme avant."),
    cards.conf, h("div.grid2", cards.suivi, cards.aut), h("div.grid2", cards.imp, cards.params), cards.hist, cards.unm, cards.clo);
  renderConflicts();
  renderCloture(cards.clo, () => { main.replaceChildren(); return render(main, context); }).catch(showError);
  renderParams(); renderImportStart(); renderHistory(); renderUnmatched(); renderSuivi(S.annee_courante);
  renderAut(S.annee_courante, "actifs_si");
}

// ------------------------------------------------------------------ paramètres
function boundsInputs(b, prefix) {
  const mk = (sem, i) => h("input", { value: (b[sem] || ["", ""])[i], size: 5, placeholder: "MM-JJ", "data-k": `${prefix}|${sem}|${i}`,
    "aria-label": `${sem} ${i ? "fin" : "début"}` });
  return [h("td", "S1 du ", mk("S1", 0), " au ", mk("S1", 1)), h("td", "S2 du ", mk("S2", 0), " au ", mk("S2", 1))];
}

function renderParams() {
  const year = h("input#annee-cour", { value: S.annee_courante, size: 10 });
  const depRows = Object.entries(S.departements);
  const tbody = h("tbody");
  const addRow = (dep, b) => tbody.append(h("tr", h("td", dep), ...boundsInputs(b, "dep:" + dep),
    h("td", h("button", { onclick: (e) => e.target.closest("tr").remove() }, "Retirer"))));
  depRows.forEach(([d, b]) => addRow(d, b));
  const depSel = h("select", { "aria-label": "Ajouter un département" }, h("option", { value: "" }, "Ajouter un département…"),
    S.departements_connus.filter((d) => !S.departements[d]).map((d) => h("option", { value: d }, d)));
  depSel.addEventListener("change", () => { if (depSel.value) { addRow(depSel.value, S.defaut); depSel.remove(depSel.selectedIndex); depSel.value = ""; } });
  fill(cards.params, h("h2", "Année universitaire et semestres"),
    h("label.field", { for: "annee-cour" }, "Année universitaire en cours",
      h("small", `Sert au contrôle des autorisations et à la « période en cours ». Proposée automatiquement : ${S.annee_auto}.`), year),
    h("table.simple", h("tbody", h("tr", h("td", h("b", "Par défaut")), ...boundsInputs(S.defaut, "def")))),
    h("p.small.muted", "Bornes au format MM-JJ (ex. 09-01 = 1er septembre). Un département peut avoir ses propres semestres :"),
    h("table.simple", tbody), h("div.row", { style: "margin-top:.5rem" }, depSel),
    h("button.primary", { style: "margin-top:.8rem", onclick: save }, "Enregistrer"));
  async function save() {
    const read = (prefix) => {
      const b = { S1: ["", ""], S2: ["", ""] };
      cards.params.querySelectorAll(`input[data-k^="${prefix}|"]`).forEach((i) => { const [, sem, n] = i.dataset.k.split("|"); b[sem][Number(n)] = i.value.trim(); });
      return b;
    };
    const deps = {};
    tbody.querySelectorAll("tr").forEach((tr) => { const d = tr.firstChild.textContent; deps[d] = read("dep:" + d); });
    try {
      S = await api("/periods/settings", { method: "PUT", body: { annee_courante: year.value, defaut: read("def"), departements: deps } });
      toast("Paramètres enregistrés.", "ok"); renderParams(); renderSuivi(S.annee_courante); renderAut(S.annee_courante, "actifs_si"); ctx.refreshFilters();
    } catch (e) { showError(e); }
  }
}

// ------------------------------------------------------------------ import d'une liste d'activité
function renderImportStart() {
  const file = h("input", { type: "file", accept: ".xlsx,.xlsm,.csv,.txt", id: "act-file" });
  fill(cards.imp, h("h2", "Liste des vacataires actifs (semestre ou année)"),
    h("p", "Fichier Excel ou CSV, colonnes libres. Seule l'identification est nécessaire (N° CIN, ou nom et prénom, ou matricule). ",
      "Année, semestre, pôle, département, matières, heures : utilisés s'ils existent."),
    h("label.field", { for: "act-file" }, "Choisir la liste", file),
    h("button.primary", { onclick: async () => {
      if (!file.files[0]) return toast("Choisissez d'abord un fichier.", "error");
      const fd = new FormData(); fd.append("file", file.files[0]);
      try { renderOptions(await api("/activity-imports", { method: "POST", form: fd })); } catch (e) { showError(e); }
    } }, "Lire la liste"));
}

function renderOptions(info) {
  const rows = info.headers.map((hd) => h("tr", h("td", h("b", hd)), h("td", h("select", { "data-h": hd, "aria-label": `Champ pour la colonne ${hd}` },
    h("option", { value: "" }, "— conservée telle quelle —"),
    info.fields.map((f) => h("option", { value: f.field, selected: info.mapping[hd] === f.field }, f.label)))),
    h("td.small.muted", (info.sample.map((r) => r[hd]).filter(Boolean)[0] || "").toString().slice(0, 30))));
  const mode = (v, label, help) => h("label", { style: "display:block;margin:.3rem 0" },
    h("input", { type: "radio", name: "act-mode", value: v, checked: info.mode === v }), " ", h("b", label), h("span.muted.small", " – " + help));
  const year = h("input#act-annee", { value: info.annee || S.annee_courante, size: 10 });
  const sem = h("select#act-sem", ["S1", "S2", ""].map((v) => h("option", { value: v, selected: (info.semestre || "") === v },
    v || "Toute l'année universitaire")));
  const enc = info.encoding_issues && info.encoding_issues.count;
  fill(cards.imp, h("h2", "Liste d'activité – réglages"),
    h("p", `« ${info.filename} » : ${info.n_rows} ligne(s).`),
    h("div.scroll", h("table.simple", h("thead", h("tr", h("th", "Colonne"), h("th", "Champ"), h("th", "Exemple"))), h("tbody", rows))),
    h("h3", { style: "margin-top:.8rem" }, "Période"),
    h("div.row", h("label", "Année ", year), h("label", "Semestre ", sem)),
    h("p.small.muted", info.has_period_columns ? "Votre fichier contient une colonne année et/ou semestre : elle est utilisée ; la période ci-dessus sert pour les lignes où elle est vide."
      : "Toute la liste sera rattachée à cette période."),
    h("h3", "Mode"),
    mode("compléter", "Compléter", "ajoute ces personnes à la liste déjà enregistrée pour la période"),
    mode("remplacer", "Remplacer", "cette liste est exhaustive : elle remplace l'ancienne liste de la période (l'historique est conservé)"),
    enc ? h("label.notice.warn", { style: "display:block" }, h("input#act-enc", { type: "checkbox" }), ` Corriger les accents abîmés (${enc} valeur(s), ex. « ${info.encoding_issues.examples[0][0]} » → « ${info.encoding_issues.examples[0][1]} »)`) : null,
    h("div.row", { style: "margin-top:.8rem" },
      h("button", { onclick: async () => { await api(`/activity-imports/${info.id}/cancel`, { method: "POST" }); renderImportStart(); } }, "Abandonner"),
      h("button.primary", { onclick: async () => {
        const mapping = {};
        cards.imp.querySelectorAll("select[data-h]").forEach((s) => { mapping[s.dataset.h] = s.value || null; });
        const m = cards.imp.querySelector("input[name=act-mode]:checked").value;
        const r = cards.imp.querySelector("#act-enc");
        try {
          const inf = await api(`/activity-imports/${info.id}/options`, { method: "PUT",
            body: { mapping, mode: m, annee: year.value, semestre: sem.value, repair_encoding: r ? r.checked : false } });
          renderPreview(inf, await api(`/activity-imports/${info.id}/preview`));
        } catch (e) { showError(e); }
      } }, "Continuer : voir le récapitulatif")));
}

function renderPreview(info, pv) {
  const det = (title, items) => items.length ? h("details", h("summary", `${title} (${items.length})`), h("ul.small", items.map((x) => h("li", x)))) : null;
  fill(cards.imp, h("h2", `Récapitulatif – mode « ${pv.mode} »`),
    h("table.simple", h("thead", h("tr", ["Période", "Lignes", "Ajoutés", "Déjà présents", "Retirés", "Non reconnus dans le SI"].map((t) => h("th", t)))),
      h("tbody", pv.periodes.map((p) => h("tr", h("td", h("b", p.label)), h("td", p.lignes), h("td", p.ajoutes), h("td", p.deja),
        h("td", p.retires), h("td", p.non_reconnus))))),
    pv.periodes.map((p) => [det(`${p.label} – retirés de la liste`, p.liste_retires), det(`${p.label} – non reconnus`, p.liste_non_reconnus)]),
    pv.n_erreurs ? h("div.notice.warn", `${pv.n_erreurs} ligne(s) ignorée(s) :`, h("ul.small", pv.erreurs.slice(0, 20).map((e) => h("li", `Ligne ${e.row} : ${e.reason}`)))) : null,
    h("p.small.muted", "Les personnes non reconnues sont conservées : elles seront rattachées automatiquement quand elles apparaîtront dans l'extrait SI, ou à la main ci-dessous."),
    h("div.row", { style: "margin-top:.8rem" },
      h("button", { onclick: () => renderOptions(info) }, "Revenir aux réglages"),
      h("button.primary", { onclick: async () => {
        try {
          const r = await api(`/activity-imports/${info.id}/commit`, { method: "POST" });
          toast("Liste enregistrée.", "ok"); S = await api("/periods/settings");
          if (r.conflits) toast(`${r.conflits} statut(s) imposé(s) à la main contredit(s) par cette liste : à trancher en haut de la page.`, "error");
          renderConflicts();
          renderImportStart(); renderHistory(); renderUnmatched(); renderSuivi(S.annee_courante); renderAut(S.annee_courante, "actifs_si"); ctx.refreshFilters();
        } catch (e) { showError(e); }
      } }, "Valider la liste")));
}

async function renderHistory() {
  const rows = await api("/activity-imports");
  const last = rows.find((r) => r.state === "validé");
  fill(cards.hist, h("h2", "Historique des listes d'activité"), rows.length ? h("div.scroll", h("table.simple",
    h("thead", h("tr", ["Date", "Fichier", "Mode", "Périodes", "État", ""].map((t) => h("th", t)))),
    h("tbody", rows.map((r) => h("tr", h("td", dateTimeFR(r.committed_at || r.imported_at)), h("td", r.filename), h("td", r.mode || ""),
      h("td.small", ((r.summary || {}).periodes || []).map((p) => `${p.periode} : +${p.ajoutes}${p.retires ? " / −" + p.retires : ""}`).join(" · ")),
      h("td", r.state === "annulé" ? "Annulée" : "Validée"),
      h("td", last && r.id === last.id ? h("button.danger", { onclick: async () => {
        if (!await confirmBox("Annuler cette liste", "La liste revient à son état d'avant cet import.", "Annuler la liste", true)) return;
        try { await api(`/activity-imports/${r.id}/cancel`, { method: "POST" }); toast("Liste annulée.", "ok"); renderHistory(); renderSuivi(S.annee_courante); ctx.refreshFilters(); }
        catch (e) { showError(e); }
      } }, "Annuler") : null)))))) : h("p.muted", "Aucune liste importée."));
}

async function renderUnmatched() {
  const rows = await api("/activity/unmatched");
  fill(cards.unm, h("h2", `Personnes des listes non reconnues dans le SI (${rows.length})`));
  if (!rows.length) return put(cards.unm, h("p.muted", "Aucune."));
  put(cards.unm, h("div.scroll", h("table.simple", h("thead", h("tr", ["Nom", "Prénom", "CIN", "Période", "Rattacher à", ""].map((t) => h("th", t)))),
    h("tbody", rows.map((a) => {
      const pick = teacherPicker();
      return h("tr", h("td", a.nom || ""), h("td", a.prenom || ""), h("td", a.cin || ""), h("td", `${a.annee} ${a.semestre || "(année)"}`), h("td", pick.el),
        h("td", h("button", { onclick: async () => {
          const tid = pick.id();
          if (!tid) return toast("Choisissez un enseignant dans la liste proposée.", "error");
          try { await api(`/activity/${a.id}/teacher`, { method: "PUT", body: { teacher_id: tid } }); renderUnmatched(); renderSuivi(S.annee_courante); }
          catch (e) { showError(e); }
        } }, "Rattacher")));
    })))));
}

// ------------------------------------------------------------------ suivi par période
const kpi = (n, label, onclick) => h("div.kpi" + (onclick ? ".clic" : ""), onclick ? { onclick, title: "Voir la liste", role: "button", tabindex: 0 } : {}, h("b", n), h("span", label));

function showList(periode) {
  setFilters({ ...getFilters(), periode, status: "tous" });
  ctx.refreshFilters();
  location.hash = "#/enseignants";
}

async function renderSuivi(annee) {
  const sel = h("select", { "aria-label": "Année universitaire" }, S.annees.map((y) => h("option", { value: y, selected: y === annee }, y)));
  sel.addEventListener("change", () => renderSuivi(sel.value));
  let k;
  try { k = await api("/periods/kpis?annee=" + encodeURIComponent(annee)); } catch (e) { return showError(e); }
  const bloc = (x, filt) => h("div", { style: "margin-bottom:.8rem" }, h("h3", x.label),
    x.has_lists ? [h("div.kpis",
      kpi(x.actifs, "actifs", () => showList(filt)), kpi(x.nouveaux, x.periode_precedente ? `nouveaux (vs ${x.periode_precedente})` : "nouveaux"),
      kpi(x.sortants, "n'interviennent plus"), kpi(x.avec_autorisation, `avec autorisation ${annee}`), kpi(x.sans_autorisation, "sans autorisation"),
      x.non_reconnus ? kpi(x.non_reconnus, "non reconnus dans le SI") : null),
    Object.keys(x.par_pole).length ? h("p.small", "Par pôle : " + Object.entries(x.par_pole).map(([p, n]) => `${p} ${n}`).join(" · ")) : null]
      : h("p.muted.small", "Aucune liste pour cette période."));
  fill(cards.suivi, h("h2", "Suivi par période ", sel), bloc(k.annee, "A:" + annee), bloc(k.S1, `S:${annee}:S1`), bloc(k.S2, `S:${annee}:S2`));
}

// ------------------------------------------------------------------ autorisations par année
async function renderAut(annee, perimetre) {
  const sel = h("select", { "aria-label": "Année universitaire" }, S.annees.map((y) => h("option", { value: y, selected: y === annee }, y)));
  const per = h("select", { "aria-label": "Périmètre" }, [["actifs_si", "Vacataires actifs du SI"], ["actifs_liste", "Actifs de l'année (listes)"]]
    .map(([v, l]) => h("option", { value: v, selected: v === perimetre }, l)));
  sel.addEventListener("change", () => renderAut(sel.value, per.value));
  per.addEventListener("change", () => renderAut(sel.value, per.value));
  let r;
  try { r = await api(`/authorizations/year?annee=${encodeURIComponent(annee)}&perimetre=${perimetre}`); } catch (e) { return showError(e); }
  const c = r.counts;
  const q = h("input", { type: "search", placeholder: "Filtrer…", oninput: () => {
    const v = q.value.toLowerCase(); tbody.querySelectorAll("tr").forEach((tr) => tr.classList.toggle("hidden", !tr.textContent.toLowerCase().includes(v)));
  } });
  const tbody = h("tbody", r.rows.map((x) => h("tr", h("td", `${x.nom || ""} ${x.prenom || ""}`), h("td.small", x.departement || ""),
    h("td", pill(x.etat, x.verdict)),
    h("td.small", x.annees), h("td.small", x.fichiers.join(", ")))));
  fill(cards.aut, h("h2", "Autorisations ", sel, " ", per),
    h("div.kpis", kpi(c.ok, `autorisation ${annee} présente`), kpi(c.av, "à vérifier"), kpi(c.ko, "absente ou d'une autre année"),
      kpi(c.non_traite, "dossiers pas encore traités")),
    h("p.small.muted", "Information indicative (sans effet sur les « pièces manquantes »). L'année est celle écrite sur l'autorisation ; ",
      "si elle manque, elle est déduite de sa date (à vérifier). Encadrants : volume horaire non exigé."),
    q, h("div.scroll", { style: "margin-top:.4rem" }, h("table.simple", h("thead", h("tr", ["Enseignant", "Département", `Autorisation ${annee}`, "Années trouvées", "Pièces"].map((t) => h("th", t)))), tbody)));
}



// ------------------------------------------------------------------ conflits : statut imposé à la main ↔ liste importée (3.5)
async function renderConflicts() {
  let rows = [];
  try { rows = await api("/activity/conflicts"); } catch { /* rien */ }
  cards.conf.classList.toggle("hidden", !rows.length);
  if (!rows.length) return fill(cards.conf);
  const lbl = (r) => `${r.annee}${r.semestre ? " " + r.semestre : " (année)"}`;
  fill(cards.conf, h("h2", `Statuts à trancher (${rows.length})`),
    h("p", "Ces statuts actif / inactif, imposés à la main, sont contredits par une liste d'activité importée ensuite. ",
      "Votre choix reste appliqué tant que vous n'avez pas tranché."),
    h("div.scroll", h("table.simple", h("thead", h("tr", ["Enseignant", "Période", "Votre choix", "Liste importée", ""].map((x) => h("th", x)))),
      h("tbody", rows.map((r) => h("tr",
        h("td", h("a", { href: `#/fiche?id=${r.teacher_id}` }, `${r.nom} ${r.prenom}`), r.departement ? h("span.small.muted", ` – ${r.departement}`) : null),
        h("td", lbl(r)), h("td", h("b", r.is_active ? "Actif" : "Inactif"), r.motif ? h("div.small.muted", r.motif) : null),
        h("td.small", `${r.is_active ? "Inactif" : "Actif"} selon « ${r.filename || "liste"} »`),
        h("td.nowrap", h("button.small.primary", { onclick: () => decide(r, true) }, "Garder mon choix"), " ",
          h("button.small", { onclick: () => decide(r, false) }, "Appliquer la liste"))))))));
  async function decide(r, keep) {
    try {
      await api(`/activity/conflicts/${r.id}`, { method: "POST", body: { keep } });
      toast(keep ? "Votre choix est gardé." : "La liste d'activité est appliquée.", "ok");
      renderConflicts(); renderSuivi(S.annee_courante);
    } catch (e) { showError(e); }
  }
}
