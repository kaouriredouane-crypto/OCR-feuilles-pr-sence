// Paramètres (phase 4) : général (compte, OCR, port, priorités), référentiels historisés, apparence, sauvegardes.
import { renderLearning } from "./learning.js";
import { renderPaymentSettings } from "./payment.js";
import { renderUpdate } from "./update.js";
import { renderEcheancesSettings } from "./echeances.js";
import { renderConservation } from "./conservation.js";
import { checkBox, fileCheck, fullResult } from "./backup_check.js";
import { api, h, toast, showError, put, fill, confirmBox, dateTimeFR, sizeFR, download, applyAppearance, SKINS, modal, icon, S as SESSION } from "../core.js";

const TABS = [["general", "Général"], ["referentiels", "Référentiels"], ["propositions", "Propositions"], ["apparence", "Apparence"], ["sauvegardes", "Sauvegardes"],
  ["relances", "Relances"], ["echeances", "Échéances"], ["conservation", "Conservation"], ["paiement", "Paiement"], ["emplacement", "Emplacement des données"], ["mise-a-jour", "Mise à jour"], ["diagnostic", "Diagnostic"]];
const TKEY = "cd-parametres-onglet";

export async function render(main) {
  let cur = "general";
  try { cur = sessionStorage.getItem(TKEY) || "general"; } catch { /* défaut */ }
  const asked = new URLSearchParams(location.hash.split("?")[1] || "").get("onglet");   // ex. depuis l'Accueil
  if (asked) cur = asked;
  const bar = h("nav.subtabs", { "aria-label": "Rubriques des paramètres" });
  const body = h("div");
  put(main, h("h1", "Paramètres"), bar, body);
  const show = async (id) => {
    try { sessionStorage.setItem(TKEY, id); } catch { /* ignoré */ }
    fill(bar, TABS.map(([k, l]) => h("button" + (k === id ? ".active" : ""), { type: "button", "data-sub": k, onclick: () => show(k) }, l)));
    fill(body, h("p.muted", "Chargement…"));
    try {
      if (id === "general") await renderGeneral(body);
      else if (id === "referentiels") await renderReferentials(body);
      else if (id === "apparence") await renderAppearance(body);
      else if (id === "diagnostic") await renderDiagnostic(body);
      else if (id === "emplacement") await renderLocation(body);
      else if (id === "relances") await renderRelances(body);
      else if (id === "propositions") await renderLearning(body);
      else if (id === "mise-a-jour") await renderUpdate(body);
      else if (id === "paiement") await renderPaymentSettings(body);
      else if (id === "echeances") await renderEcheancesSettings(body);
      else if (id === "conservation") await renderConservation(body);
      else { fill(body, backupsCard); await renderBackups(); }
    } catch (e) { showError(e); }
  };
  await show(TABS.some(([k]) => k === cur) ? cur : "general");
}

// ------------------------------------------------------------------ général
async function renderGeneral(body) {
  const [s, port] = await Promise.all([api("/settings"), api("/local-port")]);
  const old = h("input", { type: "password", id: "op", autocomplete: "current-password" });
  const n1 = h("input", { type: "password", id: "n1", autocomplete: "new-password" });
  const n2 = h("input", { type: "password", id: "n2", autocomplete: "new-password" });
  const workers = h("input", { type: "number", id: "wk", min: 1, max: 16, value: s.ocr_workers });
  const awake = h("input", { type: "checkbox", id: "aw", checked: s.ocr_sans_veille, onchange: async () => {
    try { await api("/settings", { method: "PUT", body: { ocr_sans_veille: awake.checked } }); toast("Enregistré.", "ok"); }
    catch (err) { awake.checked = !awake.checked; showError(err); }
  } });
  const portIn = h("input", { type: "number", id: "lp", min: 1024, max: 65535, value: port.configured, style: "width:8rem" });
  fill(body, h("div.grid2",
    h("form.card", {
      onsubmit: async (e) => {
        e.preventDefault();
        try {
          await api("/auth/password", { method: "POST", body: { old: old.value, new: n1.value, confirm: n2.value } });
          toast("Mot de passe modifié.", "ok"); old.value = n1.value = n2.value = "";
        } catch (err) { showError(err); }
      },
    }, h("h2", "Mot de passe"),
      h("label.field", { for: "op" }, "Mot de passe actuel", old),
      h("label.field", { for: "n1" }, "Nouveau mot de passe", h("small", `Au moins ${s.min_password} caractères.`), n1),
      h("label.field", { for: "n2" }, "Confirmez", n2),
      h("button.primary", { type: "submit" }, "Changer le mot de passe"),
      h("p.small.muted", "Votre code de secours reste valable."),
      h("button", { type: "button", onclick: newRecoveryCode }, "Créer un nouveau code de secours…")),
    h("div",
      h("form.card", {
        onsubmit: async (e) => {
          e.preventDefault();
          try { await api("/settings", { method: "PUT", body: { ocr_workers: Number(workers.value) } }); toast("Enregistré. Pris en compte dès la fin des lectures en cours.", "ok"); }
          catch (err) { showError(err); }
        },
      }, h("h2", "Traitement OCR"),
        h("label.field", { for: "wk" }, "Lectures en parallèle",
          h("small", `Ce PC a ${s.cpu_count} cœurs ; conseillé : ${s.default_workers}. Plus = plus rapide mais PC plus chargé.`), workers),
        h("button.primary", { type: "submit" }, "Enregistrer"),
        h("label.check", { for: "aw", style: "margin-top:1rem" }, awake, " Empêcher la mise en veille du PC pendant une lecture"),
        h("p.small.muted", "Seulement quand le PC est branché. L'écran peut s'éteindre. Fermer le capot d'un portable peut toujours le mettre en veille.")),
      h("form.card", {
        onsubmit: async (e) => {
          e.preventDefault();
          try { await api("/local-port", { method: "PUT", body: { port: Number(portIn.value) } }); toast("Port enregistré : il sera utilisé au prochain lancement.", "ok"); }
          catch (err) { showError(err); }
        },
      }, h("h2", "Port local"),
        h("p.small", `L'application utilise actuellement le port ${port.current || "—"} sur ce PC (127.0.0.1, invisible du réseau). `,
          "Ne le changez que si un autre logiciel utilise déjà ce port."),
        h("div.row", h("label", "Port ", portIn), h("button", { type: "submit" }, "Enregistrer")),
        h("p.small.muted", `Par défaut : ${port.default}. Si le port choisi est occupé, le suivant libre est pris automatiquement.`))),
    h("div.card", h("h2", "Priorités du tableau de bord"),
      h("p", "Critères qui font apparaître un dossier dans la liste « Priorités » du tableau de bord."),
      h("button", { onclick: async () => { const { editCriteria } = await import("./dashboard.js"); const d = await api("/dashboard"); editCriteria(d.criteres); } }, "Choisir les critères…")),
    h("div.card", h("h2", "Données"),
      h("dl.kv", h("dt", "Dossier des données"), h("dd", s.data_dir),
        h("dt", "Version"), h("dd", s.version),
        h("dt", "Moteur OCR"), h("dd", s.engine_version)))));
}

async function newRecoveryCode() {
  const pw = h("input", { type: "password", autocomplete: "current-password", style: "width:100%" });
  const ok = await modal("Nouveau code de secours", h("div", h("p", "L'ancien code de secours cessera de fonctionner. Saisissez votre mot de passe pour confirmer."), pw),
    [{ label: "Annuler" }, { label: "Créer le nouveau code", primary: true, value: true }]);
  if (!ok) return;
  try {
    const r = await api("/auth/recovery-code", { method: "POST", body: { password: pw.value } });
    const { showRecoveryCode } = await import("../app.js");
    await showRecoveryCode(r.recovery_code, false);
  } catch (e) { showError(e); }
}

// ------------------------------------------------------------------ référentiels
let refKind = "grades";
async function renderReferentials(body) {
  const list = await api("/referentials");
  const sel = h("select", { id: "ref-kind", onchange: () => { refKind = sel.value; draw(); } },
    list.map((r) => h("option", { value: r.kind, selected: r.kind === refKind }, `${r.label}${r.version ? ` (version ${r.version})` : " (origine)"}`)));
  const box = h("div");
  fill(body, h("div.card", h("h2", "Référentiels du contrôle"),
    h("p", "Les règles de contrôle ne changent pas : vous modifiez seulement leurs listes (grades, banques, mots-clés, seuil). ",
      "Chaque enregistrement crée une nouvelle version ; vous pouvez toujours revenir à une version précédente ou aux valeurs d'origine."),
    h("label.field", "Référentiel", sel)), box);
  const draw = async () => {
    const kind = refKind;
    try {
      const d = await api(`/referentials/${kind}`);
      if (kind === refKind) EDITORS[kind](box, d, () => renderReferentials(body));       // réponse tardive d'un autre choix : ignorée
    }
    catch (e) { showError(e); }
  };
  await draw();
}

function saveBar(kind, getContent, redraw, extra) {
  const comment = h("input", { placeholder: "Commentaire (facultatif) : pourquoi ce changement ?", style: "flex:1;min-width:260px", id: "ref-comment" });
  return h("div.ref-tools", comment, extra || null, h("button.primary", { id: "ref-save", onclick: async () => {
    try {
      await api(`/referentials/${kind}`, { method: "PUT", body: { content: getContent(), comment: comment.value } });
      await redraw();                                    // message une fois la page à jour : rien de saisi ensuite n'est effacé
      toast("Nouvelle version enregistrée.", "ok");
      recalcNotice();
    } catch (e) { showError(e); }
  } }, "Enregistrer une nouvelle version"));
}

function recalcNotice() {
  const n = document.getElementById("ref-recalc");
  if (n) n.classList.remove("hidden");
}

function historyCard(kind, d, redraw) {
  return h("div.card", h("h2", "Historique des versions"),
    h("div.notice.hidden#ref-recalc", h("p", "Les dossiers déjà traités gardent leurs verdicts tant qu'ils ne sont pas recalculés. ",
      "Le recalcul réutilise les lectures déjà faites : il est rapide."),
    h("button.primary", { onclick: async () => {
      try { await api("/jobs", { method: "POST", body: { scope: "recalcul" } }); toast("Recalcul lancé (onglet Traitement OCR).", "ok"); }
      catch (e) { showError(e); }
    } }, "Recalculer les dossiers déjà traités")),
    h("table.simple", h("thead", h("tr", h("th", "Version"), h("th", "Date"), h("th", "Commentaire"), h("th", "Éléments"), h("th", ""))),
      h("tbody", d.history.map((v) => h("tr", h("td", v.version ? `Version ${v.version}` : "Origine", v.current ? h("span.badge.valide", "en vigueur") : null),
        h("td", v.created_at ? dateTimeFR(v.created_at) : "—"), h("td", v.comment || ""), h("td", String(v.size)),
        h("td", v.current ? null : h("button", { onclick: async () => {
          if (!await confirmBox("Revenir à cette version", "Une nouvelle version identique à celle-ci sera créée (rien n'est effacé de l'historique).", "Revenir")) return;
          try { await api(`/referentials/${kind}/restore`, { method: "POST", body: { version_id: v.id } }); await redraw(); toast("Version rétablie.", "ok"); recalcNotice(); }
          catch (e) { showError(e); }
        } }, "Revenir à cette version")))))));
}

const EDITORS = {
  grades(box, d, redraw) {
    let rows = d.content.map((r, i) => ({ ...r, rule: d.rules[i] }));
    const q = h("input", { type: "search", placeholder: "Rechercher un grade…", style: "min-width:260px" });
    const tbody = h("tbody");
    const drawRows = () => {
      const t = q.value.trim().toLowerCase();
      fill(tbody, rows.map((r, i) => (t && !`${r.fr} ${r.ar}`.toLowerCase().includes(t)) ? null : h("tr",
        h("td", h("input", { value: r.fr, "aria-label": "Libellé français", oninput: (e) => { r.fr = e.target.value; } })),
        h("td", h("input", { value: r.ar, dir: "rtl", lang: "ar", "aria-label": "Libellé arabe", oninput: (e) => { r.ar = e.target.value; } })),
        h("td.rule" + (r.rule === null ? ".none" : ""), r.rule === undefined ? "(calculée à l'enregistrement)" : (r.rule || "Aucune règle connue → « Non justifié (contrôle manuel) »")),
        h("td", h("button.icon", { title: "Retirer cette ligne", onclick: () => { rows.splice(i, 1); drawRows(); } }, "✕")))));
    };
    q.addEventListener("input", drawRows);
    drawRows();
    fill(box, h("div.card", h("h2", `Table des grades FR/AR (${rows.length})`),
      h("p.small", "Le grade proposé est toujours écrit au libellé exact de cette table. La colonne « Règle reconnue » montre comment le moteur interprète chaque libellé ; ",
        "un libellé sans règle connue donne « Non justifié (contrôle manuel) »."),
      h("div.ref-tools", q, h("button", { id: "grade-add", onclick: () => { rows.push({ fr: "", ar: "", rule: undefined }); q.value = ""; drawRows(); tbody.lastElementChild?.querySelector("input")?.focus(); } }, "+ Ajouter un grade")),
      h("div.scroll", { style: "max-height:55vh" }, h("table.simple.ref-table", h("thead", h("tr", h("th", "Libellé français"), h("th", "Libellé arabe"), h("th", "Règle reconnue"), h("th", ""))), tbody)),
      saveBar("grades", () => rows.map(({ fr, ar }) => ({ fr, ar })), redraw)), historyCard("grades", d, redraw));
  },
  banks(box, d, redraw) {
    const rows = d.content.map((r) => ({ ...r }));
    const tbody = h("tbody");
    const drawRows = () => fill(tbody, rows.map((r, i) => h("tr",
      h("td", h("input", { value: r.code, maxlength: 3, style: "width:5rem", "aria-label": "Code", oninput: (e) => { r.code = e.target.value; } })),
      h("td", h("input", { value: r.name, "aria-label": "Banque", oninput: (e) => { r.name = e.target.value; } })),
      h("td", h("button.icon", { title: "Retirer", onclick: () => { rows.splice(i, 1); drawRows(); } }, "✕")))));
    drawRows();
    fill(box, h("div.card", h("h2", `Codes banques (${rows.length})`),
      h("p.small", "Code = 3 premiers chiffres du RIB (codes établissements Bank Al-Maghrib). Sert à nommer la banque à partir du RIB."),
      h("div.ref-tools", h("button", { onclick: () => { rows.push({ code: "", name: "" }); drawRows(); } }, "+ Ajouter un code")),
      h("div.scroll", { style: "max-height:55vh" }, h("table.simple.ref-table", h("thead", h("tr", h("th", "Code"), h("th", "Banque"), h("th", ""))), tbody)),
      saveBar("banks", () => rows, redraw)), historyCard("banks", d, redraw));
  },
  keywords(box, d, redraw) {
    const content = JSON.parse(JSON.stringify(d.content));
    let typ = Object.keys(content)[0];
    const typSel = h("select", { id: "kw-type", onchange: () => { typ = typSel.value; drawList(); } },
      Object.keys(content).map((t) => h("option", { value: t }, d.doc_labels[t] || t)));
    const list = h("tbody");
    const word = h("input", { id: "kw-word", placeholder: "Mot ou expression (ex. attestation de présence)", style: "min-width:280px" });
    const weight = h("input", { type: "number", id: "kw-weight", min: 1, max: 10, value: 4, style: "width:5rem" });
    const drawList = () => fill(list, content[typ].map((kw, i) => h("tr",
      h("td", h("code", kw[0])),
      h("td", h("input", { type: "number", min: 1, max: 10, value: kw[1], style: "width:5rem", "aria-label": "Poids", oninput: (e) => { kw[1] = Number(e.target.value); } })),
      h("td", h("button.icon", { title: "Retirer", onclick: () => { content[typ].splice(i, 1); drawList(); } }, "✕")))));
    drawList();
    const text = h("textarea", { rows: 4, style: "width:100%", placeholder: "Collez ici le texte d'une page pour voir comment elle serait classée (règles en vigueur)." });
    const fname = h("input", { placeholder: "Nom du fichier (facultatif)", style: "min-width:260px" });
    const res = h("p");
    fill(box, h("div.card", h("h2", "Mots-clés de classement des pièces"),
      h("p.small", "Chaque page reçoit des points pour les mots-clés trouvés ; le type qui a le plus de points l'emporte (4 points au moins). ",
        "Les mots sont comparés sans accents ni majuscules."),
      h("label.field", "Type de pièce", typSel),
      h("div.scroll", { style: "max-height:40vh" }, h("table.simple.ref-table", h("thead", h("tr", h("th", "Mot-clé (motif du moteur)"), h("th", "Points"), h("th", ""))), list)),
      h("div.ref-tools", word, h("label", "Points ", weight), h("button", { id: "kw-add", onclick: async () => {
        try { const r = await api("/referentials/keywords/pattern", { method: "POST", body: { text: word.value } }); content[typ].push([r.pattern, Number(weight.value)]); word.value = ""; drawList(); }
        catch (e) { showError(e); }
      } }, "+ Ajouter")),
      saveBar("keywords", () => content, redraw)),
    h("div.card", h("h2", "Tester le classement"), text, h("div.ref-tools", fname, h("button", { onclick: async () => {
      try { const r = await api("/referentials/keywords/test", { method: "POST", body: { text: text.value, filename: fname.value } });
        fill(res, "Type retenu : ", h("b", r.label), r.scores.length ? ` — points : ${r.scores.map(([l, v]) => `${l} ${v}`).join(", ")}` : " — aucun mot-clé trouvé"); }
      catch (e) { showError(e); }
    } }, "Tester")), res, h("p.small.muted", "Le test utilise les mots-clés enregistrés (pensez à enregistrer vos ajouts avant de tester).")),
    historyCard("keywords", d, redraw));
  },
  filename_hints(box, d, redraw) {
    const content = JSON.parse(JSON.stringify(d.content));
    const inputs = Object.keys(content).map((t) => {
      const i = h("input", { value: content[t].join(", "), style: "width:100%", "aria-label": d.doc_labels[t] || t });
      i.addEventListener("input", () => { content[t] = i.value.split(",").map((x) => x.trim()).filter(Boolean); });
      return h("tr", h("th", d.doc_labels[t] || t), h("td", i));
    });
    fill(box, h("div.card", h("h2", "Indices dans le nom des fichiers"),
      h("p.small", "Un mot du nom de fichier (ex. « Contrat_Dupont.pdf ») donne 4 points au type de pièce correspondant. Séparez les mots par des virgules."),
      h("table.simple.ref-table", h("tbody", inputs)), saveBar("filename_hints", () => content, redraw)), historyCard("filename_hints", d, redraw));
  },
  thresholds(box, d, redraw) {
    const s = h("input", { type: "number", id: "th-score", min: 1, max: 100, value: d.content.score_threshold, style: "width:6rem" });
    const pl = h("input", { type: "number", id: "th-plafond", min: 1, max: 2000, value: d.content.plafond_heures || 200, style: "width:6rem" });
    fill(box, h("div.card", h("h2", "Seuils"),
      h("label.field", { for: "th-score" }, "Score de fiabilité minimal (%)",
        h("small", "En dessous, la ligne est surlignée en jaune dans la grille et dans l'Excel, et le dossier est proposé au retraitement."), s),
      h("p.small.muted", "Les statuts s'affichent en pastilles (vert, orange, rouge, gris, bleu) ; l'export Excel garde ses couleurs d'origine."),
      h("label.field", { for: "th-plafond" }, "Plafond annuel d'heures d'un vacataire",
        h("small", "Au-dessus, le dossier est signalé dans « À traiter » (heures incohérentes) et reste hors de l'état de paiement tant que l'anomalie est ouverte."), pl),
      saveBar("thresholds", () => ({ score_threshold: Number(s.value), plafond_heures: Number(pl.value) }), redraw)), historyCard("thresholds", d, redraw));
  },
};

// ------------------------------------------------------------------ apparence
async function renderAppearance(body) {
  const a = await api("/appearance");
  let logo = a.logo;
  const root = document.documentElement;
  const state = { skin: a.skin || "majorelle", theme: a.theme === "sombre" ? "sombre" : "clair", custom: !!a.primary_custom };
  // aperçu immédiat : le thème s'applique dès le clic, « Enregistrer » le garde (sinon il revient au prochain affichage)
  const preview = () => applyAppearance({ ...a, skin: state.skin, theme: state.theme, primary_custom: state.custom, primary: color.value,
    logo, title: title.value, background: bgs.map((l) => l.querySelector("input")).find((x) => x.checked).value });
  const color = h("input", { type: "color", id: "ap-color", value: a.primary, disabled: !state.custom, oninput: () => state.custom && preview() });
  const custom = h("input", { type: "checkbox", id: "ap-custom", checked: state.custom, onchange: () => {
    state.custom = custom.checked; color.disabled = !state.custom; preview(); } });
  const title = h("input", { id: "ap-title", value: a.title || "", maxlength: 80, placeholder: "ex. Faculté de médecine (affiché en haut de l'écran)", style: "width:100%" });
  const skins = h("div.skin-pick", { role: "radiogroup", "aria-label": "Thème" }, SKINS.map((k) => h("label.skin-card", { "data-skin-card": k.id },
    h("input", { type: "radio", name: "ap-skin", value: k.id, checked: state.skin === k.id, onchange: () => { state.skin = k.id; preview(); } }),
    h("span.skin-sw", { "aria-hidden": "true" }, k.sw.map((c) => h("i", { style: `background:${c}` }))),
    h("b", k.label), h("small", k.desc))));
  const themes = ["clair", "sombre"].map((t) => h("label", { style: "margin-right:1rem" }, h("input", { type: "radio", name: "ap-theme", value: t,
    checked: state.theme === t, onchange: () => { state.theme = t; preview(); } }), " ", t === "clair" ? "Clair (conseillé)" : "Sombre"));
  const bgs = [["image", "Image (papier en clair, lignes en sombre)"], ["uni", "Uni"]].map(([v, l]) => h("label", { style: "margin-right:1rem" },
    h("input", { type: "radio", name: "ap-bg", value: v, checked: (a.background || "image") === v, onchange: () => { root.dataset.bg = v; } }), " ", l));
  const logoBox = h("div.row");
  const drawLogo = () => fill(logoBox, logo ? h("img", { src: logo, alt: "Logo", style: "height:48px;background:#fff;border:1px solid var(--border);border-radius:4px;padding:2px" }) : h("span.muted", "Aucun logo."),
    logo ? h("button", { onclick: () => { logo = ""; drawLogo(); } }, "Retirer le logo") : null);
  drawLogo();
  const file = h("input", { type: "file", id: "ap-logo", accept: "image/png,image/jpeg", onchange: () => {
    const f = file.files[0];
    if (!f) return;
    if (f.size > 300000) { toast("Logo trop lourd (300 Ko au plus).", "error"); file.value = ""; return; }
    const rd = new FileReader();
    rd.onload = () => { logo = rd.result; drawLogo(); };
    rd.readAsDataURL(f);
  } });
  fill(body, h("div.card", h("h2", "Apparence"),
    h("p", "Thème"), skins,
    h("p", "Mode", h("br"), themes),
    h("p.small.muted", "Les trois thèmes gardent les mêmes pastilles de statut, en clair comme en sombre. Le thème s'affiche dès le clic ; « Enregistrer » le garde."),
    h("p", "Fond d'écran", h("br"), bgs),
    h("label.field", { for: "ap-color" }, "Couleur principale", h("small", "Par défaut, celle du thème. Une couleur choisie remplace l'accent et le bandeau de l'Accueil ; une couleur trop claire est refusée (texte blanc illisible)."),
      h("label.row", { style: "font-weight:400" }, custom, "Choisir ma propre couleur"), h("div.row", color)),
    h("label.field", { for: "ap-title" }, "Nom affiché (facultatif)", title),
    h("label.field", { for: "ap-logo" }, "Logo (PNG ou JPEG, 300 Ko au plus ; aucun logo par défaut)", file), logoBox,
    h("div.row", { style: "margin-top:1rem" }, h("button.primary", { id: "ap-save", onclick: async () => {
      try {
        const background = bgs.map((l) => l.querySelector("input")).find((i) => i.checked).value;
        const payload = { skin: state.skin, theme: state.theme, primary_custom: state.custom, title: title.value, logo: logo || "", background };
        if (state.custom) payload.primary = color.value;
        const r = await api("/appearance", { method: "PUT", body: payload });
        Object.assign(a, r); applyAppearance(r); toast("Apparence enregistrée.", "ok");
      } catch (e) { showError(e); }
    } }, "Enregistrer"))));
}

// ------------------------------------------------------------------ sauvegardes
const backupsCard = h("div.card");
async function renderBackups() {
  const b = await api("/backups");
  // la rubrique est redessinée après « Sauvegarder maintenant » : la case cochée entre-temps reste cochée
  const withPieces = h("input", { type: "checkbox", id: "bk-pieces", checked: !!document.getElementById("bk-pieces")?.checked });
  const file = h("input", { type: "file", accept: ".cdsave", id: "bk-file" });
  const secret = h("input", { type: "password", id: "bk-secret", placeholder: "Mot de passe ou code de secours de la sauvegarde", style: "width:100%" });
  const exportBox = h("div.export-box");
  const dir = h("input", { id: "bk-dir", value: b.custom_dir || "", placeholder: b.dir, style: "width:100%" });
  fill(backupsCard, h("h2", "Sauvegardes"),
    h("p", `Automatiques toutes les ${b.interval_minutes} minutes, seulement si des données ont changé. Une seule est gardée : chaque nouvelle remplace la précédente, une fois écrite en entier. S'y ajoutent la dernière faite avant une mise à jour, avant une restauration, avant une clôture et la dernière faite à la main (6 mois au plus).`),
    h("p.small.muted", b.last ? `Dernière sauvegarde : ${dateTimeFR(b.last.at)}.` : "Aucune sauvegarde pour l'instant.", b.pending_changes ? " Des modifications attendent la prochaine sauvegarde." : ""),
    h("div.row", h("button", { onclick: async () => { try { await api("/backups/now", { method: "POST" }); toast("Sauvegarde faite.", "ok"); renderBackups(); } catch (e) { showError(e); } } }, "Sauvegarder maintenant")),
    checkBox(b.check, renderBackups),
    h("details", { style: "margin:.6rem 0" }, h("summary", `Sauvegardes automatiques (${b.auto.length})`),
      h("div.scroll", h("table.simple", h("tbody", b.auto.map((a) => h("tr", h("td", dateTimeFR(a.at)), h("td.small.muted", sizeFR(a.size)), h("td.small", a.bad ? h("span.bk-bad", { title: a.bad }, "défectueuse") : a.verified ? "vérifiée" : a.tag),
        h("td", a.bad ? null : h("button.small", { onclick: () => restoreAuto(a) }, "Restaurer")))))))),
    h("h3", "Sauvegarde complète (à garder hors du PC)"),
    h("p.small", "Un fichier .cdsave, chiffré, restaurable avec votre mot de passe ou votre code de secours, y compris sur un autre PC."),
    h("label", withPieces, " Inclure les pièces (fichier plus gros, mais indispensable sur un autre PC)"),
    h("div.row", { style: "margin-top:.4rem" }, h("button.primary", { id: "bk-export", onclick: async (ev) => {
      const btn = ev.currentTarget;
      try {
        const { token } = await api("/backups/export/start", { method: "POST", body: { with_pieces: withPieces.checked } });
        btn.disabled = true;
        await followExport(token, exportBox);
      } catch (e) { showError(e); }
      btn.disabled = false;
    } }, "Exporter une sauvegarde complète")),
    exportBox,
    fileCheck(),
    h("h3", "Restaurer une sauvegarde complète"),
    h("div.notice.warn.small", "L'état actuel est d'abord sauvegardé automatiquement. Ensuite, reconnectez-vous avec le mot de passe valable à la date de la sauvegarde."),
    h("label.field", { for: "bk-file" }, "Fichier .cdsave", file), h("label.field", { for: "bk-secret" }, "Mot de passe ou code de secours", secret),
    h("button.danger", { onclick: restoreFull }, "Restaurer"),
    h("h3", "Dossier des sauvegardes automatiques"),
    /onedrive|dropbox|google ?drive/i.test(b.custom_dir || b.dir) ? h("div.notice.warn.small", "Ce dossier est synchronisé (OneDrive ou autre). Chaque sauvegarde y est écrite d'un coup et remplace la précédente, mais la synchronisation renvoie une copie complète de la base à chaque fois. Pour une copie hors du PC, préférez la sauvegarde complète ; laissez ce champ vide pour le dossier local par défaut.") : null,
    h("label.field", { for: "bk-dir" }, "Dossier", h("small", "Laissez vide pour le dossier par défaut. Un disque externe ou un dossier réseau est conseillé."), dir),
    h("button", { onclick: async () => { try { await api("/backups/settings", { method: "PUT", body: { dir: dir.value } }); toast("Dossier enregistré.", "ok"); renderBackups(); } catch (e) { showError(e); } } }, "Enregistrer le dossier"));

  async function restoreAuto(a) {
    if (!await confirmBox("Restaurer cette sauvegarde", `Les données reviennent à l'état du ${dateTimeFR(a.at)}. L'état actuel est sauvegardé d'abord. Vous devrez vous reconnecter.`, "Restaurer", true)) return;
    try { await api("/backups/restore-auto", { method: "POST", body: { name: a.name } }); location.reload(); } catch (e) { showError(e); }
  }
  async function restoreFull() {
    if (!file.files[0] || !secret.value) return toast("Choisissez le fichier et saisissez le mot de passe ou le code de secours.", "error");
    if (!await confirmBox("Restaurer la sauvegarde complète", "Toutes les données actuelles seront remplacées par celles de la sauvegarde (l'état actuel est sauvegardé d'abord).", "Restaurer", true)) return;
    const fd = new FormData(); fd.append("file", file.files[0]); fd.append("secret", secret.value);
    try { await api("/backups/restore-full", { method: "POST", form: fd }); SESSION.csrf = null; toast("Sauvegarde restaurée : reconnectez-vous.", "ok"); setTimeout(() => location.reload(), 1200); }
    catch (e) { showError(e); }
  }
}


// sauvegarde complète préparée en arrière-plan (3.5.2) : progression, emplacement du fichier, téléchargement en flux
async function followExport(token, box) {
  let mark = "", since = Date.now();
  for (;;) {
    let j;
    try { j = await api(`/backups/export/${token}`); } catch (e) { showError(e); return; }
    if (j.state === "en cours") {
      const now = `${j.phase}/${j.done}/${j.bytes}`;                     // aucune progression pendant 10 min : on le dit (D-113)
      if (now !== mark) { mark = now; since = Date.now(); }
      else if (Date.now() - since > 600000) {
        fill(box, h("div.notice.warn", "La préparation de la sauvegarde complète n'avance plus depuis 10 minutes. "
          + "Vérifiez la place disque (Paramètres › Diagnostic), puis relancez-la ; si cela se répète, envoyez le rapport d'incident."));
        return;
      }
      const pc = j.total ? Math.round((100 * j.done) / j.total) : 3;
      fill(box, h("p.small", `${j.phase === "vérification" ? "Vérification" : "Préparation"} de la sauvegarde complète… ${j.total ? `${j.done} / ${j.total} pièce(s), ${sizeFR(j.bytes)} sur ${sizeFR(j.size)}` : j.phase === "vérification" ? "contrôle de la base" : "copie de la base"}`),
        h("div.progress", h("div", { style: `width:${pc}%` })));
      await new Promise((r) => setTimeout(r, 1000));
      continue;
    }
    if (j.state === "erreur") { fill(box, h("div.notice.warn", "La sauvegarde complète a échoué : " + j.error)); return; }
    fill(box, j.check ? fullResult(j.check) : null, h("div.notice.ok-notice",
      h("p", h("b", "Sauvegarde complète prête "), `(${sizeFR(j.size)}). Elle est enregistrée ici :`),
      h("p", h("code.bk-path", j.path)),
      h("p.small", "Copiez ce fichier sur une clé USB ou un disque externe, ou téléchargez-le :"),
      h("a.btn.primary", { href: `/api/backups/export/${token}/file`, download: j.name, id: "bk-download" }, "Télécharger " + j.name)));
    toast("Sauvegarde complète prête.", "ok");
    return;
  }
}

// ------------------------------------------------------------------ emplacement des données (3.15.0, D-123)
async function renderLocation(body) {
  const d = await api("/data-location");
  const max = Math.max(1, ...d.parts.map((p) => p.bytes));
  const target = h("input", { id: "loc-target", placeholder: "D:\\ControleDossiers", style: "width:100%", autocomplete: "off",
    value: (d.drives.find((x) => !x.current) || {}).suggestion || "" });
  const checkBox = h("div", { id: "loc-check", role: "status", "aria-live": "polite" });
  const rows = d.parts.map((p) => h("tr", h("td", p.label), h("td.small.num", sizeFR(p.bytes)),
    h("td", { style: "width:40%" }, h("div.progress", { "aria-hidden": "true" }, h("div", { style: `width:${Math.max(1, Math.round((100 * p.bytes) / max))}%` })))));
  const drives = d.drives.length ? h("div.row.wrap", d.drives.map((x) => h("button", { type: "button", disabled: x.current,
    title: x.current ? "Disque actuel" : "", onclick: () => { target.value = x.suggestion; fill(checkBox); } },
  `${x.letter}: — ${sizeFR(x.free)} libres${x.current ? " (actuel)" : ""}`))) : null;
  const backBtn = d.moved ? h("button", { type: "button", id: "loc-back", onclick: () => go(d.default) }, "Revenir au dossier par défaut") : null;
  fill(body,
    h("div.card", h("h2", "Place occupée par l'application"),
      h("p", "Dossier des données : ", h("code.bk-path", d.path), d.moved ? " (déplacé)" : " (dossier par défaut)"),
      h("p", h("b", sizeFR(d.total)), " au total", d.free != null ? ` · ${sizeFR(d.free)} libres sur ce disque.` : "."),
      h("table.simple", { id: "loc-usage" }, h("tbody", rows)),
      d.backups_elsewhere ? h("p.small.muted", `Les sauvegardes automatiques sont dans un autre dossier (${d.backups_elsewhere.path}) : ${sizeFR(d.backups_elsewhere.bytes)}, non comptées ci-dessus.`) : null),
    h("div.card", h("h2", "Déplacer le dossier des données"),
      h("p", "Pour libérer de la place sur C:, déplacez les données (base, pièces, lectures, sauvegardes) sur un autre disque de l'ordinateur. Le programme, lui, ne bouge pas."),
      h("ul.small",
        h("li", "Tout est copié puis vérifié fichier par fichier ; l'ancienne copie n'est effacée qu'après."),
        h("li", "L'application est indisponible pendant la copie (quelques minutes pour quelques Go), puis reprend toute seule."),
        h("li", "Choisissez un disque interne (pas une clé USB ni OneDrive) et un dossier vide ou nouveau.")),
      drives ? h("p.small", "Disques de l'ordinateur :") : null, drives,
      h("label.field", { for: "loc-target" }, "Nouveau dossier", target),
      h("div.row", h("button", { type: "button", id: "loc-verify", onclick: verify }, "Vérifier"),
        h("button.primary", { type: "button", id: "loc-move", onclick: () => go(target.value) }, "Déplacer les données…"), backBtn),
      checkBox));

  async function verify() {
    try {
      const c = await api("/data-location/check", { method: "POST", body: { target: target.value } });
      fill(checkBox, h("div.notice.ok-notice.small", `Ce dossier convient : ${sizeFR(c.needed)} à copier, ${sizeFR(c.free)} libres.`));
    } catch (e) { fill(checkBox, h("div.notice.warn.small", e.message)); }
  }
  async function go(dest) {
    let c;
    try { c = await api("/data-location/check", { method: "POST", body: { target: dest } }); }
    catch (e) { fill(checkBox, h("div.notice.warn.small", e.message)); return; }
    if (!await confirmBox("Déplacer le dossier des données",
      `Les données (${sizeFR(c.needed)}) vont être copiées dans ${c.target}, vérifiées, puis effacées de l'ancien emplacement. L'application sera indisponible pendant la copie.`,
      "Déplacer")) return;
    try { await api("/data-location/move", { method: "POST", body: { target: dest } }); }
    catch (e) { showError(e); return; }
    await followMove();
    await renderLocation(body);
  }
}

// fenêtre d'attente pendant le déplacement : la base est fermée, seul l'avancement est disponible
async function followMove() {
  const bar = h("div", { style: "width:2%" });
  const msg = h("p", { role: "status", "aria-live": "polite" }, "Préparation…");
  const veil = h("div.modal-bg", { id: "move-veil" }, h("div.modal", { role: "dialog", "aria-modal": "true", "aria-labelledby": "move-title" },
    h("h2", { id: "move-title" }, "Déplacement des données"), msg,
    h("div.progress", bar), h("p.small.muted", "Ne fermez pas cette fenêtre ni l'application.")));
  document.body.append(veil);
  try {
    for (;;) {
      await new Promise((r) => setTimeout(r, 800));
      let s;
      try { s = await api("/data-location/status"); } catch { continue; }
      const pc = s.total ? Math.min(100, Math.round((100 * s.done) / s.total)) : 2;
      bar.style.width = `${Math.max(2, pc)}%`;
      fill(msg, s.message || "", s.state === "copie" && s.total ? ` ${sizeFR(s.done)} sur ${sizeFR(s.total)}.` : "");
      if (s.state === "terminé") { toast(s.message, "ok"); return; }
      if (s.state === "erreur") { toast(s.message, "error"); return; }
    }
  } finally { veil.remove(); }
}

// ------------------------------------------------------------------ diagnostic (phase 2, D-113)
const DIAG_LABEL = { ok: "OK", info: "Info", attention: "À vérifier", erreur: "Erreur" };
const DIAG_SUMMARY = {
  ok: "Tout fonctionne normalement.",
  attention: "L'application fonctionne, mais certains points sont à vérifier.",
  erreur: "Un problème empêche une partie de l'application de fonctionner : suivez la marche à suivre indiquée.",
};

async function renderDiagnostic(body) {
  const list = h("div.diag-list", { id: "diag-list" });
  const summary = h("p.diag-summary", { id: "diag-summary", role: "status", "aria-live": "polite" });
  const when = h("p.small.muted", { id: "diag-when" });
  const runBtn = h("button.primary", { type: "button", id: "diag-run" }, "Relancer le diagnostic");
  const draw = (d) => {
    summary.className = "diag-summary diag-" + d.worst;
    fill(summary, icon(d.worst === "ok" ? "check" : "alert"), " ", DIAG_SUMMARY[d.worst] || "");
    fill(when, `Vérifié le ${dateTimeFR(d.at)}${d.deep ? "" : " (sans le test de lecture)"} · version ${d.version}.`);
    fill(list, d.items.map((it) => h("div.diag-item.diag-" + it.status, { "data-id": it.id },
      h("span.diag-badge", DIAG_LABEL[it.status] || it.status),
      h("div", h("b", it.title), h("p", it.detail), it.remedy ? h("p.diag-remedy", h("b", "Que faire : "), it.remedy) : null))));
  };
  const run = async () => {
    runBtn.disabled = true;
    fill(runBtn, "Vérification en cours… (jusqu'à 1 min 30)");
    try { draw(await api("/diagnostic?refresh=1", { timeout: 180000 })); }
    catch (e) { showError(e); }
    finally { runBtn.disabled = false; fill(runBtn, "Relancer le diagnostic"); }
  };
  runBtn.addEventListener("click", run);
  const reportBtn = h("button", { type: "button", id: "diag-report" }, icon("down"), " Préparer le rapport d'incident");
  reportBtn.addEventListener("click", async () => {
    reportBtn.disabled = true;
    try {
      const name = await download("/diagnostic/report", {});
      toast(`Rapport enregistré dans vos Téléchargements : ${name}. Envoyez ce fichier au support.`, "ok");
    } catch (e) { showError(e); }
    finally { reportBtn.disabled = false; }
  });
  fill(body,
    h("div.card", h("h2", "Diagnostic de l'installation"),
      h("p", "Vérifie Tesseract et ses dictionnaires, le processus de lecture, la place disque, la base, les sauvegardes et les erreurs récentes. Il est fait automatiquement à chaque démarrage."),
      summary, when, h("div.row", runBtn), list),
    h("div.card", h("h2", "Rapport d'incident"),
      h("p", "Si quelque chose ne fonctionne pas, préparez ce rapport et envoyez-le au support à la place d'une capture d'écran."),
      h("p.small", "Il contient le diagnostic, le journal technique récent et les erreurs de l'écran. Il ne contient aucune pièce, aucune base, aucun mot de passe ; les noms des enseignants, les noms de fichiers, les CIN et les RIB y sont masqués. Vous pouvez ouvrir chaque fichier du ZIP avec le Bloc-notes pour le vérifier."),
      h("div.row", reportBtn)));
  const d = await api("/diagnostic?refresh=0");
  draw(d);
}

// ------------------------------------------------------------------ relances (3.18, D-127)
async function renderRelances(body) {
  const [s, { langs: all, organisations: orgs }] = await Promise.all([api("/relances/settings"), api("/relances")]);
  const sig = h("input", { id: "rl-sig", value: s.signataire });
  const ent = h("textarea", { id: "rl-ent", rows: 3 }, s.entete);
  const ville = h("input", { id: "rl-ville", value: s.ville });
  const delai = h("input", { id: "rl-delai", type: "number", min: 1, max: 90, value: s.delai, style: "width:6rem" });
  const esc = h("input", { id: "rl-esc", type: "number", min: 0, max: 10, value: s.escalade ?? 2, style: "width:6rem" });
  const sNom = h("input", { id: "rl-snom", value: s.scolarite_nom });
  const sMail = h("input", { id: "rl-smail", type: "email", value: s.scolarite_email, placeholder: "adresse@exemple.ma" });
  const sDelai = h("input", { id: "rl-sdelai", type: "number", min: 1, max: 90, value: s.delai_scolarite, style: "width:6rem" });
  const sOrg = h("select", { id: "rl-sorg" }, Object.entries(orgs).map(([k, l]) => h("option", { value: k, selected: k === s.organisation }, l)));
  const boxes = Object.entries(all).map(([k, l]) => h("label.rl-lang", h("input", { type: "checkbox", value: k, checked: s.langs.includes(k) }), " ", l));
  fill(body, h("form.card", {
    onsubmit: async (e) => {
      e.preventDefault();
      const langs = boxes.map((b) => b.querySelector("input")).filter((c) => c.checked).map((c) => c.value);
      if (!langs.length) return toast("Choisissez au moins une langue.", "error");
      try {
        await api("/relances/settings", { method: "PUT",
          body: { signataire: sig.value, entete: ent.value, ville: ville.value, delai: Number(delai.value), escalade: Number(esc.value), langs,
            scolarite_nom: sNom.value, scolarite_email: sMail.value, delai_scolarite: Number(sDelai.value), organisation: sOrg.value } });
        toast("Réglages des relances enregistrés.", "ok");
      } catch (err) { showError(err); }
    },
  }, h("h2", "Relance de la scolarité"),
  h("p.small.muted", "L'état des pièces manquantes, que la scolarité utilise pour relancer les enseignants."),
  h("label.field", { for: "rl-snom" }, "Destinataire", h("small", "Repris après « À l'attention de »."), sNom),
  h("label.field", { for: "rl-smail" }, "Adresse courriel", h("small", "Facultatif : reprise dans le courriel d'accompagnement."), sMail),
  h("label.field", { for: "rl-sdelai" }, "Délai de réponse de la scolarité (jours)", sDelai),
  h("label.field", { for: "rl-sorg" }, "Organisation proposée", h("small", "Modifiable à chaque état."), sOrg),
  h("h2", "En-tête, signature et suivi"),
  h("p.small.muted", "Repris dans l'état pour la scolarité, les lettres et les courriels aux enseignants."),
  h("label.field", { for: "rl-ent" }, "En-tête", h("small", "Une ligne par ligne d'en-tête (ex. nom de l'établissement, service)."), ent),
  h("label.field", { for: "rl-ville" }, "Ville", h("small", "Pour « Fait à …, le … » ; vide : seulement la date."), ville),
  h("label.field", { for: "rl-sig" }, "Signataire", sig),
  h("label.field", { for: "rl-delai" }, "Délai de réponse des enseignants (jours)", h("small", "L'échéance de chaque relance ; passé ce délai, elle est « en retard »."), delai),
  h("label.field", { for: "rl-esc" }, "« Sans réponse » après … relances", h("small", "Après ce nombre de relances sans réponse complète, échéance dépassée, le dossier passe « Sans réponse » et une anomalie est ouverte dans À traiter. 0 : jamais."), esc),
  h("div.field", h("span", "Langue(s) des lettres aux enseignants, par défaut"), h("div.rl-langs", boxes)),
  h("button.primary", { type: "submit" }, "Enregistrer")));
}
