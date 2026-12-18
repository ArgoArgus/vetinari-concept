// The gallery (signed in): cards for every widget at a ref, a page per widget with a parameter form, a live
// preview and copy-paste snippets, and the tenants. Styling: Tailwind utilities (styles/app.css), the controls
// that repeat from static/ui.js (shared with the builder).

import {C, pill, h, fill, pager, INK, MUTED, LINE} from "./ui";
import type {Attrs, Kid} from "./ui";
import type {Available, Connection, Embed, LookupRow, ParamMeta, Refs, SourceKind, SourcesPage, Tenant, TenantDetail, TenantFiles,
  TenantReach, WidgetDetail, WidgetList, WidgetMeta} from "./gallery-api";

/** The detail of a pg-widget:loaded / :error / :select event. */
interface WidgetEventDetail { ms?: number; cached?: boolean; revision?: string; code?: string; message?: string; row?: unknown }
const API = "/gallery-api/v1";
const body = document.body;
const PUBLIC = body.dataset.publicUrl;
const ref = new URLSearchParams(location.search).get("_ref") || "main";
// Staff previewing as a tenant (?_tenant=<id>): renders and lookups are scoped to it.
let TENANT = new URLSearchParams(location.search).get("_tenant") || "";

async function get<T>(path: string, params: Record<string, string | number> = {}): Promise<T> {
  const u = new URL(API + path, location.href);
  if (ref !== "main") u.searchParams.set("_ref", ref);
  if (TENANT && /\/widgets\/[^/]+\/(render|lookup)/.test(path)) u.searchParams.set("_tenant", TENANT);
  for (const [k, v] of Object.entries(params)) u.searchParams.set(k, String(v));
  const r = await fetch(u, {credentials: "same-origin"});
  const data: { message?: string } = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data.message || `HTTP ${r.status}`), data);
  return data as T;
}

// Repeated looks on these pages.
const PANEL = `rounded-lg border ${LINE} bg-surface dark:bg-surface-dark-alt`;
const CHIP = "inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium";
const CHIPS = "flex flex-wrap gap-1.5";
const chip = (kind: string, text: string, attrs: Attrs = {}) => h(attrs.href ? "a" : "span", {...attrs, text, class: `${CHIP} ${({
  ok: "bg-success/15 text-success", warn: "bg-cdeepOrange/15 text-cdeepOrange", tenant: "bg-success/15 font-semibold text-success ring-1 ring-inset ring-success/40",
  tag: `border border-dashed ${LINE} ${MUTED}`, file: "bg-csecondary/20 text-csecondary-800 dark:text-csecondary",
  reach: "bg-cdeepOrange/15 font-semibold text-cdeepOrange", link: "bg-cprimary/10 text-cprimary-500 hover:bg-cprimary/20 hover:no-underline dark:text-cprimary",
} as Record<string, string>)[kind] || `bg-surface-alt ${MUTED} dark:bg-surface-dark`}`});
const LABEL = `text-[11px] font-semibold uppercase tracking-wider ${MUTED}`;
const code = (text: string, emit = false) => h("code", {text, class: emit ? "!bg-success/15 !text-success" : null});

function withRef(url: string): string {
  const u = new URL(url, location.href);
  if (ref !== "main") u.searchParams.set("_ref", ref);
  return u.pathname + u.search;
}

// --- header: theme and branch menu ---------------------------------------------------

// The theme switch is the brand kit's (/static/brand/vetinari.js), the same on every Vetinari page.

(async () => {
  const sel = document.getElementById("ref") as HTMLSelectElement | null;
  if (!sel) return;
  try {
    const refs = await get<Refs>("/refs");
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

// --- tenants a widget is for ----------------------------------------------------------------

// The tenant's own files a widget needs: only tenants that have them are offered it.
const fileChips = (w: WidgetMeta): HTMLElement[] => (w.tenant_files || []).map((f) =>
  chip("file", `needs ${f}`, {title: `Reads each tenant's own ${f}: only tenants with it in their folder are offered it`}));

// Which current tenants may use each tenant-safe widget (fetched once per page, cached a minute by the server).
let reachLoad: Promise<TenantReach | null> | null = null;
const reach = (): Promise<TenantReach | null> => (reachLoad ??= get<TenantReach>("/tenant-reach").catch(() => null));

function reachOf(name: string, r: TenantReach | null): {chip: HTMLElement | null; usable: string[]; why: string[]} | null {
  const x = r?.widgets?.[name];
  if (!r || !x || !Array.isArray(r.tenants)) return null;
  const all = r.tenants, nameOf = (t: string) => all.find((a) => a.tenant === t)?.name || t;
  const usable = x.usable.map(nameOf);
  const why = [...x.not_granted.map((t) => `${nameOf(t)}: not granted it`),
    ...Object.entries(x.missing_files).map(([t, f]) => `${nameOf(t)}: no ${f.join(", ")}`)];
  if (!all.length || x.usable.length === all.length) return {chip: null, usable, why};
  const text = !usable.length ? "no tenant yet" : usable.length === 1 ? `only ${usable[0]}` : `${usable.length} of ${all.length} tenants`;
  return {chip: chip("reach", text, {title: `For: ${usable.join(", ") || "none"}\nNot for: ${why.join("; ")}`}), usable, why};
}

// What a widget reads from outside the platform: what its code names (uses, worked out by the platform) and what it
// says it requires; each chip links to it on the Sources page, or says it isn't connected.
const KIND_NAME: Record<SourceKind, string> = {sources: "source", stores: "store", tiles: "tile server"};
const KINDS: SourceKind[] = ["sources", "stores", "tiles"];

function requiresChips(w: WidgetMeta, available: Available): HTMLElement[] {
  const have = (k: SourceKind, n: string) => (available[k] || []).includes(n);
  const one = (k: SourceKind, n: string, optional = false): HTMLElement => {
    const c = available.connections?.[k]?.find((x) => x.name === n), ok = have(k, n);
    const kind = c?.kind ? ` · ${c.kind === "vector tiles" ? "tiles" : c.kind}` : "";
    return chip(ok ? "ok" : optional ? "" : "warn", ok ? `${n}${kind} ✓` : optional ? `${n} (optional)` : `${n}: not connected`,
      {href: withRef(`/sources#${k}-${n}`), title: `${KIND_NAME[k]} ${n}${c?.kind ? ` (${c.kind})` : ""}` +
        (ok ? "" : optional ? ": not connected; the widget does without it" : ": not connected")});
  };
  const seen = new Set<string>(), out: HTMLElement[] = [];
  for (const k of KINDS) for (const n of w.uses?.[k] || []) if (!seen.has(n)) { seen.add(n); out.push(one(k, n)); }
  for (const n of [...(w.requires || []), ...(w.uses?.optional || [])]) {
    if (seen.has(n)) continue;
    seen.add(n);
    out.push(one(KINDS.find((k) => have(k, n)) || "sources", n, !(w.requires || []).includes(n)));
  }
  return out;
}

// --- index ------------------------------------------------------------------------------

// Parameters that identify one thing (ids), as opposed to options.
const isIdParam = (p: ParamMeta): boolean => p.type === "uuid" || /(_id|^area)$/.test(p.name);
const KIND_LABEL: Record<string, string> = {picker: "Picker", detail: "Detail", summary: "Summary"};

// Kinds in the brand's colours: pickers primary blue, details teal, summaries orange.
const KIND_CLASS: Record<string, string> = {picker: "bg-cprimary/15 text-cprimary-600 dark:text-cprimary", detail: "bg-csecondary/20 text-csecondary-800 dark:text-csecondary",
  summary: "bg-cdeepOrange/15 text-cdeepOrange"};
function kindBadge(kind: string | null | undefined): HTMLSpanElement | null {
  return kind ? h("span", {class: `shrink-0 rounded-md px-1.5 py-0.5 text-[11px] font-extrabold uppercase tracking-wide ${KIND_CLASS[kind] || pill()}`,
    text: KIND_LABEL[kind] || kind}) : null;
}

function card(w: WidgetMeta, data: WidgetList): HTMLElement {
  const link = withRef(`/w/${w.name}`);
  const takes = w.params.filter(isIdParam).map((p) => p.name);
  return h("article", {class: `group flex flex-col overflow-hidden ${PANEL} transition hover:-translate-y-px hover:border-cprimary`, "data-name": w.name},
    h("div", {class: "fade-bottom relative h-[200px] overflow-hidden p-3"},
      h("pg-widget", {name: w.name, api: API, ref: ref !== "main" ? ref : null, loading: "lazy", class: "pointer-events-none [--pg-font:var(--font-sans)]",
        params: JSON.stringify(data.examples[w.name] || {}), header: "none"}),
      h("a", {href: link, class: "absolute inset-0", "aria-label": `Open ${w.title}`})),
    h("div", {class: `grid gap-2 border-t ${LINE} px-3.5 pb-3.5 pt-3`},
      h("div", {class: "flex items-center gap-2"}, kindBadge(w.kind),
        h("h3", {class: "m-0 text-base font-bold"}, h("a", {href: link, class: `${INK} hover:text-cprimary-500 hover:no-underline dark:hover:text-cprimary`, text: w.title}))),
      w.description ? h("p", {class: `m-0 line-clamp-2 text-[13px] ${MUTED}`, text: w.description, title: w.description}) : null,
      takes.length || (w.emits || []).length ? h("div", {class: "flex flex-wrap gap-x-3.5 gap-y-1 text-xs"},
        takes.length ? h("span", {class: "flex flex-wrap items-center gap-1"}, h("span", {class: LABEL, text: "takes"}), ...takes.map((t) => code(t))) : null,
        (w.emits || []).length ? h("span", {class: "flex flex-wrap items-center gap-1"}, h("span", {class: LABEL, text: "emits"}), ...w.emits!.map((t) => code(t, true))) : null) : null,
      h("div", {class: `js-chips ${CHIPS}`}, w.tenant ? chip("tenant", "tenant-safe", {title: "Customers' (tenants') pages may show it, scoped to each tenant"}) : null,
        ...fileChips(w), ...requiresChips(w, data.available),
        ...(w.tags || []).filter((t) => !(w.requires || []).includes(t)).map((t) => chip("tag", `#${t}`)))));
}

async function index(): Promise<void> {
  const cards = document.getElementById("cards")!;
  let data: WidgetList;
  try { data = await get<WidgetList>("/widgets"); } catch (e) { cards.replaceChildren(h("p", {class: C.err, text: (e as Error).message})); return; }
  const probs = document.getElementById("problems")!;
  const errors = data.problems.filter((p) => !p.warning), warns = data.problems.filter((p) => p.warning);
  if (data.problems.length) {
    probs.hidden = false;
    probs.className = `mb-6 grid gap-1.5 rounded-lg border px-4 py-3 text-sm ${INK} ${errors.length ? "border-danger/40 bg-danger/10" : "border-cdeepOrange/40 bg-cdeepOrange/10"}`;
    fill(probs, h("h2", {class: "!m-0 text-[15px] font-bold", text: errors.length ? `Problems at ${data.ref} (${data.revision})` : `To tidy at ${data.ref}`}),
      ...data.problems.map((p) => h("div", {}, h("b", {text: p.file}), " ", p.error)));
  }
  if (!data.widgets.length) {
    cards.replaceChildren(h("p", {class: MUTED, text: "No widgets yet at this ref. Add one in widgets/ of the projects repository."}));
    return;
  }
  // Sections: the curated categories in order, then any others, then uncategorised.
  const known = Object.keys(data.categories || {});
  const present = [...new Set(data.widgets.map((w) => w.category || ""))];
  const order = [...known.filter((c) => present.includes(c)), ...present.filter((c) => c && !known.includes(c)).sort(),
    ...(present.includes("") ? [""] : [])];
  const tags = [...new Set(data.widgets.flatMap((w) => w.tags || []))].sort();
  const state: Record<"q" | "kind" | "tag", string> = {q: "", kind: "", tag: ""};
  const PAGE = 9, pages = new Map<string, number>();       // a category's page
  const toggle = (label: string, key: "kind" | "tag", value: string, title?: string) => h("button", {type: "button", "data-key": key, "data-value": value, title, text: label,
    class: `js-filter rounded-full border border-transparent bg-surface-alt px-2.5 py-1 text-[13px] ${INK} hover:border-cprimary dark:bg-surface-dark
      aria-pressed:border-cprimary aria-pressed:bg-cprimary/10 aria-pressed:font-semibold aria-pressed:text-cprimary-500 dark:aria-pressed:text-cprimary`,
    onclick: () => { state[key] = state[key] === value ? "" : value; pages.clear(); apply(); }});
  const search = h("input", {type: "search", placeholder: "Search widgets, sources, parameters…", "aria-label": "Search",
    class: `${C.field} flex-[1_1_260px]`, oninput: () => { state.q = search.value.trim().toLowerCase(); pages.clear(); apply(); }});
  const group = (label: string, ...kids: Kid[]) => h("div", {class: "flex flex-wrap items-center gap-1.5"}, h("span", {class: `mr-1 ${LABEL}`, text: label}), ...kids);
  const bar = h("div", {class: `sticky top-[calc(var(--vt-bar)+8px)] z-10 flex flex-wrap items-center gap-x-5 gap-y-2.5 px-3.5 py-2.5 ${PANEL}
      !bg-surface/95 backdrop-blur-sm dark:!bg-surface-dark-alt/95`}, search,
    group("kind", ...Object.entries(data.kinds || KIND_LABEL).map(([k, d]) => toggle(KIND_LABEL[k] || k, "kind", k, d))),
    tags.length ? group("tags", ...tags.map((t) => toggle(`#${t}`, "tag", t))) : null);
  const sections = order.map((c) => {
    const ws = data.widgets.filter((w) => (w.category || "") === c);
    const about = c ? (data.categories || {})[c] : "Widgets that don't say what they are about yet (@widget(category=...)).";
    return h("section", {"data-category": c},
      h("div", {class: "mb-3"},
        h("div", {class: "flex items-baseline gap-3"}, h("h2", {class: `!m-0 text-xl font-bold ${INK}`, text: c || "Uncategorised"}),
          h("span", {class: `js-count ${pill()}`, text: `${ws.length}`})),
        about ? h("p", {class: `!m-0 mt-1 text-sm ${MUTED}`, text: about}) : null),
      h("div", {class: "js-grid grid grid-cols-[repeat(auto-fill,minmax(min(100%,300px),1fr))] gap-3"}, ...ws.map((w) => card(w, data))),
      h("div", {class: "js-pager"}));
  });
  const empty = h("p", {class: MUTED, hidden: "", text: "No widget matches."});
  cards.className = "grid gap-7";
  cards.replaceChildren(bar, ...sections, empty);

  function apply(): void {
    bar.querySelectorAll<HTMLElement>(".js-filter").forEach((b) => b.setAttribute("aria-pressed", String(state[b.dataset.key as "kind" | "tag"] === b.dataset.value)));
    let shown = 0;
    for (const sec of sections) {
      let inSec = 0;
      const matching: HTMLElement[] = [];
      for (const el of sec.querySelectorAll<HTMLElement>("article[data-name]")) {
        const w = data.widgets.find((x) => x.name === el.dataset.name)!;
        const text = [w.name, w.title, w.description, w.category, ...(w.tags || []), ...(w.requires || []),
          ...KINDS.flatMap((k) => w.uses?.[k] || []),
          ...w.params.map((p) => p.name), ...(w.emits || [])].join(" ").toLowerCase();
        const ok = (!state.q || text.includes(state.q)) && (!state.kind || w.kind === state.kind) &&
          (!state.tag || (w.tags || []).includes(state.tag));
        el.hidden = true;
        if (ok) matching.push(el);
        inSec += Number(ok);
      }
      const cat = sec.dataset.category || "", page = Math.min(pages.get(cat) || 0, Math.max(0, Math.ceil(inSec / PAGE) - 1));
      matching.slice(page * PAGE, (page + 1) * PAGE).forEach((el) => { el.hidden = false; });
      fill(sec.querySelector(".js-pager")!, pager(inSec, PAGE, page, (p) => {
        pages.set(cat, p); apply(); sec.scrollIntoView({block: "start", behavior: "smooth"}); }));
      sec.hidden = !inSec;
      sec.querySelector(".js-count")!.textContent = String(inSec);
      shown += inSec;
    }
    empty.hidden = shown > 0;
  }
  apply();
  // "only <tenant>" / "N of M tenants" on tenant-safe widgets not every current tenant may use.
  reach().then((r) => {
    for (const el of cards.querySelectorAll<HTMLElement>("article[data-name]")) {
      const c = reachOf(el.dataset.name!, r)?.chip;
      if (c) el.querySelector(".js-chips")!.insertBefore(c, el.querySelector(".js-chips")!.children[1] || null);
    }
  });
}

// --- one widget ----------------------------------------------------------------------------

function input(p: ParamMeta, value: unknown, name: string): HTMLLabelElement {
  const id = `p-${p.name}`;
  let field: HTMLSelectElement | HTMLInputElement;
  if (p.choices) {
    field = h("select", {id, name: p.name, class: C.input}, ...(p.required ? [] : [h("option", {value: "", text: "(default)"})]),
      ...p.choices.map((c) => h("option", {value: c, text: c})));
  } else if (p.type === "boolean") {
    field = h("select", {id, name: p.name, class: C.input}, h("option", {value: "true", text: "true"}), h("option", {value: "false", text: "false"}));
  } else {
    field = h("input", {id, name: p.name, class: C.input, type: p.type === "date" ? "date" : p.type === "integer" || p.type === "number" ? "number" : "text",
      step: p.type === "number" ? "any" : null, required: p.required ? "" : null, placeholder: p.example ?? "",
      list: p.has_lookup ? `${id}-list` : null});
  }
  if (value !== undefined && value !== null) field.value = String(value);
  const help = (text: string) => h("span", {class: `text-xs font-normal ${MUTED}`, text});
  const list = p.has_lookup ? h("datalist", {id: `${id}-list`}) : null;
  if (list) {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const fill = async () => {
      try {
        const rows = await get<LookupRow[]>(`/widgets/${name}/lookup/${p.name}`, {q: field.value || "", limit: 20});
        list.replaceChildren(...rows.map((r) => h("option", {value: r.value, label: `${r.label}`, text: r.label})));
      } catch (e) { /* lookup failed: free text still works */ }
    };
    field.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(fill, 200); });
    field.addEventListener("focus", fill, {once: true});
  }
  return h("label", {for: id, class: `grid gap-1 text-[13px] font-semibold ${INK}`}, `${p.label}${p.required ? "" : " (optional)"}`,
    p.help ? help(p.help) : null, field, list, p.has_lookup ? help("Type to search, or paste an id.") : null);
}

// Python literals for the form's values, for the notebook and marimo snippets.
function pyArgs(w: WidgetMeta, params: Record<string, unknown>): string[] {
  return w.params.filter((p) => params[p.name] !== "" && params[p.name] !== null && params[p.name] !== undefined)
    .map((p) => {
      const v = params[p.name];
      const lit = p.type === "integer" || p.type === "number" ? String(v)
        : p.type === "boolean" ? (String(v) === "true" ? "True" : "False") : JSON.stringify(String(v));
      return `${p.name}=${lit}`;
    });
}

function snippets(w: WidgetDetail, params: Record<string, unknown>, key: string | undefined, theme: string): Record<string, string> {
  const attrs = Object.entries(params).filter(([, v]) => v !== "" && v !== null && v !== undefined)
    .map(([k, v]) => `${k.replace(/_/g, "-")}="${String(v).replace(/"/g, "&quot;")}"`);
  const script = `<script type="module" src="${PUBLIC}/embed.js?key=${key || "<embed key>"}"></script>`;
  const first = w.params[0];
  // Tailwind apps switch with <html class="dark">: "class" follows that; light or dark chosen here fixes the
  // widget to it.
  const tw = theme === "auto" ? "class" : theme;
  const twNote = ({class: "follows the app's dark class", light: "always light", dark: "always dark"} as Record<string, string>)[tw] || "";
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
      `@* A ViewComponent or partial, e.g. in a sidebar: *@\n` +
      `<pg-widget name="${w.name}"${first ? ` ${first.attribute}="@Model.${first.name.replace(/(^|_)(\w)/g, (_, __, c) => c.toUpperCase())}"` : ""} theme="${tw}"></pg-widget>\n` +
      `@* theme="${tw}": ${twNote} *@\n\n` +
      `@* htmx swaps need nothing extra: the element renders when it's inserted, and re-renders when an attribute changes. *@`,
    notebook: `# In a notebook on your JupyterLab: the same function, run in your kernel exactly as the widget server runs it\n` +
      `# (your logins for sources; curated and buckets only as the widget server sees them), drawn below the cell.\n` +
      `from playground_helpers.widgets import run\n\n` +
      `result = run("~/projects/widgets/${w.module}"${pyArgs(w, params).map((a) => `, ${a}`).join("")})\nresult   # drawn below the cell` +
      (w.tenant ? `\n\n# As a tenant's page would show it (list_tenants() lists them):\n` +
        `# run("~/projects/widgets/${w.module}"${pyArgs(w, params).map((a) => `, ${a}`).join("")}, tenant="<tenant id>")` : "") +
      `\n\n# result.json is the layout the API returns; result.blocks, result.warnings, result.summary().`,
    marimo: `# A marimo cell (editor in JupyterLab, or an app in apps/): the widget's function rendered in the notebook.\n` +
      `import marimo as mo\nfrom playground_helpers.widgets import run\n\n` +
      `widget = run(mo.notebook_dir().parent / "widgets" / "${w.module}"${pyArgs(w, params).map((a) => `, ${a}`).join("")}, quiet=True)\n` +
      `widget   # marimo draws it; or mo.Html(widget.html()) inside a layout\n\n` +
      `# In a deployed app (apps.<domain>) the code runs as the app server, which reads sources, stores, curated and\n` +
      `# team, like the widget server; or embed the live widget (the HTML tab) in mo.iframe(...) with an embed key\n` +
      `# for that origin.`,
  };
}

async function widgetPage(): Promise<void> {
  const name = body.dataset.widget!;
  let w: WidgetDetail;
  try { w = await get<WidgetDetail>(`/widgets/${name}`); } catch (e) {
    document.querySelector(".js-layout")!.replaceChildren(h("p", {class: C.err, text: (e as Error).message}));
    return;
  }
  document.getElementById("w-title")!.textContent = w.title;
  const desc = document.getElementById("w-desc")!;
  desc.textContent = w.description || "";
  desc.classList.add("line-clamp-4", "cursor-pointer");
  desc.title = "Show all";
  desc.onclick = () => { desc.classList.toggle("line-clamp-4"); desc.title = desc.classList.contains("line-clamp-4") ? "Show all" : ""; };
  document.title = `${w.title} · Widgets`;
  document.getElementById("w-meta")!.textContent =
    `${w.name} · ${w.module} · cache ${w.cache}s · timeout ${w.timeout}s · ${w.ref} ${w.revision}`;
  let available: Available = {};
  try { available = (await get<WidgetList>("/widgets")).available; } catch (e) { /* ignore */ }
  const req = requiresChips(w, available);
  fill(document.getElementById("w-requires")!, req.length ? h("div", {class: "grid gap-1"},
    h("span", {class: LABEL, text: "Reads"}), h("div", {class: CHIPS}, ...req)) : null);
  // View as a tenant (tenant-safe widgets): the preview and the pickers then answer as that tenant's pages would.
  if (w.tenant) {
    const sel = h("select", {id: "w-tenant", class: C.input}, h("option", {value: "", text: "internal (no tenant)"}));
    get<{ tenants: Tenant[] }>("/tenants").then((d) => {
      for (const t of d.tenants.filter((x) => x.current))
        sel.append(h("option", {value: t.tenant, text: `${t.name} (${t.tenant})`}));
      sel.value = TENANT;
    }).catch(() => {});
    sel.addEventListener("change", () => {
      TENANT = sel.value;
      const u = new URL(location.href);
      if (TENANT) u.searchParams.set("_tenant", TENANT); else u.searchParams.delete("_tenant");
      history.replaceState(null, "", u);
      document.getElementById("params")!.dispatchEvent(new Event("change"));
    });
    document.getElementById("w-requires")!.append(h("label", {class: `grid gap-1 text-xs ${MUTED}`},
      h("span", {class: "flex justify-between"}, "View as tenant", h("a", {href: "/tenants", text: "tenants →"})), sel));
  }
  // Where it sits, and what it can be composed with (from every widget's params and emits).
  try {
    const all = (await get<WidgetList>("/widgets")).widgets.filter((x) => x.name !== w.name);
    const takes = w.params.filter(isIdParam).map((p) => p.name);
    const drives = all.filter((x) => (w.emits || []).some((e) => x.params.some((p) => p.name === e)));
    const drivenBy = all.filter((x) => (x.emits || []).some((e) => takes.includes(e)));
    const none = (text: string) => h("span", {class: `text-xs ${MUTED}`, text});
    const links = (list: WidgetMeta[]) => list.length ? list.map((x) => chip("link", x.title, {href: withRef(`/w/${x.name}`)})) : [none("none yet")];
    const row = (term: string, ...kids: Kid[]) => [h("dt", {class: `pt-0.5 ${LABEL}`, text: term}), h("dd", {class: "m-0 flex flex-wrap items-center gap-1"}, ...kids)];
    fill(document.getElementById("w-class")!,
      h("div", {class: `mb-3 flex flex-wrap items-center gap-1.5 text-sm font-semibold ${INK}`}, kindBadge(w.kind), h("span", {text: w.category || "Uncategorised"}),
        ...(w.tags || []).filter((t) => !(w.requires || []).includes(t)).map((t) => chip("tag", `#${t}`))),
      h("dl", {class: "m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-[13px]"},
        ...row("Takes", ...(takes.length ? takes.map((t) => code(t)) : [none("no id")])),
        ...row("Emits", ...((w.emits || []).length ? w.emits!.map((t) => code(t, true)) : [none("nothing")])),
        ...row("Tenants", w.tenant ? chip("tenant", "tenant-safe", {title: "Customers' (tenants') pages may show it, scoped to each tenant"})
          : none("internal only (not tenant=True)")),
        // each scoped parameter and its scope kind: what a tenant's value is checked against
        ...(w.tenant && Object.keys(w.scoped || {}).length ? row("Scoped", ...Object.entries(w.scoped!).map(([n, k]) =>
          chip("tag", `${n} · ${k}`, {title: `${n} is checked against each tenant's grants (scope kind ${k}): a value outside them is "not found"`})))
          : []),
        ...((w.tenant_files || []).length ? row("Needs", ...fileChips(w)) : []),
        ...(w.tenant ? row("For", h("span", {id: "w-reach", class: `text-xs ${MUTED}`, text: "…"})) : []),
        ...((w.emits || []).length ? row("Drives", ...links(drives)) : []),
        ...(takes.length ? row("Follows", ...links(drivenBy)) : [])));
    if (w.tenant) reach().then((r) => {
      const x = reachOf(w.name, r), at = document.getElementById("w-reach");
      if (!at) return;
      if (!x) { at.textContent = r?.note || "can't tell right now"; return; }
      fill(at, x.chip || chip("tenant", "every current tenant"), " ", x.usable.length > 1 && x.chip ? x.usable.join(", ") : "",
        x.why.length ? h("details", {class: "mt-1"}, h("summary", {class: "cursor-pointer", text: `not for ${x.why.length}`}),
          h("ul", {class: "m-0 pl-4"}, ...x.why.map((t) => h("li", {text: t})))) : null);
    });
  } catch (e) { /* the page works without it */ }

  const query = new URLSearchParams(location.search);
  const form = document.getElementById("params") as HTMLFormElement;
  form.replaceChildren(...w.params.map((p) => input(p, query.get(p.name) ?? w.example[p.name], name)),
    h("div", {}, h("button", {type: "submit", class: C.btn, text: "Render"})));
  const host = document.getElementById("host")!;
  const el = h("pg-widget", {name, api: API, ref: ref !== "main" ? ref : null});
  host.append(el);

  const values = () => Object.fromEntries(w.params.map((p) => [p.name, (form.elements.namedItem(p.name) as HTMLInputElement | RadioNodeList | null)?.value ?? ""]));
  const theme = document.getElementById("w-theme") as HTMLSelectElement, palette = document.getElementById("w-palette") as HTMLSelectElement;
  const width = document.getElementById("w-width") as HTMLSelectElement, embed = document.getElementById("embed") as HTMLSelectElement;
  let tab = "html", keys: Embed[] = [];

  // The host style's backdrop follows the mode the widget is drawn in (its theme, or the page's or the OS's).
  const mode = () => { host.dataset.mode = (el as HTMLElement & {dark: boolean}).dark ? "dark" : "light"; };
  new MutationObserver(mode).observe(document.documentElement, {attributes: true, attributeFilter: ["class", "data-theme"]});
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", mode);
  const apply = () => {
    const v = values();
    el.setAttribute("params", JSON.stringify({...Object.fromEntries(Object.entries(v).filter(([, x]) => x !== "")),
      ...(TENANT ? {_tenant: TENANT} : {})}));
    el.setAttribute("theme", theme.value);
    host.classList.remove("m360", "neon", "terminal", "broadsheet");
    host.classList.add(palette.value);
    mode();
    host.style.maxWidth = width.value;
    const u = new URL(location.href);
    for (const [k, x] of Object.entries(v)) if (x !== "") u.searchParams.set(k, x); else u.searchParams.delete(k);
    history.replaceState(null, "", u);
    const key = keys.find((k) => k.name === embed.value)?.key;
    document.querySelector("#snippet code")!.textContent = snippets(w, v, key, theme.value)[tab];
    const k = keys.find((k) => k.name === embed.value);
    if (tab === "notebook" || tab === "marimo") {
      document.getElementById("snip-note")!.textContent = "No embed key needed: run() renders in your kernel, from the file in your clone (~/projects).";
      return;
    }
    document.getElementById("snip-note")!.textContent = k
      ? `Key "${k.name}" works on ${k.origins.join(", ")}${k.widgets.includes("*") ? " for every widget" : ` for ${k.widgets.length} widget${k.widgets.length === 1 ? "" : "s"}`}.` +
        (k.widgets.includes("*") || k.widgets.includes(name) ? "" : ` It doesn't include ${name}: add it with task ctl -- add-embed ${k.name} --widget ${name}` +
            " (its other widgets and origins stay).")
      : "No embed key yet: task ctl -- add-embed <app> --origin https://your.app --widget " + name +
        " --tenant (customers' pages) or --unscoped (internal tools)";
  };
  form.addEventListener("submit", (e) => { e.preventDefault(); apply(); });
  form.addEventListener("change", apply);
  for (const s of [theme, palette, width, embed]) s.addEventListener("change", apply);
  document.querySelectorAll<HTMLElement>(".js-tabs button").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".js-tabs button").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
    tab = b.dataset.tab!;
    apply();
  }));
  document.getElementById("copy")!.addEventListener("click", async (e) => {
    const target = e.target as HTMLElement;
    await navigator.clipboard.writeText(document.querySelector("#snippet code")!.textContent!);
    target.textContent = "Copied"; setTimeout(() => { target.textContent = "Copy"; }, 1200);
  });
  const log = document.getElementById("events")!;
  for (const kind of ["loaded", "error", "select"]) {
    el.addEventListener(`pg-widget:${kind}`, (e) => {
      const d = (e as CustomEvent<WidgetEventDetail>).detail;
      log.textContent = kind === "loaded" ? `loaded in ${d.ms} ms${d.cached ? " (cached)" : ""} · revision ${d.revision}`
        : kind === "error" ? `error ${d.code}: ${d.message || ""}` : `select: ${JSON.stringify(d.row).slice(0, 200)}`;
    });
  }
  try { keys = await get<Embed[]>("/embeds"); } catch (e) { keys = []; }
  embed.replaceChildren(...keys.map((k) => h("option", {value: k.name, text: k.name})),
    h("option", {value: "", text: "(none)"}));
  apply();
}

// --- sources (what is connected) ----------------------------------------------------------------

async function sourcesPage(): Promise<void> {
  const root = document.getElementById("sources")!;
  let d: SourcesPage;
  try { d = await get<SourcesPage>("/sources"); } catch (e) { fill(root, h("p", {class: C.err, text: (e as Error).message})); return; }
  const th = (t: string) => h("th", {class: "px-2 py-1.5", text: t});
  const td = (...kids: Kid[]) => h("td", {class: "px-2 py-2 align-top"}, ...kids);
  const link = (n: string) => chip("link", n, {href: withRef(`/w/${n}`)});
  const users = (ws: string[] = []) => !ws.length ? h("span", {class: `text-xs ${MUTED}`, text: "no widget yet"})
    : ws.length <= 8 ? h("div", {class: CHIPS}, ...ws.map(link))
    : h("details", {class: "group"}, h("summary", {class: `flex cursor-pointer list-none flex-wrap items-center gap-1.5`},
        ...ws.slice(0, 8).map(link), h("span", {class: "text-xs text-cprimary-500 group-open:hidden dark:text-cprimary", text: `+${ws.length - 8} more`})),
      h("div", {class: `mt-1.5 ${CHIPS}`}, ...ws.slice(8).map(link)));
  const ABOUT: Record<SourceKind, [string, string]> = {
    sources: ["Sources", "Databases, read with query(\"<name>\", ...) through a read-only login."],
    stores: ["Stores", "Buckets of files, read with query(\"duckdb\", ..., stores=[\"<name>\"]) or store_path()."],
    tiles: ["Tile servers", "Map tiles, drawn with Tiles(\"<name>\", <source>); private ones only through this server."],
  };
  const section = (k: SourceKind) => {
    const rows: Connection[] = d[k] || [];
    return h("section", {class: `${PANEL} overflow-x-auto p-4`},
      h("div", {class: "mb-2 flex items-baseline gap-3"}, h("h2", {class: `!m-0 text-xl font-bold ${INK}`, text: ABOUT[k][0]}),
        h("span", {class: pill(), text: `${rows.length}`}), h("span", {class: `text-sm ${MUTED}`, text: ABOUT[k][1]})),
      rows.length ? h("table", {class: "w-full border-collapse text-sm"},
        h("thead", {}, h("tr", {class: `border-b ${LINE} text-left ${LABEL}`}, th("Name"), th("Type"), th("Where"), th("About"), th("Read by"))),
        h("tbody", {}, ...rows.map((c) => h("tr", {id: `${k}-${c.name}`, class: `border-b ${LINE} last:border-0 target:bg-cprimary/10`},
          td(h("b", {class: INK, text: c.name})),
          td(chip("", c.kind || "?"), c.private ? " " : null, c.private ? chip("tag", "private") : null,
            c.anonymous ? " " : null, c.anonymous ? chip("tag", "public read") : null),
          td(h("code", {class: "whitespace-nowrap text-xs", text: c.where || "?"}),
            (c.sources || []).length ? h("div", {class: `mt-1 text-xs ${MUTED}`, text: `sources: ${c.sources!.join(", ")}`}) : null),
          td(h("span", {class: `text-[13px] ${MUTED}`, text: c.description || ""})),
          td(users(c.widgets))))))
        : h("p", {class: `!m-0 text-sm ${MUTED}`, text: `None connected.`}));
  };
  fill(root,
    d.missing.length ? h("section", {class: `grid gap-1.5 rounded-lg border border-cdeepOrange/40 bg-cdeepOrange/10 px-4 py-3 text-sm ${INK}`},
      h("h2", {class: "!m-0 text-[15px] font-bold", text: "Named by widgets, not connected"}),
      ...d.missing.map((m) => h("div", {class: "flex flex-wrap items-center gap-1.5"},
        h("b", {text: `${KIND_NAME[m.kind]} ${m.name}`}), h("span", {class: MUTED, text: "read by"}), users(m.widgets)))) : null,
    ...KINDS.map(section));
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView({block: "center"});
}

// --- tenants (admin) -------------------------------------------------------------------------

const bytes = (n: number): string => n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`;
const when = (iso: string | null): string => (iso || "").slice(0, 16).replace("T", " ");

// A tenant's own files, summed up (there may be hundreds): the count, what its widgets need, the latest few, and
// its folder on the files page for the rest.
function filesSummary(f: TenantFiles): HTMLElement {
  return h("div", {class: "grid gap-1.5"},
    h("span", {}, f.count ? `${f.count} file${f.count === 1 ? "" : "s"} · ${bytes(f.size)} · latest ${when(f.latest)}` : "none yet",
      f.url ? h("span", {}, " · ", h("a", {href: f.url, target: "_blank", rel: "noopener", text: `open ${f.folder} on the files page`})) : null),
    f.needed.length ? h("div", {class: CHIPS}, ...f.needed.map((n) =>
      n.present ? chip("ok", `${n.name} ✓`, {title: `read by ${n.widgets.join(", ")}`})
        : chip("", `no ${n.name}`, {title: `${n.widgets.join(", ")} need${n.widgets.length === 1 ? "s" : ""} it: not offered to this tenant until it has one`}))) : null,
    f.recent.length ? h("details", {}, h("summary", {class: "cursor-pointer text-cprimary-500 dark:text-cprimary",
      text: f.count > f.recent.length ? `the latest ${f.recent.length}` : "the files"}),
      h("ul", {class: "m-0 grid list-none gap-0.5 p-0 text-xs"}, ...f.recent.map((x) =>
        h("li", {}, h("code", {text: x.name}), h("span", {class: MUTED, text: ` ${bytes(x.size)} · ${when(x.modified)}`}))))) : null);
}

async function tenantsPage(): Promise<void> {
  const tbody = document.querySelector("#tenants tbody")!, detail = document.getElementById("tenant-detail")!;
  const cell = (extra = "") => `border-b ${LINE} px-2 py-2 align-top ${extra}`;
  let data: { tenants: Tenant[] };
  try { data = await get<{ tenants: Tenant[] }>("/tenants"); } catch (e) { fill(tbody, h("tr", {}, h("td", {colspan: "4", class: cell(C.err), text: (e as Error).message}))); return; }
  const state = (t: Tenant): string => !t.active ? "inactive" : t.current ? "current" : (t.ends && t.ends < new Date().toISOString().slice(0, 10)) ? "ended" : "not started";
  const statePill = (t: Tenant) => h("span", {class: pill(({current: "ok", "not started": "warn"} as Record<string, "ok" | "warn">)[state(t)] || "bad"), text: state(t)});
  const dims = (t: Tenant) => Object.entries(t.grants || {}).map(([d, n]) => `${d} ${n}`).join(", ") || "none";
  if (!data.tenants.length)
    fill(tbody, h("tr", {}, h("td", {colspan: "4", class: cell(MUTED),
      text: "No tenants yet: entitlements.tenants is empty (see the widget docs, \"Tenants\")."})));
  const rows = data.tenants.map((t) => h("tr", {"data-tenant": t.tenant, tabindex: "0",
    class: `cursor-pointer ${INK} hover:bg-surface-alt focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-cprimary dark:hover:bg-surface-dark
      data-[on]:bg-cprimary/10`,
    onclick: () => show(t), onkeydown: (e) => { if (e.key === "Enter") show(t); }},
  h("td", {class: cell()}, h("b", {text: t.name}), " ", h("code", {class: "text-xs", text: t.tenant})),
  h("td", {class: cell(), text: t.provider || "—"}),
  h("td", {class: cell(), text: dims(t)}),
  h("td", {class: cell()}, statePill(t))));
  if (rows.length) fill(tbody, ...rows);
  // 15 a page; the search looks through all of them
  const PAGE = 15, nav = h("div");
  tbody.closest("table")!.after(nav);
  let q = "", page = 0;
  const draw = () => {
    const hits = rows.filter((_, i) => { const t = data.tenants[i]; return !q || [t.name, t.tenant, t.provider].join(" ").toLowerCase().includes(q); });
    page = Math.min(page, Math.max(0, Math.ceil(hits.length / PAGE) - 1));
    rows.forEach((tr) => { tr.hidden = true; });
    hits.slice(page * PAGE, (page + 1) * PAGE).forEach((tr) => { tr.hidden = false; });
    fill(nav, pager(hits.length, PAGE, page, (p) => { page = p; draw(); }));
  };
  document.getElementById("tenant-q")!.oninput = (e) => { q = (e.target as HTMLInputElement).value.trim().toLowerCase(); page = 0; draw(); };
  draw();

  async function show(t: Tenant): Promise<void> {
    rows.forEach((tr) => tr.toggleAttribute("data-on", tr.dataset.tenant === t.tenant));
    history.replaceState(null, "", `?tenant=${encodeURIComponent(t.tenant)}`);
    fill(detail, h("p", {class: MUTED, text: "Loading…"}));
    let e: TenantDetail;
    try { e = await get<TenantDetail>(`/tenants/${encodeURIComponent(t.tenant)}`); } catch (err) { fill(detail, h("p", {class: C.err, text: (err as Error).message})); return; }
    const row = (k: string, v: Kid) => [h("dt", {class: `pt-0.5 ${LABEL}`, text: k}), h("dd", {class: `m-0 min-w-0 break-words ${INK}`}, v)];
    const long = (v: string[] | "all"): Kid => (v === "all" ? "all" : !v.length ? "none" : v.length <= 8 ? v.join(", ")
      : h("details", {}, h("summary", {class: "cursor-pointer text-cprimary-500 dark:text-cprimary", text: `${v.length}`}), h("span", {text: v.join(", ")})));
    const note = (text: string) => h("p", {class: `text-xs ${MUTED}`, text});
    fill(detail,
      h("div", {class: "flex flex-wrap items-baseline gap-2.5"}, h("h2", {class: `!m-0 text-lg font-bold ${INK}`, text: e.name}), h("code", {text: e.tenant}), statePill(t)),
      h("p", {class: `mt-1 text-sm ${MUTED}`, text: `From ${t.provider || "?"}${t.external_id ? ` (${t.external_id})` : ""}: change it where it comes from; this page only shows it.`}),
      h("dl", {class: "my-3 grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3.5 gap-y-1.5 text-[13px]"},
        ...row("State", `${state(t)}${t.synced_at ? ` · synced ${t.synced_at.slice(0, 16)}` : ""}`),
        ...row("Valid", `${e.starts || "…"} to ${e.ends || "open-ended"}`),
        ...Object.entries(e.grants).flatMap(([d, v]) => row(d, long(v))),
        ...(Object.keys(e.grants).length ? [] : row("Data grants", "none (it sees nothing that is scoped)")),
        ...row("Columns", e.columns === "all" ? "all" : h("span", {}, long(e.columns), e.hidden_columns ? ` (${e.hidden_columns} governed come back empty)` : "")),
        ...row("Own files", e.files ? filesSummary(e.files) : "none"),
        ...row("Own datasets", e.datasets.length ? `${e.datasets.join(", ")} (schema ${e.data_schema})` : "none"),
        ...row("Widgets", Array.isArray(e.widgets) ? e.widgets.join(", ") : e.widgets),
        ...row("Dashboards", (e.dashboards || []).length
          ? h("ul", {class: "m-0 grid list-none gap-1 p-0"}, ...e.dashboards!.map((d) => h("li", {},
              h("b", {text: d.title}), " ", h("code", {text: d.name}),
              h("span", {class: `text-xs ${MUTED}`, text: ` · ${d.version ? `v${d.version}` : "not published"} · by rule: ${d.rules.join("; ")}`}))))
          : "none (no dashboard's rules match it)")),
      h("h3", {class: `!mb-2 !mt-4 text-[13px] font-semibold ${INK}`, text: "Preview its widgets as this tenant"}),
      state(t) !== "current" ? note("Only a current tenant can be previewed (pages can't get tokens for it either).") :
        h("div", {class: CHIPS}, ...(e.widgets_usable.length ? e.widgets_usable.map((n) => {
          const u = new URL(withRef(`/w/${n}`), location.href);
          u.searchParams.set("_tenant", e.tenant);
          return chip("link", n, {href: u.pathname + u.search});
        }) : [note("no tenant-safe widgets yet")])),
      h("p", {class: `mt-3 text-xs ${MUTED}`, text: `Not for tenants (internal only): ${e.widgets_internal.join(", ") || "none"}.`}));
  }
  const want = new URLSearchParams(location.search).get("tenant");
  const first = data.tenants.find((t) => t.tenant === want) || data.tenants[0];
  if (first) show(first);
}

if (body.dataset.page === "tenants") tenantsPage();
if (body.dataset.page === "sources") sourcesPage();
if (body.dataset.page === "index") index();
if (body.dataset.page === "widget") widgetPage();
