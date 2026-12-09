// The gallery (signed in): cards for every widget at a ref, and a page per
// widget with a parameter form, a live preview and copy-paste snippets.

const API = "/gallery-api/v1";
const body = document.body;
const PUBLIC = body.dataset.publicUrl;
const EMBED_DEMO = body.dataset.embedDemo;
const ref = new URLSearchParams(location.search).get("_ref") || "main";
// Staff previewing as a tenant (?_tenant=<id>): renders and lookups are scoped to it.
let TENANT = new URLSearchParams(location.search).get("_tenant") || "";

async function get(path, params = {}) {
  const u = new URL(API + path, location.href);
  if (ref !== "main") u.searchParams.set("_ref", ref);
  if (TENANT && /\/widgets\/[^/]+\/(render|lookup)/.test(path)) u.searchParams.set("_tenant", TENANT);
  for (const [k, v] of Object.entries(params)) u.searchParams.set(k, v);
  const r = await fetch(u, {credentials: "same-origin"});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data.message || `HTTP ${r.status}`), data);
  return data;
}

function h(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") n.textContent = v; else if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c !== null && c !== undefined) n.append(c instanceof Node ? c : String(c));
  return n;
}

function withRef(url) {
  const u = new URL(url, location.href);
  if (ref !== "main") u.searchParams.set("_ref", ref);
  return u.pathname + u.search;
}

// --- header: theme and branch menu ---------------------------------------------------

document.getElementById("theme")?.addEventListener("click", () => {
  const dark = document.documentElement.classList.toggle("dark");
  document.documentElement.classList.toggle("light", !dark);   // widgets on theme="auto" follow an explicit light
  try { localStorage.setItem("pg-gallery-theme", dark ? "dark" : "light"); } catch (e) { /* private mode */ }
});

(async () => {
  const sel = document.getElementById("ref");
  if (!sel) return;
  try {
    const refs = await get("/refs");
    for (const p of refs.pulls) sel.append(h("option", {value: p.ref, text: `#${p.number} ${p.title} (${p.author})`}));
    for (const b of refs.branches) sel.append(h("option", {value: b.name, text: b.name}));
  } catch (e) { /* Gitea unreachable: main only */ }
  if (![...sel.options].some((o) => o.value === ref)) sel.append(h("option", {value: ref, text: ref}));
  sel.value = ref;
  sel.addEventListener("change", () => {
    const u = new URL(location.href);
    if (sel.value === "main") u.searchParams.delete("_ref"); else u.searchParams.set("_ref", sel.value);
    location.href = u.toString();
  });
})();

function requiresChips(w, available) {
  const have = new Set([...(available.sources || []), ...(available.stores || []), ...(available.tiles || [])]);
  return (w.requires || []).map((s) => h("span", {class: `chip ${have.has(s) ? "ok" : "missing"}`,
    text: have.has(s) ? `${s} ✓` : `${s}: not connected`}));
}

// --- index ------------------------------------------------------------------------------

// Parameters that identify one thing (ids), as opposed to options.
const isIdParam = (p) => p.type === "uuid" || /(_id|^area)$/.test(p.name);
const KIND_LABEL = {picker: "Picker", detail: "Detail", summary: "Summary"};

function kindBadge(kind) {
  return kind ? h("span", {class: `kind kind-${kind}`, text: KIND_LABEL[kind] || kind}) : null;
}

function card(w, data) {
  const link = withRef(`/w/${w.name}`);
  const takes = w.params.filter(isIdParam).map((p) => p.name);
  return h("article", {class: "card", "data-name": w.name},
    h("div", {class: "preview"},
      h("pg-widget", {name: w.name, api: API, ref: ref !== "main" ? ref : null, loading: "lazy",
        params: JSON.stringify(data.examples[w.name] || {}), header: "none"}),
      h("a", {href: link, class: "cover", "aria-label": `Open ${w.title}`})),
    h("div", {class: "body"},
      h("div", {class: "card-head"}, kindBadge(w.kind), h("h3", {}, h("a", {href: link, text: w.title}))),
      h("p", {text: w.description || ""}),
      h("div", {class: "io"},
        takes.length ? h("span", {}, h("span", {class: "io-label", text: "takes"}), ...takes.map((t) => h("code", {text: t}))) : null,
        (w.emits || []).length ? h("span", {}, h("span", {class: "io-label", text: "emits"}), ...w.emits.map((t) => h("code", {class: "emit", text: t}))) : null),
      h("div", {class: "chips"}, ...(w.tenant ? [h("span", {class: "chip tenant", title: "Customers' (tenants') pages may show it, scoped to each tenant", text: "tenant-safe"})] : []),
        ...requiresChips(w, data.available),
        ...(w.tags || []).filter((t) => !(w.requires || []).includes(t)).map((t) => h("span", {class: "chip tag", text: `#${t}`})))));
}

async function index() {
  const cards = document.getElementById("cards");
  let data;
  try { data = await get("/widgets"); } catch (e) { cards.replaceChildren(h("p", {class: "muted", text: e.message})); return; }
  const probs = document.getElementById("problems");
  const errors = data.problems.filter((p) => !p.warning), warns = data.problems.filter((p) => p.warning);
  if (data.problems.length) {
    probs.hidden = false;
    probs.classList.toggle("only-warnings", !errors.length);
    probs.replaceChildren(h("h2", {text: errors.length ? `Problems at ${data.ref} (${data.revision})` : `To tidy at ${data.ref}`}),
      ...data.problems.map((p) => h("div", {}, h("b", {text: p.file}), " ", p.error)));
  }
  if (!data.widgets.length) {
    cards.replaceChildren(h("p", {class: "muted", text: "No widgets yet at this ref. Add one in widgets/ of the projects repository."}));
    return;
  }
  // Sections: the curated categories in order, then any others, then uncategorised.
  const known = Object.keys(data.categories || {});
  const present = [...new Set(data.widgets.map((w) => w.category || ""))];
  const order = [...known.filter((c) => present.includes(c)), ...present.filter((c) => c && !known.includes(c)).sort(),
    ...(present.includes("") ? [""] : [])];
  const tags = [...new Set(data.widgets.flatMap((w) => w.tags || []))].sort();
  const state = {q: "", kind: "", tag: ""};
  const chip = (label, key, value, title) => {
    const b = h("button", {type: "button", class: "filter", "data-key": key, "data-value": value, title, text: label});
    b.onclick = () => { state[key] = state[key] === value ? "" : value; apply(); };
    return b;
  };
  const search = h("input", {type: "search", placeholder: "Search widgets, sources, parameters…", "aria-label": "Search"});
  search.oninput = () => { state.q = search.value.trim().toLowerCase(); apply(); };
  const bar = h("div", {class: "filters"}, search,
    h("div", {class: "filter-group"}, h("span", {class: "io-label", text: "kind"}),
      ...Object.entries(data.kinds || KIND_LABEL).map(([k, d]) => chip(KIND_LABEL[k] || k, "kind", k, d))),
    tags.length ? h("div", {class: "filter-group"}, h("span", {class: "io-label", text: "tags"}),
      ...tags.map((t) => chip(`#${t}`, "tag", t))) : null);
  const sections = order.map((c) => {
    const ws = data.widgets.filter((w) => (w.category || "") === c);
    return h("section", {class: "category", "data-category": c},
      h("div", {class: "category-head"},
        h("h2", {text: c || "Uncategorised"}),
        h("p", {class: "muted", text: c ? (data.categories || {})[c] || "Not one of the curated categories." :
          "Widgets that don't say what they are about yet (@widget(category=...))."}),
        h("span", {class: "count", text: `${ws.length}`})),
      h("div", {class: "cards"}, ...ws.map((w) => card(w, data))));
  });
  const empty = h("p", {class: "muted", hidden: "", text: "No widget matches."});
  cards.className = "catalog";
  cards.replaceChildren(bar, ...sections, empty);

  function apply() {
    bar.querySelectorAll(".filter").forEach((b) => b.setAttribute("aria-pressed", String(state[b.dataset.key] === b.dataset.value)));
    let shown = 0;
    for (const sec of sections) {
      let inSec = 0;
      for (const el of sec.querySelectorAll(".card")) {
        const w = data.widgets.find((x) => x.name === el.dataset.name);
        const text = [w.name, w.title, w.description, w.category, ...(w.tags || []), ...(w.requires || []),
          ...w.params.map((p) => p.name), ...(w.emits || [])].join(" ").toLowerCase();
        const ok = (!state.q || text.includes(state.q)) && (!state.kind || w.kind === state.kind) &&
          (!state.tag || (w.tags || []).includes(state.tag));
        el.hidden = !ok;
        inSec += ok;
      }
      sec.hidden = !inSec;
      sec.querySelector(".count").textContent = String(inSec);
      shown += inSec;
    }
    empty.hidden = shown > 0;
  }
  apply();
}

// --- one widget ----------------------------------------------------------------------------

function input(p, value, name) {
  const id = `p-${p.name}`;
  let field;
  if (p.choices) {
    field = h("select", {id, name: p.name}, ...(p.required ? [] : [h("option", {value: "", text: "(default)"})]),
      ...p.choices.map((c) => h("option", {value: c, text: c})));
  } else if (p.type === "boolean") {
    field = h("select", {id, name: p.name}, h("option", {value: "true", text: "true"}), h("option", {value: "false", text: "false"}));
  } else {
    field = h("input", {id, name: p.name, type: p.type === "date" ? "date" : p.type === "integer" || p.type === "number" ? "number" : "text",
      step: p.type === "number" ? "any" : null, required: p.required ? "" : null, placeholder: p.example ?? "",
      list: p.has_lookup ? `${id}-list` : null});
  }
  if (value !== undefined && value !== null) field.value = value;
  const list = p.has_lookup ? h("datalist", {id: `${id}-list`}) : null;
  if (list) {
    let timer;
    const fill = async () => {
      try {
        const rows = await get(`/widgets/${name}/lookup/${p.name}`, {q: field.value || "", limit: 20});
        list.replaceChildren(...rows.map((r) => h("option", {value: r.value, label: `${r.label}`, text: r.label})));
      } catch (e) { /* lookup failed: free text still works */ }
    };
    field.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(fill, 200); });
    field.addEventListener("focus", fill, {once: true});
  }
  return h("label", {for: id}, `${p.label}${p.required ? "" : " (optional)"}`,
    p.help ? h("span", {class: "help", text: p.help}) : null, field, list,
    p.has_lookup ? h("span", {class: "help", text: "Type to search, or paste an id."}) : null);
}

// Python literals for the form's values, for the notebook and marimo snippets.
function pyArgs(w, params) {
  return w.params.filter((p) => params[p.name] !== "" && params[p.name] !== null && params[p.name] !== undefined)
    .map((p) => {
      const v = params[p.name];
      const lit = p.type === "integer" || p.type === "number" ? String(v)
        : p.type === "boolean" ? (String(v) === "true" ? "True" : "False") : JSON.stringify(String(v));
      return `${p.name}=${lit}`;
    });
}

function snippets(w, params, key, theme) {
  const attrs = Object.entries(params).filter(([, v]) => v !== "" && v !== null && v !== undefined)
    .map(([k, v]) => `${k.replace(/_/g, "-")}="${String(v).replace(/"/g, "&quot;")}"`);
  const script = `<script type="module" src="${PUBLIC}/embed.js?key=${key || "<embed key>"}"></script>`;
  const first = w.params[0];
  // Tailwind apps (../frontend, ../mapping-demo) switch with <html class="dark">: "class" follows that; light or
  // dark chosen here fixes the widget to it.
  const tw = theme === "auto" ? "class" : theme;
  const twNote = {class: "follows the app's dark class", light: "always light", dark: "always dark"}[tw] || "";
  return {
    html: `${script}\n\n<pg-widget name="${w.name}"${attrs.length ? " " + attrs.join(" ") : ""} theme="${theme}"></pg-widget>`,
    react: `// Once, e.g. in index.html:\n${script}\n\n// React 19 passes props on custom elements as attributes or properties.\n` +
      `// TypeScript: declare the element once (e.g. src/pg-widget.d.ts)\n` +
      `declare module "react" { namespace JSX { interface IntrinsicElements {\n` +
      `  "pg-widget": React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement> & Record<string, unknown>;\n} } }\n\n` +
      `export function ${w.name.replace(/(^|-)(\w)/g, (_, __, c) => c.toUpperCase())}({ ${first ? first.name.replace(/_(\w)/g, (_, c) => c.toUpperCase()) : "props"} }) {\n` +
      `  const ref = useRef(null);\n  useEffect(() => {\n    const el = ref.current;\n` +
      `    const onSelect = (e) => console.log("picked", e.detail.row);\n` +
      `    el.addEventListener("pg-widget:select", onSelect);\n    return () => el.removeEventListener("pg-widget:select", onSelect);\n  }, []);\n` +
      `  // theme="${tw}": ${twNote}\n` +
      `  return <pg-widget ref={ref} name="${w.name}"${first ? ` ${first.attribute}={${first.name.replace(/_(\w)/g, (_, c) => c.toUpperCase())}}` : ""} theme="${tw}" />;\n}`,
    razor: `@* Views/Shared/_Layout.cshtml, once (and allow ${PUBLIC} in script-src/connect-src if you add a CSP): *@\n${script}\n\n` +
      `@* A ViewComponent or partial for the selected location, e.g. in the right sidebar widgets: *@\n` +
      `<pg-widget name="${w.name}"${first ? ` ${first.attribute}="@Model.${first.type === "uuid" ? "LocationId" : first.name}"` : ""} theme="${tw}"></pg-widget>\n` +
      `@* theme="${tw}": ${twNote} *@\n\n` +
      `@* htmx swaps need nothing extra: the element renders when it's inserted, and re-renders when an attribute changes. *@`,
    notebook: `# In a notebook on your JupyterLab: the same function, run in your kernel exactly as the widget server runs it\n` +
      `# (your logins for sources; curated and buckets only as the widget server sees them), drawn below the cell.\n` +
      `from playground_helpers.widgets import run\n\n` +
      `result = run("~/projects/widgets/${w.module}"${pyArgs(w, params).map((a) => `, ${a}`).join("")})\nresult   # drawn below the cell` +
      (w.tenant ? `\n\n# As a tenant's page would show it (list_tenants() lists them):\n` +
        `# run("~/projects/widgets/${w.module}"${pyArgs(w, params).map((a) => `, ${a}`).join("")}, tenant="playground:demo-brewing")` : "") +
      `\n\n# result.json is the layout the API returns; result.blocks, result.warnings, result.summary().`,
    marimo: `# A marimo cell (editor in JupyterLab, or an app in apps/): the widget's function rendered in the notebook.\n` +
      `import marimo as mo\nfrom playground_helpers.widgets import run\n\n` +
      `widget = run(mo.notebook_dir().parent / "widgets" / "${w.module}"${pyArgs(w, params).map((a) => `, ${a}`).join("")}, quiet=True)\n` +
      `widget   # marimo draws it; or mo.Html(widget.html()) inside a layout\n\n` +
      `# In a deployed app (apps.playground.localhost) the code runs as the app, which reads curated and team only:\n` +
      `# run() works there for widgets on curated data${(w.requires || []).length ? ` (this one reads ${w.requires.join(", ")}, so it doesn't)` : " (like this one)"};\n` +
      `# for others, embed the live widget (the HTML tab) in mo.iframe(...) with an embed key for that origin.`,
  };
}

async function widgetPage() {
  const name = body.dataset.widget;
  let w;
  try { w = await get(`/widgets/${name}`); } catch (e) {
    document.querySelector(".layout").replaceChildren(h("p", {class: "muted", text: e.message}));
    return;
  }
  document.getElementById("w-title").textContent = w.title;
  document.getElementById("w-desc").textContent = w.description || "";
  document.title = `${w.title} · Widgets`;
  document.getElementById("w-meta").textContent =
    `${w.name} · ${w.module} · cache ${w.cache}s · timeout ${w.timeout}s · ${w.ref} ${w.revision}`;
  let available = {};
  try { available = (await get("/widgets")).available; } catch (e) { /* ignore */ }
  document.getElementById("w-requires").replaceChildren(h("div", {class: "chips"}, ...requiresChips(w, available)));
  // View as a tenant (tenant-safe widgets): the preview and the pickers then answer as that tenant's pages would.
  if (w.tenant) {
    const sel = h("select", {id: "w-tenant"}, h("option", {value: "", text: "internal (no tenant)"}));
    get("/tenants").then((d) => {
      for (const t of d.tenants.filter((x) => x.current))
        sel.append(h("option", {value: t.tenant, text: `${t.name} (${t.countries.join(", ")}, ${t.provider === "m360" ? "M360" : "ours"})`}));
      sel.value = TENANT;
    }).catch(() => {});
    sel.addEventListener("change", () => {
      TENANT = sel.value;
      const u = new URL(location.href);
      if (TENANT) u.searchParams.set("_tenant", TENANT); else u.searchParams.delete("_tenant");
      history.replaceState(null, "", u);
      document.getElementById("params").dispatchEvent(new Event("change"));
    });
    document.getElementById("w-requires").append(h("label", {class: "as-tenant"}, "View as tenant", sel,
      h("a", {href: "/tenants", class: "small", text: "tenants →"})));
  }
  // Where it sits, and what it can be composed with (from every widget's params and emits).
  try {
    const all = (await get("/widgets")).widgets.filter((x) => x.name !== w.name);
    const takes = w.params.filter(isIdParam).map((p) => p.name);
    const drives = all.filter((x) => (w.emits || []).some((e) => x.params.some((p) => p.name === e)));
    const drivenBy = all.filter((x) => (x.emits || []).some((e) => takes.includes(e)));
    const links = (list) => list.length ? list.map((x) => h("a", {href: withRef(`/w/${x.name}`), class: "chip", text: x.title}))
      : [h("span", {class: "muted small", text: "none yet"})];
    document.getElementById("w-class").replaceChildren(
      h("div", {class: "class-line"}, kindBadge(w.kind), h("span", {text: w.category || "Uncategorised"}),
        ...(w.tags || []).filter((t) => !(w.requires || []).includes(t)).map((t) => h("span", {class: "chip tag", text: `#${t}`}))),
      h("dl", {class: "compose"},
        h("dt", {text: "Takes"}), h("dd", {}, ...(takes.length ? takes.map((t) => h("code", {text: t})) : [h("span", {class: "muted small", text: "no id"})])),
        h("dt", {text: "Emits"}), h("dd", {}, ...((w.emits || []).length ? w.emits.map((t) => h("code", {class: "emit", text: t})) : [h("span", {class: "muted small", text: "nothing"})])),
        h("dt", {text: "Tenants"}), h("dd", {}, w.tenant
          ? h("span", {}, h("span", {class: "chip tenant", text: "tenant-safe"}), " scoped: ",
              ...Object.entries(w.scoped || {}).map(([n, k]) => h("code", {text: `${n} (${k})`})))
          : h("span", {class: "muted small", text: "internal only (not tenant=True)"})),
        ...((w.emits || []).length ? [h("dt", {text: "Drives"}), h("dd", {}, ...links(drives))] : []),
        ...(takes.length ? [h("dt", {text: "Follows"}), h("dd", {}, ...links(drivenBy))] : [])));
  } catch (e) { /* the page works without it */ }

  const query = new URLSearchParams(location.search);
  const form = document.getElementById("params");
  form.replaceChildren(...w.params.map((p) => input(p, query.get(p.name) ?? w.example[p.name], name)),
    h("button", {type: "submit", text: "Render"}));
  const host = document.getElementById("host");
  const el = h("pg-widget", {name, api: API, ref: ref !== "main" ? ref : null});
  host.append(el);

  const values = () => Object.fromEntries(w.params.map((p) => [p.name, form.elements[p.name]?.value ?? ""]));
  const theme = document.getElementById("w-theme"), palette = document.getElementById("w-palette");
  const width = document.getElementById("w-width"), embed = document.getElementById("embed");
  let tab = "html", keys = [];

  const apply = () => {
    const v = values();
    el.setAttribute("params", JSON.stringify({...Object.fromEntries(Object.entries(v).filter(([, x]) => x !== "")),
      ...(TENANT ? {_tenant: TENANT} : {})}));
    el.setAttribute("theme", theme.value);
    host.className = `host ${palette.value}`;
    host.style.maxWidth = width.value;
    const u = new URL(location.href);
    for (const [k, x] of Object.entries(v)) if (x !== "") u.searchParams.set(k, x); else u.searchParams.delete(k);
    history.replaceState(null, "", u);
    const key = keys.find((k) => k.name === embed.value)?.key;
    document.querySelector("#snippet code").textContent = snippets(w, v, key, theme.value)[tab];
    const k = keys.find((k) => k.name === embed.value);
    if (tab === "notebook" || tab === "marimo") {
      document.getElementById("snip-note").textContent = "No embed key needed: run() renders in your kernel, from the file in your clone (~/projects).";
      return;
    }
    document.getElementById("snip-note").textContent = k
      ? `Key "${k.name}" works on ${k.origins.join(", ")}${k.widgets.includes("*") ? "" : ` for ${k.widgets.join(", ")}`}.` +
        (k.widgets.includes("*") || k.widgets.includes(name) ? "" : ` It doesn't include ${name}: add it with task ctl -- add-embed ${k.name} --widget ${name}` +
            " (its other widgets and origins stay).")
      : "No embed key yet: task ctl -- add-embed <app> --origin https://your.app --widget " + name +
        " --tenant (customers' pages) or --unscoped (internal tools)";
  };
  form.addEventListener("submit", (e) => { e.preventDefault(); apply(); });
  form.addEventListener("change", apply);
  for (const s of [theme, palette, width, embed]) s.addEventListener("change", apply);
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".tabs button").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
    tab = b.dataset.tab;
    apply();
  }));
  document.getElementById("copy").addEventListener("click", async (e) => {
    await navigator.clipboard.writeText(document.querySelector("#snippet code").textContent);
    e.target.textContent = "Copied"; setTimeout(() => { e.target.textContent = "Copy"; }, 1200);
  });
  const log = document.getElementById("events");
  for (const kind of ["loaded", "error", "select"]) {
    el.addEventListener(`pg-widget:${kind}`, (e) => {
      const d = e.detail;
      log.textContent = kind === "loaded" ? `loaded in ${d.ms} ms${d.cached ? " (cached)" : ""} · revision ${d.revision}`
        : kind === "error" ? `error ${d.code}: ${d.message || ""}` : `select: ${JSON.stringify(d.row).slice(0, 200)}`;
    });
  }
  try { keys = await get("/embeds"); } catch (e) { keys = []; }
  embed.replaceChildren(...keys.map((k) => h("option", {value: k.name, text: k.name})),
    h("option", {value: "", text: "(none)"}));
  apply();
}

// --- tenants (admin) -------------------------------------------------------------------------

const TEMPLATE = `# A tenant we define ourselves. The id is the file name (without .yaml).
id: acme-drinks
name: Acme Drinks
active: true
starts: 2026-12-01
ends: 2027-11-30
grants:
  country: [ZA]              # ISO codes
  admin_1: [Gauteng]         # provinces (leave out for whole countries)
  location_type:             # names or ids, or "*"
    - Tavern
    - Bar or Pub
  field: "*"                 # location_features columns, or "*"
  dataset: []                # tables curated for this tenant (in its own schema)
  # widget: [outlet-map, outlet-profile]   # leave out: any tenant-safe widget
`;

async function tenantsPage() {
  const tbody = document.querySelector("#tenants tbody"), detail = document.getElementById("tenant-detail");
  let data;
  try { data = await get("/tenants"); } catch (e) { tbody.replaceChildren(h("tr", {}, h("td", {colspan: "6", text: e.message}))); return; }
  document.getElementById("tenants-actions").replaceChildren(
    h("a", {class: "button", href: data.new_url, target: "_blank", rel: "noopener", text: "New tenant (Gitea) ↗"}),
    h("a", {class: "button ghost", href: data.sync_url, target: "_blank", rel: "noopener", text: "Sync now (Dagster) ↗"}));
  document.getElementById("files-link").href = data.files_url;
  document.getElementById("tenant-template").textContent = TEMPLATE;
  const state = (t) => !t.active ? "inactive" : t.current ? "current" : (t.ends && t.ends < new Date().toISOString().slice(0, 10)) ? "ended" : "not started";
  const rows = data.tenants.map((t) => {
    const tr = h("tr", {"data-tenant": t.tenant, tabindex: "0"},
      h("td", {}, h("b", {text: t.name}), t.demo ? h("span", {class: "chip tag", text: "demo"}) : null),
      h("td", {text: t.provider === "m360" ? "M360 SIT" : "ours"}),
      h("td", {text: t.countries.join(", ") || "—"}),
      h("td", {text: String(t.location_types)}), h("td", {text: String(t.fields)}),
      h("td", {}, h("span", {class: `state ${state(t)}`, text: state(t)})));
    tr.onclick = () => show(t);
    tr.onkeydown = (e) => { if (e.key === "Enter") show(t); };
    return tr;
  });
  tbody.replaceChildren(...rows);
  document.getElementById("tenant-q").oninput = (e) => {
    const q = e.target.value.trim().toLowerCase();
    rows.forEach((tr, i) => { const t = data.tenants[i]; tr.hidden = !!q && ![t.name, t.tenant, ...t.countries].join(" ").toLowerCase().includes(q); });
  };

  async function show(t) {
    rows.forEach((tr) => tr.classList.toggle("on", tr.dataset.tenant === t.tenant));
    history.replaceState(null, "", `?tenant=${encodeURIComponent(t.tenant)}`);
    detail.replaceChildren(h("p", {class: "muted", text: "Loading…"}));
    let e;
    try { e = await get(`/tenants/${encodeURIComponent(t.tenant)}`); } catch (err) { detail.replaceChildren(h("p", {text: err.message})); return; }
    const list = (v, f = (x) => x) => (v === "all" ? "all" : v.length ? v.map(f).join(", ") : "none");
    const row = (k, v) => [h("dt", {text: k}), h("dd", {}, v)];
    const long = (v, f) => (v === "all" ? "all" : h("details", {}, h("summary", {text: `${v.length}`}), h("span", {text: v.map(f || ((x) => x)).join(", ") || "none"})));
    detail.replaceChildren(
      h("div", {class: "detail-head"}, h("h2", {text: e.name}), h("code", {text: e.tenant})),
      h("p", {class: "muted"}, t.provider === "m360"
        ? `An M360 SIT subscription (${t.external_id}). Change it in M360; the next sync brings it here.`
        : "Defined by us, in the projects repository. ",
        t.edit_url ? h("a", {href: t.edit_url, target: "_blank", rel: "noopener", text: "Edit its file in Gitea ↗"}) : null,
        t.edit_url ? " (opens a pull request)." : null),
      h("dl", {class: "grants"},
        ...row("State", `${state(t)}${t.synced_at ? ` · synced ${t.synced_at.slice(0, 16)}` : ""}`),
        ...row("Valid", `${e.starts || "…"} to ${e.ends || "open-ended"}`),
        ...row("Countries", list(e.countries, (c) => `${c.name} (${c.code})`)),
        ...row("Provinces", e.provinces === "all" ? "all in those countries" : e.provinces.join(", ")),
        ...row("Location types", long(e.location_types)),
        ...row("Survey fields", long(e.fields, (c) => c.replace(/_/g, " "))),
        ...row("Hidden fields", e.hidden_fields ? `${e.hidden_fields} come back empty` : "none"),
        ...row("Own datasets", e.datasets.length ? `${e.datasets.join(", ")} (schema ${e.data_schema})` : "none"),
        ...row("Widget grant", Array.isArray(e.widgets) ? e.widgets.join(", ") : e.widgets)),
      h("h3", {text: "Preview its widgets as this tenant"}),
      state(t) !== "current" ? h("p", {class: "muted", text: "Only a current tenant can be previewed (pages can't get tokens for it either)."}) :
        h("div", {class: "chips"}, ...e.widgets_usable.map((n) => {
          const u = new URL(withRef(`/w/${n}`), location.href);
          u.searchParams.set("_tenant", e.tenant);
          return h("a", {class: "chip", href: u.pathname + u.search, text: n});
        })),
      h("p", {class: "muted small", text: `Not for tenants (internal only): ${e.widgets_internal.join(", ") || "none"}.`}));
  }
  const want = new URLSearchParams(location.search).get("tenant");
  const first = data.tenants.find((t) => t.tenant === want) || data.tenants.find((t) => t.demo) || data.tenants[0];
  if (first) show(first);
}

if (body.dataset.page === "tenants") tenantsPage();
if (body.dataset.page === "index") index();
if (body.dataset.page === "widget") widgetPage();
