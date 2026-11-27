// Aperçu d'un fichier dans un panneau latéral (3.4) : pages, zoom, rotation, actions, fichier précédent / suivant.
// Utilisé pour trancher sur les fichiers non attribués et ceux de la réserve sans quitter la liste.
import { api, h, fill, put } from "./core.js";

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
export function openPreview({ items, index = 0, actions, onShow, onClose, label = "Aperçu du fichier" }) {
  closePreview();
  let idx = index, zoom = 1, rot = 0, page = 1, pages = [], shown = null;
  const title = h("h3.pv-title");
  const counter = h("span.small.muted");
  const pagesBar = h("div.pages-bar");
  const info = h("span.small.muted");
  const img = h("img", { alt: "Page du fichier" });
  const textBox = h("pre.doc-text.hidden");
  const stage = h("div.stage", img);
  const scroller = h("div.pv-scroll", stage, textBox);
  const acts = h("div.pv-actions");
  const prevB = h("button", { onclick: () => step(-1), title: "Fichier précédent (flèche gauche)" }, "◀ Précédent");
  const nextB = h("button", { onclick: () => step(1), title: "Fichier suivant (flèche droite)" }, "Suivant ▶");
  const setZoom = (z) => { zoom = Math.max(0.3, Math.min(3, z)); layout(); };
  const panel = h("aside.preview-panel", { role: "dialog", "aria-label": label },
    h("div.pv-head", h("div", title, counter), h("button.icon", { onclick: closePreview, title: "Fermer l'aperçu (Échap)", "aria-label": "Fermer l'aperçu" }, "✕")),
    pagesBar,
    h("div.row.toolbar", h("button", { onclick: () => setZoom(zoom / 1.25), title: "Zoom arrière" }, "−"),
      h("button", { onclick: () => setZoom(1), title: "Ajuster" }, "Ajuster"), h("button", { onclick: () => setZoom(zoom * 1.25), title: "Zoom avant" }, "+"),
      h("button", { onclick: () => { rot = (rot + 270) % 360; layout(); }, title: "Tourner à gauche" }, "⟲"),
      h("button", { onclick: () => { rot = (rot + 90) % 360; layout(); }, title: "Tourner à droite" }, "⟳"), info),
    scroller, acts, h("div.row.pv-nav", prevB, nextB));
  function layout() {
    const w = Math.round((scroller.clientWidth - 24) * zoom);
    img.style.width = w + "px";
    stage.style.transform = rot ? `rotate(${rot}deg)` : "";
    stage.style.transformOrigin = "center top";
  }
  img.addEventListener("load", () => { img.style.opacity = "1"; info.textContent = ""; layout(); });
  img.addEventListener("error", () => { img.style.opacity = "1"; info.textContent = "page illisible"; });
  async function showPage(it, p) {
    page = p;
    fill(pagesBar, pages.length > 1 ? pages.map((x) => h("button.page-btn" + (x.page_no === p ? ".active" : ""),
      { onclick: () => showPage(it, x.page_no) }, `p.${x.page_no}`)) : null);
    rot = 0;
    if ((it.ext || "").toLowerCase() === ".docx" && p === 1) {
      img.classList.add("hidden"); textBox.classList.remove("hidden");
      let t = "";
      try { t = (await api(`/documents/${it.id}/pages/1/text`)).text; } catch { /* vide */ }
      textBox.textContent = t || "Document Word : son texte sera visible ici après la lecture par l'OCR.";
      return;
    }
    img.classList.remove("hidden"); textBox.classList.add("hidden");
    img.style.opacity = "0.25";
    info.textContent = "chargement de la page…";
    img.src = `/api/documents/${it.id}/pages/${p}/image?w=1400`;
  }
  async function show(i) {
    if (!items.length) return closePreview();
    idx = Math.max(0, Math.min(items.length - 1, i));
    const it = items[idx];
    shown = it;
    title.textContent = it.rel_path;
    title.title = it.rel_path;
    counter.textContent = `Fichier ${idx + 1} / ${items.length}`;
    prevB.disabled = idx === 0;
    nextB.disabled = idx >= items.length - 1;
    fill(acts, actions(it, () => done(it)));
    if (onShow) onShow(it);
    pages = [{ page_no: 1 }];
    showPage(it, 1);
    try {
      const r = await api(`/documents/${it.id}/pages`);
      if (items[idx] !== it) return;
      pages = r.pages.length ? r.pages : pages;
      showPage(it, page);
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
      if (at >= 0) { idx = at; counter.textContent = `Fichier ${idx + 1} / ${items.length}`; prevB.disabled = idx === 0; nextB.disabled = idx >= items.length - 1; fill(acts, actions(shown, () => done(shown))); }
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
