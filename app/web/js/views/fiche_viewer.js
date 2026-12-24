// Fiche enseignant : visionneuse des pièces (pages, zoom, zones surlignées, sources, reclassement d'une page).
// Séparée de fiche.js en 3.8.1 (phase 3 : code assaini, comportement identique). Les actions qui touchent au
// dossier (télécharger, déplacer, supprimer, lire, recalculer) sont fournies par fiche.js dans `deps`.
import { api, h, fill, put, toast, showError, dateTimeFR } from "../core.js";
import { zoomView } from "../zoomview.js";
import { waitJob, STILL_READING } from "./fiche_jobs.js";

export function makeViewer(box, deps) {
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
  const datesNote = h("div.small.muted.piece-dates");      // 3.28.2 (D-139) : dates du fichier reçu
  put(box, h("div.card.viewer",
    h("div.row", h("b", "Pièces"), docSel, srcNav,
      h("button.icon", { id: "piece-dl", title: "Télécharger cette pièce (sans ses pages supprimées)", "aria-label": "Télécharger cette pièce",
        onclick: () => cur && deps.downloadPieces([cur.did]) }, "⤓"),
      h("button.small", { id: "piece-move", title: "Rattacher cette pièce à un autre enseignant (erreur de rattachement)",
        onclick: () => cur && deps.movePiece(cur.did) }, "Changer d'enseignant…"),
      h("button.small.danger-soft", { id: "piece-delete", title: "Supprimer cette pièce (annulable depuis le journal des opérations)",
        onclick: () => cur && deps.deletePiece(cur.did) }, "Supprimer")),
    datesNote, pagesBar, reclassBar, unreadNote,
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
    fill(datesNote, d ? [d.file_date ? `Fichier du ${dateTimeFR(d.file_date)}` : "", d.arrived_at ? `arrivé sur ce PC le ${dateTimeFR(d.arrived_at)}` : ""]
      .filter(Boolean).join(" · ") : null);
    fill(unreadNote, d && d.read === false ? h("div.notice.warn.small", "Cette pièce n'a pas encore été lue par l'OCR : elle s'affiche telle quelle (sans redressement) ",
      "et ses valeurs ne comptent pas encore. ", h("button.small", { onclick: deps.readNow }, "Lire maintenant")) : null);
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
    const off = d ? (d.removed || []).length : 0;
    if (d && d.ext === ".pdf" && (d.pages.length > 1 || off)) put(pagesBar, h("button.small.pages-edit", { id: "pages-edit",
      title: "Supprimer ou déplacer certaines pages de ce fichier", onclick: () => deps.editPages(d, page) },
    "✂ Pages…" + (off ? ` (${off} supprimée${off > 1 ? "s" : ""})` : "")));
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
    (deps.docTypes() || []).map((t) => h("option", { value: t.typ, selected: chosen === t.typ }, t.label)));
    const all = h("input", { type: "checkbox", id: "reclass-all", checked: keep ? keep.all : false,
      onchange: () => { pending = { did: d.id, page, typ: sel.value, all: all.checked }; } });
    fill(reclassBar, h("span.small.muted", (p.typ ? `Page ${page} reconnue comme « ${labels[p.typ] || p.typ} »` : `Page ${page} pas encore lue`) + `${p.forced ? " (type imposé à la main : " + (labels[p.forced] || p.forced) + ")" : ""}` +
      (p.method === "texte" ? " – texte du PDF" : p.method === "ocr" ? " – lue par l'OCR" : "") + ". Type de la page :"),
      sel, h("label.small", all, " toute la pièce"),
      h("button.small", { id: "reclass-go", onclick: async () => {
        try {
          const r = await api(`/documents/${d.id}/pages/${page}/type`, { method: "PUT", body: { typ: sel.value, scope: all.checked ? "document" : "page", teacher_id: deps.teacherId() } });
          pending = null;
          if (r.reanalysed) toast("Pièce reclassée : dossier recalculé.", "ok");
          else if (r.queued) {
            toast(r.unread ? `Type enregistré. ${r.unread} pièce(s) du dossier n'avaient jamais été lues : lecture en cours, puis recalcul…`
              : "Type enregistré. Des pièces du dossier sont relues par l'OCR (règle de lecture mise à jour), puis recalcul…", "ok");
            if (await waitJob()) toast("Pièces lues : dossier recalculé avec le type choisi.", "ok");
            else toast(STILL_READING, "error");
          } else toast("Type enregistré. Un traitement OCR est déjà en cours : cliquez sur « Lire maintenant » à sa fin pour recalculer ce dossier.", "ok");
          await deps.afterReclass(d.id, page);
        } catch (e) { showError(e); }
      } }, "Appliquer"));
  }
  return {
    open,
    setDocs(ds, lab) {
      docs = ds; labels = lab || {};
      if (!ds.length) { zv.clear(); fill(overlay); fill(pagesBar); fill(reclassBar); fill(unreadNote); fill(datesNote); info.textContent = "Aucune pièce rattachée à ce dossier."; }
      fill(docSel, ds.length ? ds.map((d) => h("option", { value: d.id }, d.rel_path + (d.read === false ? " (pas encore lue)" : "") + (d.absent_since ? " (absente du dossier partagé)" : ""))) : h("option", "Aucune pièce rattachée"));
      if (cur) docSel.value = cur.did;
    },
  };
}
