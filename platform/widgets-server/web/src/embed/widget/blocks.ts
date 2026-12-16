/** How each block of a render is drawn. Charts and maps load their own bundles when they are drawn. */

import type {Block, BlockCtx, BlockType, KpiBlock, KpiItem, ListBlock, TableBlock, TextBlock, EmptyBlock,
  ChartBlock, MapBlock, Params} from "../types";
import {el} from "../dom";
import {fmt} from "../format";
import {markdown} from "../markdown";
import {carousel} from "./carousel";

type Tone = "good" | "bad" | "flat";

/** A sparkline: the figure's recent history, its last point marked. Its colour is the tile's delta's (`toneOf`),
 *  so the line and the arrow never disagree; without a delta, its first value against its last. */
function spark(values: (number | null)[], good: KpiItem["good"], toneOf: Tone | null = null): SVGSVGElement | null {
  const ns = "http://www.w3.org/2000/svg";
  const v = values.map((x) => (typeof x === "number" && isFinite(x) ? x : null));
  const nums = v.filter((x): x is number => x !== null);
  if (nums.length < 2) return null;
  const lo = Math.min(...nums), hi = Math.max(...nums), W = 120, H = 28;
  const x = (k: number) => (k / (v.length - 1)) * W;
  const y = (n: number) => H - 3 - (hi > lo ? ((n - lo) / (hi - lo)) * (H - 6) : (H - 6) / 2);
  const pts = v.map((n, k) => (n === null ? null : [x(k), y(n)] as const)).filter((p): p is readonly [number, number] => p !== null);
  const first = nums[0], last = nums[nums.length - 1];
  const tone = toneOf || (last === first ? "flat" : (last > first) === (good !== "down") ? "good" : "bad");
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("class", `spark ${tone}`); svg.setAttribute("aria-hidden", "true");
  const line = pts.map((p, k) => `${k ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
  const area = document.createElementNS(ns, "path");
  area.setAttribute("d", `${line}L${pts[pts.length - 1][0].toFixed(1)},${H}L${pts[0][0].toFixed(1)},${H}Z`);
  area.setAttribute("class", "a");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", line); path.setAttribute("class", "l");
  const dot = document.createElementNS(ns, "circle");
  dot.setAttribute("cx", String(pts[pts.length - 1][0])); dot.setAttribute("cy", String(pts[pts.length - 1][1]));
  dot.setAttribute("r", "2.5");
  svg.append(area, path, dot);
  return svg;
}

const deltaTone = (i: KpiItem): Tone | null => (typeof i.delta === "number" && isFinite(i.delta)
  ? (i.delta === 0 ? "flat" : (i.delta > 0) === (i.good !== "down") ? "good" : "bad") : null);

function kpi(b: KpiBlock): HTMLElement {
  const delta = (i: KpiItem) => {
    if (!("delta" in i)) return null;
    const d = i.delta;
    if (typeof d !== "number" || !isFinite(d)) return el("span", {class: "delta", text: "—"});
    const tone = deltaTone(i);
    const shown = fmt(Math.abs(d), i.delta_format || "percent:1");
    return el("span", {class: `delta ${tone}`, title: `${d > 0 ? "Up" : d < 0 ? "Down" : "No change"} ${shown}`},
      `${d > 0 ? "▲" : d < 0 ? "▼" : "■"} ${shown}`);
  };
  const has = (v: unknown) => v !== null && v !== undefined;
  return el("div", {class: `kpis n${b.items.length}`}, b.items.map((i) => el("div", {class: "kpi-item"},
    el("div", {class: "kpi-label", text: i.label ?? ""}),
    el("div", {class: typeof i.value === "string" && i.value.length > 12 ? "kpi-value words" : "kpi-value",
      text: fmt(i.value, i.format)}),
    has(i.caption) || "delta" in i ? el("div", {class: "kpi-caption"}, delta(i), has(i.caption) ? ` ${i.caption}` : null) : null,
    Array.isArray(i.spark) && i.spark.length > 1 ? spark(i.spark, i.good, deltaTone(i)) : null)));
}

function text(b: TextBlock): HTMLElement {
  return el("div", {class: b.kind === "finding" ? "md finding" : "md"}, markdown(b.markdown));
}

function empty(b: EmptyBlock): HTMLElement {
  return el("div", {class: "notice empty", role: "status"}, el("div", {class: "icon", text: "–"}),
    el("div", {class: "msg md"}, markdown(b.message)));   // the same safe markdown as text blocks
}

function list(b: ListBlock, ctx: BlockCtx): HTMLElement {
  const top = b.bar ? Math.max(0, ...b.items.map((i) => Math.abs(typeof i.value === "number" ? i.value : 0))) : 0;
  const has = (v: unknown) => v !== null && v !== undefined;
  return el("ul", {class: `list ${b.bar ? "bars" : ""}`}, b.items.map((i, n) =>
    el("li", {onclick: () => ctx.select(b, i, n, i.params)},
      i.color ? el("span", {class: "dot", style: `background:${i.color}`}) : null,
      el("div", {class: "l"}, el("div", {class: "t", text: fmt(i.label)}),
        has(i.subtitle) ? el("div", {class: "s", text: fmt(i.subtitle)}) : null,
        b.bar ? el("div", {class: "bar"}, el("span", {style: `width:${top ? (Math.abs(Number(i.value) || 0) / top) * 100 : 0}%;` +
          (i.color ? `background:${i.color}` : "")})) : null),
      has(i.badge) ? el("span", {class: `badge ${i.tone || ""}`, text: String(i.badge)}) : null,
      has(i.value) ? el("span", {class: "v", text: fmt(i.value, b.format)}) : null)));
}

function table(b: TableBlock, ctx: BlockCtx): HTMLElement {
  const wrap = el("div");
  const shown = b.columns.map((c, j) => [c, j] as const).filter(([c]) => !c.hidden);
  const numeric = b.columns.map((_, j) => b.rows.some((r) => typeof r[j] === "number"));
  const emit = b.emit;
  const paramsOf = (row: Record<string, unknown>): Params | null =>
    emit ? Object.fromEntries(Object.entries(emit).map(([p, col]) => [p, row[col]])) : null;
  let page = 0;
  const size = Math.max(1, b.page_size || 10);
  const pages = Math.max(1, Math.ceil(b.rows.length / size));
  const draw = () => {
    const rows = b.rows.slice(page * size, page * size + size);
    const tableEl = el("table", {},
      el("thead", {}, el("tr", {}, shown.map(([c, j]) => el("th", {class: numeric[j] ? "num" : null, text: c.label})))),
      el("tbody", {}, rows.map((r, n) => {
        const row = Object.fromEntries(b.columns.map((c, j) => [c.key, r[j]]));
        return el("tr", {onclick: () => ctx.select(b, row, page * size + n, paramsOf(row))},
          shown.map(([c, j]) => el("td", {class: numeric[j] ? "num" : null, text: fmt(r[j], c.format)})));
      })));
    const pager = pages > 1 ? el("div", {class: "pager"},
      el("button", {onclick: () => { page--; draw(); }, disabled: page === 0 ? "" : null, text: "‹"}),
      `${page + 1} / ${pages}`,
      el("button", {onclick: () => { page++; draw(); }, disabled: page >= pages - 1 ? "" : null, text: "›"})) : null;
    wrap.replaceChildren(el("div", {class: "table-wrap"}, tableEl), ...(pager ? [pager] : []));
  };
  draw();
  return wrap;
}

/** A block drawn by its own bundle, loaded when it is first drawn (absolute: it resolves against the widget
 *  server from any host page). */
/** The bundles' own types (type-only: nothing of them is bundled here). */
type Bundles = { chart: typeof import("../../blocks/chart"); map: typeof import("../../blocks/map") };
type Drawn = { chart: ChartBlock; map: MapBlock };
type Mount<K extends keyof Bundles> = (box: HTMLElement, b: Drawn[K], ctx: BlockCtx) => unknown;
function lazyBlock<K extends keyof Bundles>(kind: K, b: Drawn[K], ctx: BlockCtx, fallback: number): HTMLElement {
  const box = el("div", {class: kind, style: `height:${b.height || fallback}px`});
  ctx.lazy(box, () => (import(new URL(`/static/js/blocks/${kind}.js`, import.meta.url).href) as Promise<Bundles[K]>)
    .then((m) => (m.mount as Mount<K>)(box, b, ctx)));
  return box;
}

type Renderers = { [K in BlockType]: (b: Extract<Block, { type: K }>, ctx: BlockCtx) => HTMLElement };
export const RENDER: Renderers = {
  kpi, text, empty, list, table, carousel,
  chart: (b, ctx) => lazyBlock("chart", b, ctx, 240),
  map: (b, ctx) => lazyBlock("map", b, ctx, 320),
};

/** One block as the API sent it ("unknown block" for a type this script doesn't know yet). */
export function renderBlock(b: Block, ctx: BlockCtx): HTMLElement {
  const draw = RENDER[b.type] as ((b: Block, ctx: BlockCtx) => HTMLElement) | undefined;
  return draw ? draw(b, ctx) : el("div", {text: `(unknown block ${(b as {type: string}).type})`});
}
