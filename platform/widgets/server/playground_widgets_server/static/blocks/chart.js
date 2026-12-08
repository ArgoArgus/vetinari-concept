// Chart blocks: ECharts (vendored, loaded only when a widget has a chart).
import * as echarts from "../vendor/echarts-6.1.0/echarts.esm.min.mjs";

function css(host, name, fallback) {
  const v = getComputedStyle(host.shadowRoot.querySelector(".pg") || host).getPropertyValue(name).trim();
  return v || fallback;
}

function isObject(v) { return v && typeof v === "object" && !Array.isArray(v); }

// Objects merge deeply; an array of objects over an array merges item by item
// (option={"series": [{"areaStyle": {}}]} styles the first generated series).
function merge(base, extra) {
  if (Array.isArray(extra) && Array.isArray(base) && extra.every(isObject))
    return base.length >= extra.length ? base.map((b, i) => (i < extra.length ? merge(b, extra[i]) : b))
                                       : extra.map((e, i) => (i < base.length ? merge(base[i], e) : e));
  if (!isObject(extra)) return extra === undefined ? base : extra;
  const out = {...base};
  for (const [k, v] of Object.entries(extra))
    out[k] = (isObject(v) && isObject(base[k])) || (Array.isArray(v) && Array.isArray(base[k])) ? merge(base[k], v) : v;
  return out;
}

// Raw options come from widget authors as JSON: drop HTML string formatters.
function clean(v) {
  if (Array.isArray(v)) return v.map(clean);
  if (isObject(v)) {
    const out = {};
    for (const [k, x] of Object.entries(v)) {
      if (k === "formatter" && typeof x === "string" && /</.test(x)) continue;
      out[k] = clean(x);
    }
    return out;
  }
  return v;
}

function option(b, ctx) {
  const fmt = ctx.fmt;
  const host = ctx.host;
  const ink = css(host, "--_ink", "#171717"), muted = css(host, "--_muted", "#525252"), line = css(host, "--_line", "#e5e5e5");
  const font = css(host, "--_font", "sans-serif");
  const colors = ctx.palette();
  const source = [b.data.columns, ...b.data.rows];
  const valueAxis = {type: "value", axisLabel: {color: muted, formatter: (v) => fmt(v, b.format)},
    splitLine: {lineStyle: {color: line}}, axisLine: {show: false}};
  const catAxis = {type: "category", axisLabel: {color: muted, hideOverlap: true}, axisLine: {lineStyle: {color: line}},
    axisTick: {show: false}};
  const base = {
    color: colors, backgroundColor: "transparent", textStyle: {fontFamily: font, color: ink},
    animationDuration: 300,
    grid: {left: 8, right: 12, top: b.y.length > 1 ? 32 : 12, bottom: 8, containLabel: true},
    legend: b.y.length > 1 || b.kind === "pie" ? {top: 0, textStyle: {color: muted}, icon: "roundRect", itemWidth: 10,
      itemHeight: 10} : undefined,
    tooltip: {trigger: b.kind === "pie" ? "item" : "axis", backgroundColor: css(host, "--_surface", "#fff"),
      borderColor: line, textStyle: {color: ink, fontFamily: font},
      valueFormatter: (v) => fmt(v, b.format)},
    dataset: {source},
  };
  if (b.kind === "pie") {
    return merge(base, {series: [{type: "pie", radius: ["45%", "72%"], encode: {itemName: b.x, value: b.y[0]},
      label: {color: muted}, itemStyle: {borderColor: css(host, "--_surface", "#fff"), borderWidth: 2}}]});
  }
  const kind = b.kind === "area" ? "line" : b.kind;
  const series = b.y.map((y) => ({
    type: kind, name: y, encode: b.horizontal ? {y: b.x, x: y} : {x: b.x, y},
    stack: b.stack ? "total" : undefined, smooth: kind === "line" ? 0.2 : undefined, showSymbol: false,
    areaStyle: b.kind === "area" ? {opacity: 0.25} : undefined,
    symbolSize: kind === "scatter" ? 8 : undefined,
    itemStyle: kind === "bar" ? {borderRadius: b.horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]} : undefined,
    barMaxWidth: 36,
  }));
  return merge(base, {xAxis: b.horizontal ? valueAxis : catAxis, yAxis: b.horizontal ? catAxis : valueAxis, series});
}

export function mount(box, b, ctx) {
  let chart = null;
  const fit = new ResizeObserver(() => chart?.resize());
  fit.observe(box);
  const draw = () => {
    chart?.dispose();
    chart = echarts.init(box, null, {renderer: "canvas"});
    chart.setOption(merge(option(b, ctx), clean(b.option || {})));
    box.pgChart = chart;   // for scripted tests and host pages
    chart.on("click", (p) => {
      const row = Array.isArray(p.data) ? Object.fromEntries(b.data.columns.map((c, i) => [c, p.data[i]])) : p.data;
      const params = b.emit && row ? Object.fromEntries(Object.entries(b.emit).map(([k, col]) => [k, row[col]])) : null;
      ctx.select(b, row, p.dataIndex, params);
    });
  };
  draw();
  ctx.add({
    resize: () => chart?.resize(),
    theme: () => requestAnimationFrame(draw),   // after the theme class flips, re-read the colours
    dispose: () => { fit.disconnect(); chart?.dispose(); },
  });
}
