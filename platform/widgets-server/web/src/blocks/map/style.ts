/** The map's style: the basemap, the overlays (tile layers: points, lines, fills, heatmaps, hexagons), the
 *  widget's own points and shapes, and the selection, in that order (what is drawn last is on top, and a click
 *  picks the topmost). Pure: it takes the page's colours (Look), so the tests can read what it makes. */

import type {MapBlock, Overlay} from "../../embed/types";
import type {Expr, Json, Look, Paints} from "./types";
import {LINES, POINTS, POLYGONS} from "./util";

const TILE_HOSTS = [/^https:\/\/api\.mapbox\.com\//, /^https:\/\/[a-d]\.basemaps\.cartocdn\.com\//];

export function basemap(b: MapBlock, dark: boolean): { tiles: string[]; attribution: string } {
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

export const HEAT = {
  light: ["rgba(134,182,239,0)", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"],
  dark: ["rgba(28,92,171,0)", "#1c5cab", "#3987e5", "#86b6ef", "#cde2fb"],
};
// Hexagons, quietest to busiest: the busiest is the strongest colour in both themes (dark navy on a light map,
// a saturated deep blue on a dark one), and quiet cells are also more transparent (HEX_OPACITY).
export const HEX = {
  light: ["#c6dbf5", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"],
  dark: ["#2c3a4a", "#284d78", "#1f5fa8", "#1a62d0", "#0b4fd6"],
};
const HEX_OPACITY = [0.35, 0.85];

// Vector tile overlays (registered tile servers). Only hosts the widget server listed for this render
// (layout.tile_hosts) may serve them.
export function overlays(b: MapBlock, look: Look, tilesFor = (o: Overlay): string[] => o.tiles): { sources: Json; layers: Json[] } {
  const {tileHosts: allowed, primary, surface, dark} = look;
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
      // The tiles load for an invisible layer; the hexagons are drawn from them (hexagons.ts).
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

export function style(b: MapBlock, look: Look, tilesFor: (o: Overlay) => string[] = (o) => o.tiles): Json {
  const {dark, primary, surface} = look;
  const bm = basemap(b, dark);
  const ov = overlays(b, look, tilesFor);
  const {colorExpr, radius, shaded} = paints(b, look);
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

/** How the widget's own points and shapes are coloured and sized: by category (`color`, with fixed `colors`), by a
 *  number from light to dark (`shade`: properties.s, 0..1) and as bubbles (`size`: properties.r, 0..1 by area). */
export function paints(b: MapBlock, look: Look): Paints {
  const {palette: colors, primary, dark} = look;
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

export function categories(b: MapBlock): unknown[] {
  return [...new Set(b.points.features.concat(b.shapes.features).map((f) => f.properties.color)
    .filter((c) => c !== null && c !== undefined))];
}

export function radius(b: MapBlock): Expr {
  if (!b.size_by) return ["interpolate", ["linear"], ["zoom"], 4, 4, 12, 7];
  const r = ["to-number", ["get", "r"], 0];
  return ["interpolate", ["linear"], ["zoom"], 9, ["+", 2, ["*", 9, r]], 12, ["+", 3, ["*", 20, r]], 16, ["+", 5, ["*", 34, r]]];
}

