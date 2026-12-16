/** Auto height on the canvas: an item with h "auto" takes its content's height, and the items below it (in
 *  columns it shares) move by the difference, keeping the gaps the layout has. The layout is drawn with an auto
 *  item AUTO_ROWS tall (the editor's placeholder), so that is what "below" and the gaps are measured from. */

import type {ItemSpec} from "../types";
import {AUTO_ROWS, GRID, ROW} from "./constants";

export interface Placed { spec: ItemSpec; cell: HTMLElement; node: HTMLElement }

/** Where each item's top goes (px), given the auto items' heights now (px): pure, so it can be tested. */
export function tops(items: { spec: ItemSpec; height?: number }[]): number[] {
  const done: { x0: number; x1: number; nominal: number; bottom: number }[] = [];
  const order = items.map((p, i) => [p, i] as const)
    .filter(([p]) => p.spec.h !== "fill").sort((a, b) => (a[0].spec.y || 0) - (b[0].spec.y || 0));
  const out = items.map((p) => (p.spec.y || 0) * ROW);
  for (const [p, i] of order) {
    const y = (p.spec.y || 0) * ROW, x0 = p.spec.x || 0, x1 = x0 + (p.spec.w || GRID);
    let top: number | null = null;
    for (const a of done) {
      const shares = a.x0 < x1 && x0 < a.x1;
      if (shares && a.nominal <= y + 0.5) top = Math.max(top ?? -Infinity, a.bottom + (y - a.nominal));
    }
    top = top ?? y;
    const auto = p.spec.h === "auto";
    const height = auto ? (p.height ?? AUTO_ROWS * ROW) : (p.spec.h as number) * ROW;
    out[i] = Math.round(top);
    done.push({x0, x1, nominal: y + (auto ? AUTO_ROWS : p.spec.h as number) * ROW, bottom: top + height});
  }
  return out;
}

/** Lay the placed items out now and again whenever an auto item's content changes size (it loads, the screen
 *  narrows). Returns the observer to disconnect (null: no auto items). */
export function flow(placed: Placed[]): ResizeObserver | null {
  const autos = placed.filter((p) => p.spec.h === "auto");
  if (!autos.length) return null;
  const relayout = () => {
    // the cell's height: the card and its gutter
    const at = tops(placed.map((p) => ({spec: p.spec, height: p.spec.h === "auto" ? p.cell.offsetHeight : undefined})));
    placed.forEach((p, i) => { if (p.spec.h !== "fill") p.cell.style.top = `${at[i]}px`; });
  };
  let queued = false;
  const observer = new ResizeObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; relayout(); });
  });
  for (const p of autos) observer.observe(p.node);
  relayout();
  return observer;
}
