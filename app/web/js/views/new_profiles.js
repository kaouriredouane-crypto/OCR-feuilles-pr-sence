// Onglet Imports : profils à créer (3.31, D-144). Fichiers au nom de personnes sans profil, regroupés par personne.
import { api, h, fill, toast, showError, modal, confirmBox, sizeFR, download } from "../core.js";
import { openPreview, closePreview } from "../preview.js";
import { profileForm, confirmHomonyms } from "./profile_form.js";
import { cards, renderUnassigned, renderReserve } from "./imports_files.js";
import { renderImportReport } from "./import_report.js";

const SHOWN = 4;                                          // fichiers visibles par personne, les autres repliés

export async function renderNewProfiles(card) {
  let data;
  try { data = await api("/new-profiles"); } catch (e) { return showError(e); }
  card.hidden = !data.groups.length;
  if (card.hidden) return fill(card);
  const rows = new Map();                                 // clé → { tr, box, nom, prenom, g }
  const info = h("span.small.muted", { role: "status" });
  const checked = () => [...rows.values()].filter((r) => r.box.checked && !r.tr.classList.contains("hidden"));
  const upd = () => {
    const n = checked().length;
    info.textContent = n ? `${n} profil(s) coché(s)` : "";
    bulk.disabled = !n;
    xls.textContent = n ? `Exporter les ${n} coché(s) (Excel)` : "Exporter la liste (Excel)";
  };
  const values = (r) => ({ nom: r.nom.value, prenom: r.prenom.value, doc_ids: r.g.files.map((x) => x.id) });

  function refresh() {
    closePreview();
    renderNewProfiles(card); renderUnassigned(cards.un); renderReserve(cards.res); renderImportReport(cards.rep);
  }
  async function done(ids) {
    toast(ids.length > 1 ? `${ids.length} profils créés, fichiers rattachés.` : "Profil créé, fichiers rattachés.", "ok");
    refresh();
    if (await confirmBox("Lire les pièces maintenant ?", `Les fichiers de ${ids.length} nouveau(x) profil(s) peuvent être lus par l'OCR.`, "Lancer la lecture")) {
      try {
        await api("/jobs", { method: "POST", body: { scope: "sélection", teacher_ids: ids } });
        toast("Lecture lancée : voir l'onglet OCR.", "ok");
      } catch (e) { showError(e); }
    }
  }
  async function createOne(r) {
    let cin = "";
    try { cin = (await api("/new-profiles/read-info", { method: "POST", body: { doc_ids: r.g.files.map((x) => x.id) } })).cin; }
    catch { /* pièces pas encore lues */ }
    let ids = null;
    const ok = await profileForm("Créer le profil", { ...values(r), cin }, async (body, confirmed) => {
      const res = await api("/new-profiles", { method: "POST", body: { items: [{ ...body, doc_ids: r.g.files.map((x) => x.id) }], confirm: confirmed } });
      if (res.homonyms.length) return res.homonyms[0].existing;
      ids = res.ids;
      return null;
    }, h("p.small", `${r.g.files.length} fichier(s) seront rattachés à ce profil.`, cin ? " N° de CIN lu dans les pièces : à vérifier." : ""));
    if (ok) done(ids);
  }
  async function createChecked() {
    const list = checked();
    if (list.some((r) => !r.nom.value.trim() || !r.prenom.value.trim())) return toast("Le nom et le prénom sont obligatoires pour chaque profil coché.", "error");
    const ok = await modal(`Créer ${list.length} profil(s)`, h("div",
      h("p", "Avec le nom et le prénom seulement. Les autres informations pourront venir de l'extrait SI."),
      h("ul.np-names", list.map((r) => h("li", h("b", r.nom.value.toUpperCase()), " ", r.prenom.value)))),
    [{ label: "Annuler" }, { label: "Créer les profils", value: true, primary: true }]);
    if (!ok) return;
    try {
      const items = list.map(values);
      let res = await api("/new-profiles", { method: "POST", body: { items } });
      if (res.homonyms.length) {
        if (!await confirmHomonyms(res.homonyms.flatMap((x) => x.existing))) return;
        res = await api("/new-profiles", { method: "POST", body: { items, confirm: true } });
      }
      done(res.ids);
    } catch (e) { showError(e); }
  }
  async function attach(r, t) {
    if (!await confirmBox("Rattacher les fichiers", `Rattacher ${r.g.files.length} fichier(s) à ${t.nom} ${t.prenom}, sans créer de profil ?`, "Rattacher")) return;
    try {
      for (const x of r.g.files) await api(`/documents/${x.id}/assign`, { method: "PUT", body: { teacher_id: t.id } });
      toast("Fichier(s) rattaché(s).", "ok");
      refresh();
    } catch (e) { showError(e); }
  }
  const row = (g) => {
    const name = `${g.nom} ${g.prenom}`;
    const r = { g };
    r.box = h("input", { type: "checkbox", "aria-label": `Choisir ${name}`, onchange: upd });
    r.nom = h("input", { value: g.nom, maxlength: 120, "aria-label": `Nom (${name})` });
    r.prenom = h("input", { value: g.prenom, maxlength: 120, "aria-label": `Prénom (${name})` });
    const swap = h("button.small", { title: "Inverser le nom et le prénom", "aria-label": `Inverser le nom et le prénom (${name})`,
      onclick: () => { const n = r.nom.value; r.nom.value = r.prenom.value.toUpperCase(); r.prenom.value = n; } }, "⇄");
    const show = (i) => openPreview({ items: g.files, index: i, label: `Fichiers de ${name}`, actions: () => [] });
    const lines = g.files.map((x, i) => h("li", h("button.linklike", { onclick: () => show(i), title: "Afficher le fichier" }, x.rel_path),
      h("span.small.muted", ` ${sizeFR(x.size)}`)));
    const known = [...g.existing.filter((t) => ["actif", "sorti"].includes(t.status)), ...g.near];
    r.tr = h("tr", { "data-p": (name + " " + g.files.map((x) => x.rel_path).join(" ")).toLowerCase() },
      h("td", r.box), h("td", h("div.np-name", r.nom, swap, r.prenom)),
      h("td", h("ul.ir-pieces", lines.slice(0, SHOWN)), lines.length > SHOWN ? h("details", h("summary", `${lines.length - SHOWN} autre(s) fichier(s)`),
        h("ul.ir-pieces", lines.slice(SHOWN))) : null),
      h("td.small", g.remarks.map((x) => h("div", x)),
        known.map((t) => h("button.chip", { onclick: () => attach(r, t), title: "Rattacher ces fichiers à cet enseignant, sans créer de profil" }, `↳ C'est ${t.nom} ${t.prenom}`))),
      h("td.nowrap", h("button", { onclick: () => createOne(r) }, "Créer…")));
    rows.set(g.key, r);
    return r.tr;
  };
  const tbody = h("tbody", data.groups.map(row));
  const q = h("input", { type: "search", placeholder: "Filtrer les profils…", "aria-label": "Filtrer les profils à créer", oninput: () => {
    rows.forEach((r) => r.tr.classList.toggle("hidden", !r.tr.dataset.p.includes(q.value.toLowerCase()))); upd();
  } });
  const all = h("input", { type: "checkbox", "aria-label": "Cocher tous les profils affichés", onchange: () => {
    rows.forEach((r) => { if (!r.tr.classList.contains("hidden")) r.box.checked = all.checked; }); upd();
  } });
  const bulk = h("button.primary#np-bulk", { disabled: true, onclick: createChecked }, "Créer les profils cochés…");
  const xls = h("button#np-excel", { onclick: async () => {
    const keys = checked().map((r) => r.g.key);
    try { toast(`Fichier « ${await download("/new-profiles/excel", { keys: keys.length ? keys : null })} » téléchargé.`, "ok"); }
    catch (e) { showError(e); }
  } }, "Exporter la liste (Excel)");
  fill(card, h("h2", `Profils à créer (${data.groups.length})`),
    h("p", "Ces fichiers portent le nom de personnes qui n'ont pas de profil. Vérifiez le nom et le prénom, puis créez le profil : ",
      "ses fichiers lui sont rattachés. « Créer… » permet d'ajouter la CIN, le département, le grade… (facultatifs)."),
    data.unnamed ? h("p.small.muted", `${data.unnamed} autre(s) fichier(s) sans nom reconnaissable : voir « Fichiers non attribués » ou « Réserve ».`) : null,
    h("div.row.un-toolbar", q, bulk, xls, info),
    h("div.scroll.un-scroll", { style: "margin-top:.5rem" }, h("table.simple.np-table",
      h("thead", h("tr", h("th", all), h("th", "Nom et prénom"), h("th", "Fichiers"), h("th", "Remarques"), h("th", ""))), tbody)));
}
