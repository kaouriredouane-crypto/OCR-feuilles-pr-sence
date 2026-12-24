// Aperçu d'un fichier dans un panneau latéral (3.4) : pages, zoom, rotation, actions, fichier précédent / suivant.
// Utilisé pour trancher sur les fichiers non attribués et ceux de la réserve sans quitter la liste.
import { api, h, fill, put } from "./core.js";
import { zoomView } from "./zoomview.js";
import { pagesDialog } from "./pages_dialog.js";

let current = null;

export function closePreview() {
  if (!current) return;
  current.panel.remove();
  document.removeEventListener("keydown", current.onKey);
  window.removeEventListener("resize", current.layout);
  const c = current;
  current = null;
  if (c.onClose) c.onClose();
}

export const previewOpen = () => (current ? current.item() : null);

// items : tableau vivant (l'appelant peut en retirer des éléments) ; actions(item, done) → éléments du pied ;
// done() = l'élément est traité : il est retiré de la liste par l'appelant, l'aperçu passe au suivant.
export function openPreview({ items, index = 0, actions, onShow, onClose, label = "Aperçu du fichier", counterOf }) {
  closePreview();
  let idx = index, page = 1, pages = [], shown = null, edit = null;
  const count = (it) => (counterOf ? counterOf(it) : `Fichier ${idx + 1} / ${items.length}`);
  const title = h("h3.pv-title");
  const counter = h("span.small.muted");
  const pagesBar = h("div.pages-bar");
  const info = h("span.small.muted");
  const zv = zoomView({ fit: "width" });
  const img = zv.img;
  const acts = h("div.pv-actions");
  const prevB = h("button", { onclick: () => step(-1), title: "Fichier précédent (flèche gauche)" }, "◀ Précédent");
  const nextB = h("button", { onclick: () => step(1), title: "Fichier suivant (flèche droite)" }, "Suivant ▶");
  const panel = h("aside.preview-panel", { role: "dialog", "aria-label": label },
    h("div.pv-head", h("div", title, counter), h("button.icon", { onclick: closePreview, title: "Fermer l'aperçu (Échap)", "aria-label": "Fermer l'aperçu" }, "✕")),
    pagesBar,
    h("div.row.toolbar", zv.tools, info),
    zv.scroller, acts, h("div.row.pv-nav", prevB, nextB));
  const layout = () => zv.relayout();
  let hl = null, hlSeq = 0;                             // passages cherchés, surlignés sur la page (3.30)
  zv.onLayout(() => drawHl());
  function drawHl() {
    fill(zv.overlay);
    if (!hl || !hl.width) return;
    const f = img.clientWidth / hl.width;
    for (const b of hl.boxes) zv.overlay.append(h("div.hl.hl-texte", { style: `left:${b.x * f}px;top:${b.y * f}px;width:${b.w * f}px;height:${b.h * f}px` }));
  }
  async function loadHl(it, p) {
    const my = ++hlSeq;
    hl = null; drawHl();
    if (!it.hl) return;
    try {
      const r = await api(`/documents/${it.id}/pages/${p}/highlights?field=recherche&value=${encodeURIComponent(it.hl)}&w=1400`);
      if (my !== hlSeq) return;
      hl = r; drawHl();
      const first = zv.overlay.firstChild;
      if (first) first.scrollIntoView({ block: "center" });
    } catch { /* page affichée sans surlignage */ }
  }
  img.addEventListener("load", () => { info.textContent = ""; });
  img.addEventListener("error", () => { img.style.opacity = "1"; info.textContent = "page illisible"; });
  function drawPages(it, p) {
    fill(pagesBar, pages.length > 1 ? pages.map((x) => h("button.page-btn" + (x.page_no === p ? ".active" : ""),
      { onclick: () => showPage(it, x.page_no) }, `p.${x.page_no}`)) : null);
    // 3.33 : supprimer ou déplacer seulement certaines pages
    if (edit && edit.id === it.id && (pages.length > 1 || edit.removed)) put(pagesBar, h("button.small.pages-edit", { title: "Supprimer ou déplacer certaines pages de ce fichier",
      onclick: async () => {
        const r = await pagesDialog({ id: it.id, rel_path: it.rel_path, page });
        if (r.changed && current && items[idx] === it) show(idx);
      } }, "✂ Pages…" + (edit.removed ? ` (${edit.removed} supprimée${edit.removed > 1 ? "s" : ""})` : "")));
  }
  async function showPage(it, p) {
    page = p;
    hlSeq++; hl = null; drawHl();
    drawPages(it, p);
    if ((it.ext || "").toLowerCase() === ".docx" && p === 1) {
      let t = "";
      try { t = (await api(`/documents/${it.id}/pages/1/text`)).text; } catch { /* vide */ }
      zv.showText(t || "Document Word : son texte sera visible ici après la lecture par l'OCR.");
      return;
    }
    info.textContent = "chargement de la page…";
    loadHl(it, p);
    zv.load(`/api/documents/${it.id}/pages/${p}/image?w=1400`);
  }
  async function show(i) {
    if (!items.length) return closePreview();
    idx = Math.max(0, Math.min(items.length - 1, i));
    const it = items[idx];
    shown = it;
    title.textContent = it.rel_path;
    title.title = it.rel_path;
    counter.textContent = count(it);
    prevB.disabled = idx === 0;
    nextB.disabled = idx >= items.length - 1;
    fill(acts, actions(it, () => done(it)));
    if (onShow) onShow(it);
    pages = [{ page_no: it.page || 1 }];
    showPage(it, it.page || 1);
    try {
      const r = await api(`/documents/${it.id}/pages`);
      if (items[idx] !== it) return;
      pages = r.pages.length ? r.pages : pages;
      edit = r.editable ? { id: it.id, removed: r.removed.length } : null;
      if (r.pages.length && !pages.some((p) => p.page_no === page)) page = pages[0].page_no;    // page supprimée
      if (it.hl) drawPages(it, page); else showPage(it, page);
    } catch { /* l'image de la page 1 reste affichée */ }
  }
  function step(d) { if (items.length) show(idx + d); }
  function done(it) {
    // l'appelant a retiré l'élément de la liste : on reste au même rang (= fichier suivant)
    const at = items.indexOf(it);
    if (at >= 0) items.splice(at, 1);
    if (!items.length) return closePreview();
    show(Math.min(idx, items.length - 1));
  }
  const onKey = (e) => {
    if (document.querySelector(".modal-bg")) return;          // une fenêtre est ouverte par-dessus : les touches sont pour elle
    if (e.key === "Escape") { closePreview(); return; }
    const tag = (e.target.tagName || "").toLowerCase();
    if (["input", "select", "textarea"].includes(tag)) return;
    if (e.key === "ArrowRight") { e.preventDefault(); step(1); }
    if (e.key === "ArrowLeft") { e.preventDefault(); step(-1); }
  };
  document.addEventListener("keydown", onKey);
  window.addEventListener("resize", layout);
  put(document.body, panel);
  current = { panel, onKey, layout, onClose, item: () => items[idx], show, items,
    resync() {                                   // un élément a été retiré depuis la liste : on garde le fichier affiché
      const at = items.indexOf(shown);
      if (at >= 0) { idx = at; counter.textContent = count(shown); prevB.disabled = idx === 0; nextB.disabled = idx >= items.length - 1; fill(acts, actions(shown, () => done(shown))); }
      else show(Math.min(idx, items.length - 1));
    } };
  show(idx);
  return current;
}

// après une action faite dans la liste (pas dans l'aperçu) : l'aperçu se met à jour si l'élément affiché a disparu
export function previewRefresh() {
  if (!current) return;
  if (!current.items.length) return closePreview();
  current.resync();
}
