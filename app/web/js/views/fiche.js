// Fiche enseignant : valeurs (corrections historisées), validation, anomalies, autorisations, historique,
// et visionneuse des pièces avec zones surlignées. Raccourcis : J / K (suivant / précédent), Ctrl+Entrée (valider).
import { api, h, fill, put, toast, showError, modal, confirmBox, dateFR, dateTimeFR, badge, pill, teacherPicker, sizeFR } from "../core.js";
import { twinBanner } from "./duplicates.js";
import { profileForm } from "./profile_form.js";
import { makeViewer } from "./fiche_viewer.js";
import { pagesDialog } from "../pages_dialog.js";
import { waitJob, STILL_READING } from "./fiche_jobs.js";
import { setTransition, stamp, ocrLive, ribAssist } from "../motion.js";
import { langPicker, letters, mail } from "./relances.js";

let F, tid, viewer, keyHandler;
const ORDER_KEY = "cd-ordre-grille";

export function leave() { if (keyHandler) document.removeEventListener("keydown", keyHandler); keyHandler = null; }

function order() { try { return JSON.parse(sessionStorage.getItem(ORDER_KEY) || "[]"); } catch { return []; } }
function go(delta) {
  const o = order(); const i = o.indexOf(tid);
  if (i < 0 || !o[i + delta]) return toast(delta > 0 ? "Dernier dossier de la liste." : "Premier dossier de la liste.");
  setTransition(delta > 0 ? "next" : "prev");          // A1 (3.7) : la fiche glisse vers le dossier suivant / précédent
  location.hash = `#/fiche?id=${o[i + delta]}`;
}

export async function render(main) {
  tid = Number(new URLSearchParams(location.hash.split("?")[1] || "").get("id"));
  if (!tid) {
    put(main, h("h1", "Fiche enseignant"), h("div.card", h("p", "Ouvrez une fiche depuis l'onglet ",
      h("a", { href: "#/enseignants" }, "Enseignants"), " (clic sur une ligne) ou depuis « À traiter »."))); return;
  }
  const left = h("div.fiche-left"), right = h("div.fiche-right");
  put(main, h("div.fiche", left, right));
  viewer = makeViewer(right, {
    docTypes: () => F.doc_types, teacherId: () => tid, downloadPieces, movePiece, deletePiece, readNow, editPages,
    afterReclass: async (did, page) => {
      F = await api(`/teachers/${tid}/fiche`);
      renderLeft(document.querySelector(".fiche-left"));
      viewer.setDocs(F.documents, F.doc_labels);
      viewer.open(did, page);
    },
  });
  await load(left);
  leave();
  keyHandler = (e) => {
    if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
      if (e.key === "Escape") document.activeElement.blur();
      return;
    }
    if (e.key === "j" || e.key === "J") go(1);
    else if (e.key === "k" || e.key === "K") go(-1);
    else if (e.key === "Enter" && e.ctrlKey) validate();
  };
  document.addEventListener("keydown", keyHandler);
  const first = F.documents.find((d) => d.pages.length) || F.documents[0];
  if (first) viewer.open(first.id, (first.pages[0] || { page_no: 1 }).page_no);
}

async function load(left) {
  try { F = await api(`/teachers/${tid}/fiche`); } catch (e) { return showError(e); }
  renderLeft(left);
  viewer.setDocs(F.documents, F.doc_labels);
}

function renderLeft(left) {
  const t = F.teacher;
  const o = order(); const i = o.indexOf(tid);
  fill(left,
    h("div.card",
      h("div.row", h("h1", { style: "margin:0;flex:1" }, `${t.nom} ${t.prenom}`,
        h("button.icon.rename", { id: "rename-teacher", title: "Modifier le nom et le prénom", "aria-label": "Modifier le nom et le prénom", onclick: renameTeacher }, "✎")),
        h("button", { onclick: () => go(-1), title: "Dossier précédent (K)", "aria-label": "Dossier précédent", disabled: i <= 0 }, "◀"),
        h("span.muted.small", i >= 0 ? `${i + 1} / ${o.length}` : ""),
        h("button", { onclick: () => go(1), title: "Dossier suivant (J)", "aria-label": "Dossier suivant", disabled: i < 0 || i >= o.length - 1 }, "▶")),
      h("p", [t.departement, t.pole, t.grade_si && `Grade SI : ${t.grade_si}`, t.statut_si].filter(Boolean).join(" · ")),
      t.origin === "manuel" ? h("p", h("button", { id: "edit-profile", onclick: editProfile, title: "Profil créé à la main : CIN, département, pôle, grade…" }, "Compléter le profil")) : null,
      h("div", (F.validation ? [F.validation.hours_only ? "Validé – heures à confirmer" : F.validation.changes.length ? "Validé puis modifié" : "Validé"] : []).concat(F.corrected.length ? ["Corrigé"] : []).map(badge)),
      h("p.small.muted", F.computed_at ? `Pièces analysées le ${dateTimeFR(F.computed_at)} · score de fiabilité ${F.score ?? "—"} %` : "Pas encore traité par l'OCR."),
      validationBox(),
      twinBanner(F.doublons, tid, (id) => { if (id === tid) return reloadFiche(); location.hash = `#/fiche?id=${id}`; }),
      qualityBanner(),
      (F.doubtful || []).length ? h("div.notice.warn.small.doubt-banner", h("b", `Rattachement(s) automatique(s) à vérifier (${F.doubtful.length})`),
        h("ul.doubt-list", F.doubtful.map((x) => h("li",
          h("a", { href: "#", onclick: (e) => { e.preventDefault(); const d = F.documents.find((y) => y.id === x.document_id); if (d) viewer.open(d.id, (d.pages[0] || { page_no: 1 }).page_no); } }, x.rel_path),
          h("span.muted", ` – ${x.reason}`), h("div.row",
            h("button.small.primary", { onclick: () => confirmLink(x.document_id) }, "C'est bien lui"),
            h("button.small", { onclick: () => movePiece(x.document_id) }, "Changer d'enseignant…")))))) : null,
      F.unread ? h("div.notice.warn.small.unread-banner", h("b", `${F.unread} pièce(s) rattachée(s) pas encore lue(s) par l'OCR`),
        " : les valeurs ci-dessous ne les prennent pas encore en compte. ", h("button.small.primary", { id: "read-now", onclick: readNow }, "Lire maintenant"),
        F.documents.some((d) => d.read_error) ? h("ul.read-errors", F.documents.filter((d) => d.read_error).map((d) =>
          h("li", h("b", d.rel_path.split("/").pop()), ` : lecture impossible – ${d.read_error}. Ouvrez-le pour vérifier, `,
            "reclassez-le à la main ou supprimez-le s'il est inutile."))) : null) : null,
      h("div.row.fiche-actions", h("button.primary-soft", { id: "bulk-import", onclick: bulkImport, title: "Ajouter un ou plusieurs fichiers (ou un ZIP) à ce dossier" },
        "⇪ Importer des pièces…"), F.documents.length ? h("button", { id: "extract-pieces", onclick: extractPieces, title: "Télécharger une, plusieurs ou toutes les pièces de ce dossier" },
        "⤓ Extraire les pièces…") : null,
      F.documents.length ? h("button", { id: "reprocess-one", onclick: reprocessOne, title: "Relire les pièces de ce dossier et recalculer ses valeurs (vos corrections restent)" },
        "↻ Relancer l'OCR") : null, h("span.spacer"),
      h("button.danger-soft", { id: "delete-teacher", onclick: deleteTeacher, title: "Supprimer ce profil (annulable depuis le journal des opérations)" }, "Supprimer le profil…"))),
    h("div.card", h("h2", "Valeurs"), h("p.small.muted", "🔍 affiche la pièce source avec la zone surlignée · ✎ corrige la valeur (historisé ; une relance OCR ne l'écrase jamais)."),
      valuesTable()),
    F.anomalies.length ? h("div.card", h("h2", `À traiter (${F.anomalies.length})`), anomaliesList()) : null,
    relancesCard(),
    carryoverCard(),
    h("div.card", h("h2", "Observations du moteur"), F.notes.length ? h("ul", F.notes.map((n) => h("li", n))) : h("p.muted", "Aucune.")),
    h("div.card", h("h2", `Autorisation ${F.autorisations.annee_courante}`),
      F.autorisations.verdict ? h("p", pill(F.autorisations.etat, F.autorisations.verdict)) : h("p.muted", "Pas encore traité."),
      F.autorisations.historique.length ? h("table.simple.small", h("thead", h("tr", ["Année", "Date", "Heures", "Pièce"].map((x) => h("th", x)))),
        h("tbody", F.autorisations.historique.map((a) => h("tr", h("td", (a.annee || "illisible") + (a.annee_source === "à vérifier" ? " (déduite)" : "")),
          h("td", a.date ? dateFR(a.date) : ""), h("td", a.encadrement ? "encadrement" : a.total_h ? `${a.total_h} h` : ""),
          h("td", h("a", { href: "#", onclick: (e) => { e.preventDefault(); openFile(a.file, a.page, "aut_verdict", a.annee); } }, `${a.file} p.${a.page}`)))))) : null,
      h("h3", "Périodes d'activité"), F.activite.length ? h("ul.small", F.activite.map((a) => h("li", `${a.annee} ${a.semestre || "(année)"}${a.pole ? " – " + a.pole : ""}${a.active ? "" : " (retiré)"}`)))
        : h("p.muted.small", "Aucune liste ne le mentionne."),
      h("button.small", { id: "period-status", onclick: periodStatus, title: "Rendre ce dossier actif ou inactif sur une période (en cours ou passée)" }, "Statut actif / inactif par période…")),
    h("details.card", h("summary", h("b", "Données SI")), h("dl.kv", Object.entries(F.si).flatMap(([k, v]) => [h("dt", k), h("dd", v || "—")]))),
    h("details.card", h("summary", h("b", `Historique (${F.history.length})`)), h("ul.small", F.history.map((e) => h("li", `${dateTimeFR(e.at)} – [${e.type}] ${e.text}`)))),
    opsCard(),
    F.possible.length ? h("div.notice.warn.small", "Fichiers possibles (nom sans prénom), non utilisés : " + F.possible.join(", ")) : null);
}

function qualityBanner() {
  const a = F.anomalies.find((x) => x.type === "si_suspect" && x.state === "ouverte");
  if (F.teacher.status === "exclu") return h("div.notice.warn", "Fiche exclue définitivement de l'extrait SI (réintégration possible dans Imports → Qualité de l'extrait SI).");
  if (!a) return null;
  return h("div.notice.warn", h("b", "Fiche SI suspecte : "), a.message,
    h("div.row", { style: "margin-top:.4rem" },
      h("button.danger", { onclick: async () => {
        const m = h("input", { value: "Ligne invalide ou de test dans l'extrait SI", style: "width:100%" });
        if (!await modal("Exclure définitivement", h("div", h("p", "La fiche disparaîtra de l'application et la ligne sera ignorée dans les prochains extraits SI. Motif :"), m),
          [{ label: "Annuler", value: false }, { label: "Exclure définitivement", value: true, danger: true }])) return;
        try { await api(`/si-quality/${tid}/exclude`, { method: "POST", body: { reason: m.value } }); toast("Fiche exclue.", "ok"); go(1); }
        catch (e) { showError(e); }
      } }, "Exclure définitivement"),
      h("button", { onclick: async () => { await api(`/si-quality/${tid}/keep`, { method: "POST" }); F = await api(`/teachers/${tid}/fiche`); renderLeft(document.querySelector(".fiche-left")); } }, "C'est un vrai vacataire")));
}

function validationBox() {
  if (F.validation) {
    return h("div.notice" + (F.validation.changes.length ? ".bleu" : ""),
      h("b", `Validé le ${dateFR(F.validation.at)}`), F.validation.comment ? ` – ${F.validation.comment}` : "",
      F.validation.hours_only ? h("div.small", h("b", "Nouvelle année : "), "l'autorisation a apporté de nouvelles heures, à relire puis confirmer.") : null,
      F.validation.changes.length ? h("div.small", "Modifié depuis la validation : " + F.validation.changes.map((c) => `${c.field} (${c.before || "vide"} → ${c.now || "vide"})`).join(" ; ")) : null,
      h("div.row", { style: "margin-top:.4rem" }, h("button", { onclick: validate }, F.validation.hours_only ? "Confirmer les heures" : F.validation.changes.length ? "Valider de nouveau" : "Mettre à jour la validation"),
        h("button.danger", { onclick: async () => { if (await confirmBox("Retirer la validation", "Le dossier ne sera plus marqué validé.", "Retirer", true)) { F = await api(`/teachers/${tid}/validation`, { method: "DELETE" }); renderLeft(document.querySelector(".fiche-left")); } } }, "Retirer la validation")));
  }
  return h("div.row", { style: "margin-top:.4rem" }, h("button.primary", { onclick: validate, title: "Ctrl + Entrée" }, "✓ Valider le dossier"));
}

async function validate() {
  const c = h("textarea", { rows: 3, style: "width:100%", placeholder: "Commentaire (facultatif)" });
  const o = order(), i = o.indexOf(tid), hasNext = i >= 0 && i < o.length - 1;
  const ok = await modal("Valider le dossier", h("div", h("p", "La validation fige les valeurs actuelles. Si une valeur change ensuite, le dossier passera « validé puis modifié » (bleu)."),
    hasNext && !F.validation ? h("p.small.muted", `Le dossier suivant de la liste s'ouvrira ensuite (${i + 2} / ${o.length}).`) : null, c),
    [{ label: "Annuler", value: false }, { label: "Valider", value: true, primary: true }]);
  if (!ok) return;
  const first = !F.validation;
  try { F = await api(`/teachers/${tid}/validation`, { method: "POST", body: { comment: c.value } }); }
  catch (e) { return showError(e); }
  // A3 (3.7) : le tampon se pose, puis le dossier suivant arrive (la validation elle-même ne change pas)
  await stamp(document.querySelector(".fiche-left .card"));
  if (first && hasNext) { toast(`Dossier validé. Dossier suivant : ${i + 2} / ${o.length}.`, "ok"); go(1); return; }
  toast("Dossier validé.", "ok"); renderLeft(document.querySelector(".fiche-left"));
}

const ORDER = ["grade_check", "contrat", "aut_verdict", "cin", "rib", "rib_score", "banque", "etab", "specialite", "diplomes", "secteur",
  "piece_i", "diplome_ok", "cv", "attest_m", "date", "total_h", "h_sem", "semaines", "annee", "score"];

function valuesTable() {
  const tbody = h("tbody");
  for (const k of ORDER) {
    const isAut = k === "aut_verdict";
    const v = isAut ? (F.autorisations.verdict || "") : (F.values[k] ?? "");
    const st = isAut ? F.autorisations.etat : F.status[k];
    const corr = F.overrides[k];
    const label = isAut ? `Autorisation ${F.autorisations.annee_courante}` : (F.labels[k] || k);
    const tr = h("tr", h("td", label),
      h("td", pill(st, String(v === "" ? "—" : v) + (["score", "rib_score"].includes(k) && v !== "" ? " %" : "")),
        corr ? h("div.small.muted", `✎ corrigé le ${dateFR(corr.at)}${corr.verified ? " – saisie manuelle vérifiée" : ""}${corr.comment ? " – " + corr.comment : ""} (OCR : ${corr.ocr || "vide"})`) : null),
      h("td.nowrap",
        h("button.icon", { title: "Voir la pièce source", "aria-label": `Voir la pièce source : ${label}`, onclick: () => showSource(k, v) }, "🔍"),
        F.editable.includes(k) ? h("button.icon", { title: "Corriger", "aria-label": `Corriger : ${label}`, onclick: () => edit(tr, k, v) }, "✎") : null,
        corr ? h("button.icon", { title: "Annuler la correction (retour à la valeur OCR)", "aria-label": `Annuler la correction : ${label}`, onclick: () => revert(k) }, "↺") : null,
        (F.field_types || {})[k] ? h("button.icon", { title: "Ajouter la pièce manquante pour ce champ", "aria-label": `Ajouter la pièce manquante : ${label}`, onclick: () => addPiece(k, label) }, "📎") : null));
    if (isAut) dispenseActions(tr.children[1]);
    tbody.append(tr);
  }
  return h("table.simple.valeurs", tbody);
}

// D-124 : « autorisation non requise ? » (engagement sur l'honneur ou attestation de l'Ordre seuls) à confirmer
function dispenseActions(cell) {
  const d = F.autorisations.dispense;
  if (!d || F.autorisations.etat === "ok" && !d.confirmee) return;
  const send = async (confirm) => {
    try {
      F = await api(`/teachers/${tid}/autorisation-dispense`, { method: "POST", body: { confirm } });
      toast(confirm ? "Dispense d'autorisation confirmée." : "Confirmation retirée.", "ok");
      renderLeft(document.querySelector(".fiche-left"));
    } catch (e) { showError(e); }
  };
  if (d.code === "a_confirmer") {
    cell.append(h("div.small", { style: "margin-top:.3rem" }, `Le dossier contient seulement : ${d.motif}. S'il a bien quitté la fonction publique ou militaire, confirmez.`),
      h("button.small", { id: "aut-dispense-confirm", style: "margin-top:.3rem", onclick: () => send(true) }, "✓ Confirmer : autorisation non requise"));
  } else if (d.confirmee) {
    cell.append(h("button.small", { id: "aut-dispense-undo", style: "margin-top:.3rem", onclick: () => send(false) }, "Retirer la confirmation"));
  }
}

function edit(tr, k, v) {
  const choices = F.choices[k];
  const inp = choices ? h("select", choices.map((c) => h("option", { value: c, selected: c === v }, c)))
    : h("input", { value: v, style: "width:100%", placeholder: { date: "jj/mm/aaaa", rib: "24 chiffres", annee: "2026-2027" }[k] || "" });
  const com = h("input", { placeholder: "Commentaire (facultatif)", style: "width:100%" });
  const save = async () => {
    try {
      F = await api(`/teachers/${tid}/overrides`, { method: "POST", body: { field: k, value: inp.value, comment: com.value } });
      toast("Correction enregistrée.", "ok"); renderLeft(document.querySelector(".fiche-left"));
    } catch (e) { showError(e); inp.focus(); }
  };
  const ribLive = k === "rib" && !choices ? ribAssist(inp) : null;      // S6 (3.7) : blocs et clé vérifiée en tapant
  inp.addEventListener("keydown", (e) => { if (e.key === "Enter") save(); if (e.key === "Escape") renderLeft(document.querySelector(".fiche-left")); });
  const help = { rib: "Le RIB est vérifié (clé modulo 97) ; la banque est déduite du code banque.", total_h: "Total = heures/semaine × semaines.",
    grade_check: "Proposition au libellé exact de la table des grades. Le grade du SI n'est jamais modifié." }[k];
  tr.classList.add("editing");
  fill(tr.children[1], inp, ribLive, com, help ? h("div.small.muted", help) : null,
    h("div.row", { style: "margin-top:.3rem" }, h("button.primary", { onclick: save }, "Enregistrer"), h("button", { onclick: () => renderLeft(document.querySelector(".fiche-left")) }, "Annuler")));
  inp.focus();
}

async function revert(k) {
  if (!await confirmBox("Annuler la correction", "La valeur lue par l'OCR sera de nouveau affichée (la correction reste dans l'historique).", "Annuler la correction")) return;
  try { F = await api(`/teachers/${tid}/overrides/${k}`, { method: "DELETE" }); renderLeft(document.querySelector(".fiche-left")); } catch (e) { showError(e); }
}

function anomaliesList() {
  return h("ul.anomalies", F.anomalies.map((a) => h("li.sev-" + (a.severity === "bloquant" ? "ko" : a.severity === "à vérifier" ? "av" : "info"),
    h("b", a.type_label), ` – ${a.message}`, h("span.muted.small", ` (${a.state}${a.reason ? " : " + a.reason : ""})`),
    a.state === "ouverte" ? h("span", " ", h("button.small", { onclick: () => setAnomaly(a, "traitée") }, "Traitée"), h("button.small", { onclick: () => setAnomaly(a, "ignorée") }, "Ignorer"))
      : h("button.small", { onclick: () => setAnomaly(a, "ouverte") }, "Rouvrir"))));
}

export async function setAnomaly(a, state, after) {
  let reason = "";
  if (state !== "ouverte") {
    const inp = h("textarea", { rows: 2, style: "width:100%", placeholder: "Motif (obligatoire)" });
    const ok = await modal(state === "traitée" ? "Marquer comme traitée" : "Ignorer cette anomalie", h("div", h("p", `${a.type_label} – ${a.message}`), inp),
      [{ label: "Annuler", value: false }, { label: "Enregistrer", value: true, primary: true }]);
    if (!ok) return;
    reason = inp.value;
  }
  try {
    await api(`/anomalies/${a.id}`, { method: "PATCH", body: { state, reason } });
    if (after) return after();
    F = await api(`/teachers/${tid}/fiche`); renderLeft(document.querySelector(".fiche-left"));
  } catch (e) { showError(e); }
}

async function showSource(k, v) {
  const field = k === "rib_score" ? "rib" : k;
  try {
    const src = await api(`/teachers/${tid}/sources?field=${encodeURIComponent(field)}`);
    if (!src.length) return toast("Aucune pièce de ce type n'a été reconnue pour ce dossier.", "error");
    viewer.open(src[0].document_id, src[0].page, field, v, src);
  } catch (e) { showError(e); }
}

function openFile(rel, page, field, value) {
  const d = F.documents.find((x) => x.rel_path === rel);
  if (d) viewer.open(d.id, page, field, value);
}

// 3.29 (D-140) : pièces du dossier, année de réception et état (« reprise » = reçue une année précédente)
function carryoverCard() {
  const C = F.pieces_reprises;
  if (!C || !C.rows.length) return null;
  return h("div.card#carryover-card", h("h2", `Pièces reprises (${C.n_reprises})`),
    h("p.small.muted", C.n_reprises ? "Les pièces des années précédentes restent valables ; seule l'autorisation est à fournir chaque année."
      : `Toutes les pièces ont été reçues en ${C.annee_courante}. Elles resteront valables l'an prochain, sauf l'autorisation.`),
    h("div.scroll", h("table.simple.small", h("thead", h("tr", ["Pièce", "Reçue", "État"].map((x) => h("th", x)))),
      h("tbody", C.rows.map((r) => h("tr" + (r.reprise ? ".reprise" : ""),
        h("td", h("a", { href: "#", onclick: (e) => { e.preventDefault(); viewer.open(r.document_id, r.page); } }, r.label)),
        h("td", { title: `Reçue dans l'application le ${dateFR(r.recue_le)}` }, r.annee, r.reprise ? h("span.muted", " · reprise") : null),
        h("td", pill(r.etat, r.texte))))))));
}

// opérations de ce dossier (journal des opérations : annuler / modifier sans quitter la fiche)
function opsCard() {
  const box = h("div");
  const det = h("details.card#fiche-ops", { ontoggle: async () => {
    if (!det.open) return;
    const { opsTable } = await import("./operations.js");
    const reload = async () => { F = await api(`/teachers/${tid}/fiche`); renderLeft(document.querySelector(".fiche-left")); document.getElementById("fiche-ops").open = true; };
    opsTable(box, { teacher_id: tid }, { onChange: reload, compact: true });
  } }, h("summary", h("b", "Opérations sur ce dossier (annuler / modifier)")), box);
  return det;
}

// ajouter une pièce directement sur un champ (fichier choisi sur le PC) : rattachée au dossier, type imposé, puis lue
async function addPiece(field, label) {
  const types = F.field_types[field] || [];
  const file = h("input", { type: "file", accept: ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.bmp,.webp,.docx", id: "add-piece-file" });
  const sel = h("select", { id: "add-piece-type" }, types.map((t) => h("option", { value: t }, F.doc_labels[t] || t)),
    h("option", { value: "auto" }, "Laisser l'application reconnaître le type"));
  const ok = await modal(`Ajouter une pièce – ${label}`, h("div",
    h("p", "La pièce est copiée (chiffrée) dans l'application, rattachée à ce dossier puis lue par l'OCR ; le dossier est ensuite recalculé."),
    h("label.field", "Fichier (PDF, image ou Word)", file), h("label.field", "Type de pièce", sel),
    h("p.small.muted", "L'ajout figure dans le journal des opérations et peut être annulé.")),
  [{ label: "Annuler" }, { label: "Ajouter et lire", primary: true, value: true }]);
  if (!ok) return;
  if (!file.files[0]) return toast("Choisissez un fichier.", "error");
  const fd = new FormData(); fd.append("file", file.files[0]); fd.append("typ", sel.value); fd.append("field", field);
  try {
    const r = await api(`/teachers/${tid}/documents`, { method: "POST", form: fd });
    if (!r.queued) { toast(`Pièce ajoutée. ${r.message} Elle sera lue au prochain traitement.`, "ok"); return reloadFiche(); }
    toast("Pièce ajoutée : lecture en cours…", "ok");
    if (!(await waitJob(180))) {                              // attend la fin de la lecture (3 minutes au plus)
      toast(STILL_READING, "error");
      return reloadFiche();
    }
    toast("Pièce lue : dossier recalculé.", "ok");
    reloadFiche();
  } catch (e) { showError(e); }
}

async function readNow() {
  try {
    const r = await api(`/teachers/${tid}/read`, { method: "POST" });
    toast(`Lecture de ${r.unread} pièce(s) en cours…`, "ok");
    // A2 (3.7) : la page balayée et le fil de lecture remplacent le bouton pendant l'attente
    const live = ocrLive(), btn = document.getElementById("read-now");
    if (btn) btn.replaceWith(live.el);
    const done = await waitJob(600, (j) => live.update(j));
    await reloadFiche();
    if (!done) return toast(STILL_READING, "error");
    if (F.unread) toast(`${F.unread} pièce(s) n'ont pas pu être lues : la raison est indiquée sur la fiche.`, "error");
    else toast("Pièces lues : dossier recalculé.", "ok");
    const d = F.documents.find((x) => x.pages.length) || F.documents[0];
    if (d) viewer.open(d.id, (d.pages[0] || { page_no: 1 }).page_no);
  } catch (e) { showError(e); }
}

// 3.14 : relance de la lecture de ce seul dossier (pièces à lire ou à relire, puis recalcul ; corrections gardées)
async function reprocessOne() {
  const btn = document.getElementById("reprocess-one");
  try {
    await api("/jobs", { method: "POST", body: { scope: "sélection", teacher_ids: [tid] } });
    toast("Relecture du dossier en cours…", "ok");
    const live = ocrLive();
    if (btn) btn.replaceWith(live.el);
    const done = await waitJob(600, (j) => live.update(j));
    await reloadFiche();
    toast(done ? "Dossier relu et recalculé. Vos corrections sont conservées." : STILL_READING, done ? "ok" : "error");
  } catch (e) { showError(e); }
}

// extraction des pièces d'origine (déchiffrées) : une → le fichier, plusieurs → un ZIP
async function downloadPieces(ids) {
  try {
    const r = await api(`/teachers/${tid}/documents/export`, { method: "POST", body: { doc_ids: ids }, raw: true });
    const cd = r.headers.get("content-disposition") || "";
    const m = cd.match(/filename\*=utf-8''([^;]+)|filename="?([^";]+)"?/i);
    const name = m ? decodeURIComponent(m[1] || m[2]) : "pieces.zip";
    const blob = await r.blob();
    const a = h("a", { href: URL.createObjectURL(blob), download: name });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    toast(ids.length > 1 ? `${ids.length} pièces extraites (${name}).` : `Pièce extraite (${name}).`, "ok");
  } catch (e) { showError(e); }
}

async function extractPieces() {
  const boxes = F.documents.map((d) => h("label.extract-row", h("input", { type: "checkbox", checked: true, value: d.id }), " ", d.rel_path,
    (d.removed || []).length ? h("span.small.muted", ` – sans ${d.removed.length > 1 ? `les ${d.removed.length} pages supprimées` : "la page supprimée"}`) : null));
  const all = h("input", { type: "checkbox", checked: true, id: "extract-all", onchange: () => boxes.forEach((b) => { b.querySelector("input").checked = all.checked; }) });
  const ok = await modal("Extraire les pièces", h("div",
    h("p", "Les fichiers sont copiés hors de l'application tels qu'ils y sont (sans les pages supprimées), ", h("b", "non chiffrés"), " : rangez-les en lieu sûr. ",
      "Une seule pièce → le fichier ; plusieurs → un fichier ZIP."),
    h("label.extract-row.extract-all", all, " ", h("b", `Toutes les pièces (${F.documents.length})`)),
    h("div.extract-list", boxes),
    h("p.small.muted", "L'extraction est inscrite au journal d'audit et au journal des opérations.")),
  [{ label: "Annuler" }, { label: "Extraire", primary: true, value: true }]);
  if (!ok) return;
  const ids = boxes.map((b) => b.querySelector("input")).filter((i) => i.checked).map((i) => Number(i.value));
  if (!ids.length) return toast("Cochez au moins une pièce.", "error");
  downloadPieces(ids);
}

// ---- 3.5 : nom / prénom, pièce changée d'enseignant, statut par période
// import en vrac (3.5.5) : un ou plusieurs fichiers, ou un ZIP, rattachés à ce dossier ; lecture OCR proposée aussitôt
async function bulkImport() {
  const file = h("input", { type: "file", id: "bulk-files", multiple: true, accept: ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.bmp,.webp,.docx,.zip" });
  const info = h("div.small.muted");
  file.addEventListener("change", () => {
    const n = file.files.length, size = [...file.files].reduce((a, f) => a + f.size, 0);
    fill(info, n ? [h("b", `${n} fichier(s) – ${sizeFR(size)}`), h("ul.bulk-list", [...file.files].slice(0, 12).map((f) => h("li", f.name))),
      n > 12 ? h("span", `… et ${n - 12} autre(s)`) : null] : null);
  });
  const ok = await modal(`Importer des pièces – ${F.teacher.nom} ${F.teacher.prenom}`, h("div",
    h("p", "Choisissez un ou plusieurs fichiers (PDF, images, Word), ou un ZIP qui les contient. Ils sont copiés (chiffrés) ",
      "dans l'application et rattachés à ce dossier ; leur type (CV, diplôme, RIB…) est reconnu à la lecture OCR."),
    h("label.field", { for: "bulk-files" }, "Fichiers", file), info,
    h("p.small.muted", "Annulable depuis le Journal des opérations.")),
  [{ label: "Annuler" }, { label: "Importer", primary: true, value: true }]);
  if (!ok) return;
  if (!file.files.length) return toast("Choisissez au moins un fichier.", "error");
  const fd = new FormData();
  [...file.files].forEach((f) => fd.append("files", f, f.name));
  let r;
  try { toast("Import des pièces…"); r = await api(`/teachers/${tid}/documents/bulk`, { method: "POST", form: fd }); }
  catch (e) { return showError(e); }
  await reloadFiche();
  const ign = r.ignored.length ? ` ${r.ignored.length} fichier(s) ignoré(s) (format non pris en charge) : ${r.ignored.slice(0, 5).join(", ")}${r.ignored.length > 5 ? "…" : ""}.` : "";
  const read = await confirmBox("Lancer la lecture OCR ?", `${r.added} pièce(s) importée(s) dans ce dossier.${ign} ` +
    `Lancer maintenant la lecture OCR de ${r.unread} pièce(s) non lue(s) ? Le dossier sera recalculé à la fin.`, "Lire maintenant");
  if (read) readNow();
  else toast(`${r.added} pièce(s) importée(s). Elles seront lues au prochain traitement (ou avec « Lire maintenant »).`, "ok");
}

// 3.33 (D-147) : supprimer ou déplacer seulement certaines pages d'un PDF
async function editPages(d, page) {
  const r = await pagesDialog({ id: d.id, rel_path: d.rel_path, page });
  if (!r.changed) return;
  if (r.reading && !(await waitJob(180))) toast(STILL_READING, "error");
  await reloadFiche();
  const n = F.documents.find((x) => x.id === d.id);
  if (n) viewer.open(n.id, (n.pages.find((p) => p.page_no >= page) || n.pages[n.pages.length - 1] || { page_no: 1 }).page_no);
}

async function deletePiece(did) {
  const d = F.documents.find((x) => x.id === did);
  if (!await confirmBox("Supprimer cette pièce", `« ${d ? d.rel_path : ""} » sera retirée de l'application (de ce dossier et de toutes les listes). ` +
    "Le dossier est recalculé. Vous pourrez l'annuler depuis le Journal des opérations.", "Supprimer", true)) return;
  try {
    await api(`/documents/${did}/delete`, { method: "POST" });
    toast("Pièce supprimée.", "ok");
    await reloadFiche();
    const n = F.documents.find((x) => x.pages.length) || F.documents[0];
    if (n) viewer.open(n.id, (n.pages[0] || { page_no: 1 }).page_no);
  } catch (e) { showError(e); }
}

async function deleteTeacher() {
  const t = F.teacher;
  const keep = h("input", { type: "radio", name: "del-pieces", value: "detacher", checked: true });
  const del = h("input", { type: "radio", name: "del-pieces", value: "supprimer" });
  const motif = h("input", { id: "del-motif", maxlength: 300, placeholder: "ex. : doublon, profil créé par erreur" });
  const ok = await modal(`Supprimer le profil ${t.nom} ${t.prenom}`, h("div",
    h("p", "Le profil disparaît des listes, du tableau de bord et des exports. Vous pourrez l'annuler depuis le Journal des opérations."),
    t.origin !== "manuel" ? h("div.notice.warn.small", "Cette personne figure dans l'extrait SI : elle est aussi écartée des prochains imports SI ",
      "(comme « Exclure définitivement »), réintégrable depuis Imports › Qualité de l'extrait SI.") : null,
    h("p", h("b", `Ses pièces (${F.documents.length}) :`)),
    h("label.radio-row", keep, " Les remettre dans « Fichiers non attribués »"),
    h("label.radio-row", del, " Les supprimer aussi"),
    h("label.field", { for: "del-motif" }, "Motif (facultatif)", motif)),
  [{ label: "Annuler" }, { label: "Supprimer le profil", danger: true, value: true }]);
  if (!ok) return;
  try {
    await api(`/teachers/${tid}/delete`, { method: "POST", body: { pieces: del.checked ? "supprimer" : "detacher", motif: motif.value } });
    toast("Profil supprimé.", "ok");
    location.hash = "#/enseignants";
  } catch (e) { showError(e); }
}

async function confirmLink(did) {
  try {
    await api(`/documents/${did}/confirm`, { method: "POST", body: { teacher_id: tid } });
    toast("Rattachement confirmé : il ne sera plus signalé.", "ok");
    await reloadFiche();
  } catch (e) { showError(e); }
}

// profil créé à la main (3.31, D-144) : ses informations se complètent tant que l'extrait SI ne le contient pas
async function editProfile() {
  const t = F.teacher;
  const id = tid;
  const ok = await profileForm("Compléter le profil", { ...t, cin: t.cin_si }, async (body) => {
    await api(`/teachers/${id}/profile`, { method: "PUT", body: { ...body, passeport: t.passeport || "" } });
    toast("Profil enregistré.", "ok");
    return null;
  }, h("p.small", "La spécialité se corrige dans la liste des champs, comme pour les autres enseignants."), { edit: true });
  // hors du formulaire : un rechargement interrompu (onglet changé entre-temps) ne le rouvre pas
  if (ok && tid === id && location.hash.startsWith("#/fiche")) { try { await reloadFiche(); } catch (e) { showError(e); } }
}

async function renameTeacher() {
  const t = F.teacher;
  const nom = h("input", { id: "rn-nom", value: t.nom || "", maxlength: 120 });
  const prenom = h("input", { id: "rn-prenom", value: t.prenom || "", maxlength: 120 });
  const ok = await modal("Modifier le nom et le prénom", h("div",
    h("label.field", { for: "rn-nom" }, "Nom", nom), h("label.field", { for: "rn-prenom" }, "Prénom", prenom),
    h("p.small.muted", "Le nom saisi ici est gardé : les imports SI suivants ne le remplacent plus (les autres données SI restent à jour). ",
      "Les fichiers sont de nouveau rapprochés avec ce nom. Annulable depuis le journal des opérations.")),
  [{ label: "Annuler" }, { label: "Enregistrer", primary: true, value: true }]);
  if (!ok) return;
  try { await api(`/teachers/${tid}/identity`, { method: "PUT", body: { nom: nom.value, prenom: prenom.value } }); toast("Nom enregistré.", "ok"); await reloadFiche(); }
  catch (e) { showError(e); }
}

async function movePiece(did) {
  const d = F.documents.find((x) => x.id === did);
  const pick = teacherPicker({ id: "move-to", "aria-label": "Nouvel enseignant" });
  const none = h("input", { type: "checkbox", id: "move-none" });
  const ok = await modal("Changer l'enseignant de cette pièce", h("div",
    h("p", h("b", d ? d.rel_path : ""), " est retirée de ce dossier (le rattachement automatique ne la remettra plus ici)."),
    h("label.field", "Rattacher à", pick.el),
    h("label.small", none, " La remettre plutôt dans « Fichiers non attribués »"),
    h("p.small.muted", "Les deux dossiers sont recalculés. Annulable depuis le journal des opérations.")),
  [{ label: "Annuler" }, { label: "Changer d'enseignant", primary: true, value: true }]);
  if (!ok) return;
  const to = none.checked ? null : pick.id();
  if (!none.checked && !to) return toast("Choisissez un enseignant dans la liste proposée.", "error");
  try {
    const r = await api(`/documents/${did}/move`, { method: "POST", body: { from_teacher: tid, to_teacher: to } });
    toast(to ? "Pièce rattachée à l'autre enseignant." : "Pièce remise dans les fichiers non attribués.", "ok");
    if (Object.values(r.recalculated || {}).some((v) => !v)) {     // pièces à lire ou à relire (D-121)
      toast("Lecture OCR des pièces concernées en cours, puis recalcul du dossier…", "ok");
      if (!(await waitJob(180))) toast(STILL_READING, "error");
    }
    await reloadFiche();
    const n = F.documents.find((x) => x.pages.length) || F.documents[0];
    if (n) viewer.open(n.id, (n.pages[0] || { page_no: 1 }).page_no);
  } catch (e) { showError(e); }
}

async function periodStatus() {
  let rows;
  try { rows = await api(`/teachers/${tid}/periods`); } catch (e) { return showError(e); }
  const yes = (b) => (b ? "Actif" : "Inactif");
  const body = h("div");
  const draw = () => fill(body,
    h("p.small.muted", "Le statut imposé ici l'emporte sur les listes d'activité. Si une liste importée plus tard dit l'inverse, ",
      "le conflit vous est signalé (onglet Périodes et autorisations) pour trancher."),
    h("div.scroll", h("table.simple.period-table", h("thead", h("tr", ["Période", "Listes", "Statut retenu", ""].map((x) => h("th", x)))),
      h("tbody", rows.map((r) => h("tr" + (r.en_cours ? ".en-cours" : ""),
        h("td", r.label, r.en_cours ? h("span.small.muted", " (en cours)") : null),
        h("td.small", yes(r.liste)),
        h("td", h("b", yes(r.retenu)), r.manuel !== null ? h("span.small", " ✎ imposé") : null, r.conflit ? h("span.badge.conflit", "conflit") : null,
          r.motif ? h("div.small.muted", r.motif) : null),
        h("td.nowrap",
          h("button.small" + (r.manuel === true ? ".primary" : ""), { onclick: () => setP(r, true) }, "Actif"), " ",
          h("button.small" + (r.manuel === false ? ".primary" : ""), { onclick: () => setP(r, false) }, "Inactif"), " ",
          r.manuel !== null ? h("button.small", { onclick: () => setP(r, null), title: "Revenir au statut des listes d'activité" }, "Listes") : null)))))));
  async function setP(r, val) {
    try {
      await api(`/teachers/${tid}/periods`, { method: "PUT", body: { annee: r.annee, semestre: r.semestre, is_active: val } });
      rows = await api(`/teachers/${tid}/periods`); draw();
      toast(`${r.label} : ${val === null ? "statut des listes" : yes(val).toLowerCase()}.`, "ok");
    } catch (e) { showError(e); }
  }
  draw();
  await modal("Statut actif / inactif par période", body);
  reloadFiche();
}

async function reloadFiche() {
  const f = await api(`/teachers/${tid}/fiche`);
  const left = document.querySelector(".fiche-left");
  if (!left) return;                          // onglet changé pendant le chargement
  F = f;
  renderLeft(left);
  viewer.setDocs(F.documents, F.doc_labels);
}


// 3.18 (D-127) : pièces à demander à l'enseignant, relances déjà faites et leur suivi
function relancesCard() {
  const R = F.relances;
  if (!R || (!R.a_fournir.length && !R.history.length)) return null;
  const lgs = [...R.default_langs];
  const CH = { lettre: "lettre", courriel: "courriel", scolarite: "scolarité" };
  const ST = { "en retard": "ko", "en attente": "av", "complète": "ok" };
  return h("div.card#relances-card", h("h2", "Relances"),
    R.a_fournir.length ? [h("p", "À demander : "), h("ul.rl-items", R.a_fournir.map((c) => h("li", R.labels[c] || c))),
      langPicker(R.langs, lgs),
      h("div.row",
        h("button", { onclick: async () => { if (await mail(tid, lgs)) reloadFiche(); } }, "Courriel…"),
        h("button", { onclick: async () => { if (await letters([tid], lgs, "pdf")) reloadFiche(); } }, "Lettre PDF"),
        h("button", { onclick: async () => { if (await letters([tid], lgs, "docx")) reloadFiche(); } }, "Lettre Word"),
        h("span.small.muted", R.email ? `Courriel du SI : ${R.email}` : "Aucun courriel dans le fichier SI."))]
      : h("p", pill("ok", "Plus aucune pièce à demander.")),
    R.history.length ? h("table.simple.small", h("thead", h("tr", ["Date", "Canal", "Langues", "Demandé", "Suivi"].map((x) => h("th", x)))),
      h("tbody", R.history.map((r) => h("tr", h("td", r.le, r.n > 1 ? h("div.small.muted", `relance n° ${r.n}`) : null), h("td", CH[r.channel] || r.channel, r.ref ? h("div.small.muted", `état ${r.ref}`) : null), h("td", r.langs.join(", ").toUpperCase()),
        h("td", { title: r.items.map((c) => R.labels[c] || c).join("\n") }, `${r.items.length} pièce(s)`,
          r.state !== "complète" && r.left.length < r.items.length ? h("div.small.muted", `encore ${r.left.length} à fournir`) : null),
        h("td", h("span.rl-state." + ST[r.state], r.state), r.state !== "complète" ? h("span.muted", ` · échéance ${r.due}`) : null)))))
      : h("p.small.muted", "Aucune relance pour l'instant."));
}
