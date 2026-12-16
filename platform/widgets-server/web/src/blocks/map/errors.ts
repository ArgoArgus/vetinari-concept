/** Overlay tiles that keep failing (tile server unreachable, blocked by the page's CSP): the page is told with a
 *  non-fatal pg-widget:error (tiles_unavailable), and unless it takes that over, the map says so. Anything else
 *  (the widget's own points and shapes, the style) goes to the console, so a blank map has a reason someone can
 *  see (and .png() reports). */

import type {Overlay} from "../../embed/types";
import type {MapValue, Shared} from "./types";

export function watchTileErrors({map, b, ctx, box}: Shared): void {
  let tileErrors = 0, tileNoted = false;
  map.on("error", (e: MapValue) => {
    const id = String(e.sourceId || (e.source && e.source.id) || "");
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
}
