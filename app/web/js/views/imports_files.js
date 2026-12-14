// Onglet Imports : fichiers non attribués (aperçu, sélection, mise en réserve) et réserve des fichiers.
// Séparé de imports.js en 3.8.1 (phase 3 : code assaini, comportement identique).
import { api, h, toast, showError, modal, dateTimeFR, sizeFR, fill, put, teacherPicker } from "../core.js";
import { emptyState } from "../motion.js";
import { openPreview, closePreview, previewRefresh } from "../preview.js";

export const cards = {};          // cartes de l'onglet Imports (renseignées par imports.js)

export function stopReserveTimer() { clearTimeout(resTimer); }

// ------------------------------------------------------------------ fichiers non attribués (3.4 : aperçu, réserve,
// sélection ; la ligne traitée disparaît sans recharger la liste : on reste à la même position)
const tLabel = (t) => `${t.nom} ${t.prenom}${t.departement ? " – " + t.departement : ""}`;

export async function renderUnassigned(card) {
  closePreview();
  const items = await api("/documents/unassigned");
  const rows = new Map();                       // id → { tr, pick, box }
  const title = h("h2");
  const selInfo = h("span.small.muted");
  const setTitle = () => { title.textContent = `Fichiers non attribués (${items.length})`; };
  setTitle();
  fill(card, title);
  if (!items.length) return put(card, emptyState("done", "Tous les fichiers sont rattachés.", "Chaque fichier importé est rattaché à un enseignant ou mis en réserve."));
  const selected = () => [...rows.entries()].filter(([, r]) => r.box.checked && !r.tr.classList.contains("hidden")).map(([id]) => id);
  const updSel = () => { const n = selected().length; selInfo.textContent = n ? `${n} fichier(s) coché(s)` : ""; bulk.disabled = !n; };
  function remove(id) {
    const r = rows.get(id);
    if (r) { r.tr.remove(); rows.delete(id); }
    const at = items.findIndex((x) => x.id === id);
    if (at >= 0) items.splice(at, 1);
    setTitle(); updSel(); previewRefresh();
    if (!items.length) { wrap.remove(); toolbar.remove(); put(card, emptyState("done", "Tous les fichiers sont rattachés.", "Chaque fichier importé est rattaché à un enseignant ou mis en réserve.")); }
  }
  async function attach(it, pick, after) {
    const tid = pick.id();
    if (!tid) return toast("Choisissez un enseignant dans la liste proposée.", "error");
    try {
      await api(`/documents/${it.id}/assign`, { method: "PUT", body: { teacher_id: tid } });
      toast("Fichier rattaché.", "ok");
      remove(it.id); if (after) after();
    } catch (e) { showError(e); }
  }
  async function reserve(ids, motif = "", after) {
    try {
      const r = await api("/reserve", { method: "POST", body: { doc_ids: ids, motif } });
      toast(ids.length > 1 ? `${r.reserved} fichier(s) mis en réserve.` : "Fichier mis en réserve.", "ok");
      if (r.auto) toast(`${r.auto} fichier(s) rattaché(s) aussitôt : n° de CIN reconnu dans le contenu.`, "ok");
      ids.forEach(remove); if (after) after();
      renderReserve(cards.res);
    } catch (e) { showError(e); }
  }
  const suggest = (it, pick) => (it.suggestions || []).length ? h("div.sugg",
    it.suggestions.map((t) => h("button.chip", { type: "button", title: "Nom proche trouvé dans le nom du fichier : cliquez pour le choisir",
      onclick: () => pick.set(t) }, "↳ " + tLabel(t)))) : null;
  function preview(it) {
    const idx = items.indexOf(it);
    openPreview({
      items, index: idx < 0 ? 0 : idx, label: "Aperçu d'un fichier non attribué",
      onShow: (x) => { rows.forEach((r) => r.tr.classList.remove("previewing")); const r = rows.get(x.id); if (r) { r.tr.classList.add("previewing"); r.tr.scrollIntoView({ block: "nearest" }); } },
      onClose: () => rows.forEach((r) => r.tr.classList.remove("previewing")),
      actions: (x) => {
        const pick = teacherPicker({ "aria-label": `Enseignant pour ${x.rel_path}`, id: "pv-pick" });
        return [h("div.pv-attach", pick.el, h("button.primary", { id: "pv-attach", onclick: () => attach(x, pick) }, "Rattacher"),
          h("button", { id: "pv-reserve", title: "Enseignant absent de l'extrait SI : le fichier est gardé et surveillé aux prochains imports",
            onclick: () => reserve([x.id], "") }, "Mettre en réserve")), suggest(x, pick)];
      },
    });
  }
  const tbody = h("tbody", items.map((it) => {
    const pick = teacherPicker({ "aria-label": `Enseignant pour ${it.rel_path}` });
    const box = h("input", { type: "checkbox", "aria-label": `Choisir ${it.rel_path}`, onchange: updSel });
    const tr = h("tr", { "data-p": it.rel_path.toLowerCase(), "data-id": it.id },
      h("td", box),
      h("td", h("button.linklike", { onclick: () => preview(it), title: "Afficher le fichier" }, it.rel_path), suggest(it, pick)),
      h("td.small.muted", sizeFR(it.size)),
      h("td", pick.el),
      h("td.nowrap", h("button", { onclick: () => preview(it), title: "Afficher le fichier pour trancher" }, "Aperçu"), " ",
        h("button", { onclick: () => attach(it, pick) }, "Rattacher"), " ",
        h("button", { onclick: () => reserve([it.id]), title: "Enseignant absent de l'extrait SI : le fichier est gardé et surveillé aux prochains imports" }, "Réserve")));
    rows.set(it.id, { tr, pick, box });
    return tr;
  }));
  const q = h("input", { type: "search", placeholder: "Filtrer les fichiers…", oninput: () => {
    const v = q.value.toLowerCase();
    rows.forEach((r) => r.tr.classList.toggle("hidden", !r.tr.dataset.p.includes(v)));
    updSel();
  } });
  const all = h("input", { type: "checkbox", "aria-label": "Cocher tous les fichiers affichés", onchange: () => {
    rows.forEach((r) => { if (!r.tr.classList.contains("hidden")) r.box.checked = all.checked; }); updSel();
  } });
  const bulk = h("button", { disabled: true, onclick: async () => {
    const ids = selected();
    const motif = h("input", { type: "text", id: "reserve-motif", maxlength: 300, placeholder: "ex. : absents de l'extrait SI de novembre" });
    const ok = await modal("Mettre en réserve", h("div", h("p", `${ids.length} fichier(s) quitteront la liste des fichiers non attribués. `,
      "Ils seront lus en arrière-plan, puis comparés aux enseignants à chaque import de l'extrait SI : rattachés automatiquement si la ",
      "correspondance est certaine, proposés sinon."), h("label.field", { for: "reserve-motif" }, "Motif (facultatif)", motif)),
    [{ label: "Annuler", value: false }, { label: "Mettre en réserve", value: true, primary: true }]);
    if (ok) { await reserve(ids, motif.value); all.checked = false; }
  } }, "Mettre en réserve la sélection…");
  const hist = await api("/si-imports");
  const noSi = !hist.some((r) => r.state === "validé");
  const toolbar = h("div.row.un-toolbar", q, bulk, selInfo);
  const wrap = h("div.scroll.un-scroll", { style: "margin-top:.5rem" }, h("table.simple",
    h("thead", h("tr", h("th", all), h("th", "Fichier"), h("th", "Taille"), h("th", "Enseignant"), h("th", ""))), tbody));
  put(card, noSi ? h("div.notice.warn", "Aucun extrait SI n'est encore importé : ces fichiers seront rattachés automatiquement ",
    "quand vous validerez l'extrait (étape 1).") :
    h("p", "Ces fichiers ne contiennent pas « nom ET prénom » d'un enseignant actif. « Aperçu » pour trancher, puis rattachez-les ",
      "à la main, ou mettez en ", h("b", "réserve"), " ceux dont l'enseignant n'existe pas dans l'extrait SI."),
  toolbar, wrap);
}

// ------------------------------------------------------------------ réserve (3.4, D-090)
let resTimer;
export async function renderReserve(card) {
  clearTimeout(resTimer);
  let data;
  try { data = await api("/reserve"); } catch (e) { return showError(e); }
  const items = data.rows.slice().sort((a, b) => (b.proposals.length > 0) - (a.proposals.length > 0));
  const rows = new Map();
  const title = h("h2");
  const setTitle = () => { title.textContent = `Réserve (${items.length})`; };
  setTitle();
  const status = h("p.small.res-status");
  const showStatus = (d) => {
    fill(status, d.total ? `Contenu lu par l'OCR : ${d.read} / ${d.total} fichier(s)` + (d.to_read ? " — lecture en arrière-plan, quand aucun traitement OCR n'est en cours." : ".") : "",
      d.proposals ? h("b", ` ${d.proposals} correspondance(s) possible(s) à vérifier.`) : null);
  };
  showStatus(data);
  fill(card, title, h("p", "Fichiers dont l'enseignant n'existe pas (encore) dans l'extrait SI. Ils sont lus une fois par l'OCR, puis comparés aux ",
    "enseignants à chaque import SI et après chaque lecture : ", h("b", "rattachés automatiquement"), " si la correspondance est certaine ",
    "(nom ET prénom dans le nom du fichier, ou n° de CIN de l'extrait trouvé dans le contenu), ", h("b", "proposés"), " sinon (nom proche, nom et prénom trouvés dans le contenu)."),
  h("div.row", status, h("span.spacer"),
    h("button", { onclick: async () => {
      try { const r = await api("/reserve/scan", { method: "POST" }); toast(`Recherche terminée : ${r.auto} fichier(s) rattaché(s), ${r.proposals} nouvelle(s) proposition(s).`, "ok"); renderReserve(card); renderUnassigned(cards.un); }
      catch (e) { showError(e); }
    } }, "Rechercher les correspondances maintenant"),
    h("button", { onclick: () => renderReserve(card) }, "Actualiser")));
  if (data.recent.length) {
    put(card, h("details.res-recent", h("summary", `Rattachés depuis la réserve (${data.recent.length}${data.recent.length >= 50 ? " derniers" : ""})`),
      h("table.simple", h("thead", h("tr", h("th", "Date"), h("th", "Fichier"), h("th", "Enseignant"), h("th", "Raison"))),
        h("tbody", data.recent.map((r) => h("tr", h("td.nowrap", dateTimeFR(r.decided_at)), h("td", r.rel_path), h("td", `${r.nom} ${r.prenom}`), h("td.small", r.reason)))))));
  }
  if (!items.length) {
    put(card, h("p.muted", "La réserve est vide. Depuis « Fichiers non attribués », bouton « Réserve » pour y placer un fichier."));
  } else {
    const selected = () => [...rows.entries()].filter(([, r]) => r.box.checked && !r.tr.classList.contains("hidden")).map(([id]) => id);
    function remove(id) {
      const r = rows.get(id);
      if (r) { r.tr.remove(); rows.delete(id); }
      const at = items.findIndex((x) => x.id === id);
      if (at >= 0) items.splice(at, 1);
      setTitle(); previewRefresh();
    }
    async function release(ids, after) {
      try {
        await api("/reserve/release", { method: "POST", body: { doc_ids: ids } });
        toast(ids.length > 1 ? `${ids.length} fichier(s) remis dans les fichiers non attribués.` : "Fichier remis dans les fichiers non attribués.", "ok");
        ids.forEach(remove); if (after) after();
        renderUnassigned(cards.un);
      } catch (e) { showError(e); }
    }
    async function decide(it, p, accept, after) {
      try {
        await api(`/reserve/matches/${p.id}`, { method: "POST", body: { accept } });
        if (accept) { toast(`Fichier rattaché à ${p.nom} ${p.prenom}.`, "ok"); remove(it.id); if (after) after(); }
        else { toast("Proposition rejetée : elle ne sera plus proposée.", "ok"); it.proposals = it.proposals.filter((x) => x.id !== p.id); redrawProps(it); }
      } catch (e) { showError(e); }
    }
    async function attach(it, pick, after) {
      const tid = pick.id();
      if (!tid) return toast("Choisissez un enseignant dans la liste proposée.", "error");
      try { await api(`/documents/${it.id}/assign`, { method: "PUT", body: { teacher_id: tid } }); toast("Fichier rattaché.", "ok"); remove(it.id); if (after) after(); }
      catch (e) { showError(e); }
    }
    const propsBox = (it, after) => it.proposals.length ? h("div.proposals", it.proposals.map((p) => h("div.proposal",
      h("span", "Correspondance possible : ", h("b", tLabel(p)), h("span.small.muted", ` (${p.reason})`)),
      h("button.small.primary", { onclick: () => decide(it, p, true, after) }, "Confirmer"),
      h("button.small", { onclick: () => decide(it, p, false) }, "Rejeter")))) : null;
    function redrawProps(it) {
      const r = rows.get(it.id);
      if (r) fill(r.props, propsBox(it));
      previewRefresh();
    }
    const READ = { "lu": "lu", "à lire": "à lire", "illisible": "illisible" };
    function preview(it) {
      const idx = items.indexOf(it);
      openPreview({
        items, index: idx < 0 ? 0 : idx, label: "Aperçu d'un fichier en réserve",
        onShow: (x) => { rows.forEach((r) => r.tr.classList.remove("previewing")); const r = rows.get(x.id); if (r) { r.tr.classList.add("previewing"); r.tr.scrollIntoView({ block: "nearest" }); } },
        onClose: () => rows.forEach((r) => r.tr.classList.remove("previewing")),
        actions: (x) => {
          const pick = teacherPicker({ "aria-label": `Enseignant pour ${x.rel_path}` });
          return [propsBox(x), h("div.pv-attach", pick.el, h("button.primary", { onclick: () => attach(x, pick) }, "Rattacher"),
            h("button", { onclick: () => release([x.id]) }, "Remettre à traiter")),
          x.motif ? h("p.small.muted", `Motif : ${x.motif}`) : null];
        },
      });
    }
    const tbody = h("tbody", items.map((it) => {
      const box = h("input", { type: "checkbox", "aria-label": `Choisir ${it.rel_path}` });
      const props = h("div", propsBox(it));
      const tr = h("tr", { "data-p": it.rel_path.toLowerCase(), "data-id": it.id },
        h("td", box),
        h("td", h("button.linklike", { onclick: () => preview(it), title: "Afficher le fichier" }, it.rel_path), props),
        h("td.small", it.motif || ""),
        h("td.small.nowrap", dateTimeFR(it.reserved_at)),
        h("td.small", { title: it.error || "" }, READ[it.read] || it.read),
        h("td.nowrap", h("button", { onclick: () => preview(it) }, "Aperçu"), " ",
          h("button", { onclick: () => release([it.id]) }, "Remettre à traiter")));
      rows.set(it.id, { tr, box, props });
      return tr;
    }));
    const q = h("input", { type: "search", placeholder: "Filtrer la réserve…", oninput: () => {
      const v = q.value.toLowerCase();
      rows.forEach((r) => r.tr.classList.toggle("hidden", !r.tr.dataset.p.includes(v)));
    } });
    const all = h("input", { type: "checkbox", "aria-label": "Cocher tous les fichiers affichés", onchange: () => {
      rows.forEach((r) => { if (!r.tr.classList.contains("hidden")) r.box.checked = all.checked; });
    } });
    put(card, h("div.row.un-toolbar", q, h("button", { onclick: () => { const ids = selected(); if (!ids.length) return toast("Cochez d'abord des fichiers.", "error"); release(ids); all.checked = false; } }, "Remettre à traiter la sélection")),
      h("div.scroll.un-scroll", { style: "margin-top:.5rem" }, h("table.simple",
        h("thead", h("tr", h("th", all), h("th", "Fichier"), h("th", "Motif"), h("th", "En réserve depuis"), h("th", "Contenu"), h("th", ""))), tbody)));
  }
  // avancement de la lecture de fond : seul le texte d'état est mis à jour (la liste ne bouge pas)
  if (data.to_read) {
    const tick = async () => {
      if (!document.body.contains(card)) return;
      try { const d = await api("/reserve"); showStatus(d); if (d.to_read) resTimer = setTimeout(tick, 15000); } catch { /* réessai plus tard */ }
    };
    resTimer = setTimeout(tick, 15000);
  }
}
