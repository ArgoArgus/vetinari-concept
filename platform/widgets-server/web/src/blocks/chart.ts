// Chart blocks: ECharts (vendored, loaded only when a widget has a chart).
import * as echarts from "/static/vendor/echarts-6.1.0/echarts.esm.min.mjs";
import type { BlockCtx, ChartBlock } from "../embed/types";

/** A block's table as the API sends it: column names, and rows in that order. */
interface Table { columns: string[]; rows: unknown[][] }
/** A row as an object ({column: value}). */
type Row = Record<string, unknown>;

/** A chart block: what the Python chart blocks send (widget-author JSON; each kind reads its own fields). */
interface ChartSpec extends ChartBlock {
  kind: string;
  data: Table;
  format?: string | null;
  /** column -> the column holding its display text */
  labels?: Record<string, string> | null;
  /** name -> colour (a heatmap: low / mid / high) */
  colors?: Record<string, string> | null;
  option?: unknown;
  /** param -> the column of the clicked row it takes */
  emit?: Record<string, string> | null;
  // charts over x and y
  x: string;
  y: string[];
  horizontal?: boolean;
  stack?: boolean;
  size?: string | null;
  label?: string | null;
  series?: string | null;
  series_keys?: Record<string, string> | null;
  // treemap / sunburst (and gauge: value)
  path: string[];
  value: string;
  // sankey / graph
  nodes?: Table;
  source: string;
  target: string;
  node: string;
  group?: string | null;
  // heatmap
  cells: { x: string; y: string; value: string };
  // gauge
  max?: number | null;
}

/** What ECharts passes a formatter or a click handler (the fields read here; values are ECharts'). */
interface EchartsParams {
  name: string;
  value: any;   // a number, or [x, y, value] in a heatmap
  data: any;    // the item as given: a dataset row (array) or an object with its row
  dataIndex: number;
  dataType?: string;
  seriesName: string;
  treePathInfo?: { name: string }[];
}

type Named = (name: string, i: number) => string;

function css(host: HTMLElement, name: string, fallback: string): string {
  const v = getComputedStyle(host.shadowRoot!.querySelector(".pg") || host).getPropertyValue(name).trim();
  return v || fallback;
}

function isObject(v: unknown): v is Record<string, unknown> { return !!v && typeof v === "object" && !Array.isArray(v); }

// Objects merge deeply; an array of objects over an array merges item by item
// (option={"series": [{"areaStyle": {}}]} styles the first generated series).
function merge(base: unknown, extra: unknown): unknown {
  if (Array.isArray(extra) && Array.isArray(base) && extra.every(isObject))
    return base.length >= extra.length ? base.map((b, i) => (i < extra.length ? merge(b, extra[i]) : b))
                                       : extra.map((e, i) => (i < base.length ? merge(base[i], e) : e));
  if (!isObject(extra)) return extra === undefined ? base : extra;
  const obj = base as Record<string, unknown>;
  const out: Record<string, unknown> = {...obj};
  for (const [k, v] of Object.entries(extra))
    out[k] = (isObject(v) && isObject(obj[k])) || (Array.isArray(v) && Array.isArray(obj[k])) ? merge(obj[k], v) : v;
  return out;
}

// Raw options come from widget authors as JSON: drop HTML string formatters.
function clean(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(clean);
  if (isObject(v)) {
    const out: Record<string, unknown> = {};
    for (const [k, x] of Object.entries(v)) {
      if (k === "formatter" && typeof x === "string" && /</.test(x)) continue;
      out[k] = clean(x);
    }
    return out;
  }
  return v;
}

/** The block's rows as objects ({column: value}). */
function records(data: Table | undefined): Row[] {
  return (data?.rows || []).map((r) => Object.fromEntries(data!.columns.map((c, i) => [c, r[i]])));
}

/** treemap / sunburst: the rows as a tree along `path`, each node's value the sum below it, and its row (the path
 *  down to it) for clicks. Top-level nodes take their named colour. */
interface TreeNode { name: string; key: string; value: number; children: TreeNode[]; row: Row }
interface TreeItem { name: string; key: string; value: number; row: Row; children?: TreeItem[] }
function tree(b: ChartSpec, named: Named) {
  const roots: TreeNode[] = [], index = new Map<string, TreeNode>();
  const shown = b.labels || {};
  for (const r of records(b.data)) {
    let level = roots, key = "";
    const row: Row = {};
    const v = Number(r[b.value]) || 0;
    for (const col of b.path) {
      const name = r[col];
      if (name === null || name === undefined || name === "") break;
      row[col] = name;
      key += "\u0000" + name;
      let node = index.get(key);
      if (!node) {
        const text = shown[col] && r[shown[col]] !== null && r[shown[col]] !== undefined ? r[shown[col]] : name;
        node = {name: String(text), key: String(name), value: 0, children: [], row: {...row}};
        index.set(key, node);
        level.push(node);
      }
      node.value += v;
      level = node.children;
    }
  }
  const tidy = (nodes: TreeNode[]): TreeItem[] => nodes.filter((n) => n.value > 0).sort((a, c) => c.value - a.value).map((n) => {
    const kids = tidy(n.children);
    return kids.length ? {...n, children: kids} : {name: n.name, key: n.key, value: n.value, row: n.row};
  });
  return tidy(roots).map((n, i) => ({...n, itemStyle: {color: (b.colors && b.colors[n.key]) || named(n.name, i)}}));
}

/** The chart's ECharts option. */
function option(b: ChartSpec, ctx: BlockCtx): unknown {
  const fmt = ctx.fmt;
  const host = ctx.host;
  const ink = css(host, "--_ink", "#171717"), muted = css(host, "--_muted", "#525252"), line = css(host, "--_line", "#e5e5e5");
  const surface = css(host, "--_surface", "#fff"), primary = css(host, "--_primary", "#007BC2");
  const font = css(host, "--_font", "sans-serif");
  const colors = ctx.palette();
  const named: Named = (name, i) => (b.colors && b.colors[name]) || colors[i % colors.length];
  const tooltip = {backgroundColor: surface, borderColor: line, textStyle: {color: ink, fontFamily: font},
    valueFormatter: (v: unknown) => fmt(v, b.format)};
  const base = {color: colors, backgroundColor: "transparent", textStyle: {fontFamily: font, color: ink}, animationDuration: 400};
  const legend = {textStyle: {color: muted}, icon: "roundRect", itemWidth: 10, itemHeight: 10, type: "scroll"};

  if (b.kind === "treemap" || b.kind === "sunburst") {
    const data = tree(b, named);
    const tip = {...tooltip, trigger: "item", formatter: (p: EchartsParams) => {
      const path = (p.treePathInfo || []).slice(1).map((t) => t.name).join(" › ") || p.name;
      return `${escape(path)}<br><b>${escape(fmt(p.value, b.format))}</b>`;
    }};
    if (b.kind === "treemap") return {...base, tooltip: tip, series: [{type: "treemap", data, roam: false, nodeClick: false,
      breadcrumb: {show: false}, top: 0, left: 0, right: 0, bottom: 0, animationDurationUpdate: 500,
      label: {show: true, color: "#fff", fontSize: 12, overflow: "truncate",
        formatter: (p: EchartsParams) => `{n|${p.name}}\n{v|${fmt(p.value, b.format)}}`,
        rich: {n: {fontWeight: 600, fontSize: 12, color: "#fff"}, v: {fontSize: 11, color: "rgba(255,255,255,.85)", padding: [3, 0, 0, 0]}}},
      // a group's header: plain text (the label's rich formatter would show its markup here)
      upperLabel: {show: true, height: 22, color: "#fff", fontWeight: 700, fontSize: 12, overflow: "truncate",
        formatter: (p: EchartsParams) => `${p.name}   ${fmt(p.value, b.format)}`},
      itemStyle: {borderColor: surface},
      levels: [{itemStyle: {borderWidth: 0, gapWidth: 3, borderColor: surface}, upperLabel: {show: false}},
        {itemStyle: {borderWidth: 3, gapWidth: 1, borderColor: surface, borderColorSaturation: 0.5}, colorSaturation: [0.35, 0.6]},
        {colorSaturation: [0.3, 0.55], itemStyle: {gapWidth: 1, borderColorSaturation: 0.6}}]}]};
    return {...base, tooltip: tip, series: [{type: "sunburst", data, radius: ["14%", "96%"], sort: undefined,
      emphasis: {focus: "ancestor"}, itemStyle: {borderColor: surface, borderWidth: 2, borderRadius: 3},
      label: {rotate: "radial", color: "#fff", fontSize: 11, minAngle: 9, overflow: "truncate"},
      levels: [{}, {r0: "14%", r: "52%", label: {rotate: "tangential", fontWeight: 600}},
        {r0: "52%", r: "96%", itemStyle: {opacity: 0.82}, label: {align: "right", position: "outside", color: muted, silent: false}}]}]};
  }

  if (b.kind === "sankey" || b.kind === "graph") {
    const links = records(b.data).filter((r) => r[b.source] !== null && r[b.target] !== null);
    const nodeRows = new Map(records(b.nodes).map((r): [string, Row] => [String(r[b.node]), r]));
    const names: string[] = [];
    const seen = new Map<string, string>();   // node name -> the column it first appears in
    for (const r of links) for (const col of [b.source, b.target]) {
      const n = String(r[col]);
      if (!seen.has(n)) { seen.set(n, col); names.push(n); }
    }
    for (const n of nodeRows.keys()) if (!seen.has(n)) { seen.set(n, b.node); names.push(n); }
    const groups = [...new Set(names.map((n) => nodeRows.get(n)?.[b.group!]).filter((g) => g !== null && g !== undefined))].map(String);
    const colourOf = (n: string, i: number) => {
      if (b.colors && b.colors[n]) return b.colors[n];
      const g = nodeRows.get(n)?.[b.group!];
      return g !== null && g !== undefined ? named(String(g), groups.indexOf(String(g))) : colors[i % colors.length];
    };
    const sizes = names.map((n) => Number(nodeRows.get(n)?.[b.size!]) || 0);
    const top = Math.max(0, ...sizes);
    const shownCol = (b.labels || {})[b.node];
    const display = (n: string) => {
      const t = shownCol ? nodeRows.get(n)?.[shownCol] : null;
      return t !== null && t !== undefined && t !== "" ? String(t) : n;
    };
    const rowOf = (n: string) => {
      const r = nodeRows.get(n);
      return r ? Object.fromEntries(Object.entries(r).filter(([, v]) => v !== null && v !== undefined && v !== ""))
               : {[seen.get(n)!]: n};
    };
    const nodes = names.map((n, i) => ({name: n, row: rowOf(n), itemStyle: {color: colourOf(n, i)}, display: display(n),
      ...(b.kind === "graph" ? {symbolSize: b.size ? 10 + 40 * Math.sqrt((sizes[i] || 0) / (top || 1)) : 18,
        value: b.size ? sizes[i] : undefined,
        category: b.group && nodeRows.get(n)?.[b.group] !== undefined ? groups.indexOf(String(nodeRows.get(n)![b.group])) : undefined,
        label: {show: !b.size || sizes[i] >= top * 0.12}} : {})}));
    const vmax = Math.max(0, ...links.map((r) => Number(r[b.value]) || 0));
    const edges = links.map((r) => ({source: String(r[b.source]), target: String(r[b.target]), value: Number(r[b.value]) || 0,
      row: {[b.source]: r[b.source], [b.target]: r[b.target], [b.value]: r[b.value]},
      ...(b.kind === "graph" ? {lineStyle: {width: 0.8 + 5 * ((Number(r[b.value]) || 0) / (vmax || 1)),
        opacity: 0.2 + 0.5 * ((Number(r[b.value]) || 0) / (vmax || 1))}} : {})}));
    const tip = {...tooltip, trigger: "item", formatter: (p: EchartsParams) => p.dataType === "edge"
      ? `${escape(display(p.data.source))} ↔ ${escape(display(p.data.target))}<br><b>${escape(fmt(p.data.value, b.format))}</b>`
      : `${escape(display(p.name))}${p.value !== undefined && p.value !== null ? `<br><b>${escape(fmt(p.value, b.format))}</b>` : ""}`};
    if (b.kind === "sankey") return {...base, tooltip: tip, series: [{type: "sankey", data: nodes, links: edges,
      // room on the right for the last column's labels: more of a narrow chart than a fixed 90px
      left: 4, right: "24%", top: 8, bottom: 8, nodeGap: 10, nodeWidth: 14, draggable: false, emphasis: {focus: "adjacency"},
      lineStyle: {color: "gradient", opacity: 0.32, curveness: 0.5},
      label: {color: ink, fontSize: 12, formatter: (p: EchartsParams) => display(p.name)}, itemStyle: {borderWidth: 0, borderRadius: 2}}]};
    return {...base, tooltip: tip, legend: groups.length > 1 ? {...legend, top: 0, data: groups} : undefined,
      series: [{type: "graph", layout: "force", data: nodes, links: edges, roam: true, draggable: true,
        categories: groups.map((g, i) => ({name: g, itemStyle: {color: named(g, i)}})),
        top: groups.length > 1 ? 32 : 8, bottom: 8, left: 8, right: 8,
        // enough pull to the middle that loosely linked nodes stay in the box
        force: {repulsion: 200, edgeLength: [40, 120], gravity: 0.22, friction: 0.15},
        emphasis: {focus: "adjacency", lineStyle: {width: 6}}, lineStyle: {color: "source", curveness: 0.18},
        label: {position: "right", color: ink, fontSize: 11, formatter: (p: EchartsParams) => display(p.name)},
        itemStyle: {borderColor: surface, borderWidth: 1.5}}]};
  }

  if (b.kind === "heatmap") {
    const c = b.cells;
    const rows = records(b.data);
    const xs = [...new Set(rows.map((r) => r[c.x]))], ys = [...new Set(rows.map((r) => r[c.y]))];
    const vals = rows.map((r) => Number(r[c.value])).filter(isFinite);
    const lo = Math.min(...vals), hi = Math.max(...vals);
    const low = b.colors?.low || surface, high = b.colors?.high || primary;
    const textOf = (col: string) => {
      const t = (b.labels || {})[col];
      const m = new Map(rows.map((r): [unknown, unknown] => [r[col], t && r[t] !== null && r[t] !== undefined ? r[t] : r[col]]));
      return (v: unknown) => String(m.get(v) ?? v);
    };
    const xText = textOf(c.x), yText = textOf(c.y);
    const inRange = {color: b.colors?.mid ? [low, b.colors.mid, high] : [low, high]};
    return {...base, tooltip: {...tooltip, trigger: "item", formatter: (p: EchartsParams) =>
        `${escape(yText(ys[p.value[1]]))} · ${escape(xText(xs[p.value[0]]))}<br><b>${escape(fmt(p.value[2], b.format))}</b>`},
      grid: {left: 8, right: 12, top: 8, bottom: 44, containLabel: true},
      xAxis: {type: "category", data: xs, axisLabel: {color: muted, hideOverlap: true, formatter: xText}, axisLine: {show: false},
        axisTick: {show: false}, splitArea: {show: false}},
      yAxis: {type: "category", data: ys, inverse: true, axisLabel: {color: muted, formatter: yText}, axisLine: {show: false},
        axisTick: {show: false}},
      visualMap: {min: lo, max: hi, calculable: false, orient: "horizontal", left: "center", bottom: 0, itemHeight: 140,
        itemWidth: 10, text: [fmt(hi, b.format), fmt(lo, b.format)], textStyle: {color: muted, fontSize: 11}, inRange},
      series: [{type: "heatmap", data: rows.map((r) => ({value: [xs.indexOf(r[c.x]), ys.indexOf(r[c.y]), r[c.value]], row: r})),
        itemStyle: {borderColor: surface, borderWidth: 1.5, borderRadius: 3},
        emphasis: {itemStyle: {borderColor: ink, borderWidth: 1.5}}}]};
  }

  if (b.kind === "radar") {
    const rows = records(b.data);
    const top = Math.max(0, ...rows.flatMap((r) => b.y.map((y) => Number(r[y]) || 0)));
    return {...base, tooltip: {...tooltip, trigger: "item"}, legend: {...legend, bottom: 0},
      radar: {indicator: rows.map((r) => ({name: String(r[b.x]), max: top * 1.1 || 1})), radius: "66%", center: ["50%", "48%"],
        axisName: {color: muted, fontSize: 11}, splitLine: {lineStyle: {color: line}}, axisLine: {lineStyle: {color: line}},
        splitArea: {areaStyle: {color: ["transparent"]}}},
      series: [{type: "radar", symbolSize: 4, data: b.y.map((y, i) => ({name: y, value: rows.map((r) => r[y]),
        itemStyle: {color: named(y, i)}, lineStyle: {width: 2}, areaStyle: {opacity: i === 0 ? 0.25 : 0.08}}))}]};
  }

  if (b.kind === "gauge") {
    const v = b.data?.rows?.[0]?.[0];
    return {...base, series: [{type: "gauge", min: 0, max: b.max || 100, startAngle: 215, endAngle: -35, radius: "92%",
      center: ["50%", "58%"], progress: {show: true, width: 14, roundCap: true, itemStyle: {color: named(b.value, 0)}},
      axisLine: {roundCap: true, lineStyle: {width: 14, color: [[1, line]]}}, pointer: {show: false},
      axisTick: {show: false}, splitLine: {show: false}, axisLabel: {show: false}, anchor: {show: false}, title: {show: false},
      detail: {valueAnimation: true, offsetCenter: [0, "0%"], fontSize: 26, fontWeight: 700, color: ink,
        formatter: (x: unknown) => fmt(x, b.format)}, data: [{value: v ?? 0}]}]};
  }

  const source = [b.data.columns, ...b.data.rows];
  const valueAxis = {type: "value", axisLabel: {color: muted, formatter: (v: unknown) => fmt(v, b.format)},
    splitLine: {lineStyle: {color: line}}, axisLine: {show: false}};
  const xi = b.data.columns.indexOf(b.x), shownX = (b.labels || {})[b.x];
  const si = shownX ? b.data.columns.indexOf(shownX) : -1;
  const xText = si >= 0 ? new Map(b.data.rows.map((r): [string, unknown] => [String(r[xi]), r[si]])) : null;
  const catAxis = {type: "category", axisLabel: {color: muted, hideOverlap: true,
    ...(xText ? {formatter: (v: unknown) => String(xText.get(String(v)) ?? v)} : {})}, axisLine: {lineStyle: {color: line}},
    axisTick: {show: false}};
  const xy: Record<string, unknown> & { grid: object; tooltip: object } = {
    ...base,
    grid: {left: 8, right: 12, top: b.y.length > 1 ? 32 : 12, bottom: 8, containLabel: true},
    legend: b.y.length > 1 || b.kind === "pie" || b.kind === "funnel" ? {...legend, top: 0} : undefined,
    tooltip: {...tooltip, trigger: b.kind === "pie" || b.kind === "funnel" ? "item" : "axis"},
    dataset: {source},
  };
  if (b.kind === "pie" || b.kind === "funnel") {
    const names = b.data.rows.map((r) => r[0]);
    const color = (p: EchartsParams) => named(String(names[p.dataIndex]), p.dataIndex);
    if (b.kind === "funnel") return merge(xy, {series: [{type: "funnel", encode: {itemName: b.x, value: b.y[0]},
      top: 30, bottom: 6, left: "8%", width: "84%", gap: 2, sort: "descending", minSize: "8%",
      label: {position: "inside", color: "#fff", formatter: (p: EchartsParams) => `${p.name}`}, itemStyle: {color, borderColor: surface, borderWidth: 1}}]});
    return merge(xy, {series: [{type: "pie", radius: ["45%", "72%"], encode: {itemName: b.x, value: b.y[0]},
      label: {color: muted}, itemStyle: {color, borderColor: surface, borderWidth: 2}}]});
  }
  const kind = b.kind === "area" ? "line" : b.kind;
  const zi = b.size ? b.data.columns.indexOf(b.size) : -1, li = b.label ? b.data.columns.indexOf(b.label) : -1;
  const zmax = zi >= 0 ? Math.max(0, ...b.data.rows.map((r) => Number(r[zi]) || 0)) : 0;
  if (kind === "scatter") {
    xy.tooltip = {...tooltip, trigger: "item", formatter: (p: EchartsParams) => {
      const r = p.data || [];
      const head = li >= 0 ? `<b>${escape(r[li])}</b><br>` : "";
      const yv = r[b.data.columns.indexOf(p.seriesName)];
      return `${head}${escape(p.seriesName)}: ${escape(fmt(yv, b.format))}<br>${escape(b.x)}: ${escape(fmt(r[xi]))}` +
        (zi >= 0 ? `<br>${escape(b.size)}: ${escape(fmt(r[zi], b.format))}` : "");
    }};
  }
  const series = b.y.map((y, i) => ({
    type: kind, name: y, encode: b.horizontal ? {y: b.x, x: y} : {x: b.x, y},
    stack: b.stack ? "total" : undefined, smooth: kind === "line" ? 0.2 : undefined, showSymbol: false,
    areaStyle: b.kind === "area" ? {opacity: b.stack ? 0.55 : 0.25} : undefined,
    symbolSize: kind !== "scatter" ? undefined
      : zi >= 0 ? (v: unknown[]) => 5 + 26 * Math.sqrt(Math.max(Number(v?.[zi]) || 0, 0) / (zmax || 1)) : 8,
    itemStyle: {...(kind === "bar" ? {borderRadius: b.horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]} : {}),
      ...(kind === "scatter" ? {opacity: 0.78, borderColor: surface, borderWidth: 0.6} : {}),
      ...(b.colors && b.colors[y] ? {color: b.colors[y]} : {})},
    lineStyle: b.colors && b.colors[y] ? {color: b.colors[y]} : undefined,
    emphasis: b.stack ? {focus: "series"} : undefined,
    barMaxWidth: 36,
  }));
  // A scatter over numbers spreads its points by value (a category axis would space them evenly).
  const numericX = kind === "scatter" && b.data.rows.some((r) => typeof r[xi] === "number");
  const xAxis = numericX ? {...valueAxis, scale: true, axisLabel: {color: muted}, name: b.x, nameLocation: "middle",
    nameGap: 26, nameTextStyle: {color: muted}} : b.horizontal ? valueAxis : catAxis;
  if (numericX) xy.grid = {...xy.grid, bottom: 24};
  return merge(xy, {xAxis, yAxis: b.horizontal ? catAxis : valueAxis, series});
}

function escape(s: unknown): string {
  return String(s).replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"} as Record<string, string>)[c]);
}

/** What a click selected, as a row ({column: value}): a node's or cell's own row, a data row, or (a stacked or
 *  pivoted chart) the clicked series' name under the series column. */
function clicked(b: ChartSpec, p: EchartsParams): Row | null | undefined {
  if (p.data && isObject(p.data) && isObject(p.data.row)) return p.data.row;
  let row = Array.isArray(p.data) ? Object.fromEntries(b.data.columns.map((c, i) => [c, p.data[i]])) : p.data;
  if (b.series && row && p.seriesName) row = {...row, [b.series]: (b.series_keys || {})[p.seriesName] ?? p.seriesName};
  return row;
}

export function mount(box: HTMLElement & { pgChart?: unknown }, b: ChartSpec, ctx: BlockCtx): void {
  let chart: any = null;   // the ECharts instance
  const fit = new ResizeObserver(() => chart?.resize());
  fit.observe(box);
  const draw = () => {
    chart?.dispose();
    chart = echarts.init(box, null, {renderer: "canvas"});
    chart.setOption(merge(option(b, ctx), clean(b.option || {})));
    box.pgChart = chart;   // for scripted tests and host pages
    chart.on("click", (p: EchartsParams) => {
      const row = clicked(b, p);
      let params = b.emit && row ? Object.fromEntries(Object.entries(b.emit).map(([k, col]) => [k, row[col]])) : null;
      // A node or cell emits what it has (a region node no category): leave the rest out, don't clear them.
      if (params && (p.data?.row || b.kind === "heatmap"))
        params = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== null && v !== undefined));
      ctx.select(b, row, p.dataIndex, params && Object.keys(params).length ? params : null);
    });
  };
  draw();
  ctx.add({
    resize: () => chart?.resize(),
    theme: () => requestAnimationFrame(draw),   // after the theme class flips, re-read the colours
    dispose: () => { fit.disconnect(); chart?.dispose(); },
  });
}
