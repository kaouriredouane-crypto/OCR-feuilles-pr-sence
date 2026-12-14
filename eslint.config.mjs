// Contrôle de l'interface (phase 3 ; D-114) : noms non définis, variables inutilisées, clés en double.
// Outil de développement et de CI uniquement : rien n'est livré ni chargé par l'application.
export default [{
  files: ["app/web/js/**/*.js", "app/web/share/**/*.js"],
  languageOptions: { ecmaVersion: 2022, sourceType: "module",
    globals: { window: "readonly", document: "readonly", location: "readonly", sessionStorage: "readonly", localStorage: "readonly",
      fetch: "readonly", setTimeout: "readonly", clearTimeout: "readonly", setInterval: "readonly", clearInterval: "readonly",
      requestAnimationFrame: "readonly", cancelAnimationFrame: "readonly", URL: "readonly", URLSearchParams: "readonly",
      FormData: "readonly", Blob: "readonly", File: "readonly", AbortController: "readonly", navigator: "readonly",
      console: "readonly", Image: "readonly", Event: "readonly", CustomEvent: "readonly", history: "readonly", getComputedStyle: "readonly",
      matchMedia: "readonly", performance: "readonly", ResizeObserver: "readonly", IntersectionObserver: "readonly", alert: "readonly",
      DOMParser: "readonly", Node: "readonly", HTMLElement: "readonly", TextDecoder: "readonly", TextEncoder: "readonly", screen: "readonly",
      structuredClone: "readonly", queueMicrotask: "readonly", innerWidth: "readonly", innerHeight: "readonly", Chart: "readonly", scrollY: "readonly", scrollTo: "readonly", open: "readonly",
      XMLHttpRequest: "readonly", HashChangeEvent: "readonly", EventSource: "readonly", FileReader: "readonly" } },
  rules: { "no-undef": "error", "no-unused-vars": ["error", { args: "none", caughtErrors: "none" }], "no-redeclare": "error", "no-dupe-keys": "error" },
}];
