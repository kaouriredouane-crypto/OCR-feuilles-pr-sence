// Onglet prévu dans une phase ultérieure (MASTER_PROMPT § 12).
import { h, put } from "../core.js";

export function placeholder(phase, title, text) {
  return {
    phase,
    render(main) {
      put(main, h("h1", title), h("div.card", h("p", text),
        h("p.muted", `Cet onglet sera livré en phase ${phase}.`)));
    },
  };
}
