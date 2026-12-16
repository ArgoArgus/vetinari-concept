/** Clicks on the map: one click, one feature, the topmost one under the pointer over every clickable layer that
 *  is shown. (A handler per layer fired for each layer under the click, so a location inside a ward selected the
 *  ward too, whichever handler ran last.) It shows the feature's popup and tells the widget what was selected (a
 *  clicked area is highlighted, a drillable one drilled into). */

import * as maplibregl from "/static/vendor/maplibre-gl-6.16.0/maplibre-gl.mjs";
import type {Overlay, Params} from "../../embed/types";
import type {MapValue, Shared} from "./types";
import type {Drill} from "./drill";
import {pointOf, popupContent} from "./popup";

export function wireClicks(s: Shared, drill: Drill): void {
  const {map, b, ctx} = s;
  const clickable = ["points", "shapes-fill", "shapes-points",
    ...(b.overlays || []).map((o, i): [Overlay, string] => [o, `overlay-${i}`]).filter(([o]) => o.kind !== "heatmap" && o.kind !== "hexagons")
      .map(([, id]) => id)];
  const overlayOf = (layerId: unknown): Overlay | undefined => (b.overlays || [])[Number(String(layerId).replace("overlay-", ""))];
  const shown = () => clickable.filter((id) => map.getLayer(id) && map.getLayoutProperty(id, "visibility") !== "none");
  const topmost = (point: MapValue): MapValue => { const ids = shown(); return ids.length ? map.queryRenderedFeatures(point, {layers: ids})[0] : null; };
  map.on("mousemove", (e: MapValue) => { if (!s.drawing) map.getCanvas().style.cursor = topmost(e.point) ? "pointer" : ""; });
  map.on("click", async (e: MapValue) => {
    // A drawn shape usually ends where it started, which MapLibre reports as a click too.
    if (s.drawing || Date.now() - s.drewAt < 400) return;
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
      if (o.kind === "fill") s.highlight(f);
      if (o.drill && f.properties.id && f.properties.has_children !== false) drill.drillInto(f);
    } else if (f.properties.params) {
      params = typeof f.properties.params === "string" ? JSON.parse(f.properties.params) : f.properties.params;
    }
    if (params) map.getSource("selection")?.setData({type: "FeatureCollection", features: []});
    s.popup?.remove();
    s.popup = new maplibregl.Popup({closeButton: false, maxWidth: "260px"}).setLngLat(e.lngLat)
      .setDOMContent(popupContent(f)).addTo(map);
    const row = {...f.properties};
    delete row.popup; delete row.params;
    s.emit(row, params);
  });
}
