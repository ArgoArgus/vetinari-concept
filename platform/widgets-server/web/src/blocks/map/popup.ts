/** What a click shows: a feature's popup (its label, then its fields), and a dataset point's full row when the
 *  tile it came from left fields out (low zoom). */

import type {BlockCtx, Overlay} from "../../embed/types";
import type {Json} from "./types";
import {labelOf} from "./util";

export function popupContent(f: { properties: Record<string, unknown> }): HTMLDivElement {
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

/** One point of a dataset (Tiles("curated", ...)), by its feature id: what a low-zoom tile leaves out. */
export async function pointOf(o: Overlay, id: unknown, ctx: BlockCtx): Promise<Json | null> {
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
