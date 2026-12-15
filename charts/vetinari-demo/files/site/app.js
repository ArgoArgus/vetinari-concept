// The demo M360 page (DEMO-ONLY): which customer (tenant) it shows, the embed script for that tenant's tokens,
// the dashboard tabs, the filters (from the tenant's grants), and the sidebar that follows what's selected on the
// map. A widget renders once it has a name: the page gives it one (from data-widget) only when it's shown and
// the tenant is granted it, so nothing is fetched for widgets nobody sees.
(() => {
  const KEY = "pgw_DemoTenants0000000000000";                 // the demo tenant embed's key (not a secret)
  const EMBED = `https://widgets.playground.localhost/embed.js?key=${KEY}`;
  const TABS = ["market-explorer", "movement"];
  const MAIN = {"market-explorer": "map", "movement": "heat"};
  const ALL = {location_type: ["shop", "kiosk", "depot", "station"], region: ["north", "south", "east", "west", "central"]};
  const $ = (id) => document.getElementById(id);
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
  };
  const q = (t) => encodeURIComponent(t);
  const initials = (name) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  let tenant = store.get("demo-tenant") || "demo:harbor-foods";
  let granted = new Set();
  let grants = {};

  const s = document.createElement("script");
  s.type = "module";
  s.src = EMBED;
  s.dataset.tokenUrl = `/api/token?tenant=${q(tenant)}`;
  document.head.append(s);
  const element = () => customElements.whenDefined("pg-widget").then(() => customElements.get("pg-widget"));

  const has = (id) => granted.has($(id).dataset.widget);
  // Show a widget: give it its name (it renders); hide one: take the name away (it stops).
  function show(id, on) {
    const w = $(id);
    const want = on && has(id);
    if (want && !w.hasAttribute("name")) w.setAttribute("name", w.dataset.widget);
    w.hidden = !want;
  }

  function showTab() {
    const want = location.hash.slice(1);
    const tab = TABS.includes(want) ? want : TABS[0];
    document.querySelectorAll(".tabs a").forEach((a) => a.setAttribute("aria-selected", a.dataset.tab === tab));
    for (const t of TABS) {
      $(t).hidden = t !== tab || !has(MAIN[t]);
      if (t === tab) show(MAIN[t], true);
    }
    $("not-granted").hidden = has(MAIN[tab]);
  }

  // The sidebar: the overview, a location (card and trend), or a selection (a ward or a drawn area).
  function view(which) {
    $("overview").hidden = which !== "overview";
    $("location").hidden = which !== "location";
    $("area").hidden = which !== "area";
    show("summary", which === "overview");
    show("card", which === "location");
    show("trend", which === "location");
    show("selection", which === "area");
  }
  document.addEventListener("pg-widget:select", (e) => {
    const p = e.detail?.params || {};
    if (e.target.id === "map") {
      if (p.location_id) view("location");
      else if (p.ward_id || p.area) view("area");
    } else if (e.target.id === "selection" && p.location_id) {
      view("location");
    }
  });

  // Filters: chips for the values the tenant is granted; one at a time sets the map's parameter.
  function chips(box, values, current, onPick, label = (v) => v) {
    box.replaceChildren(...[["", "All"], ...values.map((v) => [v, label(v)])].map(([v, text]) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "chip"; b.textContent = text;
      b.setAttribute("aria-pressed", String(v === current));
      b.addEventListener("click", () => {
        box.querySelectorAll(".chip").forEach((c) => c.setAttribute("aria-pressed", String(c === b)));
        onPick(v);
      });
      return b;
    }));
  }
  function filters() {
    for (const [dim, box] of [["location_type", "f-type"], ["region", "f-region"]]) {
      const g = grants[dim];
      const values = g === "all" || g === undefined ? ALL[dim] : ALL[dim].filter((v) => g.includes(v));
      $("map").removeAttribute(dim.replace("_", "-"));
      chips($(box), values, "", (v) => {
        if (v) $("map").setAttribute(dim.replace("_", "-"), v); else $("map").removeAttribute(dim.replace("_", "-"));
        view("overview");
      });
    }
  }

  async function loadTenant() {
    const [w, me] = await Promise.all([
      fetch(`/api/widgets?tenant=${q(tenant)}`).then((r) => (r.ok ? r.json() : [])),
      fetch(`/api/me?tenant=${q(tenant)}`).then((r) => (r.ok ? r.json() : {})),
    ]);
    granted = new Set(w);
    grants = me;
    document.querySelectorAll(".tabs a").forEach((a) => { a.hidden = !has(MAIN[a.dataset.tab]); });
    filters();
    view("overview");
    showTab();
  }

  async function setTenant(t, label) {
    tenant = t;
    store.set("demo-tenant", t);
    $("avatar").textContent = initials(label);
    $("avatar").title = label;
    await (await element()).setTokenUrl(`/api/token?tenant=${q(t)}`);
    await loadTenant();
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
    document.querySelectorAll("[data-back]").forEach((b) => b.addEventListener("click", () => view("overview")));
    chips($("f-days"), ["1", "7", "30", "90"], "7", (v) => $("heat").setAttribute("days", v || "7"),
          (v) => (v === "1" ? "1 day" : `${v} days`));
    $("f-days").querySelector(".chip").remove();          // no "All" for days
    await loadTenant();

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
