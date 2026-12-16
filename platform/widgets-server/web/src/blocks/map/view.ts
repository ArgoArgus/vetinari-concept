/** Where the map looks: framed on what it shows when it loads (a selection first), and back to its first view. */

import type {MapBlock} from "../../embed/types";
import type {MapValue} from "./types";
import {extent} from "./util";

/** The map's first view, as the Map is made with it. */
export const initialView = (b: MapBlock): Record<string, unknown> => (b.bounds ? {bounds: b.bounds, fitBoundsOptions: {padding: 16}}
  : {center: b.center || [24, -29], zoom: b.center ? (b.zoom ?? 6) : 4});

/** Frame the widget's points and shapes (or its focus, a selection, first). */
export function fit(map: MapValue, b: MapBlock): void {
  if (b.focus) { map.fitBounds(b.focus, {padding: 40, maxZoom: 15, duration: 0}); return; }   // a selection first
  const bb = extent(b.points.features.concat(b.shapes.features).map((f) => f.geometry));
  if (!bb) {
    if (b.bounds) map.fitBounds(b.bounds, {padding: 16, duration: 0});
    else if (b.center) map.jumpTo({center: b.center, zoom: b.zoom ?? 6});
    return;
  }
  if (bb[0][0] === bb[1][0] && bb[0][1] === bb[1][1]) map.jumpTo({center: bb[0], zoom: b.zoom ?? 14});
  else map.fitBounds(bb, {padding: 28, maxZoom: b.zoom ?? 14, duration: 0});
}

/** Back to the first view, eased. */
export function home(map: MapValue, b: MapBlock): void {
  if (b.bounds) map.fitBounds(b.bounds, {padding: 16, duration: 400});
  else map.easeTo({center: b.center || [24, -29], zoom: b.center ? (b.zoom ?? 6) : 4, duration: 400});
}
