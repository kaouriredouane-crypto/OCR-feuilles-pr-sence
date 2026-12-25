// Garder sa place dans les listes (3.34.4, D-152). Après une action, les listes sont redessinées : sans précaution, elles
// remontent en haut. On note la première ligne visible et on la remet au même endroit, quelle que soit la liste.
// La ligne est reconnue par son contenu : si elle a disparu (traitée, supprimée), c'est la suivante qui sert de repère ;
// si la liste n'a plus rien à voir (autre filtre), elle reste en haut.
const scrolled = new Set();                                  // zones que l'utilisateur a fait défiler
let lastMove = 0;                                            // dernier geste de défilement : on ne lui résiste jamais
document.addEventListener("scroll", (e) => { if (e.target.nodeType === 1 && e.target.scrollTop > 0) scrolled.add(e.target); }, true);
for (const ev of ["wheel", "touchmove", "pointerdown"]) window.addEventListener(ev, () => { lastMove = performance.now(); }, { capture: true, passive: true });
window.addEventListener("keydown", (e) => {
  if (["PageDown", "PageUp", "Home", "End", "ArrowDown", "ArrowUp", " "].includes(e.key)) lastMove = performance.now();
}, true);

const ROWS = "tbody tr, li, .extract-row";
const squash = (s) => (s || "").replace(/\s+/g, " ").trim().slice(0, 90);
function keyOf(row) {
  const d = row.dataset;
  if (d.id || d.op || d.key) return `#${d.id || d.op || d.key}`;
  const link = row.querySelector("a[href*='id=']");
  if (link) return link.getAttribute("href") + squash(link.textContent);
  for (const c of row.children) { const t = squash(c.textContent); if (t) return t; }
  return squash(row.textContent);
}

function snapScroller(root, s) {
  const same = [...root.querySelectorAll("*")].filter((x) => x.className === s.className);
  const top = s.getBoundingClientRect().top, rows = [...s.querySelectorAll(ROWS)], head = s.querySelector("thead");
  const limit = top + (head ? head.offsetHeight : 0);        // l'en-tête reste collé en haut
  const first = rows.findIndex((r) => r.getBoundingClientRect().bottom > limit + 4);
  return { cls: s.className, self: s === root, at: same.indexOf(s), top: s.scrollTop, left: s.scrollLeft, total: rows.length,
    marks: first < 0 ? [] : rows.slice(first, first + 40).map((r, i) => ({ key: keyOf(r), i: first + i, dy: r.getBoundingClientRect().top - top })) };
}

function applyScroller(root, m) {
  const all = m.self ? [root] : [...root.querySelectorAll("*")].filter((x) => x.className === m.cls);
  const order = all.map((s, i) => [Math.abs(i - m.at), s]).sort((a, b) => a[0] - b[0]).map((x) => x[1]);
  for (const s of order) {
    if (s.scrollTop > 0) { if (s === order[0]) return true; continue; }          // déjà placée (ou déplacée par l'utilisateur)
    const by = new Map();
    [...s.querySelectorAll(ROWS)].forEach((r, i) => { const k = keyOf(r); if (!by.has(k)) by.set(k, []); by.get(k).push([i, r]); });
    for (const x of m.marks) {
      const found = by.get(x.key);
      if (!found) continue;
      const r = found.reduce((a, b) => (Math.abs(b[0] - x.i) < Math.abs(a[0] - x.i) ? b : a))[1];
      s.scrollTop += r.getBoundingClientRect().top - s.getBoundingClientRect().top - x.dy;
      s.scrollLeft = m.left;
      return true;
    }
  }
  const s = order[0];
  if (s && Math.abs(s.querySelectorAll(ROWS).length - m.total) <= 1 && s.scrollHeight > s.clientHeight) { s.scrollTop = m.top; s.scrollLeft = m.left; return true; }
  return false;
}

const inputKey = (x) => x.id || x.placeholder || x.getAttribute("aria-label") || "";
/** État à retrouver : défilement de la page, des listes de root, et texte de leurs champs de recherche. */
export function snapshot(root) {
  const lists = [];
  for (const s of scrolled) {
    if (!s.isConnected) scrolled.delete(s);
    else if (root.contains(s) && s.scrollTop > 0 && !s.closest(".tabulator")) lists.push(snapScroller(root, s));
  }
  const search = [...root.querySelectorAll("input[type=search]")].filter((x) => x.value && inputKey(x)).map((x) => [inputKey(x), x.value]);
  return { y: window.scrollY, lists, search };
}

function restoreSearch(root, snap) {
  snap.search = snap.search.filter(([k, v]) => {
    const el = [...root.querySelectorAll("input[type=search]")].find((x) => inputKey(x) === k);
    if (!el) return true;
    if (!el.value) { el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); }
    return false;
  });
}

const jobs = new Map();                                      // zone redessinée → travail en cours
/** À appeler juste avant de vider root : sa hauteur est tenue et sa place retrouvée dès que le contenu revient. */
export function keepPlace(root) {
  if (!root || !root.isConnected) return;
  const old = jobs.get(root);                                // redessinée en deux temps : le premier relevé est le bon
  if (old && !old.done) return;
  const snap = snapshot(root), h = root.offsetHeight;
  if (!snap.lists.length && !snap.search.length && snap.y < 1) return;
  const job = { snap, h, t0: performance.now(), done: false, held: snap.y > 0 && h > 200, min: root.style.minHeight, clamped: null };
  if (job.held) root.style.minHeight = h + "px";             // la page ne se replie pas pendant le chargement
  jobs.set(root, job);
  const finish = () => { job.done = true; if (jobs.get(root) === job) jobs.delete(root); };
  const release = () => {
    job.held = false;
    root.style.minHeight = job.min;
    if (window.scrollY < snap.y - 1 && lastMove < job.t0) job.clamped = window.scrollY;
  };
  const step = () => {
    if (!root.isConnected) return finish();
    const t = performance.now() - job.t0;
    if (snap.search.length) restoreSearch(root, snap);
    snap.lists = snap.lists.filter((m) => !applyScroller(root, m));
    if (job.held) {
      const last = root.lastElementChild;
      const full = last ? last.getBoundingClientRect().bottom - root.getBoundingClientRect().top : 0;
      const before = window.scrollY;
      if (!last || full >= 0.6 * h || t > 1500) { release(); if (Math.abs(before - snap.y) > 1) job.clamped = null; }
    }
    if (job.clamped !== null) {                              // contenu arrivé après coup : on revient où on était
      if (lastMove > job.t0 || Math.abs(window.scrollY - job.clamped) > 1) job.clamped = null;
      else { window.scrollTo(0, snap.y); if (window.scrollY >= snap.y - 1) job.clamped = null; else job.clamped = window.scrollY; }
    }
    if ((!snap.lists.length && !job.held && job.clamped === null) || t > 12000) { if (job.held) release(); return finish(); }
    t < 600 ? requestAnimationFrame(step) : setTimeout(step, 80);
  };
  queueMicrotask(step);                                      // avant l'affichage : aucun saut visible si tout est déjà là
}

/** Retour sur un écran déjà vu (liste → fiche → liste) : même page, mêmes lignes, même recherche. */
export function restorePlace(root, snap) {
  const t0 = performance.now(), s = { y: snap.y, lists: [...snap.lists], search: [...snap.search] };
  let y = s.y;
  const step = () => {
    if (!root.isConnected || performance.now() - t0 > 8000) return;
    if (s.search.length) restoreSearch(root, s);
    s.lists = s.lists.filter((m) => !applyScroller(root, m));
    if (y > 0) {
      if (lastMove > t0) y = 0;
      else { window.scrollTo(0, y); if (window.scrollY >= y - 1) y = 0; }
    }
    if (s.lists.length || y > 0 || s.search.length) setTimeout(step, 60);
  };
  step();
}
