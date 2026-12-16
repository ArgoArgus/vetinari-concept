/** Snapping while a box is dragged: to the other canvas items' edges and centres and to the canvas's edges and
 *  middle; and the dashed guide lines where it lines up. */

import {h} from "../ui";
import {GRID, lay} from "./state";
import type {CanvasItem} from "./types";

export interface Guides { x: number[]; y: number[] }

/** Snap a box being moved (or resized) when a line is within about 16 screen pixels (at least a grid step); Alt
 *  (`off`) turns it off. Returns the lines it lines up with, for showGuides. Grid units stay whole numbers. */
export function snap(spec: CanvasItem, resizing: boolean, off: boolean, colPx: number, rowPx: number): Guides {
  const others = (lay().canvas || []).filter((o) => o !== spec);
  const rows = (o: CanvasItem): number | null => (typeof o.h === "number" ? o.h : null);
  const xs = new Set([0, GRID / 2, GRID, ...others.flatMap((o) => [o.x, o.x + o.w, o.x + o.w / 2])]);
  const ys = new Set([0, ...others.flatMap((o) => {
    const hh = rows(o), y = o.y || 0;
    return hh !== null ? [y, y + hh, y + hh / 2] : [y];
  })]);
  const near = (mine: number[], lines: Set<number>, unitPx: number): number | null => {   // the smallest whole-number move that lines one of mine up
    const reach = Math.max(1, Math.round(16 / unitPx));      // about 16 screen pixels, at least one step
    let best: number | null = null;
    for (const m of mine) for (const l of lines) {
      const d = l - m;
      if (Number.isInteger(d) && Math.abs(d) <= reach && (best === null || Math.abs(d) < Math.abs(best))) best = d;
    }
    return best;
  };
  const hh = rows(spec);
  if (!off) {
    if (resizing) {
      const dx = near([spec.x + spec.w], xs, colPx), dy = hh !== null ? near([spec.y + hh], ys, rowPx) : null;
      if (dx !== null && spec.w + dx >= 1 && spec.x + spec.w + dx <= GRID) spec.w += dx;
      if (dy !== null && hh !== null && hh + dy >= 1) spec.h = hh + dy;
    } else {
      const dx = near([spec.x, spec.x + spec.w, spec.x + spec.w / 2], xs, colPx);
      const dy = spec.h === "fill" ? null : near(hh !== null ? [spec.y, spec.y + hh, spec.y + hh / 2] : [spec.y], ys, rowPx);
      if (dx !== null && spec.x + dx >= 0 && spec.x + spec.w + dx <= GRID) spec.x += dx;
      if (dy !== null && spec.y + dy >= 0) spec.y += dy;
    }
  }
  const h2 = rows(spec);
  const mineX = resizing ? [spec.x + spec.w] : [spec.x, spec.x + spec.w, spec.x + spec.w / 2];
  const mineY = h2 === null ? (resizing ? [] : [spec.y]) : resizing ? [spec.y + h2] : [spec.y, spec.y + h2, spec.y + h2 / 2];
  return {x: mineX.filter((v) => xs.has(v)), y: mineY.filter((v) => ys.has(v) && v > 0)};
}

/** Dashed lines across the canvas where the dragged box lines up (null: clear them). */
export function showGuides(canvas: Element | null, lines: Guides | null, colPx = 0, rowPx = 0): void {
  if (!canvas) return;
  canvas.querySelectorAll(".js-guide").forEach((g) => g.remove());
  if (!lines) return;
  const line = (style: string) => canvas.append(h("div", {class: "js-guide pointer-events-none absolute z-[800] border-cdeepOrange", style}));
  for (const x of new Set(lines.x)) line(`left:${x * colPx}px;top:0;bottom:0;border-left-width:1px;border-left-style:dashed`);
  for (const y of new Set(lines.y)) line(`top:${y * rowPx}px;left:0;right:0;border-top-width:1px;border-top-style:dashed`);
}
