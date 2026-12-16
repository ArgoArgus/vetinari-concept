/** Hexagons (Tiles(kind="hexagons")): the H3 cells a heatmap source sends (one point per cell, with its h3_index
 *  and count) drawn as their outlines, coloured by count. Where the source sends one point per location instead
 *  (some sources do when zoomed in) they are grouped into finer cells here. Tiles overlap by a buffer, so a cell or a
 *  location can arrive twice: each is counted once. */

import * as maplibregl from "/static/vendor/maplibre-gl-6.16.0/maplibre-gl.mjs";
import type {Feature, FeatureCollection, MapBlock, Overlay} from "../../embed/types";
import type {MapValue} from "./types";

const HEX_RES_FROM_POINTS = (zoom: number): number => Math.min(12, Math.max(9, Math.floor(zoom) - 3));

/** The hexagon overlays and their source ids. */
export const hexOverlaysOf = (b: MapBlock): [Overlay, string][] =>
  (b.overlays || []).map((o, i): [Overlay, string] => [o, `overlay-${i}`]).filter(([o]) => o.kind === "hexagons");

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

/** Draw the hexagons, and again when tiles arrive, after a move, and after a restyle (which empties their source);
 *  a click on one shows its count. */
export function wireHexagons(map: MapValue, hexOverlays: [Overlay, string][], h3: MapValue): void {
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
