/** A dashboard's drawers: a left or right panel over (overlay) or beside (push) the canvas, or a bottom sheet on a
 *  phone; each shows one of its states, the one a selection asks for, else its home. */

import type {DrawerSpec} from "../types";
import {el} from "../dom";
import {DRAWER_STRIP} from "./constants";
import type {PgDashboard} from "./element";

export type Side = "left" | "right";

export interface Drawer {
  spec: DrawerSpec;
  node: HTMLElement;
  bar: HTMLElement;
  body: HTMLElement;
  home: string;
  mode: "push" | "overlay" | "sheet";
  width: number;
  canvas: HTMLElement;
  bodies: Record<string, HTMLElement>;
  open: boolean;
  current: string | null;
  toggle?: HTMLButtonElement;
  sized?: ResizeObserver;
}

export function drawer(d: PgDashboard, side: Side, spec: DrawerSpec, derived: boolean, canvas: HTMLElement): HTMLElement {
  const home = (spec.states.find((s) => s.when === null || s.when === undefined) || spec.states[0]).id;
  const mode = derived ? "sheet" : spec.mode === "push" ? "push" : "overlay";
  const width = Math.max(160, Math.min(800, spec.width || 380));
  const bar = el("div", {class: "bar"});
  const body = el("div", {class: "body"});
  const node = el("aside", {class: `drawer ${side} ${mode} surface`, part: `drawer drawer-${side}`, style: `--w:${width}px`},
    bar, body);
  const dr: Drawer = (d.drawers[side] = {spec, node, bar, body, home, mode, width, canvas, bodies: {}, open: false, current: null});
  dr.toggle = el("button", {class: "toggle", type: "button", onclick: () => open(d, side, !dr.open)});
  show(d, side, home, {quiet: true});
  open(d, side, derived ? false : spec.open !== false);
  return node;
}

export function open(d: PgDashboard, side: Side, isOpen: boolean): void {
  const dr = d.drawers[side];
  if (!dr) return;
  dr.open = isOpen;
  dr.node.classList.toggle("closed", !isOpen);
  if (dr.toggle) {
    dr.toggle.textContent = dr.mode === "sheet" ? (isOpen ? "▾" : "▴") : (isOpen === (side === "right") ? "›" : "‹");
    dr.toggle.setAttribute("aria-label", isOpen ? "Hide" : "Show");
    dr.toggle.setAttribute("aria-expanded", String(isOpen));
  }
  if (dr.mode === "push") dr.canvas.style[side] = `${covered(d, side)}px`;
  inset(d, side);
}

/** Show one of a drawer's states (its widgets made on first show; the others' hidden, so they don't fetch). */
export function show(d: PgDashboard, side: Side, id: string, {quiet = false} = {}): void {
  const dr = d.drawers[side];
  if (!dr) return;
  const st = dr.spec.states.find((s) => s.id === id);
  if (!st) return;
  if (!dr.bodies[id]) {
    const box = el("div", {class: "state", "data-state": id});
    for (const spec of st.items || []) { const n = d.item(spec, "drawer"); if (n) box.append(n); }
    dr.bodies[id] = box;
    dr.body.append(box);
  }
  for (const [sid, box] of Object.entries(dr.bodies)) {
    box.hidden = sid !== id;
    box.querySelectorAll<HTMLElement>("pg-widget").forEach((w) => {
      if (sid === id) d.activate(w); else { w.hidden = true; w.dataset.active = ""; }
    });
  }
  // A state with nothing to show leaves the drawer out (an empty default doesn't take room); a selection
  // that brings content shows it again.
  dr.current = id;
  fit(d, side);                                                       // held-back widgets don't count
  const homeTitle = dr.spec.states.find((s) => s.id === dr.home)?.title;
  dr.bar.replaceChildren(id === dr.home
    ? el("div", {class: "title", text: st.title || ""})
    : el("button", {class: "back", type: "button", text: `← ${homeTitle || "Back"}`, onclick: () => show(d, side, dr.home)}),
  dr.toggle || "");
  if (!quiet) { if (id !== dr.home || dr.mode !== "sheet") open(d, side, true); d.emit("state", {drawer: side, state: id}); }
}

/** Leave out a drawer whose state shows nothing (an empty default, or widgets still waiting for input). */
export function fit(d: PgDashboard, side: Side): void {
  const dr = d.drawers[side];
  if (!dr || !dr.current) return;
  const empty = ![...dr.bodies[dr.current].children].some((c) => !(c as HTMLElement).hidden);
  dr.node.hidden = empty;
  if (dr.mode === "push") dr.canvas.style[side] = `${covered(d, side)}px`;
  inset(d, side);
}

/** A drawer over the canvas (overlay): the width it covers, as --pg-inset-<side> on the canvas, so a map under
 *  it keeps its buttons, legend and credits in the part still showing. A bottom sheet lifts the bottom corners. */
function inset(d: PgDashboard, side: Side): void {
  const dr = d.drawers[side];
  if (!dr) return;
  if (dr.mode === "sheet") {
    if (!dr.sized) { dr.sized = new ResizeObserver(() => inset(d, side)); dr.sized.observe(dr.node); }
    dr.canvas.style.setProperty("--pg-inset-bottom", dr.node.hidden ? "0px" : `${dr.node.offsetHeight + 8}px`);
    return;
  }
  dr.canvas.style.setProperty(`--pg-inset-${side}`, dr.mode === "overlay" ? `${covered(d, side)}px` : "0px");
}

/** How much of the canvas's side a drawer takes: its width open, the strip with its toggle closed (the canvas
 *  makes room for that too, so nothing is cut off under it), nothing when it is hidden. */
function covered(d: PgDashboard, side: Side): number {
  const dr = d.drawers[side];
  if (!dr || dr.node.hidden) return 0;
  return dr.open ? dr.width : DRAWER_STRIP;
}
