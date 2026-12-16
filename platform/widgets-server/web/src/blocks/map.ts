// Map blocks: MapLibre GL (vendored, loaded only when a widget has a map).
// A raster basemap (Mapbox with the playground's public token, or CARTO),
// points and shapes from the widget, and any raw layers it adds.
import * as maplibregl from "/static/vendor/maplibre-gl-6.16.0/maplibre-gl.mjs";
import type {BlockCtx, MapBlock, Params} from "../embed/types";

// --- what a map block carries (the rest of MapBlock, which types.ts leaves open) -------------------

/** GeoJSON coordinates: a position, or nested arrays of them. */
type Position = number[];
type Coords = Position | Coords[];
interface Geometry { type: string; coordinates: Coords }
interface Feature { type: "Feature"; id?: string | number; properties: Record<string, unknown>; geometry: Geometry | null }
interface FeatureCollection { type: "FeatureCollection"; features: Feature[] }
/** [[west, south], [east, north]] */
type Bounds = [[number, number], [number, number]];
/** A MapLibre expression, layer or paint (plain JSON). */
type Expr = unknown[];
type Json = Record<string, unknown>;

interface BasemapTiles { tiles?: string[]; attribution?: string }

/** A vector tile overlay (Tiles(...) on the Python side). */
interface Overlay {
  tiles: string[];
  server?: string | null;
  source?: string | null;
  name?: string | null;
  layer?: string;
  kind?: string | null;
  color?: string | null;
  colors?: Record<string, string> | null;
  weight?: string | null;
  fields?: string[] | null;
  opacity?: number | null;
  paint?: Json | null;
  filter?: unknown;
  minzoom?: number | null;
  maxzoom?: number | null;
  drill?: string | null;
  emit?: Record<string, string> | null;
  id_field?: string | null;
  label?: string | null;
  popup?: string[] | null;
}

interface MapSpec extends MapBlock {
  points: FeatureCollection;
  shapes: FeatureCollection;
  overlays?: Overlay[] | null;
  layers?: Json[] | null;
  basemap?: { light?: BasemapTiles; dark?: BasemapTiles } | null;
  name?: string | null;
  format?: string | null;
  legend?: boolean;
  colored?: boolean;
  colors?: Record<string, string> | null;
  shade_by?: string | null;
  shade_colors?: [string, string] | null;
  shade_range?: [unknown, unknown] | null;
  size_by?: string | null;
  size_range?: [unknown, unknown] | null;
  bounds?: Bounds | null;
  focus?: Bounds | null;
  center?: [number, number] | null;
  zoom?: number | null;
  fullscreen?: boolean;
  draw?: string | null;
}

/** One layer of the legend (and of the layer switch). */
interface LayerGroup { key: string; name: string; ids: string[]; parts: string[] }

/** A feature, event or control as MapLibre hands it over: untyped, like the library itself (src/vendor.d.ts). */
type MapValue = any;

/** A drill level: the boundary clicked into. */
interface Crumb { id?: unknown; name: string; skip?: boolean }

const CSS_URL = new URL("/static/vendor/maplibre-gl-6.16.0/maplibre-gl.css", import.meta.url).href;
const TILE_HOSTS = [/^https:\/\/api\.mapbox\.com\//, /^https:\/\/[a-d]\.basemaps\.cartocdn\.com\//];
let SHEET: CSSStyleSheet | null = null;

async function sheet(): Promise<CSSStyleSheet> {
  if (!SHEET) {
    SHEET = new CSSStyleSheet();
    SHEET.replaceSync(await (await fetch(CSS_URL, {mode: "cors", credentials: "omit"})).text());
  }
  return SHEET;
}

function cssVar(host: HTMLElement, name: string, fallback: string): string {
  const v = getComputedStyle(host.shadowRoot!.querySelector(".pg") || host).getPropertyValue(name).trim();
  return v || fallback;
}

function basemap(b: MapSpec, dark: boolean): { tiles: string[]; attribution: string } {
  const bm = (b.basemap || {})[dark ? "dark" : "light"] || {};
  const tiles = (bm.tiles || []).filter((t) => TILE_HOSTS.some((re) => re.test(t)));
  return {tiles, attribution: bm.attribution || ""};
}

// H3 cell heatmaps (a source with h3_resolution and count: one point per H3
// cell, or one per location when zoomed in). Each kernel covers its cell's real
// size in pixels at every zoom, so neighbouring cells blend into a surface
// instead of a grid of dots, and the weight is ln(count) against a busy cell at
// that resolution (`peak`: defaults tuned on dense point data; a source with
// sparser cells draws paler).
const H3HEAT = {
  edge: {1: 418676, 2: 158244, 3: 59811, 4: 22606, 5: 8544, 6: 3229, 7: 1221, 8: 461, 9: 174},   // metres
  peak: {1: 200000, 2: 71810, 3: 60545, 4: 24333, 5: 11342, 6: 4163, 7: 2090, 8: 947, 9: 154},
  kernel: 1.6,                   // radius in cell spacings (√3 × edge)
  curve: [[0, 0], [0.3, 0.02], [0.55, 0.15], [0.75, 0.45], [0.9, 0.8], [1, 1]],
  pointMeters: 110, pointWeight: 0.3, intensity: 2.4,
};
// Heroicons (outline).
const ICONS = {
  draw: "m16.862 4.487 1.687-1.688a1.875 1.875 0 1 1 2.652 2.652L10.582 16.07a4.5 4.5 0 0 1-1.897 1.13L6 18l.8-2.685a4.5 4.5 0 0 1 1.13-1.897l8.932-8.931Zm0 0L19.5 7.125M18 14v4.75A2.25 2.25 0 0 1 15.75 21H5.25A2.25 2.25 0 0 1 3 18.75V8.25A2.25 2.25 0 0 1 5.25 6H10",
  clear: "m14.74 9-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 0 1-2.244 2.077H8.084a2.25 2.25 0 0 1-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 0 0-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 0 1 3.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 0 0-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 0 0-7.5 0",
  home: "m2.25 12 8.954-8.955c.44-.439 1.152-.439 1.591 0L21.75 12M4.5 9.75v10.125c0 .621.504 1.125 1.125 1.125H9.75v-4.875c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21h4.125c.621 0 1.125-.504 1.125-1.125V9.75M8.25 21h8.25",
};
const MPP0 = 78271;              // metres per pixel at z0 (512 px tiles, at the equator)
// Density ramp: transparent at the low end (no pale wash over sparse areas),
// the playground blues through to deep navy for the busiest cores.
const H3RAMP = {
  light: [[0, "rgba(134,182,239,0)"], [0.15, "rgba(134,182,239,0.35)"], [0.4, "#86b6ef"], [0.65, "#3987e5"],
          [0.85, "#1c5cab"], [1, "#0d366b"]],
  dark: [[0, "rgba(28,92,171,0)"], [0.15, "rgba(28,92,171,0.45)"], [0.4, "#1c5cab"], [0.65, "#3987e5"],
         [0.85, "#86b6ef"], [1, "#cde2fb"]],
};
function h3Paint(o: Overlay, dark: boolean): Json {
  const share = 1;               // the peaks hold for unfiltered sources; a filtered one draws paler
  const byRes = (table: Record<string, number>, fallback: number): Expr => ["match", ["get", "h3_resolution"],
    ...Object.entries(table).flatMap(([r, v]) => [Number(r), v]), fallback];
  const cell = ["==", ["get", "kind"], "cell"];
  const meters = ["case", cell, byRes(Object.fromEntries(Object.entries(H3HEAT.edge)
    .map(([r, e]) => [r, H3HEAT.kernel * Math.sqrt(3) * e])), H3HEAT.pointMeters), H3HEAT.pointMeters];
  const at = (z: number): Expr => ["min", 220, ["max", 4, ["*", 2 ** z / MPP0, meters]]];
  const lnPeak = Object.fromEntries(Object.entries(H3HEAT.peak).map(([r, p]) => [r, Math.log1p(Math.max(4, p * share))]));
  return {
    "heatmap-radius": ["interpolate", ["exponential", 2], ["zoom"], ...Array.from({length: 19}, (_, z) => [z, at(z)]).flat()],
    "heatmap-weight": ["case", cell,
      ["interpolate", ["linear"],
        ["min", 1, ["/", ["ln", ["+", 1, ["coalesce", ["get", "count"], 0]]], byRes(lnPeak, Math.log1p(200000))]],
        ...H3HEAT.curve.flat()],
      H3HEAT.pointWeight],
    "heatmap-intensity": H3HEAT.intensity,
    "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], ...H3RAMP[dark ? "dark" : "light"].flat()],
  };
}

const HEAT = {
  light: ["rgba(134,182,239,0)", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"],
  dark: ["rgba(28,92,171,0)", "#1c5cab", "#3987e5", "#86b6ef", "#cde2fb"],
};
// Hexagons, quietest to busiest: the busiest is the strongest colour in both themes (dark navy on a light map,
// a saturated deep blue on a dark one), and quiet cells are also more transparent (HEX_OPACITY).
const HEX = {
  light: ["#c6dbf5", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"],
  dark: ["#2c3a4a", "#284d78", "#1f5fa8", "#1a62d0", "#0b4fd6"],
};
const HEX_OPACITY = [0.35, 0.85];

// Vector tile overlays (registered tile servers). Only hosts the
// widget server listed for this render (layout.tile_hosts) may serve them.
// A tile URL with one query parameter set (or removed); keeps {z}/{x}/{y} intact.
function withParam(url: string, key: string, value: unknown): string {
  const [path, query = ""] = url.split("?");
  const q = new URLSearchParams(query);
  if (value === null || value === undefined) q.delete(key); else q.set(key, String(value));
  const qs = q.toString().replace(/\+/g, "%20");
  return qs ? `${path}?${qs}` : path;
}

// Hexagons (Tiles(kind="hexagons")): the H3 cells a heatmap source sends (one point per cell, with its
// h3_index and count) drawn as their outlines, coloured by count. Where the source sends one point per location
// instead (some sources do when zoomed in) they are grouped into finer cells here. Tiles overlap by a buffer, so a
// cell or a location can arrive twice: each is counted once.
const HEX_RES_FROM_POINTS = (zoom: number): number => Math.min(12, Math.max(9, Math.floor(zoom) - 3));

function hexagons(map: MapValue, o: Overlay, id: string, h3: MapValue): FeatureCollection {
  const cells = new Map<string, number>(), seen = new Set<unknown>();
  const res = HEX_RES_FROM_POINTS(map.getZoom());
  for (const f of map.querySourceFeatures(id, {sourceLayer: o.layer})) {
    const p = f.properties || {};
    const w = o.weight ? Number(p[o.weight]) || 0 : 1;
    if (p.h3_index) { cells.set(p.h3_index, Math.max(cells.get(p.h3_index) || 0, w)); continue; }
    if (!f.geometry || f.geometry.type !== "Point") continue;
    const key = p.id ?? f.id ?? f.geometry.coordinates.join(",");
    if (seen.has(key)) continue;
    seen.add(key);
    const [lng, lat] = f.geometry.coordinates;
    const c = h3.latLngToCell(lat, lng, res);
    cells.set(c, (cells.get(c) || 0) + (w || 1));
  }
  let max = 1;
  for (const n of cells.values()) if (n > max) max = n;
  const features: Feature[] = [];
  for (const [c, n] of cells) {
    features.push({type: "Feature", properties: {count: n, t: Math.log1p(n) / Math.log1p(max)},
      geometry: {type: "Polygon", coordinates: [h3.cellToBoundary(c, true)]}});
  }
  return {type: "FeatureCollection", features};
}

function overlays(b: MapSpec, ctx: BlockCtx, dark: boolean, tilesFor = (o: Overlay): string[] => o.tiles): { sources: Json; layers: Json[] } {
  const allowed = (ctx.layout && ctx.layout.tile_hosts) || [];
  const primary = cssVar(ctx.host, "--_primary", "#007BC2");
  const surface = cssVar(ctx.host, "--_surface", "#ffffff");
  const sources: Json = {}, layers: Json[] = [];
  (b.overlays || []).forEach((o, i) => {
    if (!o.tiles.every((t) => allowed.some((h) => t.startsWith(h + "/")))) {
      console.warn("pg-widget: tile host not allowed for this widget", o.tiles);
      return;
    }
    const id = `overlay-${i}`;
    // Datasets (server "curated") carry each point's own feature id; tile servers' features have an "id" property.
    sources[id] = {type: "vector", tiles: tilesFor(o), minzoom: 0, maxzoom: 16,
      ...(o.server === "curated" ? {} : {promoteId: "id"})};
    const color = o.colors && o.color
      ? ["match", ["to-string", ["get", o.color]], ...Object.entries(o.colors).flat(), primary]
      : (o.color && o.color.startsWith("#")) || (o.color && o.color.startsWith("rgb")) ? o.color : primary;
    const base = {id, source: id, "source-layer": o.layer, ...(o.minzoom != null ? {minzoom: o.minzoom} : {}),
      ...(o.maxzoom != null ? {maxzoom: o.maxzoom} : {}), ...(o.filter ? {filter: o.filter} : {})};
    let paint: Json;
    if (o.kind === "hexagons") {
      // The tiles load for an invisible layer; the hexagons are drawn from them (hexagons() above).
      layers.push({...base, type: "circle", paint: {"circle-radius": 1, "circle-opacity": 0, "circle-stroke-opacity": 0}});
      sources[`${id}-hex`] = {type: "geojson", data: {type: "FeatureCollection", features: []}};
      const ramp = HEX[dark ? "dark" : "light"];
      // The hexagon layer keeps the overlay's zoom range; the tile filter and source layer belong to the tiles.
      const {filter: _filter, "source-layer": _layer, ...zooms} = base;
      layers.push({...zooms, id: `${id}-hex`, source: `${id}-hex`, type: "fill", paint: {
        "fill-color": ["interpolate", ["linear"], ["get", "t"], ...ramp.flatMap((c, j) => [j / (ramp.length - 1), c])],
        "fill-opacity": ["interpolate", ["linear"], ["get", "t"], 0, HEX_OPACITY[0], 1, o.opacity ?? HEX_OPACITY[1]],
        "fill-outline-color": surface, ...(o.paint || {})}});
    } else if (o.kind === "heatmap") {
      const ramp = HEAT[dark ? "dark" : "light"];
      const h3 = (o.fields || []).includes("h3_resolution") && (o.fields || []).includes("count");
      paint = {
        "heatmap-weight": o.weight
          ? ["interpolate", ["linear"], ["ln", ["+", 1, ["coalesce", ["to-number", ["get", o.weight]], 1]]], 0, 0.05, 9, 1]
          : 1,
        // Dense sources (a cell every ~100 m) pile up under a wide radius and saturate to one flat blob: a
        // radius near the spacing at city zooms, and a low intensity, keep the busy places apart from the rest.
        "heatmap-radius": ["interpolate", ["exponential", 2], ["zoom"], 0, 2, 5, 5, 8, 9, 11, 13, 13, 18, 15, 30],
        "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 0, 0.5, 11, 0.85, 14, 1.4],
        "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], ...ramp.flatMap((c, j) => [j / (ramp.length - 1), c])],
        "heatmap-opacity": o.opacity ?? 0.85,
        ...(h3 ? h3Paint(o, dark) : {}),
      };
      layers.push({...base, type: "heatmap", paint: {...paint, ...(o.paint || {})}});
    } else if (o.kind === "line") {
      layers.push({...base, type: "line", paint: {"line-color": color, "line-width": 1.2, "line-opacity": o.opacity ?? 0.8,
        ...(o.paint || {})}});
    } else if (o.kind === "fill") {
      const op = o.opacity ?? 0.25;
      layers.push({...base, type: "fill", paint: {"fill-color": color,
        "fill-opacity": ["case", ["boolean", ["feature-state", "selected"], false], Math.min(0.75, op + 0.35), op],
        ...(o.paint || {})}});
    } else {
      layers.push({...base, type: "circle", paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 1.5, 12, 3, 15, 5, 18, 8],
        "circle-color": color, "circle-opacity": o.opacity ?? 0.9,
        "circle-stroke-color": surface, "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 10, 0, 14, 1],
        ...(o.paint || {})}});
    }
  });
  return {sources, layers};
}

function style(b: MapSpec, ctx: BlockCtx, dark: boolean, tilesFor: (o: Overlay) => string[]): Json {
  const bm = basemap(b, dark);
  const ov = overlays(b, ctx, dark, tilesFor);
  const colors = ctx.palette();
  const primary = cssVar(ctx.host, "--_primary", "#007BC2");
  const surface = cssVar(ctx.host, "--_surface", "#ffffff");
  const {colorExpr, radius, shaded} = paints(b, ctx, dark);
  return {
    version: 8,
    sources: {
      basemap: {type: "raster", tiles: bm.tiles, tileSize: 256, attribution: bm.attribution},
      points: {type: "geojson", data: b.points},
      shapes: {type: "geojson", data: b.shapes},
      selection: {type: "geojson", data: {type: "FeatureCollection", features: []}},
      ...ov.sources,
    },
    layers: [
      {id: "background", type: "background", paint: {"background-color": dark ? "#1b1b1b" : "#eef1f4"}},
      ...(bm.tiles.length ? [{id: "basemap", type: "raster", source: "basemap"}] : []),
      ...ov.layers,
      // Each geometry type in its own layer: a MultiPoint is dots, never a filled shape.
      {id: "shapes-fill", type: "fill", source: "shapes", filter: ["in", ["geometry-type"], ["literal", POLYGONS]],
        paint: {"fill-color": colorExpr, "fill-opacity": shaded ? 0.7 : 0.25}},
      {id: "shapes-line", type: "line", source: "shapes", filter: ["in", ["geometry-type"], ["literal", [...POLYGONS, ...LINES]]],
        paint: {"line-color": colorExpr, "line-width": 1.5}},
      {id: "shapes-points", type: "circle", source: "shapes", filter: ["in", ["geometry-type"], ["literal", POINTS]],
        paint: {"circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 3, 12, 5], "circle-color": colorExpr,
          "circle-stroke-color": surface, "circle-stroke-width": 1}},
      {id: "points", type: "circle", source: "points", ...(b.size_by ? {layout: {"circle-sort-key": ["-", 0, ["get", "r"]]}} : {}),
        paint: {"circle-radius": radius, "circle-color": colorExpr, "circle-opacity": b.size_by ? 0.82 : 1,
          "circle-stroke-color": surface, "circle-stroke-width": b.size_by ? 1 : 1.5}},
      {id: "selection-fill", type: "fill", source: "selection", paint: {"fill-color": primary, "fill-opacity": 0.15}},
      {id: "selection-line", type: "line", source: "selection",
        paint: {"line-color": primary, "line-width": 2, "line-dasharray": [2, 1]}},
      ...(b.layers || []),
    ],
  };
}

function bounds(b: MapSpec): Bounds | null {
  const pts: Position[] = [];
  const walk: (c: Coords) => void = (c) => (typeof c[0] === "number" ? pts.push(c as Position) : (c as Coords[]).forEach(walk));
  for (const f of b.points.features.concat(b.shapes.features)) if (f.geometry) walk(f.geometry.coordinates);
  if (!pts.length) return null;
  const lon = pts.map((p) => p[0]), lat = pts.map((p) => p[1]);
  return [[Math.min(...lon), Math.min(...lat)], [Math.max(...lon), Math.max(...lat)]];
}

const POINTS = ["Point", "MultiPoint"], LINES = ["LineString", "MultiLineString"], POLYGONS = ["Polygon", "MultiPolygon"];

// One point of a dataset (Tiles("curated", ...)), by its feature id: what a low-zoom tile leaves out.
async function pointOf(o: Overlay, id: unknown, ctx: BlockCtx): Promise<Json | null> {
  const [path, query] = o.tiles[0].split("?");
  const url = path.replace("/{z}/{x}/{y}", `/feature/${encodeURIComponent(id as string | number)}`) + (query ? `?${query}` : "");
  const opts: RequestInit = url.includes("/gallery-api/") ? {credentials: "include"} : {headers: (ctx.auth && ctx.auth(url.replace("/feature/", "/0/0/"))) || {}};
  try {
    const r = await fetch(url, opts);
    return r.ok ? await r.json() : null;
  } catch (e) {
    return null;
  }
}

// "location_type" -> "Location type": popup fields read as labels, not column names.
const labelOf = (k: unknown): string => { const s = String(k).replace(/_/g, " "); return s.charAt(0).toUpperCase() + s.slice(1); };

function popupContent(f: { properties: Record<string, unknown> }): HTMLDivElement {
  const div = document.createElement("div");
  if (f.properties.label !== null && f.properties.label !== undefined) {
    const t = document.createElement("div");
    t.className = "pop-title";
    t.textContent = String(f.properties.label);
    div.append(t);
  }
  let popup = f.properties.popup;
  if (typeof popup === "string") { try { popup = JSON.parse(popup); } catch (e) { popup = []; } }
  const items = popup as [unknown, unknown][] | null | undefined;   // [[field, value], ...]
  if (items && items.length) {
    const dl = document.createElement("dl");
    for (const [k, v] of items) {
      const dt = document.createElement("dt");
      dt.textContent = labelOf(k);
      const dd = document.createElement("dd");
      dd.textContent = (v ?? "—") as string;
      dl.append(dt, dd);
    }
    div.append(dl);
  }
  return div;
}

interface Paints { shaded: boolean; radius: Expr; cats: [unknown, string][]; range?: [string, string]; colorExpr: unknown }

/** How the widget's own points and shapes are coloured and sized: by category (`color`, with fixed `colors`), by a
 *  number from light to dark (`shade`: properties.s, 0..1) and as bubbles (`size`: properties.r, 0..1 by area). */
function paints(b: MapSpec, ctx: BlockCtx, dark: boolean): Paints {
  const colors = ctx.palette();
  const primary = cssVar(ctx.host, "--_primary", "#007BC2");
  const fixed = b.colors || {};
  const cats = categories(b);
  if (b.shade_by) {
    const [lo, hi] = b.shade_colors || [dark ? "#1e293b" : "#e0f2fe", primary];
    return {shaded: true, radius: radius(b), cats: [], range: [lo, hi],
      colorExpr: ["case", ["<", ["to-number", ["get", "s"], -1], 0], dark ? "#4b5563" : "#9ca3af",
        ["interpolate", ["linear"], ["to-number", ["get", "s"], 0], 0, lo, 1, hi]]};
  }
  const colourOf = (c: unknown, i: number): string => fixed[String(c)] || colors[i % colors.length];
  return {shaded: false, radius: radius(b), cats: cats.map((c, i): [unknown, string] => [c, colourOf(c, i)]),
    colorExpr: b.colored && cats.length
      ? ["match", ["to-string", ["get", "color"]], ...cats.flatMap((c, i) => [String(c), colourOf(c, i)]), primary] : primary};
}

function categories(b: MapSpec): unknown[] {
  return [...new Set(b.points.features.concat(b.shapes.features).map((f) => f.properties.color)
    .filter((c) => c !== null && c !== undefined))];
}

function radius(b: MapSpec): Expr {
  if (!b.size_by) return ["interpolate", ["linear"], ["zoom"], 4, 4, 12, 7];
  const r = ["to-number", ["get", "r"], 0];
  return ["interpolate", ["linear"], ["zoom"], 9, ["+", 2, ["*", 9, r]], 12, ["+", 3, ["*", 20, r]], 16, ["+", 5, ["*", 34, r]]];
}

/** The map's layers: the widget's own points and shapes, and each overlay (by name: a tenant's map draws one
 *  overlay per granted region and type, all of one source, as one layer). [{key, name, ids, swatches (html)}] */
function layerGroups(b: MapSpec, ctx: BlockCtx, dark: boolean): LayerGroup[] {
  const p = paints(b, ctx, dark);
  const fmt = ctx.fmt;
  const groups: LayerGroup[] = [];
  const own = b.points.features.length + b.shapes.features.length;
  if (own) {
    const parts: string[] = [];
    if (p.cats.length > 1) parts.push(...p.cats.slice(0, 10).map(([c, col]) =>
      `<span class="i"><i style="background:${col}"></i>${esc(String(c))}</span>`));
    if (p.shaded && b.shade_range) parts.push(`<span class="i g"><b>${esc(String(b.shade_by || "").replace(/_/g, " "))}</b>` +
      `${esc(fmt(b.shade_range[0], b.format))}<i class="ramp" style="background:linear-gradient(90deg,${p.range![0]},${p.range![1]})"></i>` +
      `${esc(fmt(b.shade_range[1], b.format))}</span>`);
    if (b.size_by && b.size_range) parts.push(`<span class="i"><i class="o s"></i><i class="o l"></i>` +
      `up to ${esc(fmt(b.size_range[1], b.format))}</span>`);
    groups.push({key: "own", name: b.name || "", ids: ["points", "shapes-fill", "shapes-line", "shapes-points"], parts});
  }
  const primary = cssVar(ctx.host, "--_primary", "#007BC2");
  const byName = new Map<string, LayerGroup>();
  (b.overlays || []).forEach((o, i) => {
    const name = o.name || labelOf(String(o.source || `layer ${i + 1}`));
    if (!byName.has(name)) {
      const parts: string[] = [];
      if (o.kind === "heatmap" || o.kind === "hexagons") {
        const ramp = (o.kind === "heatmap" ? HEAT : HEX)[dark ? "dark" : "light"];
        parts.push(`<span class="i">fewer<i class="ramp" style="background:linear-gradient(90deg,${ramp.slice(1).join(",")})"></i>more</span>`);
      } else if (o.colors && o.color) {
        parts.push(...Object.entries(o.colors).slice(0, 8).map(([v, col]) =>
          `<span class="i"><i class="${o.kind === "fill" ? "f" : "d"}" style="background:${esc(col)}"></i>${esc(labelOf(v))}</span>`));
      } else {
        const col = o.color && /^(#|rgb)/.test(o.color) ? o.color : primary;
        parts.push(`<span class="i"><i class="${o.kind === "fill" ? "f" : "d"}" style="background:${esc(col)}"></i></span>`);
      }
      byName.set(name, {key: `o:${name}`, name, ids: [], parts});
    }
    byName.get(name)!.ids.push(`overlay-${i}`, `overlay-${i}-hex`);
  });
  return [...groups, ...byName.values()];
}

/** The legend, which is also the layer switch: what each layer's colours, shading and sizes mean, and (with more
 *  than one layer) a box to turn each off and on. In a corner the controls don't use. */
function legend(box: HTMLElement, b: MapSpec, ctx: BlockCtx, dark: boolean, corner: string, hidden: Set<string>,
                onToggle: (g: LayerGroup, on: boolean) => void): HTMLDivElement | null {
  box.querySelectorAll(".pg-map-legend").forEach((n) => n.remove());
  if (b.legend === false) return null;
  const groups = layerGroups(b, ctx, dark).filter((g) => g.parts.length || g.name);
  if (!groups.length || (groups.length === 1 && !groups[0].parts.length)) return null;
  const switchable = groups.length > 1;
  const n = document.createElement("div");
  n.className = `pg-map-legend${switchable ? " layers" : ""}`;
  // On a narrow map (a phone; a container query on the map's own width) the key folds behind one button,
  // folded at first, so it doesn't cover the map; on a wide one the button isn't shown.
  const head = document.createElement("button");
  head.type = "button"; head.className = "head";
  head.textContent = "Map key";
  head.setAttribute("aria-expanded", "false");
  head.onclick = () => { const open = n.classList.toggle("open"); head.setAttribute("aria-expanded", String(open)); };
  n.append(head);
  for (const g of groups) {
    const row = document.createElement(switchable ? "label" : "div");
    row.className = `row${hidden.has(g.key) ? " off" : ""}`;
    if (switchable) {
      const cb = document.createElement("input");
      cb.type = "checkbox"; cb.checked = !hidden.has(g.key);
      cb.setAttribute("aria-label", `Show ${g.name || "this layer"}`);
      cb.onchange = () => { row.classList.toggle("off", !cb.checked); onToggle(g, cb.checked); };
      row.append(cb);
    }
    const body = document.createElement("span");
    body.className = "body";
    body.innerHTML = (g.name ? `<b>${esc(g.name)}</b>` : "") + g.parts.join("");
    row.append(body);
    n.append(row);
  }
  const [v, h] = (corner === "top-left" ? "bottom-left" : "top-left").split("-");
  n.dataset.corner = `${v}-${h}`;
  Object.assign(n.style, {position: "absolute", [v]: "8px", zIndex: 2, display: "flex", flexDirection: "column",
    gap: "4px", maxWidth: "min(70%, 420px)", padding: "6px 9px", borderRadius: "8px", font: "11px/1.3 var(--_font, system-ui, sans-serif)",
    background: dark ? "rgba(17,17,17,.82)" : "rgba(255,255,255,.9)", color: dark ? "#e5e5e5" : "#262626",
    boxShadow: "0 1px 4px rgba(0,0,0,.18)", backdropFilter: "blur(4px)"});
  return n;
}

function esc(s: unknown): string {
  return String(s).replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"} as Record<string, string>)[c]);
}

const LEGEND_CSS = `.pg-map-legend .i { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; }
.pg-map-legend .row { display: flex; align-items: flex-start; gap: 6px; }
.pg-map-legend .row .body { display: flex; flex-wrap: wrap; align-items: center; gap: 3px 10px; }
.pg-map-legend.layers .row { cursor: pointer; }
.pg-map-legend .row.off .body { opacity: .45; }
.pg-map-legend { pointer-events: none; }
.pg-map-legend.layers .row { pointer-events: auto; }
/* (all: unset would reset pointer-events to the panel's none: it is set again after it) */
.pg-map-legend .head { all: unset; pointer-events: auto; cursor: pointer; font-weight: 600; display: none; align-items: center;
  gap: 6px; padding: 4px 2px; }
.pg-map-legend .head::after { content: ""; width: 5px; height: 5px; border: solid currentColor; border-width: 0 1.5px 1.5px 0;
  transform: rotate(45deg); margin-top: -3px; }
.pg-map-legend.open .head::after { transform: rotate(225deg); margin-top: 2px; }
@container pgmap (max-width: 560px) {
  .pg-map-legend .head { display: inline-flex; }
  .pg-map-legend:not(.open) .row { display: none; }
}
.pg-map-legend input { margin: 1px 0 0; accent-color: var(--_accent, #007BC2); cursor: pointer; }
.pg-map-legend .i > i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; }
.pg-map-legend .i > i.d { border-radius: 50%; }
.pg-map-legend .i > i.f { opacity: .55; }
/* the legend's corner, clear of a drawer over the map (--pg-inset-*: set by a dashboard) */
.pg-map-legend[data-corner$="left"] { left: calc(8px + var(--pg-inset-left, 0px)); }
.pg-map-legend[data-corner$="right"] { right: calc(8px + var(--pg-inset-right, 0px)); }
.pg-map-legend .i > i.ramp { width: 64px; height: 8px; border-radius: 4px; }
.pg-map-legend .i > i.o { border-radius: 50%; border: 1.5px solid currentColor; background: transparent; opacity: .7; }
.pg-map-legend .i > i.o.s { width: 6px; height: 6px; } .pg-map-legend .i > i.o.l { width: 14px; height: 14px; }
.pg-map-legend b { font-weight: 600; margin-right: 2px; }`;

export async function mount(box: HTMLElement, block: MapBlock, ctx: BlockCtx): Promise<void> {
  const b = block as MapSpec;
  const root = ctx.host.shadowRoot!;
  const css = await sheet();
  if (!root.adoptedStyleSheets.includes(css)) root.adoptedStyleSheets = [...root.adoptedStyleSheets, css];
  let dark = ctx.dark();
  // Drilling (Tiles(drill="parent_id")): the trail of boundaries clicked into.
  const trail: Crumb[] = [];
  const tilesFor = (o: Overlay): string[] => (o.drill && trail.length ? o.tiles.map((t) => withParam(t, o.drill!, trail[trail.length - 1].id)) : o.tiles);
  const hexOverlays = (b.overlays || []).map((o, i): [Overlay, string] => [o, `overlay-${i}`]).filter(([o]) => o.kind === "hexagons");
  const h3 = hexOverlays.length ? await import(new URL("/static/vendor/h3-js-4.5.0/h3-js.es.js", import.meta.url).href) : null;
  const map = new maplibregl.Map({container: box, style: style(b, ctx, dark, tilesFor), attributionControl: {compact: true},
    // Tenant maps get their tiles from the widget server's tile gateway, with the page's tenant token.
    // Dataset tiles in a gallery or notebook preview come from the gallery's route, with the viewer's sign-in.
    transformRequest: (url: string) => {
      if (url.includes("/gallery-api/v1/tiles/")) return {url, credentials: "include"};
      const headers = ctx.auth && ctx.auth(url); return headers ? {url, headers} : undefined;
    },
    // A map in a scrolling page needs Ctrl to zoom with the wheel; one filling its element (fill) is the page.
    cooperativeGestures: !ctx.host.hasAttribute("fill"), maxZoom: 18,
    ...(b.bounds ? {bounds: b.bounds, fitBoundsOptions: {padding: 16}}
      : {center: b.center || [24, -29], zoom: b.center ? (b.zoom ?? 6) : 4})});
  // Where the zoom and full-screen buttons go: map-controls="top-left|top-right|bottom-left|bottom-right" on the
  // element (a host page with its own panels moves them out of the way); top right by default.
  const CORNERS = ["top-left", "top-right", "bottom-left", "bottom-right"];
  const asked = ctx.host.getAttribute("map-controls");
  const corner = asked !== null && CORNERS.includes(asked) ? asked : "top-right";
  map.addControl(new maplibregl.NavigationControl({showCompass: false}), corner);
  if (b.fullscreen !== false) {
    // The map alone on the whole screen; Esc (or the button) returns. Full screen, the wheel zooms without Ctrl:
    // there is no page around the map to scroll.
    const full = new maplibregl.FullscreenControl({container: box});
    map.addControl(full, corner);
    full.on("fullscreenstart", () => map.cooperativeGestures.disable());
    full.on("fullscreenend", () => map.cooperativeGestures.enable());
  }
  (box as HTMLElement & { pgMap?: unknown }).pgMap = map;   // for scripted tests and host pages that want the map instance
  box.style.containerType = "inline-size";    // the legend folds on a narrow map (LEGEND_CSS)
  box.style.containerName = "pgmap";
  // Layers turned off (legend keys): kept across a restyle (a theme change) and the legend's redraws.
  const hidden = new Set<string>();
  const applyHidden = () => {
    for (const g of layerGroups(b, ctx, dark)) for (const id of g.ids)
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", hidden.has(g.key) ? "none" : "visible");
  };
  const toggle = (g: LayerGroup, on: boolean) => {
    if (on) hidden.delete(g.key); else hidden.add(g.key);
    applyHidden();
    if (!on) popup?.remove();
  };
  const showLegend = () => {
    const n = legend(box, b, ctx, dark, corner, hidden, toggle);
    if (!n) return;
    if (!root.querySelector("style[data-pg-map-legend]")) {
      const st = document.createElement("style"); st.dataset.pgMapLegend = ""; st.textContent = LEGEND_CSS; root.append(st);
    }
    box.append(n);
  };
  showLegend();
  // Overlay tiles that keep failing (tile server unreachable, blocked by the page's CSP): tell the page with a
  // non-fatal pg-widget:error (tiles_unavailable), and unless it takes that over, say so on the map.
  let tileErrors = 0, tileNoted = false;
  map.on("error", (e: MapValue) => {
    const id = String(e.sourceId || (e.source && e.source.id) || "");
    // Anything else (the widget's own points and shapes, the style) goes to the console, so a blank map has a
    // reason someone can see (and .png() reports).
    if (!id.startsWith("overlay-")) {
      if (id !== "basemap") console.warn(`pg-widget map: ${(e.error && e.error.message) || e.type}` + (id ? ` (${id})` : ""));
      return;
    }
    if (tileNoted || ++tileErrors < 3) return;
    tileNoted = true;
    const o: Partial<Overlay> = (b.overlays || [])[Number(id.replace(/^overlay-(\d+).*$/, "$1"))] || {};
    const detail = {code: "tiles_unavailable", fatal: false, source: o.server,
      message: `Map layer ${o.source || id} couldn't load from ${o.server || "its tile server"}`};
    const show = ctx.host.dispatchEvent(new CustomEvent("pg-widget:error", {detail, bubbles: true, composed: true,
      cancelable: true}));
    if (!show || ctx.host.getAttribute("errors") === "hide") return;
    const note = document.createElement("div");
    note.textContent = "Some map layers couldn't load: their tile server isn't reachable right now.";
    Object.assign(note.style, {position: "absolute", left: "8px", bottom: "8px", zIndex: 2, padding: "4px 8px",
      font: "12px var(--_font, system-ui, sans-serif)", borderRadius: "6px", background: "rgba(0,0,0,.65)", color: "#fff"});
    box.append(note);
  });
  if (hexOverlays.length) {
    // Redraw the hexagons when tiles arrive, after a move, and after a restyle (which empties their source).
    let queued = false;
    const redraw = () => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => {
        queued = false;
        for (const [o, id] of hexOverlays) map.getSource(`${id}-hex`)?.setData(hexagons(map, o, id, h3));
      });
    };
    map.on("sourcedata", (e: MapValue) => { if (e.isSourceLoaded && hexOverlays.some(([, id]) => id === e.sourceId)) redraw(); });
    map.on("moveend", redraw);
    map.on("styledata", redraw);
    for (const [, id] of hexOverlays) {
      map.on("click", `${id}-hex`, (e: MapValue) => {
        const n = e.features[0]?.properties?.count;
        if (n !== undefined) new maplibregl.Popup({closeButton: false}).setLngLat(e.lngLat)
          .setText(`${Number(n).toLocaleString()}`).addTo(map);
      });
      map.on("mouseenter", `${id}-hex`, () => { map.getCanvas().style.cursor = "pointer"; });
      map.on("mouseleave", `${id}-hex`, () => { map.getCanvas().style.cursor = ""; });
    }
  }
  const fit = () => {
    if (b.focus) { map.fitBounds(b.focus, {padding: 40, maxZoom: 15, duration: 0}); return; }   // a selection first
    const bb = bounds(b);
    if (!bb) {
      if (b.bounds) map.fitBounds(b.bounds, {padding: 16, duration: 0});
      else if (b.center) map.jumpTo({center: b.center, zoom: b.zoom ?? 6});
      return;
    }
    if (bb[0][0] === bb[1][0] && bb[0][1] === bb[1][1]) map.jumpTo({center: bb[0], zoom: b.zoom ?? 14});
    else map.fitBounds(bb, {padding: 28, maxZoom: b.zoom ?? 14, duration: 0});
  };
  map.once("load", fit);
  const sized = new ResizeObserver(() => map.resize());
  sized.observe(box);
  // Every param this map can emit: a selection sets its own and clears the others.
  const firstParams = (b.points.features.concat(b.shapes.features).find((f) => f.properties.params) || ({} as Partial<Feature>)).properties;
  const emitted = new Set([...Object.keys(((firstParams && firstParams.params) || {}) as object),
    ...(b.overlays || []).flatMap((o) => Object.keys(o.emit || {})), ...(b.draw ? [b.draw] : [])]);
  const withCleared = (own: Params | null): Params | null => own ? {...Object.fromEntries([...emitted].map((k) => [k, null])), ...own} : null;
  let selected: { source: unknown; sourceLayer: unknown; id: unknown } | null = null;   // {source, sourceLayer, id} of a highlighted tile feature
  let popup: { remove(): unknown } | null = null;
  let drewAt = 0;
  const highlight = (f: MapValue) => {
    if (selected) map.setFeatureState(selected, {selected: false});
    selected = f && f.id !== undefined ? {source: f.source, sourceLayer: f.sourceLayer, id: f.id} : null;
    if (selected) map.setFeatureState(selected, {selected: true});
  };
  const clickable = ["points", "shapes-fill", "shapes-points",
    ...(b.overlays || []).map((o, i): [Overlay, string] => [o, `overlay-${i}`]).filter(([o]) => o.kind !== "heatmap" && o.kind !== "hexagons")
      .map(([, id]) => id)];
  const overlayOf = (layerId: unknown): Overlay | undefined => (b.overlays || [])[Number(String(layerId).replace("overlay-", ""))];
  // One click, one feature: the topmost one under the pointer, over every clickable layer that is shown. (A
  // handler per layer fired for each layer under the click, so a location inside a ward selected the ward too,
  // whichever handler ran last.)
  const shown = () => clickable.filter((id) => map.getLayer(id) && map.getLayoutProperty(id, "visibility") !== "none");
  const topmost = (point: MapValue): MapValue => { const ids = shown(); return ids.length ? map.queryRenderedFeatures(point, {layers: ids})[0] : null; };
  map.on("mousemove", (e: MapValue) => { if (!drawing) map.getCanvas().style.cursor = topmost(e.point) ? "pointer" : ""; });
  map.on("click", async (e: MapValue) => {
      // A drawn shape usually ends where it started, which MapLibre reports as a click too.
      if (drawing || Date.now() - drewAt < 400) return;
      const f = topmost(e.point);
      if (!f) return;
      const layer = f.layer.id;
      const o = layer.startsWith("overlay-") ? overlayOf(layer) : null;
      let params: Params | null = null;
      if (o && o.server === "curated") {   // low zoom: the tile has the colour only; ask for this one point
        const need = [o.id_field, o.label, ...(o.popup || []), ...Object.values(o.emit || {})].filter((k): k is string => Boolean(k));
        if (need.some((k) => !(k in f.properties)) && f.id !== undefined) {
          const row = await pointOf(o, f.id, ctx);
          if (row) f.properties = {...f.properties, ...row};
        }
      }
      if (o) {   // tile features: label and popup name properties of the feature
        params = o.emit ? Object.fromEntries(Object.entries(o.emit).map(([k, prop]) => [k, f.properties[prop] ?? null])) : null;
        f.properties = {label: o.label ? f.properties[o.label] : null,
          popup: (o.popup || []).map((k) => [k, f.properties[k]]), ...f.properties};
        if (o.kind === "fill") highlight(f);
        if (o.drill && f.properties.id && f.properties.has_children !== false) drillInto(f);
      } else if (f.properties.params) {
        params = typeof f.properties.params === "string" ? JSON.parse(f.properties.params) : f.properties.params;
      }
      if (params) map.getSource("selection")?.setData({type: "FeatureCollection", features: []});
      popup?.remove();
      popup = new maplibregl.Popup({closeButton: false, maxWidth: "260px"}).setLngLat(e.lngLat)
        .setDOMContent(popupContent(f)).addTo(map);
      const row = {...f.properties};
      delete row.popup; delete row.params;
      ctx.select(b, row, null, withCleared(params));
  });
  const drillable = (b.overlays || []).map((o, i): [Overlay, string] => [o, `overlay-${i}`]).filter(([o]) => o.drill);
  const crumbs = document.createElement("div");
  crumbs.className = "maplibregl-ctrl pg-crumbs";
  const reload = () => {
    for (const [o, id] of drillable) map.getSource(id)?.setTiles(tilesFor(o));
    renderCrumbs();
  };
  const boundsOf = (features: MapValue[]): Bounds | null => {
    const pts: Position[] = [];
    const walk: (c: Coords) => void = (c) => (typeof c[0] === "number" ? pts.push(c as Position) : (c as Coords[]).forEach(walk));
    for (const f of features) walk(f.geometry.coordinates);
    if (!pts.length) return null;
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    return [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]];
  };
  const children = (): MapValue[] => {
    const seen = new Map<unknown, MapValue>();
    for (const [o, id] of drillable) {
      if (o.kind !== "fill") continue;
      for (const f of map.querySourceFeatures(id, {sourceLayer: o.layer})) {
        if (!seen.has(f.properties.id)) seen.set(f.properties.id, f);
      }
    }
    return [...seen.values()];
  };
  // After a drill, frame the children. A level that only repeats its parent
  // (one child with the same name) is skipped.
  // Drilled tiles can take a few seconds: check whenever a source finishes
  // loading, until the new level's features (parent_id = the clicked one) are there.
  let settling: (() => void) | null = null;
  const settle = () => {
    if (settling) map.off("sourcedata", settling);
    const last = trail[trail.length - 1];
    const started = Date.now();
    settling = () => {
      const kids = children().filter((f) => !last || f.properties.parent_id === last.id);
      if (!kids.length) {
        if (Date.now() - started > 10000) { map.off("sourcedata", settling); settling = null; }
        return;
      }
      if (!drillable.every(([, id]) => map.isSourceLoaded(id))) return;
      map.off("sourcedata", settling); settling = null;
      if (kids.length === 1 && last && kids[0].properties.name === last.name && kids[0].properties.has_children) {
        trail.push({id: kids[0].properties.id, name: last.name, skip: true});
        reload(); settle(); return;
      }
      const bb = boundsOf(kids);
      if (bb) map.fitBounds(bb, {padding: 24, duration: 400, maxZoom: 15});
    };
    map.on("sourcedata", settling);
  };
  const drillInto = (f: MapValue) => {
    if (trail.length && trail[trail.length - 1].id === f.properties.id) return;
    trail.push({id: f.properties.id, name: f.properties.name});
    setTimeout(() => { popup?.remove(); popup = null; }, 0);   // the drilled-into area's popup is now in the way
    const bb = boundsOf([f]);
    if (bb) map.fitBounds(bb, {padding: 24, duration: 0, maxZoom: 15});
    highlight(null);
    reload(); settle();
  };
  const goTo = (n: number) => {     // keep the first n trail entries
    trail.length = n;
    while (trail.length && trail[trail.length - 1].skip) trail.pop();
    reload();
    if (trail.length) settle();
    else if (b.bounds) map.fitBounds(b.bounds, {padding: 16, duration: 400});
    else map.easeTo({center: b.center || [24, -29], zoom: b.center ? (b.zoom ?? 6) : 4, duration: 400});
  };
  const renderCrumbs = () => {
    const shown = trail.map((t, i): [Crumb, number] => [t, i]).filter(([t]) => !t.skip);
    const items: [Crumb, number][] = [[{name: "All areas"}, -1], ...shown];
    crumbs.replaceChildren(...items.flatMap(([t, i], k) => {
      const last = k === items.length - 1;
      const node = document.createElement(last ? "span" : "button");
      node.textContent = t.name;
      node.className = last ? "here" : "crumb";
      if (!last) { (node as HTMLButtonElement).type = "button"; node.onclick = () => goTo(i + 1); }
      const sep = document.createElement("span");
      sep.className = "sep"; sep.textContent = "›";
      return k ? [sep, node] : [node];
    }));
  };
  if (drillable.length) {
    map.addControl({onAdd: () => crumbs, onRemove: () => crumbs.remove()}, "bottom-left");
    renderCrumbs();
  }

  // draw="<param>": a freehand area, emitted as "lon lat,lon lat,..." (at most 80 points).
  let drawing = false;
  // Map actions: a floating toolbar at the top centre (icon buttons with
  // tooltips; the active tool underlined in the brand colour).
  const toolbar = document.createElement("nav");
  toolbar.className = "pg-toolbar";
  toolbar.setAttribute("aria-label", "Map actions");
  const hint = document.createElement("div");
  hint.className = "pg-toolbar-hint";
  hint.hidden = true;
  // Icon buttons, as in M360's own map toolbar; what each does is in its tooltip and accessible name.
  const tool = (icon: string, title: string, onclick: () => void) => {
    const btn = document.createElement("button");
    btn.type = "button"; btn.title = title; btn.setAttribute("aria-label", title);
    btn.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="${icon}"/></svg>`;
    btn.onclick = onclick;
    return btn;
  };
  const group = (...buttons: HTMLElement[]) => {
    const g = document.createElement("div");
    g.className = "pg-tool-group";
    g.append(...buttons);
    return g;
  };
  const groups: HTMLElement[] = [];
  if (drillable.length) {
    groups.push(group(tool(ICONS.home, "Back to all areas", () => goTo(0))));
  }
  let start: HTMLButtonElement | null = null;
  const setDrawing = (on: boolean) => {
    drawing = on;
    if (on) { popup?.remove(); popup = null; }
    start?.classList.toggle("active", on);
    start?.setAttribute("aria-pressed", String(on));
    hint.hidden = !on;
    if (on) map.dragPan.disable(); else map.dragPan.enable();
  };
  if (b.draw) {
    start = tool(ICONS.draw, "Draw an area to select what's in it", () => setDrawing(!drawing));
    hint.textContent = "Drag on the map to draw an area";
    const clear = tool(ICONS.clear, "Clear the selection (a drawn area or a clicked shape)", () => {
      setDrawing(false);
      map.getSource("selection").setData({type: "FeatureCollection", features: []});
      highlight(null);
      ctx.select(b, {kind: "cleared"}, null, withCleared({}));
    });
    groups.push(group(start, clear));
  }
  if (groups.length) {
    toolbar.append(...groups);
    box.append(toolbar, hint);
  }
  if (b.draw) {   // freehand drawing on the canvas
    const canvas = map.getCanvasContainer();
    let pts: Position[] | null = null;
    const lngLat = (e: PointerEvent): MapValue => {
      const r = canvas.getBoundingClientRect();
      return map.unproject([e.clientX - r.left, e.clientY - r.top]);
    };
    const show = (ring: Position[]) => map.getSource("selection").setData({type: "Feature", properties: {},
      geometry: {type: "Polygon", coordinates: [[...ring, ring[0]]]}});
    canvas.addEventListener("pointerdown", (e: PointerEvent) => {
      if (!drawing) return;
      e.preventDefault(); canvas.setPointerCapture(e.pointerId);
      const p = lngLat(e); pts = [[p.lng, p.lat]];
    });
    canvas.addEventListener("pointermove", (e: PointerEvent) => {
      if (!drawing || !pts) return;
      const p = lngLat(e), last = map.project(pts[pts.length - 1]), now = map.project([p.lng, p.lat]);
      if (Math.hypot(now.x - last.x, now.y - last.y) < 4) return;
      pts.push([p.lng, p.lat]);
      if (pts.length > 2) show(pts);
    });
    canvas.addEventListener("pointerup", () => {
      if (!drawing || !pts) return;
      const ring = pts; pts = null;
      drewAt = Date.now();
      setDrawing(false);
      if (ring.length < 3) return;
      const step = Math.max(1, Math.ceil(ring.length / 80));
      const kept = ring.filter((_, i) => i % step === 0);
      show(kept);
      highlight(null);
      const area = kept.map(([x, y]) => `${x.toFixed(5)} ${y.toFixed(5)}`).join(",");
      ctx.select(b, {kind: "area", vertices: kept.length}, null, withCleared({[b.draw!]: area}));
    });
  }

  ctx.add({
    resize: () => map.resize(),
    theme: (d: boolean) => {
      if (d === dark) return;
      dark = d;
      const keep = map.getSource("selection")?.serialize?.().data;
      requestAnimationFrame(() => {
        map.setStyle(style(b, ctx, dark, tilesFor));
        showLegend();
        map.once("styledata", applyHidden);
        if (keep) map.once("styledata", () => map.getSource("selection")?.setData(keep));
      });
    },
    dispose: () => { sized.disconnect(); map.remove(); },
  });
}
