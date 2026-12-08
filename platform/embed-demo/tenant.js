// The demo app's sign-in (a stand-in for a real app's login): which tenant this
// browser's pages show widgets for, remembered across pages. Loads embed.js with
// the tenant embed key and the page backend's token URL for that tenant (host.py
// mints the tokens); the top bar (nav.js) switches tenant with demoTenant.signIn().
// A real app takes the tenant from its user's session instead of a picker.
(() => {
  const KEY = "__DEMO_TENANT_KEY__";
  const API = "https://widgets.playground.localhost/api/v1";
  const store = {get: () => { try { return localStorage.getItem("demo-tenant"); } catch (e) { return null; } },
                 set: (v) => { try { localStorage.setItem("demo-tenant", v); } catch (e) { /* private mode */ } }};
  const tokenUrl = (t) => `/widget-token?tenant=${encodeURIComponent(t)}`;
  const id = store.get() || "playground:demo-brewing";
  const s = document.createElement("script");
  s.type = "module";
  s.src = `https://widgets.playground.localhost/embed.js?key=${KEY}`;
  s.dataset.tokenUrl = tokenUrl(id);
  document.head.append(s);

  const element = () => customElements.whenDefined("pg-widget").then(() => customElements.get("pg-widget"));
  window.demoTenant = {
    key: KEY, api: API, id,
    tenants: fetch("/demo-tenants").then((r) => (r.ok ? r.json() : [])).catch(() => []),
    granted: null,           // the widgets the tenant may use (null until known)
    async token() { return (await element()).ensureToken(); },
    /** GET the widget API as the signed-in tenant. */
    async get(path) {
      const sep = path.includes("?") ? "&" : "?";
      return fetch(`${API}${path}${sep}key=${KEY}`, {headers: {Authorization: `Bearer ${await this.token()}`}, credentials: "omit"});
    },
    /** Show a widget unless the tenant isn't granted it. */
    show(el) { el.hidden = !!(this.granted && !this.granted.has(el.getAttribute("name"))) && !el.hasAttribute("embed-key"); },
    async refreshGrants() {
      const r = await this.get("/widgets");
      this.granted = new Set(r.ok ? (await r.json()).widgets.map((w) => w.name) : []);
      document.querySelectorAll("pg-widget:not([embed-key])").forEach((w) => {
        w.toggleAttribute("data-not-granted", !this.granted.has(w.getAttribute("name")));
        if (w.hasAttribute("data-not-granted")) w.hidden = true;
      });
      return this.granted;
    },
    async signIn(t) {
      store.set(t);
      this.id = t;
      await (await element()).setTokenUrl(tokenUrl(t));
      await this.refreshGrants();
      document.dispatchEvent(new CustomEvent("demo:tenant", {detail: {tenant: t}}));
    },
  };
  // Once embed.js is there: the grants for the first tenant, then tell the page.
  document.addEventListener("DOMContentLoaded", async () => {
    await window.demoTenant.token();
    await window.demoTenant.refreshGrants();
    document.dispatchEvent(new CustomEvent("demo:tenant", {detail: {tenant: window.demoTenant.id, first: true}}));
  });
})();
