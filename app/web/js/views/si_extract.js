// Extrait SI repéré dans « Téléchargements », noms proches à trancher, compte rendu de l'import SI (3.34, D-148).
import { api, h, fill, showError, toast, confirmBox, dateTimeFR, sizeFR, pill } from "../core.js";

/** Bandeau « nouvel extrait repéré » de la carte 1 ; open(info) ouvre la suite de l'import. */
export async function extractNotice(box, open) {
  let w;
  try { w = await api("/watch"); } catch { return; }
  const ex = w.result && w.result.extract;
  if (!ex || !box.isConnected) return fill(box);
  fill(box, h("div.notice#sx-found", { role: "status" },
    h("b", "Nouvel extrait des professeurs repéré dans « Téléchargements »"),
    h("div", h("b", ex.name), ` (${sizeFR(ex.size)}, téléchargé le ${dateTimeFR(ex.mtime)})`),
    h("div.row", { style: "margin-top:.5rem" },
      h("button.primary#sx-open", {
        onclick: async (e) => {
          const b = e.currentTarget;
          b.disabled = true; b.textContent = "Comparaison en cours…";
          try { open(await api("/si-extract/prepare", { method: "POST", timeout: 180000 })); }
          catch (err) { showError(err); extractNotice(box, open); }
        },
      }, "Voir ce qui change"),
      h("button", { onclick: async () => {
        try { await api("/watch/ignore", { method: "POST", body: { name: ex.name, size: ex.size } }); toast("Extrait écarté.", "ok"); extractNotice(box, open); }
        catch (err) { showError(err); }
      } }, "Écarter"))));
}

const who = (p) => [h("b", `${p.nom} ${p.prenom}`), h("div.small.muted", [p.departement, p.cin ? `CIN ${p.cin}` : ""].filter(Boolean).join(" · "))];

/** « Même personne ? » : une question par personne de l'extrait qui ressemble à un profil existant. */
export function questionsBox(questions) {
  if (!questions.length) return { el: null, read: () => ({}), missing: () => 0 };
  const answers = {};
  const el = h("div.notice.warn#sx-questions",
    h("h3", `Est-ce la même personne ? (${questions.length})`),
    h("p", "Ces personnes de l'extrait ressemblent à un profil déjà présent dans l'application. ",
      h("b", "« Même personne »"), " relie le profil au SI en gardant ses pièces et vos corrections ; ",
      h("b", "« Deux personnes »"), " en crée un nouveau."),
    h("div.scroll", h("table.simple.sx-q",
      h("thead", h("tr", ["Dans l'extrait", "Profil déjà présent", "Votre réponse"].map((t) => h("th", t)))),
      h("tbody", questions.map((q) => {
        const pick = (v, lab) => h("label.sx-opt", h("input", { type: "radio", name: `sx-${q.row}`, value: v, onchange: () => { answers[q.row] = v; } }), " ", lab);
        return h("tr", h("td", who(q)),
          h("td", q.candidates.map((c) => h("div.sx-cand", who(c),
            h("div.small", c.manuel ? "créé à la main" : c.sorti ? "sorti du SI" : "absent de ce nouvel extrait", ` · ${c.pieces} pièce(s)`),
            (c.differs || []).map((x) => h("div.small.sx-diff", x))))),
          h("td", { role: "radiogroup", "aria-label": `Réponse pour ${q.nom} ${q.prenom}` },
            q.candidates.map((c) => pick(c.id, q.candidates.length > 1 ? `Même personne que ${c.nom} ${c.prenom}` : "Même personne")),
            pick(0, "Deux personnes")));
      })))));
  return { el, read: () => answers, missing: () => questions.filter((q) => !(q.row in answers)).length };
}

/** Même numéro pour plusieurs personnes : toutes importées, à corriger dans le SI (3.34.3, D-151). */
export function sharedBox(groups, open = false) {
  if (!groups || !groups.length) return null;
  const n = groups.reduce((s, g) => s + g.personnes.length, 0);
  return h("details.notice.sx-shared", { open }, h("summary", h("b", `${n} personnes partagent un même numéro avec quelqu'un d'autre : à corriger dans le SI`)),
    h("p.small", "Chaque personne garde sa propre fiche, reconnue par son nom. Le numéro en commun n'est pas utilisé."),
    h("ul", groups.map((g) => h("li", h("b", `${g.champ} ${g.valeur}`), g.remplissage ? " (valeur de remplissage)" : "", " : ",
      g.personnes.map((p) => `${p.nom} ${p.prenom} (ligne ${p.row})`).join(", ")))));
}

// ------------------------------------------------------------------ compte rendu
const KINDS = {
  nouveau: ["ok", "Nouveau"], relié: ["ok", "Profil relié au SI"], réintégré: ["ok", "Réintégré"],
  modifié: ["av", "Modifié"], absent: [null, "Absent de l'extrait (reste actif)"], sorti: ["av", "Sorti (ancienne règle)"], fichiers: [null, "Fichiers rattachés"],
};
const FILTERS = [["tous", "Tous"], ["nouveau", "Nouveaux"], ["relié", "Profils reliés"], ["réintégré", "Réintégrés"], ["avec", "Fichiers rattachés"],
  ["modifié", "Modifiés"], ["absent", "Absents"], ["sorti", "Sortis"]];
const MAX_ROWS = 300;
let current = { id: null, filter: "tous" };

/** Même nom, à la fois « nouveau » et « absent » : le numéro a sans doute été corrigé dans le SI (3.34.2, D-150). */
function twinsBox(rep, card) {
  const pairs = rep.rows.filter((r) => r.twin && r.kind === "nouveau");
  const boxes = pairs.map((r) => h("input", { type: "checkbox", value: r.twin.duplicate_id, "aria-label": `Choisir ${r.nom} ${r.prenom}` }));
  const all = h("input#sx-tw-all", { type: "checkbox", onchange: (e) => boxes.forEach((b) => { b.checked = e.target.checked; }) });
  const old = (r) => rep.rows.find((x) => x.teacher_id === r.twin.other);
  const send = async (state) => {
    const ids = boxes.filter((b) => b.checked).map((b) => Number(b.value));
    if (!ids.length) return toast("Cochez d'abord les personnes concernées.", "error");
    const same = state === "même personne";
    if (same && !await confirmBox("Réunir les fiches", `${ids.length} personne(s) : l'ancienne fiche et la nouvelle deviennent une seule, avec le numéro ` +
      "du nouvel extrait, toutes les pièces et vos corrections. Une seule opération, annulable dans « Opérations ».", "Réunir")) return;
    try {
      const r = await api("/duplicates/decide", { method: "POST", body: { ids, state } });
      toast(same ? `${r.merged} personne(s) réunie(s) en une seule fiche.` : `${r.n} réponse(s) enregistrée(s).`, "ok");
      document.dispatchEvent(new CustomEvent("doublons-decides"));
    } catch (e) { showError(e); }
    renderSiReport(card);
  };
  return h("div.notice.warn#sx-twins", h("h3", `Même nom, à la fois « nouveau » et « absent » (${pairs.length})`),
    h("p", "Leur numéro a changé dans l'extrait (souvent une correction de saisie) : l'application a donc créé une seconde fiche. ",
      "Vérifiez les noms, cochez, puis répondez."),
    h("div.scroll.sx-tw", { tabindex: "0", role: "region", "aria-label": "Fiches en double probables" }, h("table.simple",
      h("thead", h("tr", h("th", h("label", all, " Tout")), ["Enseignant", "Ce qui diffère", "Pièces", "Fiches"].map((t) => h("th", t)))),
      h("tbody", pairs.map((r, i) => h("tr", h("td", boxes[i]), h("td", h("b", `${r.nom} ${r.prenom}`), h("div.small.muted", r.departement)),
        h("td.small", r.twin.differs.map((x) => h("div", x))),
        h("td.small", `ancienne : ${(old(r) || {}).pieces || 0} · nouvelle : ${r.pieces}`),
        h("td.small", h("a", { href: `#/fiche?id=${r.twin.other}` }, "ancienne"), " · ", h("a", { href: `#/fiche?id=${r.teacher_id}` }, "nouvelle"))))))),
    h("div.row", { style: "margin-top:.6rem" },
      h("button.primary#sx-tw-same", { onclick: () => send("même personne") }, "Même personne : réunir les cochés"),
      h("button", { onclick: () => send("personnes différentes") }, "Personnes différentes")));
}

export async function renderSiReport(card, want) {
  let list, rep, out;
  try {
    out = await api("/si-exited");
    list = await api("/si-reports");
    if (!list.length) { card.hidden = true; return; }
    if (want) current = { id: Number(want), filter: "tous" };
    if (!list.some((x) => x.id === current.id)) current = { id: list[0].id, filter: "tous" };
    rep = await api(`/si-reports/${current.id}`);
  } catch (e) { return showError(e); }
  card.hidden = false;
  const keep = (r, f) => f === "tous" || (f === "avec" ? r.files > 0 : r.kind === f);
  const count = (f) => rep.rows.filter((r) => keep(r, f)).length;
  const rows = rep.rows.filter((r) => keep(r, current.filter));
  const c = rep.counts, rd = rep.reading;
  const change = (x) => h("div", h("b", x.field), x.old === null ? " : modifié" : ` : ${x.old || "(vide)"} → ${x.new || "(vide)"}`);
  fill(card, h("h2", "Compte rendu de l'import des professeurs"),
    h("div.row", h("label", { for: "sr-import" }, "Import "),
      h("select#sr-import", { onchange: (e) => renderSiReport(card, e.target.value) },
        list.map((x) => h("option", { value: x.id, selected: x.id === current.id }, `${dateTimeFR(x.committed_at)} – ${x.filename}`))),
      h("a.btn", { href: `/api/si-reports/${current.id}/excel`, download: "" }, "Exporter (Excel)")),
    h("div.kpis", [[c.nouveau, "nouveaux"], [c.relié, "profils reliés"], [c.réintégré, "réintégrés"], [c.modifié, "modifiés"], [c.absent + c.sorti, "absents de l'extrait"],
      [rep.n_files, "fichiers déjà reçus rattachés"]].map(([n, l]) => h("div.kpi", h("b", n), h("span", l)))),
    out.length ? h("div.notice#sx-exited", h("b", `${out.length} enseignant(s) marqué(s) « sorti(s) » par d'anciens imports.`),
      " L'application ne fait plus sortir personne ; ceux-ci peuvent redevenir actifs.",
      h("details", h("summary", "Voir la liste"), h("ul.small.sx-out", out.map((t) => h("li", h("a", { href: `#/fiche?id=${t.id}` }, `${t.nom} ${t.prenom}`), h("span.muted", t.departement ? ` – ${t.departement}` : ""))))),
      h("div.row", { style: "margin-top:.5rem" }, h("button.primary", { onclick: async (e) => {
        e.currentTarget.disabled = true;
        try { const r = await api("/si-exited/reactivate", { method: "POST", body: { ids: out.map((t) => t.id) } }); toast(`${r.n} profil(s) remis actif(s).`, "ok"); }
        catch (err) { showError(err); }
        renderSiReport(card);
      } }, "Les remettre tous actifs"))) : null,
    rep.detailed ? null : h("p.small.muted", "Import antérieur à la version 3.34 : les profils reliés et les fichiers rattachés n'avaient pas été notés."),
    rep.n_twins ? twinsBox(rep, card) : null,
    sharedBox(rep.shared),
    h("ul.sx-next",
      rep.with_files ? h("li", `${rep.with_files} enseignant(s) ont reçu des fichiers déjà importés`,
        rd && rd.job_id ? [" ; la lecture de leurs dossiers a été lancée : ", h("a", { href: "#/traitement" }, "voir Traitement OCR")] : "",
        rd && rd.message ? [` ; lecture non lancée (${rd.message}) : `, h("a", { href: "#/traitement" }, "Traitement OCR")] : "", ".") : null,
      rep.no_files ? h("li", `${rep.no_files} nouvel(s) enseignant(s) ou profil(s) relié(s) n'ont encore aucune pièce.`) : null,
      rep.near_files ? h("li", h("b", `${rep.near_files} personne(s) dans « Profils à créer »`), " ressemblent à un enseignant de cet import : ",
        h("a", { href: "#/imports?profils=1", onclick: (e) => { e.preventDefault(); document.getElementById("new-profiles").scrollIntoView({ block: "start" }); } }, "à rattacher")) : null,
      rep.duplicates ? h("li", h("b", `${rep.duplicates} doublon(s) probable(s) à confirmer`), " : carte « Doublons probables à confirmer » plus bas.") : null,
      rep.skipped.length ? h("li", h("details", h("summary", `${rep.skipped.length} ligne(s) de l'extrait ignorée(s)`),
        h("ul.small", rep.skipped.map((s) => h("li", `Ligne ${s.row} : ${s.reason}`))))) : null),
    h("div.row.ir-filters", { role: "group", "aria-label": "Filtrer le compte rendu" }, FILTERS.filter(([k]) => k === "tous" || count(k)).map(([k, lab]) =>
      h("button.chip" + (current.filter === k ? ".active" : ""), { "aria-pressed": String(current.filter === k), "data-f": k,
        onclick: () => { current.filter = k; renderSiReport(card); } }, `${lab} (${count(k)})`))),
    rows.length ? h("div.scroll.sx-rows", { tabindex: "0", role: "region", "aria-label": "Enseignants du compte rendu" }, h("table.simple.ir-table",
      h("thead", h("tr", ["Enseignant", "Situation", "Pièces", "Changements dans le SI"].map((t) => h("th", t)))),
      h("tbody", rows.slice(0, MAX_ROWS).map((r) => h("tr", { "data-tid": r.teacher_id },
        h("td", h("a", { href: `#/fiche?id=${r.teacher_id}` }, `${r.nom} ${r.prenom}`), h("div.small.muted", r.departement)),
        h("td", pill(...(KINDS[r.kind] || [null, r.kind])), r.profil ? h("div.small", `profil « ${r.profil} »`) : null,
          r.twin ? h("div.small.sx-diff", r.kind === "nouveau" ? "même nom qu'un profil absent : probablement la même personne" : "un nouveau porte le même nom : probablement la même personne") : null),
        h("td", r.files ? h("b", `+ ${r.files} fichier(s) rattaché(s)`) : null, h("div.small", `${r.pieces} pièce(s)`,
          r.score === null ? "" : ` · complet à ${Math.round(r.score)} %`)),
        h("td.small", r.changes.map(change))))))) : h("p.muted", "Rien pour ce filtre."),
    rows.length > MAX_ROWS ? h("p.small.muted", `${MAX_ROWS} premières lignes sur ${rows.length} : l'export Excel les contient toutes.`) : null);
}
