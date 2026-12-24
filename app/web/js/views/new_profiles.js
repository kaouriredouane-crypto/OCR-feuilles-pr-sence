// Onglet Imports : profils à créer (3.31, D-144). Fichiers au nom de personnes sans profil, regroupés par personne.
import { api, h, fill, toast, showError, modal, confirmBox, sizeFR, download, teacherPicker } from "../core.js";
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
    link.disabled = !checked().some((r) => known(r.g).length);
    xls.textContent = n ? `Exporter les ${n} coché(s) (Excel)` : "Exporter la liste (Excel)";
  };
  const values = (r) => ({ nom: r.nom.value, prenom: r.prenom.value, doc_ids: r.g.files.map((x) => x.id) });

  function refresh() {
    closePreview();
    renderNewProfiles(card); renderUnassigned(cards.un); renderReserve(cards.res); renderImportReport(cards.rep);
  }
  const created = (n) => toast(n > 1 ? `${n} profils créés, fichiers rattachés.` : "Profil créé, fichiers rattachés.", "ok");
  async function done(all) {
    const ids = [...new Set(all)];
    refresh();
    if (await confirmBox("Lire les pièces maintenant ?", `Les fichiers de ${ids.length} profil(s) peuvent être lus par l'OCR.`, "Lancer la lecture")) {
      try {
        await api("/jobs", { method: "POST", body: { scope: "sélection", teacher_ids: ids } });
        toast("Lecture lancée : voir l'onglet OCR.", "ok");
      } catch (e) { showError(e); }
    }
  }
  // 3.33 (D-146) : décider depuis l'aperçu, personne après personne ; les listes sont refaites à la fermeture
  let session = null;                                     // { items, cur, touched, dirty } pendant l'aperçu
  const filesOf = (r) => r.g.files.filter((x) => !x.same_as);
  function decided(r, ids = [], also = []) {
    if (!session) return ids.length ? done(ids) : refresh();
    session.dirty = true;
    session.touched.push(...ids);
    const at = session.items.findIndex((x) => x.r === r), out = [r, ...also];
    out.forEach((x) => { x.tr.remove(); rows.delete(x.g.key); });
    setTitle(); upd();
    session.items.splice(0, session.items.length, ...session.items.filter((x) => !out.includes(x.r)));
    if (!session.items.length) return closePreview();
    const next = session.items[Math.min(at, session.items.length - 1)];
    session.cur.show(session.items.findIndex((x) => x.r === next.r));
  }
  function closed() {
    const s = session;
    session = null;
    rows.forEach((r) => r.tr.classList.remove("previewing"));
    if (!s.dirty || !location.hash.startsWith("#/imports")) return;
    if (s.touched.length) done(s.touched); else refresh();
  }
  function look(r0, i = 0) {
    const items = [...rows.values()].filter((r) => r === r0 || !r.tr.classList.contains("hidden"))
      .flatMap((r) => filesOf(r).map((x) => ({ ...x, r })));
    closePreview();
    session = { items, touched: [], dirty: false };
    const people = () => [...new Set(session.items.map((x) => x.r))];
    session.cur = openPreview({
      items, index: items.findIndex((x) => x.r === r0) + i, label: "Aperçu pour décider de la création du profil",
      counterOf: (x) => { const f = filesOf(x.r), p = [...new Set(items.map((y) => y.r))];
        return `Personne ${p.indexOf(x.r) + 1} / ${p.length} · fichier ${f.findIndex((y) => y.id === x.id) + 1} / ${f.length}`; },
      onShow: (x) => { rows.forEach((r) => r.tr.classList.toggle("previewing", r === x.r)); x.r.tr.scrollIntoView({ block: "nearest" }); },
      onClose: closed,
      actions: (x) => decision(x, (n) => { const p = people(), k = p.indexOf(x.r) + n;
        if (k >= 0 && k < p.length) session.cur.show(session.items.findIndex((y) => y.r === p[k])); }),
    });
  }
  function decision(x, jump) {
    const r = x.r, g = r.g, f = filesOf(r);
    const copy = (src, label) => h("input", { value: src.value, maxlength: 120, "aria-label": label, oninput: (e) => { src.value = e.target.value; } });
    const nom = copy(r.nom, "Nom"), prenom = copy(r.prenom, "Prénom");
    const swap = h("button.small", { title: "Inverser le nom et le prénom", "aria-label": "Inverser le nom et le prénom",
      onclick: () => { r.swap(); nom.value = r.nom.value; prenom.value = r.prenom.value; } }, "⇄");
    const read = h("p.small.muted.np-read", { role: "status" });
    const show = (d) => { read.textContent = d.read ? `Lu dans ses pièces : ${d.types.join(", ") || "type non reconnu"}${d.cin ? ` · CIN ${d.cin}` : ""}` : "Pièces pas encore lues par l'OCR."; };
    if (r.info) show(r.info);
    else api("/new-profiles/read-info", { method: "POST", body: { doc_ids: g.files.map((y) => y.id) } }).then((d) => { r.info = d; show(d); }).catch(() => {});
    const pick = teacherPicker({ "aria-label": `Enseignant existant pour ${g.nom} ${g.prenom}`, placeholder: "Ou un enseignant existant…" });
    const toPick = async () => {
      const id = pick.id();
      if (!id) return toast("Choisissez un enseignant dans la liste proposée.", "error");
      await attach(r, { id, nom: pick.el.querySelector("input").value, prenom: "" });
    };
    return [
      f.length > 1 ? h("div.pages-bar", { role: "group", "aria-label": "Fichiers de cette personne" }, f.map((y, i) => h("button.page-btn" + (y.id === x.id ? ".active" : ""),
        { title: y.rel_path, onclick: () => session.cur.show(session.items.findIndex((z) => z.id === y.id)) }, `Fichier ${i + 1}`))) : null,
      h("div.np-name", nom, swap, prenom), read,
      g.remarks.length ? h("ul.small.np-remarks", g.remarks.map((t) => h("li", t))) : null,
      h("div.row.wrap", h("button.primary", { id: "np-pv-create", onclick: () => createOne(r) }, "Créer le profil…"),
        known(g).map((t) => attachBtn(r, t)),
        g.files.every((y) => y.reserve) ? null : h("button", { onclick: () => toReserve(r), title: "Décider plus tard : ses fichiers quittent les fichiers non attribués" }, "Mettre en réserve")),
      h("div.pv-attach", pick.el, h("button", { onclick: toPick }, "Rattacher")),
      h("div.row", h("button", { onclick: () => jump(-1) }, "◀ Personne précédente"), h("button", { id: "np-pv-next", onclick: () => jump(1) }, "Passer à la personne suivante ▶")),
    ];
  }
  async function toReserve(r) {
    try {
      await api("/reserve", { method: "POST", body: { doc_ids: r.g.files.map((x) => x.id), motif: "" } });
      toast("Fichiers mis en réserve.", "ok");
      decided(r);
    } catch (e) { showError(e); }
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
    if (ok) { created(1); decided(r, ids); }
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
      created(res.ids.length);
      done(res.ids);
    } catch (e) { showError(e); }
  }
  async function attach(r, t) {
    // autres lignes où le même enseignant est reconnu (nom écrit autrement) : à cocher pour tout rattacher d'un coup
    const others = [...rows.values()].filter((x) => x !== r && known(x.g).some((k) => k.id === t.id))
      .map((x) => ({ x, box: h("input", { type: "checkbox", value: x.g.key }) }));
    if (!await modal("Rattacher au profil existant", h("div",
      h("p", `${r.g.files.length} fichier(s) de « ${r.g.nom} ${r.g.prenom} » seront rattachés à `, h("b", `${t.nom} ${t.prenom}`), ", sans créer de profil."),
      others.length ? [h("p", "Ces lignes ressemblent aussi à cet enseignant. Cochez celles à rattacher en même temps :"),
        others.map(({ x, box }) => h("label.extract-row", box, ` ${x.g.nom} ${x.g.prenom} (${x.g.files.length} fichier(s))`))] : null,
      h("p.small.muted", "Annulable depuis le Journal des opérations.")),
    [{ label: "Annuler" }, { label: "Rattacher", value: true, primary: true }])) return;
    const also = others.filter((o) => o.box.checked).map((o) => o.x);
    if (await sendAttach([r, ...also].map((x) => [x, t]))) decided(r, [t.id], also);
  }
  async function sendAttach(pairs) {
    try {
      const res = await api("/new-profiles/attach", { method: "POST", body: { items: pairs.map(([x, t]) => ({ teacher_id: t.id, doc_ids: x.g.files.map((f) => f.id) })) } });
      toast(`${res.files} fichier(s) rattaché(s) à ${res.ids.length > 1 ? `${res.ids.length} profils existants` : "ce profil existant"}.`, "ok");
      return res.ids;
    } catch (e) { showError(e); return null; }
  }
  const attachBtn = (r, t) => h("button.small.np-to", { onclick: () => attach(r, t), title: "Rattacher ses fichiers à ce profil existant, sans créer de profil" },
    "Rattacher à ", h("b", `${t.nom} ${t.prenom}`));
  // lignes cochées → profil existant reconnu ; une ligne avec plusieurs enseignants possibles se tranche une à une
  async function attachChecked() {
    const list = checked(), one = list.filter((r) => known(r.g).length === 1), rest = list.length - one.length;
    if (!one.length) return toast("Plusieurs enseignants sont possibles pour ces lignes : choisissez avec le bouton « Rattacher à… » de chacune.", "error");
    const picks = one.map((r) => ({ r, t: known(r.g)[0], box: h("input", { type: "checkbox", checked: true }) }));
    if (!await modal("Rattacher aux profils reconnus", h("div",
      h("p", "Vérifiez chaque ligne et décochez celles qui ne vont pas. Aucun profil n'est créé."),
      h("div.np-names", picks.map(({ r, t, box }) => h("label.extract-row", box, ` ${r.g.nom} ${r.g.prenom} (${r.g.files.length} fichier(s)) → `, h("b", `${t.nom} ${t.prenom}`)))),
      rest ? h("p.small.muted", `${rest} ligne(s) cochée(s) laissée(s) de côté : aucun enseignant reconnu, ou plusieurs possibles.`) : null),
    [{ label: "Annuler" }, { label: "Rattacher", value: true, primary: true }])) return;
    const go = picks.filter((p) => p.box.checked);
    if (!go.length) return;
    const ids = await sendAttach(go.map((p) => [p.r, p.t]));
    if (ids) done(ids);
  }
  const known = (g) => [...g.existing.filter((t) => ["actif", "sorti"].includes(t.status)), ...g.near];
  const row = (g) => {
    const name = `${g.nom} ${g.prenom}`;
    const r = { g };
    r.box = h("input", { type: "checkbox", "aria-label": `Choisir ${name}`, onchange: upd });
    r.nom = h("input", { value: g.nom, maxlength: 120, "aria-label": `Nom (${name})` });
    r.prenom = h("input", { value: g.prenom, maxlength: 120, "aria-label": `Prénom (${name})` });
    const swap = h("button.small", { title: "Inverser le nom et le prénom", "aria-label": `Inverser le nom et le prénom (${name})`,
      onclick: () => r.swap() }, "⇄");
    r.swap = () => { const n = r.nom.value; r.nom.value = r.prenom.value.toUpperCase(); r.prenom.value = n; };
    const lines = filesOf(r).map((x, i) => {
      const same = g.files.filter((y) => y.same_as === x.id);
      return h("li", h("button.linklike", { onclick: () => look(r, i), title: "Afficher le fichier" }, x.rel_path),
        h("span.small.muted", { title: same.map((y) => y.rel_path).join("\n") }, ` ${sizeFR(x.size)}${same.length ? ` · ${same.length + 1} exemplaires identiques` : ""}`));
    });
    r.tr = h("tr", { "data-p": (name + " " + g.files.map((x) => x.rel_path).join(" ")).toLowerCase() },
      h("td", r.box), h("td", h("div.np-name", r.nom, swap, r.prenom)),
      h("td", h("ul.ir-pieces", lines.slice(0, SHOWN)), lines.length > SHOWN ? h("details", h("summary", `${lines.length - SHOWN} autre(s) fichier(s)`),
        h("ul.ir-pieces", lines.slice(SHOWN))) : null),
      h("td.small", g.remarks.map((x) => h("div", x)),
        h("div.np-attach", known(g).map((t) => attachBtn(r, t)))),
      h("td.nowrap", h("button", { onclick: () => look(r), title: "Voir ses fichiers pour décider" }, "Aperçu"), " ", h("button", { onclick: () => createOne(r) }, "Créer…")));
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
  const link = h("button#np-link", { disabled: true, onclick: attachChecked, title: "Pour les lignes cochées où un enseignant existant est reconnu" }, "Rattacher les cochés au profil reconnu…");
  const xls = h("button#np-excel", { onclick: async () => {
    const keys = checked().map((r) => r.g.key);
    try { toast(`Fichier « ${await download("/new-profiles/excel", { keys: keys.length ? keys : null })} » téléchargé.`, "ok"); }
    catch (e) { showError(e); }
  } }, "Exporter la liste (Excel)");
  const title = h("h2");
  const setTitle = () => { title.textContent = `Profils à créer (${rows.size})`; };
  setTitle();
  fill(card, title,
    h("p", "Ces fichiers portent le nom de personnes qui n'ont pas de profil. « Aperçu » montre les pièces pour décider, personne après ",
      "personne. « Rattacher à… » les affecte à un profil existant ; à la création, ils sont rattachés au nouveau profil. « Créer… » permet d'ajouter la CIN, le département, le grade… (facultatifs)."),
    data.unnamed ? h("p.small.muted", `${data.unnamed} autre(s) fichier(s) sans nom reconnaissable : voir « Fichiers non attribués » ou « Réserve ».`) : null,
    h("div.row.un-toolbar", q, bulk, link, xls, info),
    h("div.scroll.un-scroll", { style: "margin-top:.5rem" }, h("table.simple.np-table",
      h("thead", h("tr", h("th", all), h("th", "Nom et prénom"), h("th", "Fichiers"), h("th", "Remarques"), h("th", ""))), tbody)));
}
