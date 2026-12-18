// Affichage d'une page de pièce (3.5) : rotation par quart de tour toujours centrée (la page reste entière à l'écran),
// « Largeur » / « Page entière », zoom par boutons, Ctrl + molette (ou pincement du pavé tactile) ancré sous le curseur,
// double-clic pour zoomer / revenir, glisser pour se déplacer, raccourcis + − 0 R quand la zone a le focus.
// Les zones surlignées (overlay) tournent et zooment avec la page.
import { h } from "./core.js";

const STEP = 1.25, MIN = 0.25, MAX = 6;

export function zoomView({ fit = "width" } = {}) {
  const img = h("img", { alt: "Page de la pièce", draggable: "false" });
  const overlay = h("div.overlay");
  const rotBox = h("div.zv-rot", img, overlay);
  const textBox = h("pre.doc-text.zv-text.hidden");
  const stage = h("div.zv-stage", rotBox);
  const scroller = h("div.zv-scroll", { tabindex: "0", "aria-label": "Page : Ctrl + molette pour zoomer, glisser pour se déplacer" }, stage, textBox);
  const pct = h("button.zv-pct", { type: "button", title: "Revenir à l'ajustement", onclick: () => setMode(mode === "free" ? lastFit : mode) }, "100 %");
  let mode = fit, lastFit = fit, factor = 1, angle = 0, natW = 0, natH = 0, scale = 1;
  const listeners = [];

  const bt = (label, title, fn, cls = "") => h("button" + cls, { type: "button", title, "aria-label": title, onclick: fn }, label);
  const fitW = bt("Largeur", "Ajuster à la largeur", () => setMode("width"), ".zv-fit");
  const fitP = bt("Page", "Afficher la page entière", () => setMode("page"), ".zv-fit");
  const tools = h("div.zv-tools",
    bt("−", "Zoom arrière (−)", () => zoomBy(1 / STEP)), pct, bt("+", "Zoom avant (+)", () => zoomBy(STEP)),
    fitW, fitP,
    bt("⟲", "Tourner à gauche (Maj + R)", () => rotate(-90)), bt("⟳", "Tourner à droite (R)", () => rotate(90)));

  const box = () => ({ w: Math.max(80, scroller.clientWidth - 24), h: Math.max(80, scroller.clientHeight - 24) });
  const turned = () => angle % 180 !== 0;
  function fitScale(m) {
    if (!natW) return 1;
    const b = box();
    const rw = turned() ? natH : natW, rh = turned() ? natW : natH;
    return m === "page" ? Math.min(b.w / rw, b.h / rh) : b.w / rw;
  }
  function layout(anchor) {
    if (!natW) return;
    const before = anchor ? { x: (scroller.scrollLeft + anchor.x) / Math.max(1, stage.offsetWidth), y: (scroller.scrollTop + anchor.y) / Math.max(1, stage.offsetHeight) } : null;
    scale = (mode === "free" ? fitScale(lastFit) * factor : fitScale(mode));
    const w = natW * scale, hh = natH * scale;
    const bw = turned() ? hh : w, bh = turned() ? w : hh;
    const b = box();
    const sw = Math.max(bw, b.w), sh = Math.max(bh, b.h);
    stage.style.width = sw + "px"; stage.style.height = sh + "px";
    rotBox.style.width = w + "px"; rotBox.style.height = hh + "px";
    rotBox.style.left = (sw - w) / 2 + "px";
    rotBox.style.top = (bh < b.h ? (sh - hh) / 2 : (bh - hh) / 2) + "px";
    rotBox.style.transform = angle ? `rotate(${angle}deg)` : "";
    const rel = scale / fitScale(lastFit);
    pct.textContent = `${Math.round(rel * 100)} %`;
    fitW.classList.toggle("on", mode === "width"); fitP.classList.toggle("on", mode === "page");
    scroller.classList.toggle("can-pan", bw > b.w + 1 || bh > b.h + 1);
    if (before) {
      scroller.scrollLeft = before.x * sw - anchor.x;
      scroller.scrollTop = before.y * sh - anchor.y;
    }
    listeners.forEach((f) => f(scale));
  }
  function setMode(m) { mode = m; lastFit = m; factor = 1; layout(); scroller.scrollTop = 0; }
  function zoomBy(k, anchor) {
    const cur = scale / fitScale(lastFit);
    factor = Math.max(MIN, Math.min(MAX, cur * k));
    mode = "free";
    layout(anchor || { x: scroller.clientWidth / 2, y: scroller.clientHeight / 2 });
  }
  function rotate(d) {
    angle = (angle + d + 360) % 360;
    if (mode === "free") { mode = lastFit; factor = 1; }
    layout();
  }
  img.addEventListener("load", () => {
    natW = img.naturalWidth; natH = img.naturalHeight;
    img.style.opacity = "1";
    layout();
  });
  // Ctrl + molette / pincement : zoom ancré sous le curseur
  scroller.addEventListener("wheel", (e) => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    const r = scroller.getBoundingClientRect();
    zoomBy(e.deltaY < 0 ? 1.12 : 1 / 1.12, { x: e.clientX - r.left, y: e.clientY - r.top });
  }, { passive: false });
  scroller.addEventListener("dblclick", (e) => {
    const r = scroller.getBoundingClientRect();
    if (mode === "free" && scale / fitScale(lastFit) > 1.01) setMode(lastFit);
    else zoomBy(2, { x: e.clientX - r.left, y: e.clientY - r.top });
  });
  // glisser pour se déplacer quand la page dépasse
  let drag = null;
  scroller.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || !scroller.classList.contains("can-pan")) return;
    drag = { x: e.clientX, y: e.clientY, l: scroller.scrollLeft, t: scroller.scrollTop, id: e.pointerId };
    scroller.setPointerCapture(e.pointerId);
    scroller.classList.add("panning");
  });
  scroller.addEventListener("pointermove", (e) => {
    if (!drag) return;
    scroller.scrollLeft = drag.l - (e.clientX - drag.x);
    scroller.scrollTop = drag.t - (e.clientY - drag.y);
  });
  const endDrag = () => { if (drag) { try { scroller.releasePointerCapture(drag.id); } catch { /* déjà relâché */ } } drag = null; scroller.classList.remove("panning"); };
  scroller.addEventListener("pointerup", endDrag);
  scroller.addEventListener("pointercancel", endDrag);
  scroller.addEventListener("keydown", (e) => {
    if (e.key === "+" || e.key === "=") { e.preventDefault(); zoomBy(STEP); }
    else if (e.key === "-") { e.preventDefault(); zoomBy(1 / STEP); }
    else if (e.key === "0") { e.preventDefault(); setMode(lastFit); }
    else if (e.key === "r" || e.key === "R") { e.preventDefault(); rotate(e.shiftKey ? -90 : 90); }
  });
  // mise en page à l'image suivante : la faire dans le rappel même relance l'observateur (avertissement
  // « ResizeObserver loop » du navigateur, qui s'affichait comme une erreur de l'écran – 3.16.1)
  let pending = 0;
  if (typeof ResizeObserver !== "undefined") new ResizeObserver(() => {
    if (!pending) pending = requestAnimationFrame(() => { pending = 0; layout(); });
  }).observe(scroller);
  else window.addEventListener("resize", () => layout());

  return {
    scroller, tools, img, overlay,
    get scale() { return scale; },
    onLayout(f) { listeners.push(f); },
    load(src) {                                       // nouvelle page : orientation et ajustement d'origine
      textBox.classList.add("hidden"); stage.classList.remove("hidden");
      angle = 0; mode = lastFit; factor = 1;
      img.style.opacity = "0.25";
      img.src = src;
    },
    showText(t) { stage.classList.add("hidden"); textBox.classList.remove("hidden"); textBox.textContent = t; img.removeAttribute("src"); natW = 0; },
    clear() { img.removeAttribute("src"); natW = 0; stage.style.width = stage.style.height = "0px"; },
    relayout: () => layout(),
  };
}
