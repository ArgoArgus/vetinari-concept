/** The stage (middle): in Edit, the canvas on a screen-sized frame (boxes to drag, move and resize on the grid, a
 *  canvas taller than the screen scrolling in it), the top bar, and the drawers (edited in panels beside the frame,
 *  outlined on it); in Preview, the dashboard itself. A device that follows the desktop shows its preview. */

import {C, clone, fill, h, type Kid} from "../ui";
import {AUTO_ROWS, FRAME, GRID, PANEL, ROW, S, TOP_H, derived, filtersLabel, itemsOf, itemTitle, lay, meta, newId, stateLabel} from "./state";
import type {CanvasItem, Item} from "./types";
import {change, select_} from "./edit";
import {renderInspector} from "./inspector";
import {renderPreview} from "./preview";
import {showGuides, snap} from "./snap";

type Side = "left" | "right";

export function renderStage(): void {
  const stage = document.getElementById("b-stage")!;
  const [fw, fh] = FRAME[S.device];
  if (S.mode === "preview") { void renderPreview(stage, fw, fh); return; }
  const bar = h("div", {class: "mb-3 flex flex-wrap items-center gap-2"});
  const parts: Kid[] = [bar];
  if (derived()) {
    parts.push(h("div", {class: `mb-3 flex flex-wrap items-center gap-3 rounded-lg border border-dashed ${C.line} px-4 py-3 ${C.note}`},
      h("span", {}, h("b", {class: C.ink, text: `${S.device[0].toUpperCase() + S.device.slice(1)} follows the desktop layout. `}),
        "The canvas stacks (full-height items take what's left) and drawers become bottom sheets, as shown below."),
      S.editor ? h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "Lay it out by hand", onclick: () => change(() => {
        S.layout.layouts[S.device] = clone(lay("desktop"));
      })}) : null));
    // What it looks like now: the dashboard itself at this device's size.
    const live = h("div", {class: "js-derived"});
    parts.push(live);
    fill(stage, ...parts);
    void renderPreview(live, fw, fh, {note: false});
    return;
  }
  const L = lay();
  if (S.device !== "desktop" && S.editor)
    bar.append(h("button", {type: "button", class: `${C.ghost} ${C.small}`, text: "Follow the desktop layout again",
      onclick: () => change(() => { S.layout.layouts[S.device] = {derived_from: "desktop"}; S.sel = null; })}));
  if (S.editor && !L.top)
    bar.append(h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "+ Top bar", title: "A bar fixed across the top, for filters",
      onclick: () => change(() => {
        // the filters the canvas or drawers don't already show go in it
        L.top = {items: (S.layout.filters || []).length && !itemsOf(L).some((i) => i.spec.kind === "filters") ? [{id: newId("filters"), kind: "filters"}] : []};
        S.sel = {kind: "top"};
      })}));
  for (const side of ["left", "right"] as const) if (S.editor && !L[side])
    bar.append(h("button", {type: "button", class: `${C.btn} ${C.small}`, text: `+ ${side === "left" ? "Left" : "Right"} drawer`, onclick: () => change(() => {
      lay()[side] = {width: 380, mode: "overlay", open: true, states: [{id: "default", title: "", when: null, items: []}]};
      S.sel = {kind: "drawer", side};
    })}));
  // A canvas may run below the screen (the page scrolls it): the frame is the screen, and the canvas scrolls in it.
  const topH = L.top ? TOP_H : 0;
  const usedRows = Math.max(0, ...(L.canvas || []).filter((c) => typeof c.h === "number").map((c) => (c.y || 0) + (c.h as number)));
  const tall = usedRows * ROW > fh - topH;
  const canvasH = Math.max(fh - topH, (usedRows + (S.editor ? 16 : 0)) * ROW);   // room below, to drag into
  bar.append(h("span", {class: `ml-auto ${C.note}`, text: `${GRID} columns · rows of ${ROW}px · ${fw}×${fh}`
    + (tall ? ` · the canvas runs to ${usedRows * ROW + topH}px and scrolls` : "")}));

  // The drawers are edited in panels beside the frame (so they never cover the canvas); on the frame, a dashed
  // outline shows where each will sit. A drawer "beside the canvas" narrows the canvas, as it does in the page.
  const sides = (["left", "right"] as const).filter((sd) => L[sd]);
  // Drawer panels beside the frame, or in a row below it: whichever leaves the canvas bigger.
  const W = Math.max(280, stage.clientWidth - 34), H = Math.max(240, stage.clientHeight - 72), BELOW = 230;
  const beside = Math.min(1, (W - sides.length * (PANEL + 12)) / fw, H / fh);
  const under = sides.length ? Math.min(1, W / fw, (H - BELOW - 12) / fh) : 0;
  const below = under > beside;
  const scale = (S.scale = Math.max(0.2, below ? under : beside));
  const push = (sd: Side) => {
    const dr = L[sd];
    return dr?.mode === "push" && dr.open !== false ? Math.min(dr.width || 380, fw * 0.6) : 0;
  };
  const inset = {left: push("left") * scale, right: push("right") * scale};
  const cw = fw * scale - inset.left - inset.right;
  const col = cw / GRID;
  S.geo = {col, row: ROW * scale};
  const frame = h("div", {class: `relative shrink-0 overflow-hidden rounded-md border ${C.line} bg-surface shadow-sm dark:bg-surface-dark-alt`,
    style: `width:${fw * scale}px;height:${fh * scale}px`});
  const scroller = h("div", {class: "js-scroller absolute inset-x-0 bottom-0 overflow-y-auto overflow-x-hidden [scrollbar-width:thin]",
    style: `top:${topH * scale}px`, onscroll: () => { S.scrollTop = scroller.scrollTop; }});
  const canvas = h("div", {class: "js-canvas canvas-grid absolute top-0",
    style: `height:${canvasH * scale}px;left:${inset.left}px;right:${inset.right}px;--col:${col}px;--row8:${ROW * 4 * scale}px`});
  scroller.append(canvas);
  frame.append(scroller);
  // Where the first screen ends: what a viewer sees before scrolling.
  if (canvasH > fh - topH) canvas.append(h("div", {class: "pointer-events-none absolute inset-x-0 border-t-2 border-dashed border-cdeepOrange/70",
    style: `top:${(fh - topH) * scale}px;z-index:800`},
  h("span", {class: "absolute right-1 -top-5 rounded bg-cdeepOrange/90 px-1.5 py-0.5 text-[10px] font-semibold text-white",
    text: "bottom of the screen · the page scrolls below"})));
  if (topH) frame.append(topBar(scale));
  canvas.addEventListener("pointerdown", (e) => { if (e.target === canvas) select_(null); });
  for (const spec of L.canvas || []) canvas.append(box(spec, col, scale, fh - topH));
  for (const sd of sides) frame.append(drawerOutline(sd, scale, inset[sd], topH * scale));
  if (below) parts.push(h("div", {class: "grid justify-center gap-3"}, frame,
    h("div", {class: "flex justify-between gap-3", style: `width:${fw * scale}px`},
      L.left ? drawerEdit("left", BELOW, true) : h("span"), L.right ? drawerEdit("right", BELOW, true) : null)));
  else parts.push(h("div", {class: "flex items-start justify-center gap-3"},
    L.left ? drawerEdit("left", fh * scale) : null, frame, L.right ? drawerEdit("right", fh * scale) : null));
  fill(stage, ...parts);
  scroller.scrollTop = S.scrollTop || 0;      // a redraw (an edit) keeps the place
}

const isSel = (id: string): boolean => S.sel?.kind === "item" && S.sel.id === id;

/** The top bar on the frame: its filters items (select one; drop Filters here), and its settings. */
function topBar(scale: number): HTMLElement {
  const items = lay().top?.items || [];
  const selected = S.sel?.kind === "top";
  return h("div", {
    class: `js-items absolute inset-x-0 top-0 flex items-center gap-1.5 overflow-hidden border-b border-dashed px-2
      ${selected ? "border-cprimary bg-cprimary/15" : "border-csecondary-700 bg-[color-mix(in_srgb,var(--color-csecondary)_10%,var(--color-surface))] dark:bg-[color-mix(in_srgb,var(--color-csecondary)_14%,var(--color-surface-dark-alt))]"}`,
    style: `height:${TOP_H * scale}px;z-index:950`, "data-side": "top",
    onclick: (e) => { if (e.target === e.currentTarget) select_({kind: "top"}); }},
  h("button", {type: "button", class: `shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${C.muted} hover:bg-surface-alt dark:hover:bg-surface-dark`,
    text: "Top bar", title: "Top bar settings", onclick: () => select_({kind: "top"})}),
  ...items.map((spec) => h("button", {type: "button",
    class: `min-w-0 truncate rounded border border-dashed border-csecondary-700 bg-surface/80 px-2 py-0.5 text-[11px] ${C.ink} dark:bg-surface-dark-alt/80
      data-[sel]:ring-2 data-[sel]:ring-cprimary`,
    "data-sel": isSel(spec.id) ? "" : null, text: filtersLabel(spec), onclick: () => select_({kind: "item", id: spec.id})})),
  !items.length ? h("span", {class: `truncate text-[11px] ${C.muted}`, text: "Drop Filters here"}) : null);
}

/** Where a drawer sits on the frame: a dashed outline (clicks go through to the canvas below it). */
function drawerOutline(side: Side, scale: number, inset: number, top = 0): HTMLElement {
  const dr = lay()[side];
  const w = inset || Math.min((dr?.width || 380) * scale, FRAME[S.device][0] * scale * 0.6);
  const selected = S.sel?.kind === "drawer" && S.sel.side === side;
  return h("div", {
    class: `pointer-events-none absolute border-2 border-dashed ${selected ? "border-cprimary" : "border-cprimary/40"} bg-cprimary/5
      inset-y-0 ${side === "left" ? "left-0" : "right-0"}`,
    style: `width:${w}px;z-index:900;${top ? `margin-top:${top}px` : ""}`},
  h("span", {class: `absolute left-1 top-1 rounded bg-surface/90 px-1.5 py-0.5 text-[10px] font-semibold ${C.muted} dark:bg-surface-dark-alt/90`,
    text: `${side === "left" ? "Left" : "Right"} drawer · ${inset ? "beside" : "over"} the canvas`}));
}

/** A framed widget in a cell of a set height sits inset from its cell in the page (the gutter between cards, .cell.card
 *  in embed/dashboard/styles.ts): drawn the same here, so cards placed edge to edge don't look as if they touch. */
const CARD_GAP = 5;
const carded = (spec: CanvasItem): boolean => !!spec.widget && typeof spec.h === "number" && !(spec.attrs || {}).frameless;

function boxGeometry(el: HTMLElement, spec: CanvasItem, col: number, scale: number, fh: number): void {
  const g = carded(spec) ? CARD_GAP * scale : 0;
  el.style.left = `${spec.x * col + g}px`;
  el.style.width = `${spec.w * col - 2 * g}px`;
  el.style.top = `${spec.y * ROW * scale + g}px`;
  // auto: drawn AUTO_ROWS tall (the page measures its layout from this height and moves what's below)
  el.style.height = spec.h === "fill" ? `${fh * scale - spec.y * ROW * scale}px` : spec.h === "auto" ? `${AUTO_ROWS * ROW * scale}px`
    : `${spec.h * ROW * scale - 2 * g}px`;
  el.style.zIndex = String(spec.z || 0);
}

/** A box on the canvas: select it, drag it (snapping), drag its corner to resize. */
function box(spec: CanvasItem, col: number, scale: number, fh: number): HTMLElement {
  const m = meta(spec.widget);
  const gone = !!spec.widget && (!m || (S.layout.audience === "tenant" && !m.tenant));
  // Opaque tints (mixed with the surface): boxes stacked on each other don't add up to a bright fill.
  const tone = gone ? "border-danger bg-[color-mix(in_srgb,var(--color-danger)_12%,var(--color-surface))] dark:bg-[color-mix(in_srgb,var(--color-danger)_18%,var(--color-surface-dark-alt))]"
    : spec.kind === "filters" ? "border-dashed border-csecondary-700 bg-[color-mix(in_srgb,var(--color-csecondary)_14%,var(--color-surface))] dark:bg-[color-mix(in_srgb,var(--color-csecondary)_16%,var(--color-surface-dark-alt))]"
    : "border-cprimary bg-[color-mix(in_srgb,var(--color-cprimary)_12%,var(--color-surface))] dark:bg-[color-mix(in_srgb,var(--color-cprimary)_16%,var(--color-surface-dark-alt))]";
  // items exactly under this one (same place, drawn before it): otherwise invisible
  const all = lay().canvas || [];
  const under = all.filter((o) => o !== spec && o.x === spec.x && o.y === spec.y && o.w === spec.w && o.h === spec.h
    && ((o.z || 0) < (spec.z || 0) || ((o.z || 0) === (spec.z || 0) && all.indexOf(o) < all.indexOf(spec)))).length;
  // A full-height box (a map) labels itself at the bottom: panels placed over it sit at the top.
  const el = h("div", {
    class: `js-box absolute flex cursor-move touch-none select-none flex-col overflow-hidden rounded border px-2 py-1.5 text-xs ${tone} ${C.ink}
      ${spec.h === "fill" ? "justify-end" : "justify-start"}
      ${spec.h === "auto" ? "border-dashed" : ""} data-[sel]:ring-2 data-[sel]:ring-cprimary data-[sel]:ring-offset-1
      data-[dragging]:opacity-85 data-[dragging]:shadow-xl data-[dragging]:cursor-grabbing`,
    "data-sel": isSel(spec.id) ? "" : null},
  h("div", {class: "flex min-w-0 items-center gap-1.5"}, h("b", {class: "truncate", text: itemTitle(spec)}),
    under ? h("span", {class: "shrink-0 rounded bg-cdeepOrange/20 px-1.5 py-0.5 text-[10px] font-semibold text-cdeepOrange",
      text: `+${under} under it`, title: "Items in exactly the same place: see Layers"}) : null),
  h("code", {class: `block truncate font-mono text-[11px] ${C.muted}`, text: `${spec.id}${spec.h === "fill" ? " · fills" : spec.h === "auto" ? " · grows to its content; what's below moves with it" : ""}${spec.widget && (spec.attrs || {}).frameless ? " · no frame" : ""}`}),
  S.editor ? h("div", {class: "resize-handle"}) : null);
  boxGeometry(el, spec, col, scale, fh);
  el.addEventListener("pointerdown", (e) => {
    e.stopPropagation();
    if (!isSel(spec.id)) {
      S.sel = {kind: "item", id: spec.id};
      renderInspector();
      document.querySelectorAll(".js-box[data-sel]").forEach((b) => b.removeAttribute("data-sel"));
      el.setAttribute("data-sel", "");
    }
    if (!S.editor) return;
    const resizing = (e.target as Element).classList.contains("resize-handle");
    // The pointer's start (px, py) apart from the item's own grid place (x, y, w).
    const scroller = el.closest(".js-scroller");
    const start = {...clone(spec), px: e.clientX, py: e.clientY, scroll: scroller ? scroller.scrollTop : 0,
      rows: typeof spec.h === "number" ? spec.h : Math.round(el.offsetHeight / (ROW * scale))};
    const before = clone(S.layout);
    el.setPointerCapture(e.pointerId);
    let moved = false;
    const move = (ev: PointerEvent) => {
      if (scroller) {     // near the top or bottom of the visible canvas: scroll it (the item follows)
        const r = scroller.getBoundingClientRect();
        if (ev.clientY > r.bottom - 28) scroller.scrollTop += 12;
        else if (ev.clientY < r.top + 28) scroller.scrollTop -= 12;
      }
      const scrolled = scroller ? scroller.scrollTop - start.scroll : 0;
      const dc = Math.round((ev.clientX - start.px) / col), dr = Math.round((ev.clientY - start.py + scrolled) / (ROW * scale));
      if (!dc && !dr && !moved) return;
      moved = true;
      if (resizing) {
        spec.w = Math.max(1, Math.min(GRID - spec.x, start.w + dc));
        spec.h = Math.max(1, start.rows + dr);
      } else {
        spec.x = Math.max(0, Math.min(GRID - spec.w, start.x + dc));
        spec.y = Math.max(0, start.y + dr);
      }
      showGuides(el.parentElement, snap(spec, resizing, ev.altKey, col, ROW * scale), col, ROW * scale);
      boxGeometry(el, spec, col, scale, fh);
    };
    const up = () => {
      showGuides(el.parentElement, null);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
      el.removeAttribute("data-dragging");
      if (moved) { change(() => {}, {redraw: false, before}); renderInspector(); }
    };
    el.setAttribute("data-dragging", "");
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
  });
  return el;
}

/** A drawer's editing panel beside the frame: its settings, its states (tabs), and the current state's items
 *  (reorder them; drop widgets here). */
function drawerEdit(side: Side, height: number, wide = false): HTMLElement {
  const dr = lay()[side]!;
  const tab = S.tab[side];
  const current = tab && dr.states.some((s) => s.id === tab) ? tab : dr.states[0].id;
  S.tab[side] = current;
  const st = dr.states.find((s) => s.id === current)!;
  const stItems: Item[] = st.items || [];
  const small = `${C.icon} border ${C.line}`;
  const items = h("div", {class: "js-items grid min-h-16 flex-1 grid-cols-[minmax(0,1fr)] content-start gap-1.5 overflow-y-auto p-2", "data-side": side, "data-state": current},
    ...stItems.map((spec, i) => {
      const move = (d: number) => change(() => { const a = st.items || []; [a[i], a[i + d]] = [a[i + d], a[i]]; });
      return h("div", {
        class: `flex cursor-pointer items-center gap-1.5 rounded border border-cprimary bg-cprimary/10 px-2 py-1.5 text-xs ${C.ink} data-[sel]:ring-2 data-[sel]:ring-cprimary`,
        "data-sel": isSel(spec.id) ? "" : null, onclick: () => select_({kind: "item", id: spec.id})},
      h("span", {class: "min-w-0 flex-1 truncate", text: itemTitle(spec)}),
      S.editor && i > 0 ? h("button", {type: "button", class: small, text: "↑", title: "Up", onclick: (e) => { e.stopPropagation(); move(-1); }}) : null,
      S.editor && i < stItems.length - 1 ? h("button", {type: "button", class: small, text: "↓", title: "Down", onclick: (e) => { e.stopPropagation(); move(1); }}) : null);
    }),
    S.editor ? h("div", {class: `rounded border border-dashed ${C.line} px-2 py-3 text-center text-xs ${C.muted}`,
      text: stItems.length ? "Drop more widgets here" : "Drop widgets for this state here"}) : null);
  const selected = S.sel?.kind === "drawer" && S.sel.side === side;
  return h("div", {
    class: `flex shrink-0 flex-col overflow-hidden rounded-md border ${C.line} bg-surface text-xs shadow-sm dark:bg-surface-dark-alt
      ${selected ? "ring-2 ring-cprimary" : ""}`,
    style: `width:${wide ? "calc(50% - 6px)" : `${PANEL}px`};height:${height}px`},
  h("button", {type: "button", class: `grid border-b ${C.line} px-2.5 py-1.5 text-left hover:bg-surface-alt dark:hover:bg-surface-dark`,
    title: "Drawer settings", onclick: () => select_({kind: "drawer", side})},
  h("span", {class: `font-semibold ${C.ink}`, text: `${side === "left" ? "Left" : "Right"} drawer`}),
  h("span", {class: `text-[11px] ${C.muted}`, text: `${dr.width || 380}px · ${dr.mode === "push" ? "beside" : "over"} the canvas${dr.open === false ? " · closed at first" : ""}`})),
  h("div", {class: `flex flex-wrap gap-1 border-b ${C.line} px-2 py-1.5`}, ...dr.states.map((s) => h("button", {type: "button",
    class: `rounded-full border ${C.line} px-2 py-0.5 text-[11px] ${C.ink} hover:border-cprimary aria-pressed:border-cprimary aria-pressed:bg-cprimary aria-pressed:text-on-cprimary`,
    "aria-pressed": String(s.id === current), title: s.when ? "Shown when something is selected" : "Shown when nothing is selected",
    text: stateLabel(s), onclick: () => { S.tab[side] = s.id; renderStage(); }}))),
  items);
}
