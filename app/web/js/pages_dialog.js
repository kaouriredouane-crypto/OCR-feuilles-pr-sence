// 3.33 (D-147) : pages d'un PDF choisies une à une – les supprimer, les envoyer à un autre enseignant, les remettre.
// Fenêtre commune à la fiche et à l'aperçu latéral ; se ferme sur true si quelque chose a changé.
import { api, h, fill, modal, toast, showError, teacherPicker } from "./core.js";

const say = (l) => (l.length === 1 ? `Page ${l[0]}` : `${l.length} pages`);

export async function pagesDialog({ id, rel_path, page }) {
  let changed = false, reading = false, st = { pages: [], removed: [] };
  const chosen = new Set();
  const grid = h("div.pg-grid", { role: "group", "aria-label": "Pages du fichier" });
  const count = h("b", { "aria-live": "polite" });
  const pick = teacherPicker({ id: "pg-teacher", "aria-label": "Enseignant qui reçoit les pages", placeholder: "Nom de l'enseignant…" });
  const del = h("button.danger", { id: "pg-remove", onclick: () => run("remove") }, "Supprimer les pages cochées");
  const mov = h("button", { id: "pg-move", onclick: () => run("move") }, "Déplacer vers cet enseignant");
  const gone = h("div.pg-gone");
  const thumb = (n) => h("img", { src: `/api/documents/${id}/pages/${n}/thumb`, alt: `Page ${n}`, loading: "lazy" });

  function sync() {
    const n = chosen.size, all = n > 0 && n >= st.pages.length;
    count.textContent = all ? "Toutes les pages sont cochées : pour cela, supprimez ou déplacez le fichier entier."
      : n ? `${n} page${n > 1 ? "s" : ""} cochée${n > 1 ? "s" : ""}` : "Cochez les pages concernées.";
    del.disabled = mov.disabled = !n || all;
  }
  function draw() {
    fill(grid, st.pages.map((p) => {
      const box = h("input", { type: "checkbox", checked: chosen.has(p.page_no), value: p.page_no,
        onchange: () => { if (box.checked) chosen.add(p.page_no); else chosen.delete(p.page_no); sync(); } });
      return h("label.pg-card", thumb(p.page_no), h("span", box, ` Page ${p.page_no}`), h("span.small.muted", p.typ ? p.label : ""));
    }));
    fill(gone, st.removed.length ? [h("b", "Pages supprimées de ce fichier"), h("div.pg-grid", st.removed.map((n) =>
      h("div.pg-card.off", thumb(n), h("span", `Page ${n}`),
        h("button.small", { "aria-label": `Remettre la page ${n}`, onclick: () => run("restore", [n]) }, "Remettre"))))] : null);
    sync();
  }
  async function load() { st = await api(`/documents/${id}/pages`); draw(); }
  async function run(action, pages = [...chosen].sort((a, b) => a - b)) {
    const to = action === "move" ? pick.id() : null;
    if (action === "move" && !to) { toast("Choisissez un enseignant dans la liste proposée.", "error"); pick.input.focus(); return; }
    del.disabled = mov.disabled = true;
    try {
      const r = await api(`/documents/${id}/pages/${action}`, { method: "POST", body: { pages, teacher_id: to } });
      changed = true; reading = reading || r.reading;
      chosen.clear();
      const many = pages.length > 1 ? "s" : "";
      toast(`${say(pages)} ${{ remove: "supprimée", restore: "remise", move: "déplacée" }[action]}${many}` +
        (r.reading ? " : lecture OCR en cours, puis recalcul." : ".") + " Annulable depuis le Journal des opérations.", "ok");
      await load();
    } catch (e) { showError(e); sync(); }
  }
  try { await load(); } catch (e) { showError(e); return { changed, reading }; }
  if (page && st.pages.length > 1 && st.pages.some((p) => p.page_no === page)) { chosen.add(page); draw(); }
  await modal("Pages du fichier", h("div.pg-dialog", h("p.small.muted.pg-name", rel_path), grid,
    h("div.pg-acts", count, del, h("span.pg-move", pick.el, mov)),
    h("p.small.muted", "Une page supprimée ne compte plus dans le dossier et n'est plus dans les fichiers extraits ; ",
      "elle peut être remise ici. Les pages déplacées forment une nouvelle pièce dans l'autre dossier."), gone));
  return { changed, reading };
}
