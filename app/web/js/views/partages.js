// Onglet Partages : lien réseau local en lecture seule (révocable) et instantané protégé par mot de passe.
import { api, h, put, fill, toast, showError, modal, confirmBox, getFilters, dateFR, dateTimeFR } from "../core.js";
import { emptyState } from "../motion.js";
import { filterLabel } from "./dashboard.js";

const STATUS_CLASS = { actif: "valide", "expiré": "sorti", "révoqué": "sorti" };

export async function render(main) {
  const d = await api("/shares");
  const kpis = await api("/dashboard/kpis");
  const top = h("div"), create = h("div"), list = h("div"), snap = h("div");
  put(main, h("h1", "Partages"), top, create, list, snap);
  drawActive(top, d, main);
  drawCreate(create, d, kpis, main);
  drawList(list, d, main);
  drawSnapshot(snap, kpis);
}

function drawActive(box, d, main) {
  const port = h("input", { type: "number", id: "share-port", min: 1024, max: 65535, value: d.port, style: "width:8rem" });
  const toggle = async (active) => {
    try { await api("/shares/active", { method: "PUT", body: { active, port: Number(port.value) } }); toast(active ? "Partage actif." : "Partage désactivé.", "ok"); render(clearEl(main)); }
    catch (e) { showError(e); }
  };
  fill(box, h("div.card", h("h2", "Partage sur le réseau local", h("span.badge." + (d.running ? "valide" : "sorti"), d.running ? "Partage actif" : "Partage désactivé")),
    h("p", "Quand le partage est actif, les collègues ", h("b", "du même réseau (même bâtiment / Wi-Fi de l'établissement)"),
      " peuvent ouvrir, dans leur navigateur, les liens que vous créez ci-dessous. Ils ne voient que ce que chaque lien autorise, ",
      "sans pouvoir rien modifier. Quand il est désactivé, aucun lien ne fonctionne."),
    d.running ? h("div.notice", h("p", "Adresse(s) de ce PC sur le réseau : ", d.addresses.length ? d.addresses.map((a) => h("code", a)).reduce((acc, el) => (acc.length ? [...acc, " ou ", el] : [el]), []) : "aucune adresse réseau détectée (PC hors réseau ?)"),
      h("p.small", "Les liens ne fonctionnent que tant que l'application est ouverte et déverrouillée sur ce PC.")) : null,
    h("div.notice.warn", h("p", h("b", "Pare-feu Windows : "), "à la première activation, Windows peut afficher « Le Pare-feu Windows a bloqué certaines fonctionnalités ». ",
      "Cochez seulement ", h("b", "« Réseaux privés »"), " (réseau de l'établissement) puis « Autoriser l'accès ». Si vous refusez, les collègues ne pourront pas ouvrir les liens ; ",
      "vous pourrez changer d'avis dans « Pare-feu Windows › Autoriser une application ».")),
    h("div.row", h("label", "Port ", port), d.running
      ? h("button.danger", { onclick: () => toggle(false) }, "Désactiver le partage")
      : h("button.primary", { id: "share-on", onclick: () => toggle(true) }, "Activer le partage"))));
}

function clearEl(el) { el.replaceChildren(); return el; }

function drawCreate(box, d, kpis, main) {
  const recipient = h("input", { id: "sh-recipient", placeholder: "ex. Chef du département de Pharmacie", maxlength: 120 });
  const secs = Object.entries(d.sections).map(([k, l]) => h("label", h("input", { type: "checkbox", value: k, checked: k !== "fiches" }), " ", l));
  const kpi = h("select", { id: "sh-kpi" }, h("option", { value: "" }, "Aucun"), Object.entries(kpis).map(([k, l]) => h("option", { value: k }, l)));
  const cin = h("input", { type: "checkbox", id: "sh-cin" }), rib = h("input", { type: "checkbox", id: "sh-rib" }), pcs = h("input", { type: "checkbox", id: "sh-pieces" });
  const exp = h("input", { type: "date", id: "sh-exp", value: new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10) });
  const lbl = filterLabel();
  fill(box, h("div.card", h("h2", "Nouveau lien de partage"),
    h("label.field", { for: "sh-recipient" }, "Destinataire (pour vous y retrouver)", recipient),
    h("p", h("b", "Rubriques partagées : ")), h("div.row", secs),
    h("p", "Périmètre : le ", h("b", "filtre global"), " actuel, figé dans le lien : ", h("b", lbl || "tous les vacataires présents dans le SI"), "."),
    h("label.field", "Restreindre en plus à un indicateur", kpi),
    h("label.field", { for: "sh-exp" }, "Expire le (vide = jamais)", exp),
    h("label.check", cin, " Montrer les CIN en entier (sinon : 4 derniers caractères)"),
    h("label.check", rib, " Montrer les RIB en entier (sinon : 4 derniers caractères)"),
    h("label.check", pcs, " Permettre de consulter les pièces (images des pages, depuis les fiches)"),
    h("div.row", { style: "margin-top:.8rem" }, h("button.primary", { id: "sh-create", onclick: async () => {
      const f = getFilters();
      const body = { recipient: recipient.value, sections: secs.map((s) => s.querySelector("input")).filter((i) => i.checked).map((i) => i.value),
        filters: { status: f.status, segment: f.segment, departement: f.departement, pole: f.pole, periode: f.periode, kpi: kpi.value },
        show_cin: cin.checked, show_rib: rib.checked, allow_pieces: pcs.checked, expires_at: exp.value || null };
      try {
        const r = await api("/shares", { method: "POST", body });
        await showLink(r.urls, d.running);
        render(clearEl(main));
      } catch (e) { showError(e); }
    } }, "Créer le lien"))));
}

async function showLink(urls, running) {
  const input = h("input", { readonly: true, value: urls[0] || "", style: "width:100%", id: "sh-link" });
  const body = h("div",
    h("p", "Voici le lien. ", h("b", "Il n'est affiché qu'une seule fois"), " (il n'est pas conservé en clair) : copiez-le maintenant et envoyez-le au destinataire."),
    input, urls.length > 1 ? h("p.small.muted", "Autres adresses possibles : ", urls.slice(1).join(" · ")) : null,
    !urls.length ? h("p.notice.warn", "Aucune adresse réseau détectée : ce PC semble hors réseau.") : null,
    !running ? h("div.notice.warn", h("p", "Le partage est désactivé : activez-le pour que le lien fonctionne.")) : null,
    h("button", { onclick: async () => { input.select(); try { await navigator.clipboard.writeText(input.value); toast("Lien copié.", "ok"); } catch { document.execCommand("copy"); toast("Lien copié.", "ok"); } } }, "Copier le lien"));
  await modal("Lien de partage créé", body, [{ label: "J'ai copié le lien", primary: true }]);
}

function drawList(box, d, main) {
  const rows = d.shares.map((s) => h("tr",
    h("td", s.recipient), h("td", s.sections.map((x) => d.sections[x] || x).join(", ")),
    h("td.small", filtersText(s.filters) || "—", s.show_cin ? h("div", "CIN visibles") : null, s.show_rib ? h("div", "RIB visibles") : null, s.allow_pieces ? h("div", "Pièces consultables") : null),
    h("td", dateFR(s.created_at)), h("td", s.expires_at ? dateFR(s.expires_at) : "jamais"),
    h("td", s.last_access_at ? dateTimeFR(s.last_access_at) : "—", s.n_access ? h("div.small.muted", `${s.n_access} consultation(s)`) : null),
    h("td", h("span.badge." + (STATUS_CLASS[s.status] || "sorti"), s.status)),
    h("td", h("button", { onclick: () => showAccesses(s) }, "Journal"),
      s.status === "actif" ? h("button.danger", { onclick: async () => {
        if (!await confirmBox("Révoquer le lien", `Le lien de « ${s.recipient} » cessera de fonctionner immédiatement.`, "Révoquer", true)) return;
        try { await api(`/shares/${s.id}/revoke`, { method: "POST" }); toast("Lien révoqué.", "ok"); render(clearEl(main)); } catch (e) { showError(e); }
      } }, "Révoquer") : null)));
  fill(box, h("div.card", h("h2", `Liens créés (${d.shares.length})`),
    d.shares.length ? h("div.scroll", h("table.simple", h("thead", h("tr", ["Destinataire", "Rubriques", "Périmètre", "Créé le", "Expire le", "Dernier accès", "Statut", ""].map((t) => h("th", t)))), h("tbody", rows)))
      : emptyState("link", "Aucun lien pour l'instant.", "Créez un lien ci-dessus : vos collègues consultent en lecture seule, CIN et RIB masqués, tant que le partage est actif.")));
}

function filtersText(f) {
  return [f.departement && `Département : ${f.departement}`, f.pole && `Pôle : ${f.pole}`, f.periode && `Période : ${f.periode === "courante" ? "en cours" : f.periode.replace(/^[AS]:/, "")}`,
    f.status && f.status !== "actif" && `Statut : ${f.status}`, f.segment && f.segment !== "vacataires" && `Population : ${f.segment}`, f.kpi && `Indicateur : ${f.kpi}`].filter(Boolean).join(" · ");
}

async function showAccesses(s) {
  try {
    const a = await api(`/shares/${s.id}/accesses`);
    await modal(`Consultations – ${s.recipient}`, a.length ? h("div.scroll", h("table.simple", h("thead", h("tr", h("th", "Date"), h("th", "Adresse IP"), h("th", "Rubrique"))),
      h("tbody", a.map((x) => h("tr", h("td", dateTimeFR(x.at)), h("td", x.ip), h("td", x.section)))))) : h("p.muted", "Aucune consultation."));
  } catch (e) { showError(e); }
}

function drawSnapshot(box, kpis) {
  const title = h("input", { id: "sn-title", placeholder: "ex. Point COMEX – novembre", maxlength: 120 });
  const tb = h("input", { type: "checkbox", value: "tableau", checked: true }), li = h("input", { type: "checkbox", value: "liste", checked: true });
  const kpi = h("select", { id: "sn-kpi" }, h("option", { value: "" }, "Aucun"), Object.entries(kpis).map(([k, l]) => h("option", { value: k }, l)));
  const cin = h("input", { type: "checkbox" }), rib = h("input", { type: "checkbox" });
  const pw = h("input", { type: "password", id: "sn-pw", autocomplete: "new-password" }), pw2 = h("input", { type: "password", id: "sn-pw2", autocomplete: "new-password" });
  const exp = h("input", { type: "date", id: "sn-exp", value: new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10) });
  fill(box, h("div.card", h("h2", "Instantané protégé (fichier à envoyer)"),
    h("p", "Produit un ", h("b", "fichier HTML unique"), ", chiffré par un mot de passe, que le destinataire ouvre dans son navigateur, même sans réseau. ",
      "Pratique pour une pièce jointe de messagerie. Le contenu est figé à aujourd'hui."),
    h("div.notice.warn", h("p", h("b", "À savoir : "), "un fichier envoyé ne peut pas être révoqué. La date limite est vérifiée par la page, d'après l'horloge de l'ordinateur ",
      "qui l'ouvre ; quelqu'un qui connaît le mot de passe peut le contourner. Communiquez le mot de passe par un autre canal (téléphone, SMS) que le fichier.")),
    h("label.field", { for: "sn-title" }, "Titre", title),
    h("div.row", h("label", tb, " Tableau de bord"), h("label", li, " Liste des enseignants")),
    h("p", "Périmètre : filtre global actuel (", h("b", filterLabel() || "tous les vacataires présents dans le SI"), ")."),
    h("label.field", "Restreindre à un indicateur", kpi),
    h("label.check", cin, " Montrer les CIN en entier"), h("label.check", rib, " Montrer les RIB en entier"),
    h("div.row.wrap", h("label.field", { for: "sn-pw" }, "Mot de passe (10 caractères au moins)", pw), h("label.field", { for: "sn-pw2" }, "Confirmez", pw2),
      h("label.field", { for: "sn-exp" }, "Valable jusqu'au", exp)),
    h("button.primary", { id: "sn-go", onclick: async () => {
      const f = getFilters();
      const body = { title: title.value, sections: [tb, li].filter((i) => i.checked).map((i) => i.value),
        filters: { status: f.status, segment: f.segment, departement: f.departement, pole: f.pole, periode: f.periode, kpi: kpi.value },
        filter_label: [filterLabel(f), kpi.value ? `Indicateur : ${kpis[kpi.value]}` : ""].filter(Boolean).join(" · "),
        show_cin: cin.checked, show_rib: rib.checked, password: pw.value, confirm: pw2.value, expires_at: exp.value || null };
      try {
        toast("Chiffrement de l'instantané…");
        const r = await api("/snapshots", { method: "POST", body, raw: true });
        const blob = await r.blob();
        const cd = r.headers.get("content-disposition") || "";
        const m = cd.match(/filename\*=utf-8''([^;]+)/i);
        const a = h("a", { href: URL.createObjectURL(blob), download: m ? decodeURIComponent(m[1]) : "Instantane_protege.html" });
        document.body.append(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 30000);
        pw.value = pw2.value = "";
        toast("Instantané téléchargé (dossier Téléchargements).", "ok");
      } catch (e) { showError(e); }
    } }, "Créer l'instantané")));
}
