/** Drawing an area (draw="<param>"): a freehand shape dragged on the map, emitted as "lon lat,lon lat,..." (at most
 *  80 points); and clearing the selection (a drawn area or a clicked shape). Returns the toolbar group. */

import type {Position} from "../../embed/types";
import type {MapValue, Shared} from "./types";
import {ICONS, group, tool} from "./toolbar";

export function drawTool(s: Shared, param: string, hint: HTMLElement): HTMLElement {
  const {map} = s;
  let start: HTMLButtonElement | null = null;
  const setDrawing = (on: boolean) => {
    s.drawing = on;
    if (on) s.closePopup();
    start?.classList.toggle("active", on);
    start?.setAttribute("aria-pressed", String(on));
    hint.hidden = !on;
    if (on) map.dragPan.disable(); else map.dragPan.enable();
  };
  start = tool(ICONS.draw, "Draw an area to select what's in it", () => setDrawing(!s.drawing));
  hint.textContent = "Drag on the map to draw an area";
  const clear = tool(ICONS.clear, "Clear the selection (a drawn area or a clicked shape)", () => {
    setDrawing(false);
    map.getSource("selection").setData({type: "FeatureCollection", features: []});
    s.highlight(null);
    s.emit({kind: "cleared"}, {});
  });

  // freehand, on the canvas
  const canvas = map.getCanvasContainer();
  let pts: Position[] | null = null;
  const lngLat = (e: PointerEvent): MapValue => {
    const r = canvas.getBoundingClientRect();
    return map.unproject([e.clientX - r.left, e.clientY - r.top]);
  };
  const show = (ring: Position[]) => map.getSource("selection").setData({type: "Feature", properties: {},
    geometry: {type: "Polygon", coordinates: [[...ring, ring[0]]]}});
  canvas.addEventListener("pointerdown", (e: PointerEvent) => {
    if (!s.drawing) return;
    e.preventDefault(); canvas.setPointerCapture(e.pointerId);
    const p = lngLat(e); pts = [[p.lng, p.lat]];
  });
  canvas.addEventListener("pointermove", (e: PointerEvent) => {
    if (!s.drawing || !pts) return;
    const p = lngLat(e), last = map.project(pts[pts.length - 1]), now = map.project([p.lng, p.lat]);
    if (Math.hypot(now.x - last.x, now.y - last.y) < 4) return;
    pts.push([p.lng, p.lat]);
    if (pts.length > 2) show(pts);
  });
  canvas.addEventListener("pointerup", () => {
    if (!s.drawing || !pts) return;
    const ring = pts; pts = null;
    s.drewAt = Date.now();
    setDrawing(false);
    if (ring.length < 3) return;
    const step = Math.max(1, Math.ceil(ring.length / 80));
    const kept = ring.filter((_, i) => i % step === 0);
    show(kept);
    s.highlight(null);
    const area = kept.map(([x, y]) => `${x.toFixed(5)} ${y.toFixed(5)}`).join(",");
    s.emit({kind: "area", vertices: kept.length}, {[param]: area});
  });
  return group(start, clear);
}
