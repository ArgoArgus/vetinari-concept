/** The palette (left): the widgets to add (search, chips, categories), and Layers (every item, front to back, to
 *  select one even when it is covered); dragging a widget onto the canvas, the top bar or a drawer state. */

import {C, fill, h, input, type Kid} from "../ui";
import {GRID, S, derived, itemsOf, itemTitle, lay, meta, newId, stateLabel} from "./state";
import type {CanvasItem, Item, WidgetMeta} from "./types";
import {change, removeItem, select_} from "./edit";
import {foldButton, folded, rail} from "./page";
import {heading} from "./panels";

/** What a palette entry adds: a widget, or a filters item. */
type NewItem = { widget: string } | { kind: "filters" };

export function renderPalette(): void {
  const box = document.getElementById("b-palette")!;
  if (folded.left && S.mode === "edit") { fill(box, rail("left", "Add and layers")); return; }
  if (S.mode !== "edit" || derived()) {
    fill(box, h("p", {class: C.note, text: S.mode !== "edit" ? "Previewing: switch to Edit to change it."
      : "This device follows the desktop layout: lay it out by hand to change it."}));
    return;
  }
  const count = itemsOf(lay()).length;
  const tabs = h("div", {class: "mb-3 flex items-center gap-2"}, h("div", {class: `${C.seg} flex flex-1`},
    ...([["add", "Add"], ["layers", `Layers · ${count}`]] as const).map(([v, text]) => h("button", {type: "button",
      class: `${C.segBtn} flex-1`, "aria-pressed": String(S.left === v), text, onclick: () => { S.left = v; renderPalette(); }}))),
  foldButton("left", "the palette"));
  if (S.left === "layers") { fill(box, tabs, layers()); return; }
  // Finding a widget among hundreds: words (all must match: name, title, category, tags, kind, description),
  // chips (connects here, not used yet, a kind, internal ones on a tenant dashboard), categories that fold.
  const P = (S.pal ||= {q: "", connects: false, unused: false, kind: "", internal: false, open: new Set()});
  const q = input({type: "search", placeholder: "Search widgets…  ( / )", "aria-label": "Search widgets", value: P.q,
    class: `${C.input} js-pal-search`});
  const chipsBox = h("div", {class: "mt-2 flex flex-wrap gap-1.5"});
  const countLine = h("p", {class: `mt-1.5 ${C.note}`});
  const list = h("div", {class: "mt-2 grid grid-cols-[minmax(0,1fr)] gap-1.5"});
  const all = [...S.widgets.values()];
  const tenantDash = S.layout.audience === "tenant";
  // What this dashboard can feed a widget: parameters its filters set, and what its widgets emit.
  const used = new Set(itemsOf(lay()).map((i) => i.spec.widget).filter(Boolean));
  const fed = new Set<string>();
  for (const {spec} of itemsOf(lay())) {
    for (const [name, b] of Object.entries(spec.params || {})) if (b && "filter" in b && b.filter) fed.add(name);
    for (const e of meta(spec.widget)?.emits || []) fed.add(e);
  }
  const connects = (m: WidgetMeta) => (m.params || []).some((p) => fed.has(p.name));
  const kinds = [...new Set(all.map((m) => m.kind).filter((k): k is string => !!k))].sort();
  const chip = (label: string, on: boolean, toggle: () => void, title: string) => h("button", {type: "button", title, "aria-pressed": String(on),
    class: `rounded-full border ${C.line} px-2.5 py-0.5 text-[11px] font-medium ${C.muted} transition-colors hover:bg-black/5
      dark:hover:bg-white/10 aria-pressed:border-cprimary aria-pressed:bg-cprimary/15 aria-pressed:text-cprimary-600
      dark:aria-pressed:text-cprimary`, text: label, onclick: () => { toggle(); draw(); }});
  const draw = () => {
    const words = P.q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const hay = (m: WidgetMeta) => [m.name, m.title, m.category, m.kind, ...(m.tags || []), m.description].join(" ").toLowerCase();
    const shown = all.filter((m) => (!words.length || words.every((w) => hay(m).includes(w)))
      && (!P.connects || connects(m)) && (!P.unused || !used.has(m.name)) && (!P.kind || m.kind === P.kind)
      && (!tenantDash || P.internal || m.tenant));
    const titleHit = (m: WidgetMeta) => (words.length && words.every((w) => m.title.toLowerCase().includes(w)) ? 1 : 0);
    fill(chipsBox,
      fed.size ? chip("Connects here", P.connects, () => { P.connects = !P.connects; },
        "Widgets taking a parameter this dashboard's filters set or its widgets emit") : null,
      chip("Not used yet", P.unused, () => { P.unused = !P.unused; }, "Leave out the widgets already on this dashboard"),
      ...kinds.map((k) => chip(k, P.kind === k, () => { P.kind = P.kind === k ? "" : k; }, `Only ${k} widgets`)),
      tenantDash ? chip("Show internal", P.internal, () => { P.internal = !P.internal; },
        "Internal widgets can't go on a tenant dashboard; show them anyway") : null);
    countLine.textContent = shown.length === all.length ? `${all.length} widget${all.length === 1 ? "" : "s"}`
      : `Showing ${shown.length} of ${all.length}`;
    const groups = new Map<string, WidgetMeta[]>();
    for (const m of shown) {
      const c = m.category || "Other";
      if (!groups.has(c)) groups.set(c, []);
      groups.get(c)!.push(m);
    }
    // Folding by default only helps when there is a lot to scroll past: several categories, many widgets.
    const filtering = !!(words.length || P.connects || P.unused || P.kind) || groups.size < 2 || shown.length <= 40;
    const out: Kid[] = [];
    if (!words.length || "filters dropdowns layout".includes(words.join(" ")))
      out.push(heading("Layout"), palItem({kind: "filters"}, "Filters", "dropdowns: canvas, drawer or top bar"));
    for (const [cat, ms] of [...groups.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
      // A big category starts folded until a search or a chip narrows the list; a click opens or folds it.
      const open = filtering || ms.length <= 12 ? !P.open.has(`-${cat}`) : P.open.has(cat);
      out.push(h("button", {type: "button", class: `${C.section} flex w-full items-center justify-between text-left hover:text-on-surface-strong
        dark:hover:text-on-surface-dark-strong`, "aria-expanded": String(open), onclick: () => {
        const key = filtering || ms.length <= 12 ? `-${cat}` : cat;
        if (P.open.has(key)) P.open.delete(key); else P.open.add(key);
        draw();
      }}, h("span", {text: `${cat} · ${ms.length}`}), h("span", {class: open ? "rotate-90 transition-transform" : "transition-transform", text: "›"})));
      if (!open) continue;
      ms.sort((a, b) => (titleHit(b) - titleHit(a)) || a.title.localeCompare(b.title));
      for (const m of ms) {
        const off = tenantDash && !m.tenant;
        const sub = off ? "internal only: not on a tenant dashboard"
          : [m.name, m.kind, used.has(m.name) ? "on it" : null, connects(m) ? "connects" : null].filter(Boolean).join(" · ");
        out.push(palItem({widget: m.name}, m.title, sub, off));
      }
    }
    if (!shown.length) out.push(h("p", {class: C.note, text: "No widget matches: try fewer words, or turn a chip off."}));
    fill(list, ...out);
  };
  q.oninput = () => { P.q = q.value; draw(); };
  draw();
  fill(box, tabs, q, chipsBox, countLine,
    S.editor ? h("p", {class: `mt-1 ${C.note}`, text: "Drag onto the canvas or into a drawer, or press +."}) : null, list);
}

/** Every item of this layout, front to back, then each drawer's states: select one even when it's covered. */
export function layers(): HTMLElement {
  const L = lay();
  const sel = S.sel;
  const row = (spec: Item, depth = 0) => h("div", {
    class: `group flex cursor-pointer items-center gap-2 rounded-radius py-1 pr-1 text-[13px] ${C.ink} hover:bg-surface-alt dark:hover:bg-surface-dark
      data-[sel]:bg-cprimary/15`,
    style: `padding-left:${8 + depth * 12}px`, role: "button", tabindex: "0", title: spec.id,
    "data-sel": sel?.kind === "item" && sel.id === spec.id ? "" : null, onclick: () => select_({kind: "item", id: spec.id})},
  h("span", {class: "min-w-0 flex-1 truncate", text: itemTitle(spec)}),
  h("code", {class: `max-w-16 shrink-0 truncate font-mono text-[10px] ${C.muted}`, text: spec.id}),
  S.editor ? h("button", {type: "button", class: `${C.icon} invisible group-hover:visible group-data-[sel]:visible`,
    title: `Remove ${spec.id}`, "aria-label": `Remove ${spec.id}`, text: "✕",
    onclick: (e) => { e.stopPropagation(); removeItem(spec.id); }}) : null);
  const group = (text: string, isSel = false, onclick: (() => void) | null = null) => h(onclick ? "button" : "div", {type: onclick ? "button" : null, onclick,
    "data-sel": isSel ? "" : null,
    class: `mt-1.5 w-full rounded-radius px-2 py-1 text-left text-[11px] font-semibold ${C.muted} ${onclick ? "hover:bg-surface-alt dark:hover:bg-surface-dark" : ""} data-[sel]:bg-cprimary/15`, text});
  // Front first: a higher layer, or on the same layer the later one (it's drawn over the earlier).
  const canvas = (L.canvas || []).map((c, i) => [c, i] as const).sort((a, b) => (b[0].z || 0) - (a[0].z || 0) || b[1] - a[1]).map(([c]) => c);
  const out: Kid[] = [group("Canvas · front first"), ...canvas.map((c) => row(c))];
  if (!canvas.length) out.push(h("p", {class: `px-2 ${C.note}`, text: "Nothing yet"}));
  if (L.top) {
    out.push(group("Top bar", sel?.kind === "top", () => select_({kind: "top"})));
    for (const it of L.top.items || []) out.push(row(it, 1));
  }
  for (const side of ["left", "right"] as const) {
    const dr = L[side];
    if (!dr) continue;
    out.push(group(`${side === "left" ? "Left" : "Right"} drawer`, sel?.kind === "drawer" && sel.side === side,
      () => select_({kind: "drawer", side})));
    for (const st of dr.states) {
      out.push(h("div", {class: `px-3 pt-1 text-[11px] italic ${C.muted}`, text: stateLabel(st)}));
      for (const it of st.items || []) out.push(row(it, 1));
    }
  }
  return h("div", {class: "js-layers grid grid-cols-[minmax(0,1fr)] gap-px"}, ...out);
}

function palItem(spec: NewItem, title: string, sub: string, off = false): HTMLElement {
  const item = h("div", {
    class: `relative select-none touch-none rounded-radius border ${C.line} bg-surface-alt py-2 pl-3 pr-10 dark:bg-surface-dark
      ${off ? "cursor-not-allowed opacity-50" : "cursor-grab hover:border-cprimary"}`,
    "aria-disabled": off ? "true" : null, title: off ? sub : `Drag ${title} onto the canvas or into a drawer`},
  h("span", {class: `block truncate text-[13px] font-semibold ${C.ink}`, text: title}),
  h("small", {class: `block truncate text-[11px] ${C.muted}`, text: sub}),
  !off && S.editor ? h("button", {type: "button", class: `js-add absolute right-1.5 top-1/2 -translate-y-1/2 ${C.btn} size-7 p-0 text-base`,
    title: `Add ${title} to the canvas`, "aria-label": `Add ${title} to the canvas`, text: "+",
    onclick: (e) => { e.stopPropagation(); addToCanvas(spec, 0, nextFreeRow()); }}) : null);
  if (!off && S.editor) item.addEventListener("pointerdown", (e) => { if (!(e.target as Element).closest(".js-add")) dragNew(e, spec, title); });
  return item;
}

/** Drag a new item from the palette: a ghost follows the pointer; it lands on the canvas (where it's dropped)
 *  or in the drawer state under the pointer. A press without moving adds nothing. */
function dragNew(e: PointerEvent, spec: NewItem, title: string): void {
  if (e.button !== 0) return;
  e.preventDefault();
  const start = [e.clientX, e.clientY];
  let ghost: HTMLElement | null = null, target: HTMLElement | null = null;
  const find = (x: number, y: number): HTMLElement | null => {
    const under = document.elementFromPoint(x, y);
    const t = (under?.closest(".js-items") || under?.closest(".js-canvas") || null) as HTMLElement | null;
    return t?.dataset.side === "top" && !("kind" in spec) ? null : t;     // the top bar holds filters only
  };
  const move = (ev: PointerEvent) => {
    if (!ghost) {
      if (Math.hypot(ev.clientX - start[0], ev.clientY - start[1]) < 6) return;
      ghost = h("div", {class: "pointer-events-none fixed left-0 top-0 z-[5000] rounded-radius bg-cprimary px-2.5 py-1.5 text-xs font-semibold text-on-cprimary shadow-xl", text: title});
      document.body.append(ghost);
      document.body.classList.add("dragging");
    }
    ghost.style.transform = `translate(${ev.clientX + 12}px, ${ev.clientY + 12}px)`;
    const t = find(ev.clientX, ev.clientY);
    if (t !== target) { target?.classList.remove("drop-target"); t?.classList.add("drop-target"); target = t; }
  };
  const up = (ev: PointerEvent) => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    window.removeEventListener("pointercancel", up);
    document.body.classList.remove("dragging");
    ghost?.remove();
    target?.classList.remove("drop-target");
    if (!ghost || !target || ev.type === "pointercancel") return;
    if (target.matches(".js-canvas")) {
      const r = target.getBoundingClientRect(), geo = S.geo || {col: 1, row: 1};
      addToCanvas(spec, Math.round((ev.clientX - r.left) / geo.col), Math.round((ev.clientY - r.top) / geo.row));
    } else if (target.dataset.side === "top") addToTop(spec);
    else addToState(target.dataset.side as "left" | "right", target.dataset.state || "", spec);
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
  window.addEventListener("pointercancel", up);
}

function nextFreeRow(): number {
  return Math.max(0, ...(lay().canvas || []).filter((c) => typeof c.h === "number").map((c) => c.y + (c.h as number)));
}

/** A new canvas item's size and look: a map on an empty canvas is its background (full screen, no frame); among
 *  other cards, one more framed card. */
function defaults(spec: NewItem): { w: number; h: CanvasItem["h"]; attrs: Record<string, unknown> } {
  const m = "widget" in spec ? meta(spec.widget) : undefined;
  const map = !!m && ((m.tags || []).includes("map") || (m.kind === "picker" && /map/.test(m.name)));
  if ("kind" in spec) return {w: 8, h: "auto", attrs: {}};
  const cards = (lay().canvas || []).filter((c) => c.kind !== "filters");
  if (map && !cards.length) return {w: GRID, h: "fill", attrs: {fill: true, frameless: true, header: "none", "map-controls": "bottom-left"}};
  if (map) return {w: 24, h: 60, attrs: {}};
  return {w: 16, h: 40, attrs: {}};
}

function addToCanvas(spec: NewItem, x: number, y: number): void {
  change(() => {
    const d = defaults(spec);
    const canvas = (lay().canvas ||= []);
    const id = newId("widget" in spec ? spec.widget : "filters");
    const z = Math.max(-1, ...canvas.map((c) => c.z || 0)) + 1;
    const w = Math.min(d.w, GRID);
    canvas.push({id, ...spec, x: Math.max(0, Math.min(x, GRID - w)), y: d.h === "fill" ? 0 : y, w: d.h === "fill" ? GRID : w,
      h: d.h, z: d.h === "fill" ? 0 : z, attrs: d.attrs, params: {}});
    S.sel = {kind: "item", id};
  });
}

function addToTop(spec: NewItem): void {
  change(() => {
    const id = newId("filters");
    const top = (lay().top ||= {items: []});
    (top.items ||= []).push({id, ...spec});
    S.sel = {kind: "item", id};
  });
}

function addToState(side: "left" | "right", stateId: string, spec: NewItem): void {
  change(() => {
    const st = lay()[side]?.states.find((s) => s.id === stateId);
    if (!st) return;
    const id = newId("widget" in spec ? spec.widget : "filters");
    (st.items ||= []).push({id, ...spec, attrs: "widget" in spec ? {frameless: true} : {}, params: {}});
    S.sel = {kind: "item", id};
  });
}
