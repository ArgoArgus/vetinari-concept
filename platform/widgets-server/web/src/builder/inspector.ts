/** The inspector (right): the settings of what is selected (the dashboard, an item, a drawer, the top bar) or
 *  History; the problems under them. */

import {C, asList, fill, field, h, input, option, pill, select, type Ev, type Kid} from "../ui";
import {call, describe} from "./api";
import {GRID, S, derived, emitters, findItem, itemTitle, itemsOf, lay, meta, type Placed} from "./state";
import type {Binding, CanvasItem, EditorFilter, Item, ParamMeta, Rule, WidgetMeta} from "./types";
import {change, duplicate, removeItem, select_} from "./edit";
import {foldButton, folded, rail} from "./page";
import {layers} from "./palette";
import {renderProblems} from "./problems";
import {section, title2, two} from "./panels";
import {openShortcuts} from "./dialogs";
import {historyPanel} from "./history";

export function renderInspector(): void {
  const box = document.getElementById("b-inspector")!;
  const sel = S.sel;
  if (folded.right) {
    const errors = S.problems.filter((p) => p.level === "error").length;
    const what = sel?.kind === "item" ? itemTitle(findItem(sel.id)?.spec || {id: ""}) : sel?.kind === "drawer" ? `${sel.side} drawer`
      : sel?.kind === "top" ? "Top bar" : "Settings";
    fill(box, rail("right", what, errors ? h("span", {class: pill("bad"), text: String(errors), title: `${errors} error${errors > 1 ? "s" : ""}`}) : null));
    return;
  }
  const parts = !sel ? dashboardSettings() : sel.kind === "item" ? itemSettings(sel.id) : sel.kind === "drawer" ? drawerSettings(sel.side)
    : sel.kind === "top" ? topSettings() : historyPanel();
  fill(box, h("div", {class: "-mb-1 flex justify-end"}, foldButton("right", "the settings")),
    S.editor ? null : h("p", {class: `mb-3 rounded-radius bg-surface-alt px-3 py-2 ${C.note} dark:bg-surface-dark`, text: "Read-only: dashboard editors change it."}),
    h("div", {class: "grid grid-cols-[minmax(0,1fr)] gap-3"}, ...parts), h("div", {id: "b-problems", class: "mt-6 grid gap-1.5"}));
  renderProblems();
  if (!S.editor) box.querySelectorAll<HTMLInputElement>("input, select, textarea").forEach((x) => { x.disabled = true; });
  // the Layers list follows the selection, however it was made
  const old = document.querySelector(".js-layers");
  if (old && S.mode === "edit" && !derived()) old.replaceWith(layers());
}

// --- the dashboard ---------------------------------------------------------------------------------

function dashboardSettings(): Kid[] {
  const L = S.layout;
  const basics = [
    field("Title", input({value: L.title || "", onchange: (e: Ev) => change(() => { L.title = e.target.value; })})),
    field("Description (what the host's tabs or menu may show)", h("textarea", {class: `${C.input} min-h-20 resize-y`, rows: 4,
      value: L.description || "", onchange: (e: Ev) => change(() => { L.description = e.target.value; })})),
    field("For", select({onchange: (e: Ev) => change(() => { L.audience = e.target.value as "tenant" | "internal"; })},
      option("tenant", "Tenants (customers' pages)", L.audience === "tenant"), option("internal", "Internal (the team's tools)", L.audience === "internal"))),
    h("p", {class: `-mt-1 ${C.note}`, text: L.audience === "tenant"
      ? "Tenant-safe widgets only; the tenants its rules match see it, through tenant embeds that list it."
      : "Any widget; only internal embeds that list it show it, never a tenant."})];
  const filters: Kid[] = [h("p", {class: C.note, text: "Dropdowns, shown by Filters items (on the canvas, in a drawer or in the top bar). A widget parameter bound to a filter takes the chosen value."})];
  const dims = Object.keys(S.dims);
  const sources = optionSources();
  for (const [i, f] of (L.filters || []).entries()) {
    const from = filterSource(f);
    const opts = f.options;
    const key = opts?.widget ? `${opts.widget}|${opts.param}` : "";
    filters.push(h("div", {class: `${C.card} grid gap-2`},
      two(field("Label", input({value: f.label || "", onchange: (e: Ev) => change(() => { f.label = e.target.value; })})),
        field("Id", input({value: f.id, onchange: (e: Ev) => change(() => {
          const old = f.id, id = e.target.value.trim();
          f.id = id;
          for (const dev of Object.values(S.layout.layouts)) for (const it of itemsOf(dev)) {   // follow the rename
            for (const b of Object.values(it.spec.params || {})) if (b && "filter" in b && b.filter === old) b.filter = id;
            if (Array.isArray(it.spec.filters)) it.spec.filters = it.spec.filters.map((x) => (x === old ? id : x));
          }
        })}))),
      field("Options", select({onchange: (e: Ev) => change(() => {
        const [widget, param] = e.target.value.split("|");
        if (widget) f.options = {widget, param}; else delete f.options;
      })}, option("", "Automatic", !key),
      ...sources.map((o) => option(`${o.widget}|${o.param}`, o.text, `${o.widget}|${o.param}` === key)),
      opts && key && !sources.some((o) => `${o.widget}|${o.param}` === key) ? option(key, `${opts.widget} · ${opts.param}`, true) : null)),
      field("Kept to the tenant's grants in", select({onchange: (e: Ev) => change(() => { if (e.target.value) f.dimension = e.target.value; else delete f.dimension; })},
        option("", "no dimension", !f.dimension),
        ...[...new Set([...dims, f.dimension])].filter((d): d is string => !!d).map((d) => option(d, d, d === f.dimension)))),
      h("p", {class: `text-xs ${from ? C.muted : "text-cdeepOrange"}`, text: from ? `Offers: ${from}.`
        : "Offers nothing yet: bind a widget parameter to it, pick its options, or a dimension."}),
      S.editor ? h("button", {type: "button", class: `${C.icon} absolute right-2 top-2`, title: "Remove this filter", "aria-label": "Remove this filter", text: "✕",
        onclick: () => change(() => { (L.filters || []).splice(i, 1); })}) : null));
  }
  if (S.editor) filters.push(h("div", {}, h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "+ Filter", onclick: () => change(() => {
    const taken = new Set((L.filters || []).map((x) => x.id));
    let id = "filter", n = 2;
    while (taken.has(id)) id = `filter${n++}`;
    (L.filters ||= []).push({id, label: "Filter"});
  })})));
  const rules = S.layout.audience === "tenant" ? (S.dash?.assignments || []).length : 0;
  return [...title2("Dashboard", "Select an item on the canvas, in a drawer or in Layers to change it."),
    section("d-basics", "Basics", ...basics),
    section("d-filters", `Filters · ${(L.filters || []).length}`, ...filters),
    section("d-export", L.export?.pdf ? "Export · PDF" : "Export · off", ...exportSettings()),
    section("d-who", S.layout.audience === "tenant" ? `Who sees it · ${rules} rule${rules === 1 ? "" : "s"}` : "Who sees it", ...whoSeesIt())];
}

/** Export: whether viewers get an Export button (a PDF of what they see, in their filters), its page, and the
 *  widgets left out unless the viewer ticks them. */
function exportSettings(): Kid[] {
  const L = S.layout;
  const ex = L.export;
  const out: Kid[] = [h("label", {class: C.check}, h("input", {type: "checkbox", class: "accent-cprimary", checked: !!ex?.pdf,
    onchange: (e: Ev) => change(() => { if (e.target.checked) L.export = {...(L.export || {}), pdf: true}; else delete L.export; })}),
    "Viewers can export it as a PDF"),
  h("p", {class: C.note, text: ex?.pdf
    ? "An Export button at the top bar's end: they pick the filters, the widgets and the page, and get a PDF of what they see."
    : "Off: no Export button, and the page's script can't export it either."})];
  if (!ex?.pdf) return out;
  out.push(field("Page", select({onchange: (e: Ev) => change(() => {
    if (e.target.value === "portrait") ex.orientation = "portrait"; else delete ex.orientation;
  })}, option("landscape", "Landscape", ex.orientation !== "portrait"), option("portrait", "Portrait", ex.orientation === "portrait"))));
  const widgets = (L.layouts.desktop?.canvas || []).filter((c) => !!c.widget);
  if (widgets.length) {
    const leave = new Set(ex.leave_out || []);
    out.push(h("p", {class: `mt-1 ${C.note}`, text: "In the PDF unless left out here (viewers can still tick them):"}),
      h("div", {class: "flex flex-wrap gap-x-4 gap-y-1"}, ...widgets.map((c) => h("label", {class: C.check},
        h("input", {type: "checkbox", class: "accent-cprimary", checked: !leave.has(c.id), onchange: (e: Ev) => change(() => {
          const set = new Set(ex.leave_out || []);
          if (e.target.checked) set.delete(c.id); else set.add(c.id);
          if (set.size) ex.leave_out = [...set]; else delete ex.leave_out;
        })}), typeof c.attrs?.header === "string" && c.attrs.header !== "none" ? c.attrs.header : itemTitle(c)))));
  }
  return out;
}

function whoSeesIt(): Kid[] {
  const out: Kid[] = [];
  const listing = S.embeds.filter((e) => (e.dashboards || []).some((n) => n === "*" || n === S.name));
  if (S.layout.audience !== "tenant") {
    out.push(h("p", {class: C.note, text: "Internal: shown only through internal (unscoped) embeds that list it, never to a tenant."}));
  } else {
    const rules = S.dash?.assignments || [];
    out.push(rules.length ? h("div", {class: `divide-y ${C.line} divide-outline dark:divide-outline-dark`}, ...rules.map((a) => h("div", {class: "flex items-center justify-between gap-2 py-2"},
      h("span", {class: `text-[13px] ${C.ink}`, text: a.describe || describe(a.rule)}),
      S.editor ? h("button", {type: "button", class: `${C.danger} ${C.small}`, text: "Remove", onclick: async () => {
        await call("DELETE", `/dashboards/${encodeURIComponent(S.name)}/rules/${a.id}`);
        await reloadRules();
      }}) : null))) : h("p", {class: C.note, text: "No rules yet: no tenant sees it."}));
    if (S.editor) out.push(ruleForm());
  }
  out.push(h("p", {class: C.note}, listing.length ? `Embeds that list it: ${listing.map((e) => e.name).join(", ")}.`
    : ["No embed lists it yet (", h("code", {class: C.code, text: `task ctl -- add-embed NAME --dashboard ${S.name}`}), ")."]));
  return out;
}

async function reloadRules(): Promise<void> {
  const d = await call("GET", `/dashboards/${encodeURIComponent(S.name)}`);
  if (S.dash) S.dash.assignments = d.assignments;
  renderInspector();
}

/** A rule for who sees a tenant dashboard: tenants (any of), a provider, granted values; checked, then added. */
function ruleForm(): HTMLElement {
  const tenants = select({multiple: true, size: Math.min(4, Math.max(2, S.tenants.length))},
    ...S.tenants.map((t) => option(t.tenant, `${t.name} (${t.tenant})`)));
  const provider = select({}, option("", "any provider"), ...S.providers.map((p) => option(p, p)));
  const grants = h("div", {class: "grid gap-2"});
  const addGrant = () => {
    const dim = select({class: `${C.field} flex-1`}, ...Object.keys(S.dims).map((d) => option(d, d)));
    const val = select({class: `${C.field} flex-1`});
    const refill = () => fill(val, ...(S.dims[dim.value] || []).map((v) => option(v, v)));
    dim.onchange = refill;
    refill();
    const exactly = h("input", {type: "checkbox", class: "accent-cprimary"});
    grants.append(h("div", {class: "flex flex-wrap items-center gap-1.5", "data-grant": "1"}, dim, h("span", {class: C.note, text: "has"}), val,
      h("label", {class: C.check, title: "Only tenants granted this value by name (not those granted all of the dimension)"}, exactly, "exactly"),
      h("button", {type: "button", class: C.icon, title: "Remove", "aria-label": "Remove this condition", text: "✕",
        onclick: (e) => e.currentTarget.closest("[data-grant]")?.remove()})));
  };
  const result = h("p", {class: "text-xs"});
  const rule = (): Rule => {
    const r: Rule = {};
    const ts = [...tenants.selectedOptions].map((o) => o.value);
    if (ts.length) r.tenants = ts;
    if (provider.value) r.provider = provider.value;
    const gs = [...grants.querySelectorAll("[data-grant]")].map((row) => {
      const [d, v] = row.querySelectorAll("select");
      return {dimension: d.value, value: v.value, ...(row.querySelector("input")?.checked ? {exactly: true} : {})};
    }).filter((g) => g.value);
    if (gs.length) r.grants = gs;
    return r;
  };
  const check = async (): Promise<boolean> => {
    const r = await call<{ ok: boolean; problem?: string; tenants: { name: string }[] }>("POST", "/dashboards/rule-check", {rule: rule()});
    result.className = `text-xs ${r.ok ? C.ink : "text-danger"}`;
    result.textContent = !r.ok ? r.problem || "" : r.tenants.length ? `Matches now: ${r.tenants.map((t) => t.name).join(", ")}` : "Matches no current tenant.";
    return r.ok;
  };
  return h("div", {class: `${C.card} grid gap-2.5`},
    h("b", {class: `text-xs ${C.ink}`, text: "Add a rule (every condition must hold)"}),
    field("Tenants (any of)", tenants), field("Provider", provider),
    h("span", {class: C.note, text: "Granted values"}), grants,
    h("div", {class: "flex flex-wrap gap-1.5"},
      h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "+ Granted value", onclick: addGrant}),
      h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "Check", onclick: () => { void check(); }}),
      h("button", {type: "button", class: `${C.primary} ${C.small}`, text: "Add rule", onclick: async () => {
        if (!(await check())) return;
        try { await call("POST", `/dashboards/${encodeURIComponent(S.name)}/rules`, {rule: rule()}); await reloadRules(); }
        catch (e) { result.className = "text-xs text-danger"; result.textContent = (e as Error).message; }
      }})),
    result);
}

/** Where a filter's options come from, in words (as the server works it out: dashboards.options_source). */
function filterSource(f: EditorFilter): string | null {
  const param = (w: string | undefined, n: string) => (meta(w)?.params || []).find((q) => q.name === n);
  const opts = f.options;
  if (opts?.widget) {
    const q = param(opts.widget, opts.param);
    return !q ? "a parameter that isn't there" : q.choices?.length ? `${q.choices.length} choices of ${opts.widget} · ${q.name}`
      : q.has_lookup ? `the server: ${opts.widget} · ${q.name}'s lookup` : `${opts.widget} · ${q.name}: no choices or lookup`;
  }
  const bound = itemsOf(lay("desktop")).flatMap((i) => Object.entries(i.spec.params || {})
    .filter(([, b]) => !!b && "filter" in b && b.filter === f.id).map(([n]) => ({w: i.spec.widget, q: param(i.spec.widget, n)})))
    .filter((x): x is { w: string | undefined; q: ParamMeta } => !!x.q);
  const choices = [...new Set(bound.flatMap((x) => (x.q.choices || []).map(String)))];
  if (choices.length) return `${choices.length} choices of the bound parameters${f.dimension ? `, kept to each tenant's ${f.dimension}` : ""}`;
  const lk = bound.find((x) => x.q.has_lookup);
  if (lk) return `the server: ${lk.w} · ${lk.q.name}'s lookup (each tenant's own)`;
  if (f.dimension) return `the values granted in ${f.dimension} (${(S.dims[f.dimension] || []).length} now)`;
  return null;
}

/** Widget parameters that can give a filter its options: ones with choices or a server-side lookup. */
function optionSources(): { widget: string; param: string; text: string }[] {
  const out: { widget: string; param: string; text: string }[] = [];
  for (const m of S.widgets.values()) {
    if (S.layout.audience === "tenant" && !m.tenant) continue;
    for (const q of m.params || []) if (q.choices?.length || q.has_lookup) out.push({widget: m.name, param: q.name,
      text: `${m.title} · ${q.label || q.name} (${q.choices?.length ? `${q.choices.length} choices` : "lookup"})`});
  }
  return out.sort((a, b) => a.text.localeCompare(b.text));
}

// --- an item ------------------------------------------------------------------------------------------

function itemSettings(id: string): Kid[] {
  const found = findItem(id);
  if (!found) { S.sel = null; return dashboardSettings(); }
  const {spec, where} = found;
  const m = meta(spec.widget);
  const out: Kid[] = [...title2(itemTitle(spec), [h("code", {class: C.code, text: spec.widget || "filters"}),
    ` · in ${where === "canvas" ? "the canvas" : where === "top" ? "the top bar" : `the ${where.replace("/", " drawer, state ")}`}`]),
  m?.description ? h("p", {class: C.note, text: m.description}) : null,
  !m && spec.widget ? h("p", {class: C.err, text: "This widget isn't on main any more."}) : null,
  field("Item id (what other items and drawer states refer to)", input({value: spec.id, onchange: (e: Ev) => change(() => {
    const old = spec.id, newIdValue = e.target.value.trim();
    spec.id = newIdValue;
    S.sel = {kind: "item", id: newIdValue};
    const rename = (from: string | string[]) => (Array.isArray(from) ? from.map((f) => (f === old ? newIdValue : f)) : from === old ? newIdValue : from);
    for (const i of itemsOf(lay())) for (const b of Object.values(i.spec.params || {}))   // follow the rename
      if (b && "from" in b) b.from = rename(b.from);
    for (const side of ["left", "right"] as const) for (const st of lay()[side]?.states || [])
      if (st.when) st.when.from = rename(st.when.from);
  })}))];
  const place: Kid[] = [], look: Kid[] = [], params: Kid[] = [];
  if (where === "canvas") {
    const c = spec as CanvasItem;
    const num = (k: "x" | "y" | "w" | "h" | "z", min: number, max: number) => input({type: "number", min, max, value: c[k],
      onchange: (e: Ev) => change(() => { (c as unknown as Record<string, unknown>)[k] = Math.max(min, Math.min(max, +e.target.value || 0)); })});
    const hKind = typeof c.h === "number" ? "rows" : c.h;
    place.push(h("div", {class: "grid grid-cols-4 gap-2"},
      field("x (col)", num("x", 0, GRID - 1)), field("y (row)", num("y", 0, 9999)), field("w (cols)", num("w", 1, GRID)),
      field("height", select({onchange: (e: Ev) => change(() => { c.h = e.target.value === "rows" ? 40 : e.target.value as "fill" | "auto"; })},
        ...([["rows", "rows"], ["fill", "fill"], ["auto", "auto"]] as const).map(([v, t]) => option(v, t, v === hKind))))),
    h("div", {class: "grid grid-cols-4 items-end gap-2"},
      typeof c.h === "number" ? field("h (rows)", num("h", 1, 9999)) : null, field("layer", num("z", 0, 99)),
      S.editor ? h("div", {class: "col-span-2"}, layering(c)) : null));
  }
  if (spec.kind === "filters") params.push(...filtersPick(spec));
  if (spec.widget) {
    const A = (spec.attrs ||= {});
    const flag = (k: string, label: string) => h("label", {class: C.check}, h("input", {type: "checkbox", class: "accent-cprimary", checked: !!A[k],
      onchange: (e: Ev) => change(() => { if (e.target.checked) A[k] = true; else delete A[k]; })}), label);
    const header = typeof A.header === "string" ? A.header : "";
    // Its own buttons (actions="view save"): view it larger in a modal, save it as a PNG.
    const acts = () => (typeof A.actions === "string" ? A.actions.split(/\s+/).filter(Boolean) : []);
    const act = (k: string, label: string) => h("label", {class: C.check}, h("input", {type: "checkbox", class: "accent-cprimary",
      checked: acts().includes(k), onchange: (e: Ev) => change(() => {
        const next = ["view", "save"].filter((x) => (x === k ? e.target.checked : acts().includes(x)));
        if (next.length) A.actions = next.join(" "); else delete A.actions;
      })}), label);
    look.push(h("div", {class: "flex flex-wrap gap-4"}, flag("fill", "fill its space (maps)"), flag("frameless", "no frame")),
      h("div", {class: "flex flex-wrap gap-4"}, act("view", "view larger button"), act("save", "save as PNG button")),
      two(field("Header", select({onchange: (e: Ev) => change(() => {
        if (e.target.value === "custom") A.header = (m && m.title) || spec.widget;
        else if (e.target.value) A.header = e.target.value; else delete A.header;
      })},
      option("", "the widget's title"), option("custom", "my own words", !!header && header !== "none"),
      option("none", "none", header === "none"))),
      field("Map buttons", select({onchange: (e: Ev) => change(() => { if (e.target.value) A["map-controls"] = e.target.value; else delete A["map-controls"]; })},
        ...["", "top-left", "top-right", "bottom-left", "bottom-right"].map((v) => option(v, v || "default (top right)", (A["map-controls"] || "") === v))))));
    // A header in the dashboard's own words (a widget's title is the gallery's: "Demo category mix")
    if (header && header !== "none")
      look.push(field("Header text", h("input", {class: C.input, value: header, maxlength: 80,
        onchange: (e: Ev) => change(() => { const v = e.target.value.trim(); if (v) A.header = v; else delete A.header; })})));
    params.push(...paramEditors(spec, m));
  }
  const needed = (m?.params || []).filter((q) => q.required && !(spec.params || {})[q.name] && !(spec.params || {})["*"]).length;
  if (place.length) out.push(section("i-place", "Place", ...place));
  if (look.length) out.push(section("i-look", "Look", ...look));
  if (params.length) out.push(spec.kind === "filters" ? section("i-filters", "Shows", ...params)
    : section("i-params", `Parameters${needed ? ` · ${needed} needed` : ""}`, ...params));
  if (S.editor) out.push(h("div", {class: "mt-2 flex flex-wrap gap-2"},
    h("button", {type: "button", class: `${C.btn} ${C.small}`, title: "Ctrl+D", text: "Duplicate", onclick: () => duplicate(spec.id)}),
    h("button", {type: "button", class: `${C.danger} ${C.small}`, title: "Delete", text: "Remove", onclick: () => removeItem(spec.id)})),
  h("p", {class: C.note}, "Delete removes it, Ctrl+D duplicates it, arrows move it. ",
    h("button", {type: "button", class: "text-cprimary-500 underline-offset-2 hover:underline dark:text-cprimary", text: "All shortcuts (?)",
      onclick: () => openShortcuts()})));
  return out;
}

/** A filters item's settings: which of the dashboard's filters it shows (all, or the ones ticked). */
function filtersPick(spec: Item): Kid[] {
  const all = S.layout.filters || [];
  if (!all.length) return [h("p", {class: C.note, text: "The dashboard has no filters yet: add them in the dashboard's settings (Esc), then bind widget parameters to them."})];
  const on = (f: EditorFilter) => !Array.isArray(spec.filters) || spec.filters.includes(f.id);
  return [h("p", {class: C.note, text: "Each filter is a dropdown. Untick the ones another filters item shows (the top bar, a drawer)."}),
    h("div", {class: "flex flex-wrap gap-x-3 gap-y-1"}, ...all.map((f) => h("label", {class: C.check},
      h("input", {type: "checkbox", class: "accent-cprimary", checked: on(f), onchange: (e: Ev) => change(() => {
        const set = new Set(all.filter(on).map((x) => x.id));
        if (e.target.checked) set.add(f.id); else set.delete(f.id);
        if (set.size === all.length) delete spec.filters; else spec.filters = all.map((x) => x.id).filter((id) => set.has(id));
      })}), f.label || f.id)))];
}

/** Front, forward, backward, back: what covers what on the canvas. */
function layering(spec: CanvasItem): HTMLElement {
  const canvas = () => lay().canvas || [];
  const zs = () => canvas().map((c) => c.z || 0);
  const step = (d: 1 | -1) => change(() => {
    // swap places with the nearest item in front (d = 1) or behind (d = -1)
    const others = canvas().filter((c) => c !== spec).sort((a, b) => d * ((a.z || 0) - (b.z || 0)));
    const next = others.find((c) => (d > 0 ? (c.z || 0) >= (spec.z || 0) : (c.z || 0) <= (spec.z || 0)));
    if (!next) return;
    const z = spec.z || 0;
    spec.z = next.z || 0;
    next.z = z === spec.z ? z - d : z;
    const low = Math.min(...zs());
    if (low < 0) for (const c of canvas()) c.z = (c.z || 0) - low;      // keep layers 0 and up
  });
  const b = (text: string, title: string, onclick: () => void) => h("button", {type: "button", class: `${C.segBtn} px-2 py-1 text-xs`, text, title, onclick});
  return h("span", {class: C.seg, title: "Layer: what covers what on the canvas"},
    b("⤒", "To the front", () => change(() => { spec.z = Math.max(0, ...zs()) + 1; })),
    b("↑", "Forward", () => step(1)), b("↓", "Backward", () => step(-1)),
    b("⤓", "To the back", () => change(() => {
      for (const c of canvas()) if (c !== spec) c.z = (c.z || 0) + 1;
      spec.z = 0;
    })));
}

/** A widget's parameters: each not set, a fixed value, a filter's choice, or what is selected in other items; and
 *  "everything selected in…" (*). */
function paramEditors(spec: Item, m: WidgetMeta | undefined): Kid[] {
  if (!m) return [];
  const P = (spec.params ||= {});
  const out: Kid[] = [];
  const others = (param: string | null) => emitters(param).filter((i) => i.spec.id !== spec.id);
  const checks = (items: Placed[], isOn: (i: Placed) => boolean, toggle: (i: Placed, on: boolean) => void) =>
    h("div", {class: "flex flex-wrap gap-x-3 gap-y-1"}, ...items.map((i) =>
      h("label", {class: C.check}, h("input", {type: "checkbox", class: "accent-cprimary", checked: isOn(i), onchange: (e: Ev) => toggle(i, e.target.checked)}), i.spec.id)));
  const setOf = (v: string | string[], add: boolean, id: string): string | string[] => {
    const set = new Set(asList(v));
    if (add) set.add(id); else set.delete(id);
    return set.size === 1 ? [...set][0] : [...set];
  };
  for (const p of m.params || []) {
    const b = P[p.name];
    let detail: Kid = null;
    if (b && "value" in b) {
      detail = (p.choices || []).length
        ? select({onchange: (e: Ev) => change(() => { b.value = e.target.value; })}, ...(p.choices || []).map((c) => option(c, c, String(c) === String(b.value))))
        : input({value: b.value ?? "", placeholder: p.example ?? "", onchange: (e: Ev) => change(() => { b.value = e.target.value; })});
    } else if (b && "filter" in b) {
      detail = select({onchange: (e: Ev) => change(() => { b.filter = e.target.value; })},
        ...(S.layout.filters || []).map((f) => option(f.id, f.label || f.id, f.id === b.filter)));
    } else if (b && "from" in b) {
      const srcs = others(p.name);
      detail = srcs.length ? checks(srcs, (i) => asList(b.from).includes(i.spec.id), (i, on) => change(() => { b.from = setOf(b.from, on, i.spec.id); }))
        : h("span", {class: C.note, text: `no item here emits ${p.name}`});
    }
    const mode = !b ? "" : "value" in b ? "value" : "filter" in b ? "filter" : "from";
    out.push(h("div", {class: `${C.card} grid gap-2`},
      h("div", {class: "flex items-baseline justify-between gap-2"}, h("b", {class: `text-[13px] ${C.ink}`, text: p.label || p.name}),
        h("code", {class: C.code, text: p.name}), p.required ? h("span", {class: pill(b ? "" : "warn"), text: "needed"}) : null),
      select({onchange: (e: Ev) => change(() => {
        const v = e.target.value;
        if (!v) delete P[p.name];
        else if (v === "value") P[p.name] = {value: p.default ?? (p.choices || [])[0] ?? ""};
        else if (v === "filter") P[p.name] = {filter: (S.layout.filters || [])[0]?.id || ""};
        else P[p.name] = {from: others(p.name)[0]?.spec.id || ""};
      })},
      option("", "not set", !mode),
      option("value", "a fixed value", mode === "value"),
      option("filter", "a filter's choice", mode === "filter", !(S.layout.filters || []).length),
      option("from", "what is selected in…", mode === "from", !others(p.name).length)),
      detail));
  }
  const star = P["*"] as (Binding & { from?: string | string[] }) | null | undefined;
  const any = others(null);
  if (any.length) out.push(h("div", {class: `${C.card} grid gap-2`},
    h("div", {class: "flex items-baseline justify-between gap-2"}, h("b", {class: `text-[13px] ${C.ink}`, text: "Everything selected in…"}), h("code", {class: C.code, text: "*"})),
    h("p", {class: C.note, text: "Takes every parameter those items emit that this widget accepts (a ward, or a drawn area)."}),
    checks(any, (i) => !!star && asList(star.from).includes(i.spec.id), (i, on) => change(() => {
      const from = setOf(star?.from || [], on, i.spec.id);
      if (!asList(from).length) delete P["*"]; else P["*"] = {from};
    }))));
  return out;
}

// --- a drawer, the top bar ----------------------------------------------------------------------------

function topSettings(): Kid[] {
  if (!lay().top) { S.sel = null; return dashboardSettings(); }
  return [...title2("Top bar", "A bar fixed across the top of the dashboard, above the canvas and the drawers. It holds filters, in a row."),
    h("p", {class: C.note, text: "Drag Filters from the palette onto it; a filters item's settings say which filters it shows. With nothing to offer, the bar is left out."}),
    S.editor ? h("div", {}, h("button", {type: "button", class: `${C.danger} ${C.small}`, text: "Remove top bar",
      onclick: () => change(() => { delete lay().top; S.sel = null; })})) : null];
}

function drawerSettings(side: "left" | "right"): Kid[] {
  const dr = lay()[side];
  if (!dr) { S.sel = null; return dashboardSettings(); }
  const out: Kid[] = [...title2(`${side === "left" ? "Left" : "Right"} drawer`,
    "A panel at the side; what it shows (its state) follows what is selected. On a phone it becomes a bottom sheet."),
  section("r-size", "Size and place", h("div", {class: "grid grid-cols-3 gap-2"},
    field("Width (px)", input({type: "number", min: 160, max: 800, value: dr.width || 380,
      onchange: (e: Ev) => change(() => { dr.width = Math.max(160, Math.min(800, +e.target.value || 380)); })})),
    field("Sits", select({onchange: (e: Ev) => change(() => { dr.mode = e.target.value as "push" | "overlay"; })},
      option("overlay", "over the canvas", dr.mode !== "push"), option("push", "beside it", dr.mode === "push"))),
    field("At first", select({onchange: (e: Ev) => change(() => { dr.open = e.target.value === "open"; })},
      option("open", "open", dr.open !== false), option("closed", "closed", dr.open === false)))))];
  const states: Kid[] = [];
  const sources = emitters(null);
  for (const [i, st] of dr.states.entries()) {
    const w = st.when;
    const params = [...new Set(asList(w?.from).flatMap((f) => meta(findItem(f)?.spec.widget)?.emits || []))];
    const ticks = (items: { value: string; label: string }[], isOn: (x: { value: string }) => boolean, onToggle: (x: { value: string }, on: boolean) => void) =>
      h("div", {class: "flex flex-wrap gap-x-3 gap-y-1"}, ...items.map((x) =>
        h("label", {class: C.check}, h("input", {type: "checkbox", class: "accent-cprimary", checked: isOn(x), onchange: (e: Ev) => onToggle(x, e.target.checked)}), x.label)));
    const toggle = (key: "from" | "param") => (x: { value: string }, on: boolean) => change(() => {
      if (!st.when) return;
      const set = new Set(asList(st.when[key]));
      if (on) set.add(x.value); else set.delete(x.value);
      st.when[key] = set.size === 1 ? [...set][0] : [...set];
    });
    states.push(h("div", {class: `${C.card} grid gap-2`},
      two(field("Id", input({value: st.id, onchange: (e: Ev) => change(() => { const v = e.target.value.trim(); if (S.tab[side] === st.id) S.tab[side] = v; st.id = v; })})),
        field("Title (at the top)", input({value: st.title || "", onchange: (e: Ev) => change(() => { st.title = e.target.value; })}))),
      !w ? h("p", {class: C.note, text: "The default state: shown when nothing (else) is selected, and by the back button."})
        : h("div", {class: "grid gap-1.5"},
          h("span", {class: C.note, text: "Shown when something is selected in:"}),
          ticks(sources.map((s) => ({value: s.spec.id, label: s.spec.id})), (x) => asList(w.from).includes(x.value), toggle("from")),
          h("span", {class: C.note, text: "…that sets:"}),
          ticks(params.map((p) => ({value: p, label: p})), (x) => asList(w.param).includes(x.value), toggle("param"))),
      S.editor && w ? h("div", {}, h("button", {type: "button", class: `${C.danger} ${C.small}`, text: "Remove state",
        onclick: () => change(() => { dr.states.splice(i, 1); })})) : null));
  }
  if (S.editor) states.push(h("div", {class: "flex flex-wrap gap-2"},
    h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "+ State", disabled: !sources.length ? true : null,
      title: sources.length ? null : "Nothing on this layout emits a selection yet", onclick: () => change(() => {
        const s = sources[0];
        const taken = new Set(dr.states.map((x) => x.id));
        let id = "selected", n = 2;
        while (taken.has(id)) id = `selected${n++}`;
        dr.states.push({id, title: "", when: {from: s.spec.id, param: (meta(s.spec.widget)?.emits || [])[0]}, items: []});
        S.tab[side] = id;
      })}),
    h("button", {type: "button", class: `${C.danger} ${C.small}`, text: "Remove drawer", onclick: () => change(() => { delete lay()[side]; S.sel = null; })})));
  out.push(section("r-states", `States · ${dr.states.length}`, ...states));
  return out;
}
