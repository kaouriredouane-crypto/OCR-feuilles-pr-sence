// Journal des opérations (version 3.1) : annuler (avec les opérations dépendantes), rétablir, modifier.
import { api, h, put, fill, toast, showError, modal, dateTimeFR } from "../core.js";

const STATE = { active: ["en vigueur", "valide"], "annulée": ["annulée", "sorti"] };

export async function render(main) {
  const kinds = h("select", { id: "op-kind", "aria-label": "Type d'opération" }, h("option", { value: "" }, "Toutes les opérations"));
  const st = h("select", { id: "op-state", "aria-label": "État de l'opération" }, h("option", { value: "" }, "Tous les états"), h("option", { value: "active" }, "En vigueur"),
    h("option", { value: "annulée" }, "Annulées"));
  const q = h("input", { type: "search", id: "op-q", placeholder: "Rechercher (enseignant, fichier, référentiel…)", style: "min-width:280px" });
  const du = h("input", { type: "date", id: "op-du" }), au = h("input", { type: "date", id: "op-au" });
  const box = h("div");
  put(main, h("h1", "Journal des opérations"),
    h("p", "Toutes vos actions, de la plus récente à la plus ancienne. ", h("b", "Annuler"), " remet les données dans l'état d'avant ; si des opérations plus récentes en dépendent, ",
      "elles vous sont montrées et annulées ensemble, après confirmation. Une annulation peut elle-même être annulée (", h("b", "Rétablir"), "). ",
      h("b", "Modifier"), " rouvre l'action avec ses valeurs. Rien n'est jamais effacé du journal."),
    h("div.toolbar", kinds, st, q, h("label", "du ", du), h("label", "au ", au)), box);
  const load = () => opsTable(box, { kind: kinds.value, state: st.value, q: q.value.trim(), du: du.value, au: au.value }, { onChange: load, kinds });
  let t;
  q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(load, 250); });
  [kinds, st, du, au].forEach((x) => x.addEventListener("change", load));
  await load();
}

// tableau réutilisable (onglet et fiche enseignant)
export async function opsTable(box, query, { onChange, kinds, compact } = {}) {
  const params = new URLSearchParams(Object.entries({ limit: compact ? 50 : 300, ...query }).filter(([, v]) => v !== "" && v !== undefined && v !== null));
  let d;
  try { d = await api("/operations?" + params.toString()); } catch (e) { showError(e); return; }
  if (kinds && kinds.options.length === 1) Object.entries(d.kinds).forEach(([k, l]) => kinds.append(h("option", { value: k }, l)));
  if (!d.rows.length) return fill(box, h("p.muted", "Aucune opération pour ce choix."));
  fill(box, h("p.small.muted", `${d.total} opération(s)${d.total > d.rows.length ? ` — les ${d.rows.length} plus récentes affichées (affinez la recherche)` : ""}.`),
    h("div" + (compact ? "" : ".scroll.ops-scroll"), h("table.simple.ops", h("thead", h("tr", h("th", "Date"), h("th", "Opération"), h("th", "État"), h("th", ""))),
      h("tbody", d.rows.map((o) => row(o, onChange))))));
}

function row(o, onChange) {
  const isUndo = o.kind === "annulation";
  const [stTxt, stCls] = STATE[o.state] || [o.state, "sorti"];
  return h("tr" + (o.state === "annulée" ? ".op-annulee" : ""), { "data-op": o.id },
    h("td.small", { style: "white-space:nowrap" }, dateTimeFR(o.at)),
    h("td", h("span.badge.op-kind", o.kind_label), " ", o.label,
      o.state === "annulée" && o.undone_at ? h("div.small.muted", `Annulée le ${dateTimeFR(o.undone_at)}`) : null,
      !o.reversible ? h("div.small.muted", `Sans retour possible : ${o.reason}`) : null),
    h("td", o.reversible ? h("span.badge." + stCls, stTxt) : h("span.badge.sorti", "information")),
    h("td.op-actions",
      o.reversible && o.state === "active" ? h("button" + (isUndo ? "" : ".danger"), { "data-act": "undo", onclick: () => undo(o, onChange) }, isUndo ? "Rétablir" : "Annuler") : null,
      o.modifiable ? h("button", { "data-act": "modify", onclick: () => modify(o, onChange) }, "Modifier") : null,
      o.open ? h("a.btn", { href: o.open, title: "Ouvrir l'écran concerné" }, "Ouvrir") : null));
}

async function undo(o, onChange) {
  let p;
  try { p = await api(`/operations/${o.id}/plan`); } catch (e) { return showError(e); }
  const isUndo = o.kind === "annulation";
  const deps = p.dependents;
  const body = h("div",
    h("p", isUndo ? "Les opérations annulées par cette annulation vont être rétablies :" : "Cette opération va être annulée : les données reviennent à leur état d'avant."),
    h("p", h("b", o.label)),
    deps.length ? h("div.notice.warn", h("p", h("b", `${deps.length} opération(s) plus récente(s) en dépendent`), " et seront annulées en même temps :"),
      h("ul.small", deps.map((x) => h("li", `${dateTimeFR(x.at)} – ${x.label}`)))) : null,
    h("p.small.muted", "Vous pourrez revenir en arrière avec « Rétablir » dans le journal."));
  const n = p.ids.length;
  if (!await modal(isUndo ? "Rétablir" : "Annuler l'opération", body, [{ label: "Ne rien faire" },
    { label: isUndo ? "Rétablir" : (n > 1 ? `Annuler les ${n} opérations` : "Annuler l'opération"), primary: true, value: true }])) return;
  try {
    await api(`/operations/${o.id}/undo`, { method: "POST", body: { ids: p.ids } });
    toast(isUndo ? "Opération(s) rétablie(s)." : `${n} opération(s) annulée(s).`, "ok");
    if (onChange) onChange();
  } catch (e) { showError(e); }
}

async function modify(o, onChange) {
  let f;
  try { f = await api(`/operations/${o.id}/form`); } catch (e) { return showError(e); }
  const inputs = {};
  const fields = f.fields.map((x) => {
    let el;
    if (x.choices) el = h("select", x.choices.map((c) => h("option", { value: c, selected: c === x.value }, c)));
    else if (x.lookup) el = teacherPicker(x.value);
    else el = h("input", { value: x.value ?? "", style: "width:100%" });
    inputs[x.name] = el;
    return h("label.field", x.label, el);
  });
  if (!await modal("Modifier l'opération", h("div", h("p.small.muted", f.label), fields, h("p.small.muted", "La modification est enregistrée comme une nouvelle opération (elle-même annulable).")),
    [{ label: "Annuler" }, { label: "Enregistrer la modification", primary: true, value: true }])) return;
  const values = Object.fromEntries(Object.entries(inputs).map(([k, el]) => [k, el.dataset.value ?? el.value]));
  try { await api(`/operations/${o.id}/modify`, { method: "POST", body: { values } }); toast("Modification enregistrée.", "ok"); if (onChange) onChange(); }
  catch (e) { showError(e); }
}

function teacherPicker(current) {
  const wrap = h("div");
  const inp = h("input", { "aria-label": "Rechercher l'enseignant", placeholder: "Nom ou prénom de l'enseignant…", style: "width:100%" });
  const sel = h("select", { "aria-label": "Enseignant trouvé", size: 5, style: "width:100%;margin-top:.3rem" });
  wrap.dataset.value = current;
  inp.addEventListener("input", async () => {
    if (inp.value.trim().length < 2) return;
    const r = await api("/teachers/lookup?q=" + encodeURIComponent(inp.value.trim()));
    fill(sel, r.map((t) => h("option", { value: t.id }, `${t.nom} ${t.prenom} – ${t.departement || ""}`)));
  });
  sel.addEventListener("change", () => { wrap.dataset.value = sel.value; });
  put(wrap, inp, sel);
  return wrap;
}
