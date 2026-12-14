// Fiche enseignant : valeurs (corrections historisées), validation, anomalies, autorisations, historique,
// et visionneuse des pièces avec zones surlignées. Raccourcis : J / K (suivant / précédent), Ctrl+Entrée (valider).
import { api, h, fill, put, toast, showError, modal, confirmBox, dateFR, dateTimeFR, STATUS_ICON, badge, teacherPicker, sizeFR } from "../core.js";
import { zoomView } from "../zoomview.js";
import { setTransition, stamp, ocrLive, ribAssist } from "../motion.js";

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
  viewer = makeViewer(right);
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
        h("button", { onclick: () => go(-1), title: "Dossier précédent (K)", disabled: i <= 0 }, "◀"),
        h("span.muted.small", i >= 0 ? `${i + 1} / ${o.length}` : ""),
        h("button", { onclick: () => go(1), title: "Dossier suivant (J)", disabled: i < 0 || i >= o.length - 1 }, "▶")),
      h("p", [t.departement, t.pole, t.grade_si && `Grade SI : ${t.grade_si}`, t.statut_si].filter(Boolean).join(" · ")),
      h("div", (F.validation ? [F.validation.changes.length ? "Validé puis modifié" : "Validé"] : []).concat(F.corrected.length ? ["Corrigé"] : []).map(badge)),
      h("p.small.muted", F.computed_at ? `Pièces analysées le ${dateTimeFR(F.computed_at)} · score de fiabilité ${F.score ?? "—"} %` : "Pas encore traité par l'OCR."),
      validationBox(),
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
        "⤓ Extraire les pièces…") : null, h("span.spacer"),
      h("button.danger-soft", { id: "delete-teacher", onclick: deleteTeacher, title: "Supprimer ce profil (annulable depuis le journal des opérations)" }, "Supprimer le profil…"))),
    h("div.card", h("h2", "Valeurs"), h("p.small.muted", "🔍 affiche la pièce source avec la zone surlignée · ✎ corrige la valeur (historisé ; une relance OCR ne l'écrase jamais)."),
      valuesTable()),
    F.anomalies.length ? h("div.card", h("h2", `À traiter (${F.anomalies.length})`), anomaliesList()) : null,
    h("div.card", h("h2", "Observations du moteur"), F.notes.length ? h("ul", F.notes.map((n) => h("li", n))) : h("p.muted", "Aucune.")),
    h("div.card", h("h2", `Autorisation ${F.autorisations.annee_courante}`),
      F.autorisations.verdict ? h("p" + (F.autorisations.etat ? ".st-" + F.autorisations.etat : ""), { style: "padding:.3rem .5rem" },
        `${STATUS_ICON[F.autorisations.etat] || ""} ${F.autorisations.verdict}`) : h("p.muted", "Pas encore traité."),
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
      F.validation.changes.length ? h("div.small", "Modifié depuis la validation : " + F.validation.changes.map((c) => `${c.field} (${c.before || "vide"} → ${c.now || "vide"})`).join(" ; ")) : null,
      h("div.row", { style: "margin-top:.4rem" }, h("button", { onclick: validate }, F.validation.changes.length ? "Valider de nouveau" : "Mettre à jour la validation"),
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
      h("td" + (st ? ".st-" + st : ""), st && STATUS_ICON[st] ? STATUS_ICON[st] + " " : "", String(v === "" ? "—" : v) + (["score", "rib_score"].includes(k) && v !== "" ? " %" : ""),
        corr ? h("div.small.muted", `✎ corrigé le ${dateFR(corr.at)}${corr.verified ? " – saisie manuelle vérifiée" : ""}${corr.comment ? " – " + corr.comment : ""} (OCR : ${corr.ocr || "vide"})`) : null),
      h("td.nowrap",
        h("button.icon", { title: "Voir la pièce source", onclick: () => showSource(k, v) }, "🔍"),
        F.editable.includes(k) ? h("button.icon", { title: "Corriger", onclick: () => edit(tr, k, v) }, "✎") : null,
        corr ? h("button.icon", { title: "Annuler la correction (retour à la valeur OCR)", onclick: () => revert(k) }, "↺") : null,
        (F.field_types || {})[k] ? h("button.icon", { title: "Ajouter la pièce manquante pour ce champ", onclick: () => addPiece(k, label) }, "📎") : null));
    tbody.append(tr);
  }
  return h("table.simple.valeurs", tbody);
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

// ------------------------------------------------------------------ visionneuse
function makeViewer(box) {
  let docs = [], labels = {}, cur = null, sources = [], hl = null, freshUntil = 0;   // S2 : cadres tracés juste après l'ouverture de la source, pas à chaque zoom
  const W = 1400;
  const docSel = h("select", { "aria-label": "Pièce" });
  const pagesBar = h("div.pages-bar");
  const reclassBar = h("div.reclass-bar");
  let pending = null;                       // choix en cours conservé si la barre est redessinée (chargement de la page)
  const zv = zoomView({ fit: "width" });
  const overlay = zv.overlay;
  const info = h("div.small.muted.zv-info");
  const srcNav = h("span");
  const unreadNote = h("div");
  put(box, h("div.card.viewer",
    h("div.row", h("b", "Pièces"), docSel, srcNav,
      h("button.icon", { id: "piece-dl", title: "Télécharger cette pièce (fichier d'origine)", "aria-label": "Télécharger cette pièce",
        onclick: () => cur && downloadPieces([cur.did]) }, "⤓"),
      h("button.small", { id: "piece-move", title: "Rattacher cette pièce à un autre enseignant (erreur de rattachement)",
        onclick: () => cur && movePiece(cur.did) }, "Changer d'enseignant…"),
      h("button.small.danger-soft", { id: "piece-delete", title: "Supprimer cette pièce (annulable depuis le journal des opérations)",
        onclick: () => cur && deletePiece(cur.did) }, "Supprimer")),
    pagesBar, reclassBar, unreadNote,
    h("div.row.toolbar", zv.tools, info),
    zv.scroller));
  docSel.addEventListener("change", () => { const d = docs.find((x) => x.id === Number(docSel.value)); if (d) open(d.id, (d.pages[0] || { page_no: 1 }).page_no); });
  function drawBoxes() {
    fill(overlay);
    if (!hl || !hl.width) return;
    const f = zv.img.clientWidth / hl.width;
    for (const b of hl.boxes) {
      overlay.append(h("div.hl" + (performance.now() < freshUntil ? ".hl-draw" : "") + ".hl-" + b.kind, { style: `left:${b.x * f}px;top:${b.y * f}px;width:${b.w * f}px;height:${b.h * f}px`, title: b.label },
        h("span", b.label)));
    }
  }
  zv.onLayout(() => drawBoxes());
  zv.img.addEventListener("load", () => {
    info.textContent = info.textContent.replace(" – chargement de la page…", "");
    const first = overlay.firstChild;
    if (first) first.scrollIntoView({ block: "center", behavior: "smooth" });
  });
  // pièce rattachée mais jamais lue par l'OCR : pages comptées dans le fichier (le type pourra être imposé)
  async function ensurePages(d) {
    if (!d || d.pages.length) return;
    try {
      const r = await api(`/documents/${d.id}/pages`);
      d.pages = r.pages.map((p) => ({ ...p, typ: p.typ || null }));
    } catch { d.pages = [{ page_no: 1, typ: null }]; }
  }
  async function open(did, page, field, value, srcs) {
    if (srcs) sources = srcs;
    else if (!field) sources = [];
    cur = { did, page };
    const d = docs.find((x) => x.id === did);
    docSel.value = did;
    await ensurePages(d);
    if (!cur || cur.did !== did) return;
    renderPages(d, page);
    fill(unreadNote, d && d.read === false ? h("div.notice.warn.small", "Cette pièce n'a pas encore été lue par l'OCR : elle s'affiche telle quelle (sans redressement) ",
      "et ses valeurs ne comptent pas encore. ", h("button.small", { onclick: readNow }, "Lire maintenant")) : null);
    hl = null; fill(overlay);
    fill(srcNav, sources.length > 1 ? [h("span.small.muted", ` source ${sources.findIndex((s) => s.document_id === did && s.page === page) + 1}/${sources.length} `),
      h("button.small", { onclick: () => stepSource(1, field, value) }, "Source suivante")] : null);
    info.textContent = d ? `${d.rel_path} – page ${page}` : "";
    if (d && d.ext === ".docx" && page === 1) {
      const t = await api(`/documents/${did}/pages/1/text`);
      zv.showText(t.text || "Document Word : son texte sera visible ici après la lecture par l'OCR."); return;
    }
    info.textContent += " – chargement de la page…";
    zv.load(`/api/documents/${did}/pages/${page}/image?w=${W}`);
    if (field) {
      info.textContent += " – recherche de la zone…";
      try {
        hl = await api(`/documents/${did}/pages/${page}/highlights?field=${encodeURIComponent(field)}&value=${encodeURIComponent(value || "")}&w=${W}`);
        info.textContent = `${d ? d.rel_path : ""} – page ${page}` + (hl.boxes.length ? ` – ${hl.boxes.length} zone(s) surlignée(s)` : " – zone non retrouvée sur cette page");
        freshUntil = performance.now() + 1500;
        drawBoxes();
        const first = overlay.firstChild;
        if (first) first.scrollIntoView({ block: "center", behavior: "smooth" });
      } catch (e) { showError(e); }
    }
  }
  function stepSource(delta, field, value) {
    const i = sources.findIndex((s) => s.document_id === cur.did && s.page === cur.page);
    const n = sources[(i + delta + sources.length) % sources.length];
    open(n.document_id, n.page, field, value);
  }
  function renderPages(d, page) {
    fill(pagesBar, d ? d.pages.map((p) => h("button.page-btn" + (p.page_no === page ? ".active" : "") + (p.forced ? ".forced" : ""),
      { onclick: () => open(d.id, p.page_no), title: p.forced ? "Type imposé à la main" : "Type reconnu automatiquement" },
      `p.${p.page_no} ${labels[p.typ] || p.typ || (d.read === false ? "non lue" : "")}${p.forced ? " ✎" : ""}`)) : null);
    renderReclass(d, page);
  }
  // reclasser la page affichée (ex. un CV reconnu comme diplôme) : le dossier est recalculé aussitôt (annulable)
  function renderReclass(d, page) {
    const p = d && d.pages.find((x) => x.page_no === page);
    if (!d || !p) return fill(reclassBar);
    const keep = pending && pending.did === d.id && pending.page === page ? pending : null;
    const chosen = keep ? keep.typ : (p.forced || "auto");
    const sel = h("select", { "aria-label": "Type de la page", id: "reclass-type",
      onchange: () => { pending = { did: d.id, page, typ: sel.value, all: all.checked }; } },
    h("option", { value: "auto", selected: chosen === "auto" }, "Classement automatique"),
    (F.doc_types || []).map((t) => h("option", { value: t.typ, selected: chosen === t.typ }, t.label)));
    const all = h("input", { type: "checkbox", id: "reclass-all", checked: keep ? keep.all : false,
      onchange: () => { pending = { did: d.id, page, typ: sel.value, all: all.checked }; } });
    fill(reclassBar, h("span.small.muted", (p.typ ? `Page ${page} reconnue comme « ${labels[p.typ] || p.typ} »` : `Page ${page} pas encore lue`) + `${p.forced ? " (type imposé à la main : " + (labels[p.forced] || p.forced) + ")" : ""}. Type de la page :`),
      sel, h("label.small", all, " toute la pièce"),
      h("button.small", { id: "reclass-go", onclick: async () => {
        try {
          const r = await api(`/documents/${d.id}/pages/${page}/type`, { method: "PUT", body: { typ: sel.value, scope: all.checked ? "document" : "page", teacher_id: tid } });
          pending = null;
          if (r.reanalysed) toast("Pièce reclassée : dossier recalculé.", "ok");
          else if (r.queued) {
            toast(`Type enregistré. ${r.unread} pièce(s) du dossier n'avaient jamais été lues : lecture en cours, puis recalcul…`, "ok");
            if (await waitJob()) toast("Pièces lues : dossier recalculé avec le type choisi.", "ok");
            else toast(STILL_READING, "error");
          } else toast("Type enregistré. Un traitement OCR est déjà en cours : cliquez sur « Lire maintenant » à sa fin pour recalculer ce dossier.", "ok");
          F = await api(`/teachers/${tid}/fiche`);
          renderLeft(document.querySelector(".fiche-left"));
          viewer.setDocs(F.documents, F.doc_labels);
          viewer.open(d.id, page);
        } catch (e) { showError(e); }
      } }, "Appliquer"));
  }
  return {
    open,
    setDocs(ds, lab) {
      docs = ds; labels = lab || {};
      if (!ds.length) { zv.clear(); fill(overlay); fill(pagesBar); fill(reclassBar); fill(unreadNote); info.textContent = "Aucune pièce rattachée à ce dossier."; }
      fill(docSel, ds.length ? ds.map((d) => h("option", { value: d.id }, d.rel_path + (d.read === false ? " (pas encore lue)" : ""))) : h("option", "Aucune pièce rattachée"));
      if (cur) docSel.value = cur.did;
    },
  };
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

// attend la fin du traitement OCR en cours (lecture des pièces du dossier), 10 minutes au plus.
// Renvoie true si la lecture est finie, false si le délai est dépassé (la lecture continue alors en arrière-plan).
const STILL_READING = "La lecture prend plus de temps que prévu : elle continue en arrière-plan. Revenez sur cette fiche "
  + "un peu plus tard ou suivez-la dans l'onglet Traitement OCR.";
async function waitJob(maxS = 600, onJob = null) {
  let failures = 0;
  for (let i = 0; i < maxS; i++) {
    await new Promise((res) => setTimeout(res, 1000));
    let j = null;
    try { j = await api("/jobs/current", { timeout: 30000 }); failures = 0; }
    catch (e) { if (++failures >= 30) throw e; continue; }   // serveur muet 30 s de suite : on le dit
    const job = j && (j.job || j);
    if (onJob && job && job.state) onJob(job);
    if (!job || !job.state || !["en cours", "en attente"].includes(job.state)) return true;
  }
  return false;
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
  const boxes = F.documents.map((d) => h("label.extract-row", h("input", { type: "checkbox", checked: true, value: d.id }), " ", d.rel_path));
  const all = h("input", { type: "checkbox", checked: true, id: "extract-all", onchange: () => boxes.forEach((b) => { b.querySelector("input").checked = all.checked; }) });
  const ok = await modal("Extraire les pièces", h("div",
    h("p", "Les fichiers d'origine sont copiés hors de l'application, ", h("b", "non chiffrés"), " : rangez-les en lieu sûr. ",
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
    await api(`/documents/${did}/move`, { method: "POST", body: { from_teacher: tid, to_teacher: to } });
    toast(to ? "Pièce rattachée à l'autre enseignant." : "Pièce remise dans les fichiers non attribués.", "ok");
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
  F = await api(`/teachers/${tid}/fiche`);
  renderLeft(document.querySelector(".fiche-left"));
  viewer.setDocs(F.documents, F.doc_labels);
}

