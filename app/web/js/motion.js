// Animations et touches signature (3.7, D-110). Aucune bibliothèque : Web Animations API et View Transitions du
// navigateur (Edge / Chrome), rien n'est chargé depuis Internet. Tout est coupé quand Windows demande de réduire les
// animations (prefers-reduced-motion) : l'état final s'affiche directement. Aucune règle métier ici : affichage seulement.
import { h, api, fill, reducedMotion, icon } from "./core.js";

export const SPRING = "cubic-bezier(.2, 1.35, .4, 1)";          // léger dépassement, façon ressort

// animation d'un élément ; renvoie une promesse résolue à la fin (immédiatement si le mouvement réduit est demandé)
export function anim(el, frames, opts = {}) {
  if (!el || reducedMotion() || !el.animate) return Promise.resolve();
  const a = el.animate(frames, { duration: 300, easing: "ease-out", fill: "none", ...opts });
  return a.finished.catch(() => {});
}

// ------------------------------------------------------------------ A1 : transitions entre écrans
// nom partagé posé sur l'élément cliqué (nom de l'enseignant) : il « glisse » jusqu'au titre de la fiche
export function markShared(el) {
  document.querySelectorAll(".vt-src").forEach((x) => { x.style.viewTransitionName = ""; x.classList.remove("vt-src"); });
  if (el) { el.style.viewTransitionName = "vt-teacher"; el.classList.add("vt-src"); }
}
// kind : "open" (liste → fiche), "next" / "prev" (dossier suivant / précédent)
let pendingKind = null;
export const setTransition = (kind) => { pendingKind = kind; };
export async function viewTransition(update, kind) {
  const k = kind || pendingKind; pendingKind = null;
  if (!k || !document.startViewTransition || reducedMotion()) { markShared(null); return update(); }
  document.documentElement.dataset.vt = k;
  const t = document.startViewTransition(update);
  t.finished.finally(() => { delete document.documentElement.dataset.vt; markShared(null); });
  try { await t.updateCallbackDone; } catch { /* la mise à jour a déjà signalé son erreur */ }
}

// ------------------------------------------------------------------ A2 : lecture OCR en direct
// Une page qui se fait balayer pendant la lecture et un fil des événements réellement envoyés par la file
// (dossier en cours, fichier lu, dossier analysé). Le moteur ne publie pas les zones page par page : les cadres
// qui s'allument marquent chaque fichier lu, sans prétendre montrer sa position exacte.
export function ocrLive() {
  const zones = [0, 1, 2].map((i) => h("i.ol-zone.z" + i));
  const page = h("div.ol-page", { "aria-hidden": "true" }, h("i.ol-scan"), zones);
  const feed = h("ol.ol-feed", { "aria-live": "polite" });
  const el = h("div.ocr-live", page, h("div.ol-side", h("div.ol-title", "Lecture en direct"), feed));
  let last = null, zi = 0;
  const push = (txt, cls = "") => {
    const li = h("li" + cls, txt);
    feed.prepend(li);
    while (feed.children.length > 5) feed.lastElementChild.remove();
    anim(li, [{ opacity: 0, transform: "translateY(-6px)" }, { opacity: 1, transform: "none" }], { duration: 260 });
  };
  const flash = () => {
    const z = zones[zi++ % zones.length];
    z.classList.remove("on"); void z.offsetWidth; z.classList.add("on");
  };
  function update(j) {
    const running = j && j.state === "en cours";
    el.classList.toggle("running", !!running);
    el.classList.toggle("hidden", !j || !["en cours", "en pause", "en attente"].includes(j.state));
    if (!j) { last = null; return; }
    if (last && last.id === j.id) {
      const names = (j.current || []).map((c) => `${c.nom} ${c.prenom}`);
      const before = new Set((last.current || []).map((c) => `${c.nom} ${c.prenom}`));
      names.filter((n) => !before.has(n)).forEach((n) => push(`Dossier en cours : ${n}`));
      const nf = (j.files_done || 0) - (last.files_done || 0);
      if (nf > 0) { push(nf > 1 ? `${nf} fichiers lus (${j.files_done} / ${j.files_total})` : `Fichier lu (${j.files_done} / ${j.files_total})`); flash(); }
      const nd = (j.done || 0) - (last.done || 0);
      if (nd > 0) push(nd > 1 ? `${nd} dossiers analysés` : "Dossier analysé", ".ok");
      if (j.state !== last.state) push(j.state === "en pause" ? "Lecture en pause" : j.state === "en cours" ? "Lecture reprise" : `Traitement ${j.state}`);
    } else if (["en cours", "en pause", "en attente"].includes(j.state)) {
      fill(feed);                                                  // nouveau traitement : le fil repart de zéro
      push(running ? "Lecture démarrée" : j.state === "en pause" ? "Lecture en pause" : "Lecture en attente");
    }
    last = { id: j.id, state: j.state, done: j.done, files_done: j.files_done, current: j.current };
  }
  return { el, update };
}

// ------------------------------------------------------------------ A3 : tampon « Validé »
export async function stamp(card, label = "VALIDÉ") {
  if (!card) return;
  const s = h("div.stamp", { "aria-hidden": "true" }, h("span", label));
  card.classList.add("stamp-host");
  card.append(s);
  if (reducedMotion()) { s.style.opacity = "1"; await new Promise((r) => setTimeout(r, 400)); return; }
  await anim(s, [{ opacity: 0, transform: "rotate(-12deg) scale(1.7)" }, { opacity: 1, transform: "rotate(-12deg) scale(1)" }],
    { duration: 300, easing: SPRING, fill: "forwards" });
  await new Promise((r) => setTimeout(r, 380));
}

// ------------------------------------------------------------------ S1 : compteur à ressort et écart
// le chiffre monte avec un léger dépassement ; l'écart avec le dernier affichage (même PC) apparaît ensuite
export function springCount(el, to, ms = 1000) {
  const n = Number(to);
  if (reducedMotion() || !Number.isFinite(n) || n === 0) { el.textContent = String(to); return Promise.resolve(); }
  const dec = Math.min(2, (String(to).split(".")[1] || "").length);
  const c1 = 1.25, c3 = c1 + 1;                                      // easeOutBack
  const ease = (k) => 1 + c3 * Math.pow(k - 1, 3) + c1 * Math.pow(k - 1, 2);
  return new Promise((done) => {
    const t0 = performance.now();
    const step = (t) => {
      const k = Math.min(1, (t - t0) / ms);
      el.textContent = Math.max(0, n * ease(k)).toFixed(dec);
      if (k < 1) requestAnimationFrame(step); else { el.textContent = String(to); done(); }
    };
    requestAnimationFrame(step);
  });
}
// écart avec le calcul précédent (fourni par le serveur avec sa date) ; vert si l'évolution va dans le bon sens
export function deltaChip(x) {
  if (!x || !x.delta) return null;
  const better = (x.delta > 0) === (x.good === "up");
  return h("span.delta-chip." + (better ? "good" : "bad"), { title: x.delta_ref ? `Par rapport au calcul du ${x.delta_ref}` : "Par rapport au calcul précédent" },
    `${x.delta > 0 ? "▲ +" : "▼ −"}${Math.abs(x.delta)}${x.unit ? " pts" : ""}`);
}
export function showDelta(chip, after) {
  if (!chip) return;
  chip.style.opacity = "0";
  Promise.resolve(after).then(() => { chip.style.opacity = ""; anim(chip, [{ opacity: 0, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }], { duration: 300 }); });
}

// ------------------------------------------------------------------ S3 : états vides illustrés
const ART = {
  done: '<svg viewBox="0 0 170 118" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><path d="M30 96h110" stroke-opacity=".3"/><rect class="e-back" x="40" y="32" width="78" height="56" rx="6"/><rect class="e-front" x="46" y="24" width="78" height="56" rx="6"/><path d="M58 42h40M58 52h52M58 62h30" stroke-opacity=".45"/><g class="e-ok" transform="rotate(-14 118 68)"><circle class="e-front" cx="118" cy="68" r="22" stroke-width="2.4"/><circle cx="118" cy="68" r="17"/><path d="m109 68 6 6 12-12" stroke-width="2.6" stroke-linecap="round"/></g></svg>',
  link: '<svg viewBox="0 0 170 118" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"><path d="M30 96h110" stroke-opacity=".3"/><rect class="e-front" x="36" y="26" width="98" height="62" rx="8"/><path d="M36 40h98" stroke-opacity=".45"/><circle cx="46" cy="33" r="2"/><circle cx="54" cy="33" r="2"/><path class="e-accent" d="M74 66l-6 6a8 8 0 0 1-11-11l6-6M92 54l6-6a8 8 0 0 1 11 11l-6 6M78 62l14-12" stroke-width="2.4"/></svg>',
  inbox: '<svg viewBox="0 0 170 118" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"><path d="M30 96h110" stroke-opacity=".3"/><path class="e-front" d="M40 58l14-30h62l14 30v28a4 4 0 0 1-4 4H44a4 4 0 0 1-4-4z"/><path d="M40 58h26l6 10h26l6-10h26" stroke-opacity=".6"/><path class="e-accent" d="M85 18v24m-9-9 9 9 9-9" stroke-width="2.4"/></svg>',
  queue: '<svg viewBox="0 0 170 118" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"><path d="M30 96h110" stroke-opacity=".3"/><rect class="e-back" x="52" y="20" width="66" height="70" rx="6"/><rect class="e-front" x="44" y="28" width="66" height="70" rx="6"/><path d="M56 46h42M56 56h34M56 66h38" stroke-opacity=".45"/><path class="e-accent" d="M56 80h42" stroke-width="3"/></svg>',
};
export function emptyState(kind, title, text, ...actions) {
  const t = document.createElement("template");
  t.innerHTML = ART[kind] || ART.done;
  const art = t.content.firstElementChild;
  art.setAttribute("aria-hidden", "true"); art.setAttribute("focusable", "false");
  return h("div.empty-state", h("div.empty-art", art), h("b", title), text ? h("p.muted", text) : null,
    actions.length ? h("div.row.empty-actions", actions) : null);
}

// ------------------------------------------------------------------ S5 : recherche rapide (Ctrl K)
const norm = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
export function commandPalette(screens, onText) {
  let box = null, sel = 0, items = [], timer = null, seq = 0, opener = null;
  function close() {
    if (!box) return;
    box.remove(); box = null; clearTimeout(timer);
    if (opener && opener.focus) opener.focus();
  }
  function go(it) {
    close();
    if (!it) return;
    if (it.text) onText(it.text);
    if (it.text && location.hash === it.href) window.dispatchEvent(new HashChangeEvent("hashchange"));   // déjà sur l'écran
    else location.hash = it.href;
  }
  function open() {
    if (box) return box.querySelector("input").focus();
    opener = document.activeElement;
    const input = h("input#cmdk-input", { type: "search", autocomplete: "off", spellcheck: "false", placeholder: "Nom d'enseignant, CIN, matricule ou écran…",
      role: "combobox", "aria-expanded": "true", "aria-controls": "cmdk-list", "aria-autocomplete": "list", "aria-label": "Recherche rapide" });
    const list = h("ul#cmdk-list", { role: "listbox", "aria-label": "Résultats" });
    const draw = () => {
      sel = Math.max(0, Math.min(sel, items.length - 1));
      fill(list, items.length ? items.map((it, i) => h("li", { role: "option", id: `cmdk-o${i}`, "aria-selected": String(i === sel),
        onmousedown: (e) => { e.preventDefault(); go(it); }, onmousemove: () => { if (sel !== i) { sel = i; draw(); } } },
      h("span.cmdk-kind", it.kind), h("b", it.label), it.sub ? h("small", it.sub) : null))
        : h("li.cmdk-empty", input.value.trim().length < 2 ? "Tapez au moins deux lettres." : "Aucun résultat."));
      input.setAttribute("aria-activedescendant", items.length ? `cmdk-o${sel}` : "");
      const cur = list.querySelector('[aria-selected="true"]');
      if (cur) cur.scrollIntoView({ block: "nearest" });
    };
    const search = () => {
      const q = input.value.trim(), nq = norm(q), my = ++seq;
      const scr = screens.filter((s) => !nq || norm(s.label).includes(nq)).slice(0, nq ? 4 : 8)
        .map((s) => ({ kind: "Écran", label: s.label, href: "#/" + s.id }));
      const deep = q.length > 1 ? [{ kind: "Pièces", label: `« ${q} » dans le texte des pièces`, href: "#/recherche", text: q }] : [];
      items = [...scr, ...deep]; sel = 0; draw();
      clearTimeout(timer);
      if (q.length < 2) return;
      timer = setTimeout(async () => {
        try {
          const r = await api("/teachers/lookup?q=" + encodeURIComponent(q));
          if (my !== seq || !box) return;
          const people = r.slice(0, 8).map((t) => ({ kind: "Fiche", label: `${t.nom} ${t.prenom}`, href: `#/fiche?id=${t.id}`,
            sub: [t.departement, t.cin_tail ? "CIN ••••" + t.cin_tail : "", t.status === "sorti" ? "sorti du SI" : ""].filter(Boolean).join(" · ") }));
          items = [...people, ...scr, ...deep]; sel = 0; draw();
        } catch { /* recherche indisponible : les écrans restent proposés */ }
      }, 150);
    };
    input.addEventListener("input", search);
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { sel++; draw(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { sel--; draw(); e.preventDefault(); }
      else if (e.key === "Enter") { e.preventDefault(); go(items[sel]); }
      else if (e.key === "Escape") { e.preventDefault(); close(); }
      else if (e.key === "Tab") e.preventDefault();
    });
    const panel = h("div.cmdk", { role: "dialog", "aria-modal": "true", "aria-label": "Recherche rapide" },
      h("div.cmdk-field", h("span.cmdk-ico", { "aria-hidden": "true" }, icon("search")), input, h("kbd", "Échap")), list,
      h("p.cmdk-help.small.muted", "↑ ↓ pour choisir · Entrée pour ouvrir · Ctrl K depuis n'importe quel écran"));
    box = h("div.cmdk-backdrop", { onmousedown: (e) => { if (e.target === box) close(); } }, panel);
    document.body.append(box);
    anim(panel, [{ opacity: 0, transform: "translateY(-8px) scale(.98)" }, { opacity: 1, transform: "none" }], { duration: 180 });
    search();
    input.focus();
  }
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
      if (!document.querySelector(".layout")) return;            // seulement une fois connecté
      e.preventDefault(); box ? close() : open();
    }
  });
  window.addEventListener("hashchange", close);
  return { open, close };
}

// ------------------------------------------------------------------ S6 : RIB vérifié en tapant
// affichage seulement : le serveur refait le contrôle (clé modulo 97) à l'enregistrement, rien ne change côté règles
export const ribDigits = (s) => String(s || "").replace(/\D/g, "").slice(0, 24);
export const ribGroups = (d) => [d.slice(0, 3), d.slice(3, 6), d.slice(6, 22), d.slice(22, 24)].filter(Boolean).join(" ");
export function ribKeyOk(d) { return d.length === 24 && BigInt(d) % 97n === 0n; }
export function ribAssist(input) {
  const st = h("div.rib-live", { "aria-live": "polite" });
  let wasOk = null;
  const check = (animate = true) => {
    const before = input.value;
    const caret = input.selectionStart ?? before.length;
    const digitsBefore = ribDigits(before.slice(0, caret)).length;
    const d = ribDigits(before);
    const g = ribGroups(d);
    if (before !== g && /^[\d\s]*$/.test(before)) {
      input.value = g;
      let pos = 0, seen = 0;                       // replace le curseur après le même nombre de chiffres
      while (pos < g.length && seen < digitsBefore) { if (/\d/.test(g[pos])) seen++; pos++; }
      try { input.setSelectionRange(pos, pos); } catch { /* ignoré */ }
    }
    if (!/^[\d\s]*$/.test(before)) { fill(st); wasOk = null; return; }
    if (d.length < 24) { fill(st, h("span.muted", `${d.length} chiffre(s) sur 24 · banque, ville, compte, clé`)); wasOk = null; return; }
    const ok = ribKeyOk(d);
    if (ok) {
      const t = document.createElement("template");
      t.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="10" stroke-width="2"/><path class="ck" d="m7 12.5 3.5 3.5L17 9" pathLength="1"/></svg>';
      const svg = t.content.firstElementChild;
      fill(st, svg, h("b.rib-ok", "Clé correcte"));
      if (animate && wasOk !== true) {
        anim(svg.querySelector(".ck"), [{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], { duration: 450 });
        anim(svg, [{ transform: "scale(.6)" }, { transform: "scale(1)" }], { duration: 380, easing: SPRING });
      }
    } else {
      fill(st, h("span.rib-ko", "✗ Clé incorrecte : vérifiez les chiffres"));
      if (animate && wasOk !== false) anim(input, [{ transform: "translateX(0)" }, { transform: "translateX(-6px)" }, { transform: "translateX(6px)" },
        { transform: "translateX(-3px)" }, { transform: "translateX(0)" }], { duration: 300 });
    }
    wasOk = ok;
  };
  input.classList.add("rib-input");
  input.setAttribute("inputmode", "numeric");
  input.addEventListener("input", () => check(true));
  check(false);
  return st;
}
