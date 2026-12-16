/** A dashboard's filters as dropdowns ("All", or the widgets' shared default, first): a box on the canvas, a
 *  column in a drawer, a row in the top bar. A filters item shows the filters it lists (else all); a filter with
 *  nothing to offer is left out. Options are the server's list, or (a filter on a widget parameter's lookup)
 *  asked of that lookup, kept to the tenant. */

import type {Filter, ItemSpec} from "../types";
import {el} from "../dom";
import {apiFetch, apiUrl} from "../api";
import type {PgDashboard} from "./element";

type Option = { value: unknown; label?: unknown };
const LIMIT = 100;

export function filtersNode(d: PgDashboard, spec: ItemSpec, where: string): HTMLElement | null {
  const ids = Array.isArray(spec.filters) ? spec.filters : null;
  const filters = (d.dash?.filters || []).filter((f) => (!ids || ids.includes(f.id)) && ((f.values || []).length || f.lookup));
  if (!filters.length) return null;
  const row = where === "top";
  const box = el("div", {class: `filters ${row ? "row" : where === "canvas" ? "box surface" : ""}`, part: "filters",
    role: "group", "aria-label": "Filters"}, where === "canvas" ? el("div", {class: "head", text: "Filters"}) : null);
  for (const f of filters) box.append(filterNode(d, f));
  return box;
}

function filterNode(d: PgDashboard, f: Filter): HTMLElement {
  const sel = el("select", {"data-filter": f.id, "aria-label": f.label || f.id, onchange: () => d.pick(f, sel.value || null)});
  // Left empty, the widgets take their own default: the empty option then says what that is ("Last 12 months"),
  // and the default isn't listed twice; with no shared default, empty means "All".
  // A value without a label: a plain lowercase word reads as one ("north" -> "North", "location_type" -> ...).
  const named = (v: unknown): string => (f.labels && f.labels[String(v)])
    ?? (/^[a-z][a-z_ -]*$/.test(String(v)) ? String(v).charAt(0).toUpperCase() + String(v).slice(1).replace(/_/g, " ") : String(v));
  const dflt = f.default !== undefined && f.default !== null ? String(f.default) : null;
  const all = () => el("option", {value: "", text: dflt !== null ? named(dflt) : "All"});
  const pick = el("span", {class: "pick"}, el("span", {class: "drop"}, sel));
  const setOptions = (rows: Option[]) => {
    const now = d.filterValues[f.id] || "";
    const opts = [all(), ...rows.filter((r) => dflt === null || String(r.value) !== dflt)
      .map((r) => el("option", {value: String(r.value), text: String(r.label ?? r.value)}))];
    if (now && !rows.some((r) => String(r.value) === now)) opts.push(el("option", {value: now, text: d.filterLabels[f.id] || now}));
    sel.replaceChildren(...opts);
    sel.value = now;
    sel.classList.toggle("set", !!now);
  };
  const lookup = f.lookup;
  if (lookup) {
    let search: HTMLInputElement | null = null, timer: ReturnType<typeof setTimeout> | undefined, seq = 0;
    const load = async (q = "", {narrowed = false} = {}) => {
      const mine = ++seq;
      try {
        const u = apiUrl(d, `widgets/${encodeURIComponent(lookup.widget)}/lookup/${encodeURIComponent(lookup.param)}`);
        u.searchParams.set("q", q);
        u.searchParams.set("limit", String(LIMIT));
        for (const [k, v] of Object.entries(d.passParams())) if (k.startsWith("_")) u.searchParams.set(k, String(v));
        // What its options depend on (a Subcategory on its Category): the filters that set those parameters.
        for (const [param, by] of Object.entries(f.depends || {})) {
          const v = d.filterValues[by];
          if (v) u.searchParams.set(`p.${param}`, v);
        }
        const res = await apiFetch(u);
        const rows: unknown = res.ok ? await res.json() : [];
        if (mine !== seq) return;
        const list = Array.isArray(rows) ? rows as Option[] : [];
        // A filter it depends on changed, and the value chosen isn't among the new options: clear it.
        const now = d.filterValues[f.id];
        if (narrowed && now && list.length < LIMIT && !list.some((r) => String(r.value) === now)) {
          d.pick(f, null);
          setOptions(list);
          return;
        }
        setOptions(list);
        // A long list gets a search field beside it (the lookup searches on the server).
        if (!search && list.length >= LIMIT && !q) {
          const field: HTMLInputElement = el("input", {type: "search", placeholder: "Search…", "aria-label": `Search ${f.label || f.id}`,
            oninput: () => { clearTimeout(timer); timer = setTimeout(() => { void load(field.value.trim()); }, 250); }});
          search = field;
          pick.prepend(field);
        }
      } catch { if (mine === seq) setOptions([]); }
    };
    setOptions([]);
    void load();
    if (f.depends) (d.reloads[f.id] ||= []).push(() => { void load(search?.value.trim() || "", {narrowed: true}); });
  } else setOptions((f.values || []).map((v) => ({value: v, label: named(v)})));
  return el("label", {class: "filter", part: "filter"}, el("span", {text: f.label || f.id}), pick);
}
