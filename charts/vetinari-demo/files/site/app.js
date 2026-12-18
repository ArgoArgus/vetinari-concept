// The demo M360 page (DEMO-ONLY): which customer (tenant) it shows, and that customer's dashboards as tabs. Vetinari
// does the rest: <pg-dashboard> draws the dashboard (its map, filters and sidebar) for the tenant's token.
(() => {
  const KEY = "pgw_DemoTenants0000000000000";                 // the demo tenant embed's key (not a secret)
  const EMBED = `https://widgets.playground.localhost/embed.js?key=${KEY}`;
  const $ = (id) => document.getElementById(id);
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
  };
  const q = (t) => encodeURIComponent(t);
  const initials = (name) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  const slug = (name) => name.replace(/^demo-/, "");          // #market-explorer for demo-market-explorer
  let tenant = store.get("demo-tenant") || "demo:harbor-foods";
  let dashboards = [];

  const s = document.createElement("script");
  s.type = "module";
  s.src = EMBED;
  s.dataset.tokenUrl = `/api/token?tenant=${q(tenant)}`;
  document.head.append(s);
  const element = (name) => customElements.whenDefined(name).then(() => customElements.get(name));

  function showTab() {
    const want = dashboards.find((d) => slug(d.name) === location.hash.slice(1)) || dashboards[0];
    $("none").hidden = !!want;
    $("board").hidden = !want;
    for (const a of $("tabs").children) a.setAttribute("aria-selected", String(a.dataset.name === want?.name));
    if (want && $("dashboard").getAttribute("name") !== want.name) $("dashboard").setAttribute("name", want.name);
  }

  async function loadDashboards() {
    dashboards = await (await element("pg-dashboard")).list().catch(() => []);
    $("tabs").replaceChildren(...dashboards.map((d) => {
      const a = document.createElement("a");
      a.role = "tab"; a.href = `#${slug(d.name)}`; a.dataset.name = d.name; a.textContent = d.title;
      a.title = d.description || "";
      return a;
    }));
    showTab();
  }

  async function setTenant(t, label) {
    tenant = t;
    store.set("demo-tenant", t);
    $("avatar").textContent = initials(label);
    $("avatar").title = label;
    $("dashboard").removeAttribute("name");                    // the new tenant's dashboards may differ
    await (await element("pg-widget")).setTokenUrl(`/api/token?tenant=${q(t)}`);
    await loadDashboards();
  }

  window.addEventListener("hashchange", showTab);
  document.addEventListener("DOMContentLoaded", async () => {
    const sel = $("tenant");
    const tenants = await fetch("/api/tenants").then((r) => (r.ok ? r.json() : [])).catch(() => []);
    for (const t of tenants) sel.append(new Option(t.name.replace(/\s*\(demo\)$/, ""), t.tenant_id));
    if (!tenants.some((t) => t.tenant_id === tenant) && tenants.length) tenant = tenants[0].tenant_id;
    sel.value = tenant;
    const label = () => sel.selectedOptions[0]?.textContent || tenant;
    $("avatar").textContent = initials(label());
    $("avatar").title = label();
    sel.addEventListener("change", () => setTenant(sel.value, label()));
    await loadDashboards();

    // The look (index.html's styled looks): the same dashboards, restyled by the page alone.
    const style = $("style");
    style.value = ["neon", "terminal", "broadsheet"].find((s) => document.documentElement.classList.contains(s)) || "m360";
    style.addEventListener("change", () => {
      // charts and maps take their colours when they draw: the page draws them again in the new look
      store.set("demo-style", style.value);
      location.reload();
    });

    const theme = $("theme");
    const paint = () => { theme.textContent = document.documentElement.classList.contains("dark") ? "☀" : "☾"; };
    theme.addEventListener("click", () => {
      const dark = !document.documentElement.classList.contains("dark");
      document.documentElement.classList.toggle("dark", dark);
      document.documentElement.classList.toggle("light", !dark);
      store.set("theme", dark ? "dark" : "light");
      paint();
    });
    paint();
  });
})();
