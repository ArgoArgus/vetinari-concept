/** Small helpers of the map: the page's colours, escaping, labels, tile URLs, geometry extents. */

import type {BlockCtx, Bounds, Coords, Geometry, Position} from "../../embed/types";
import type {Look} from "./types";

export const POINTS = ["Point", "MultiPoint"], LINES = ["LineString", "MultiLineString"], POLYGONS = ["Polygon", "MultiPolygon"];

export function cssVar(host: HTMLElement, name: string, fallback: string): string {
  const v = getComputedStyle(host.shadowRoot!.querySelector(".pg") || host).getPropertyValue(name).trim();
  return v || fallback;
}

/** What the map is drawn with now (see Look). */
export function look(ctx: BlockCtx, dark: boolean): Look {
  return {dark, palette: ctx.palette(), primary: cssVar(ctx.host, "--_primary", "#007BC2"),
    surface: cssVar(ctx.host, "--_surface", "#ffffff"), fmt: ctx.fmt, tileHosts: (ctx.layout && ctx.layout.tile_hosts) || []};
}

export function esc(s: unknown): string {
  return String(s).replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"} as Record<string, string>)[c]);
}

// "location_type" -> "Location type": popup fields read as labels, not column names.
export const labelOf = (k: unknown): string => { const s = String(k).replace(/_/g, " "); return s.charAt(0).toUpperCase() + s.slice(1); };

/** A tile URL with one query parameter set (or removed); keeps {z}/{x}/{y} intact. */
export function withParam(url: string, key: string, value: unknown): string {
  const [path, query = ""] = url.split("?");
  const q = new URLSearchParams(query);
  if (value === null || value === undefined) q.delete(key); else q.set(key, String(value));
  const qs = q.toString().replace(/\+/g, "%20");
  return qs ? `${path}?${qs}` : path;
}

/** The box around some geometries ([[west, south], [east, north]]; null: no coordinates). */
export function extent(geometries: (Geometry | null | undefined)[]): Bounds | null {
  const pts: Position[] = [];
  const walk: (c: Coords) => void = (c) => (typeof c[0] === "number" ? pts.push(c as Position) : (c as Coords[]).forEach(walk));
  for (const g of geometries) if (g) walk(g.coordinates);
  if (!pts.length) return null;
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]];
}
