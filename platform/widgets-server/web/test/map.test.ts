// The map's style and key (blocks/map/style.ts, legend.ts) and its helpers: what is drawn in which order (a click
// picks the topmost), which tile hosts may serve overlays, how points are coloured, and what the key lists.
import {test} from "node:test";
import assert from "node:assert/strict";
import {overlays, paints, style} from "../src/blocks/map/style";
import {layerGroups} from "../src/blocks/map/legend";
import {extent, withParam} from "../src/blocks/map/util";
import type {Look} from "../src/blocks/map/types";
import type {Feature, MapBlock, Overlay} from "../src/embed/types";

const look: Look = {dark: false, palette: ["#111", "#222", "#333"], primary: "#007BC2", surface: "#fff",
  fmt: (v) => String(v), tileHosts: ["https://tiles.example"]};
const point = (color: string | null, lng = 18, lat = -33): Feature =>
  ({type: "Feature", properties: {color, label: "x"}, geometry: {type: "Point", coordinates: [lng, lat]}});
const tiles = (over: Partial<Overlay> = {}): Overlay =>
  ({kind: null, tiles: ["https://tiles.example/sites/{z}/{x}/{y}"], layer: "sites", server: "tiles", ...over});
const block = (over: Partial<MapBlock> = {}): MapBlock => ({
  type: "map", height: 320, points: {type: "FeatureCollection", features: []}, shapes: {type: "FeatureCollection", features: []},
  overlays: [], layers: [], basemap: null, name: null, format: null, legend: true, colored: false, colors: null,
  shade_by: null, shade_colors: null, size_by: null, bounds: null, focus: null, center: null, zoom: null,
  fullscreen: true, draw: null, ...over});
const ids = (s: Record<string, unknown>) => (s.layers as { id: string }[]).map((l) => l.id);

test("drawing order: overlays under the widget's own shapes and points, the selection on top, raw layers last", () => {
  const s = style(block({overlays: [tiles({kind: "fill"}), tiles()], layers: [{id: "extra", type: "line", source: "shapes"}]}), look);
  assert.deepEqual(ids(s), ["background", "overlay-0", "overlay-1", "shapes-fill", "shapes-line", "shapes-points", "points",
    "selection-fill", "selection-line", "extra"]);
});

test("a basemap only from the known tile hosts", () => {
  const bm = (t: string) => ids(style(block({basemap: {light: {tiles: [t]}}}), look)).includes("basemap");
  assert.equal(bm("https://api.mapbox.com/styles/v1/x/{z}/{x}/{y}"), true);
  assert.equal(bm("https://evil.example/{z}/{x}/{y}"), false);
});

test("overlays only from the hosts this render allows; hexagons draw from an invisible tile layer", () => {
  const o = overlays(block({overlays: [tiles({tiles: ["https://elsewhere.example/a/{z}/{x}/{y}"]}), tiles({kind: "hexagons"})]}), look);
  assert.deepEqual(Object.keys(o.sources), ["overlay-1", "overlay-1-hex"]);
  assert.deepEqual(o.layers.map((l) => `${l.id}:${l.type}`), ["overlay-1:circle", "overlay-1-hex:fill"]);
});

test("datasets keep their own feature ids; tile servers' features are keyed by their id property", () => {
  const o = overlays(block({overlays: [tiles({server: "curated"}), tiles()]}), look);
  assert.equal((o.sources["overlay-0"] as Record<string, unknown>).promoteId, undefined);
  assert.equal((o.sources["overlay-1"] as Record<string, unknown>).promoteId, "id");
});

test("points coloured by category: fixed colours first, then the palette", () => {
  const b = block({colored: true, colors: {south: "#f00"}, points: {type: "FeatureCollection", features: [point("north"), point("south"), point("north")]}});
  const p = paints(b, look);
  assert.deepEqual(p.cats, [["north", "#111"], ["south", "#f00"]]);
  assert.deepEqual(p.colorExpr, ["match", ["to-string", ["get", "color"]], "north", "#111", "south", "#f00", "#007BC2"]);
  assert.equal(paints(block({points: b.points}), look).colorExpr, "#007BC2");   // not coloured: the brand colour
});

test("the key: the widget's own layer, then one per overlay name (a tenant's many overlays as one layer)", () => {
  const b = block({name: "Your locations", colored: true, points: {type: "FeatureCollection", features: [point("shop"), point("kiosk")]},
    overlays: [tiles({kind: "heatmap", name: "Movement"}), tiles({kind: "fill", name: "Wards"}), tiles({kind: "fill", name: "Wards"})]});
  const g = layerGroups(b, look);
  assert.deepEqual(g.map((x) => [x.key, x.name, x.ids]), [
    ["own", "Your locations", ["points", "shapes-fill", "shapes-line", "shapes-points"]],
    ["o:Movement", "Movement", ["overlay-0", "overlay-0-hex"]],
    ["o:Wards", "Wards", ["overlay-1", "overlay-1-hex", "overlay-2", "overlay-2-hex"]]]);
  assert.equal(g[0].parts.length, 2);                       // shop, kiosk
  assert.ok(g[1].parts[0].includes("fewer") && g[1].parts[0].includes("more"));
});

test("the key escapes what it shows", () => {
  const b = block({colored: true, points: {type: "FeatureCollection", features: [point("<b>a</b>"), point("c")]}});
  assert.ok(layerGroups(b, look)[0].parts[0].includes("&lt;b&gt;a&lt;/b&gt;"));
});

test("tile URLs: one parameter set or removed, the {z}/{x}/{y} kept", () => {
  assert.equal(withParam("https://t/a/{z}/{x}/{y}?q=1", "parent_id", "w 1"), "https://t/a/{z}/{x}/{y}?q=1&parent_id=w%201");
  assert.equal(withParam("https://t/a/{z}/{x}/{y}?parent_id=3", "parent_id", null), "https://t/a/{z}/{x}/{y}");
});

test("extent: the box around nested coordinates, skipping missing geometry", () => {
  assert.deepEqual(extent([{type: "Polygon", coordinates: [[[18, -34], [19, -33], [18.5, -35]]]}, null,
    {type: "Point", coordinates: [17, -30]}]), [[17, -35], [19, -30]]);
  assert.equal(extent([]), null);
});
