// Map blocks: MapLibre GL (vendored, loaded only when a widget has a map).
// A raster basemap (Mapbox with the playground's public token, or CARTO), points and shapes from the widget,
// vector tile overlays, and any raw layers it adds. mount() puts the parts in map/ together:
//   style.ts      the layers and their paints (pure)        legend.ts   the key, which is also the layer switch
//   clicks.ts     the topmost feature: popup and selection   drill.ts    drilling into areas, and the trail back
//   draw.ts       drawing an area                            toolbar.ts  the map actions
//   hexagons.ts   H3 hexagon overlays                        popup.ts    what a popup shows
//   errors.ts     overlay tiles that fail                    view.ts     framing the map
import * as maplibregl from "/static/vendor/maplibre-gl-6.16.0/maplibre-gl.mjs";
import type {BlockCtx, MapBlock, Params} from "../embed/types";
import type {MapValue, Shared} from "./map/types";
import {style} from "./map/style";
import {layerSwitch} from "./map/legend";
import {wireClicks} from "./map/clicks";
import {drilling} from "./map/drill";
import {drawTool} from "./map/draw";
import {ICONS, group, tool, toolbar} from "./map/toolbar";
import {hexOverlaysOf, wireHexagons} from "./map/hexagons";
import {watchTileErrors} from "./map/errors";
import {fit, initialView} from "./map/view";
import {look} from "./map/util";

const CSS_URL = new URL("/static/vendor/maplibre-gl-6.16.0/maplibre-gl.css", import.meta.url).href;
let SHEET: CSSStyleSheet | null = null;

async function sheet(): Promise<CSSStyleSheet> {
  if (!SHEET) {
    SHEET = new CSSStyleSheet();
    SHEET.replaceSync(await (await fetch(CSS_URL, {mode: "cors", credentials: "omit"})).text());
  }
  return SHEET;
}

// Where the zoom and full-screen buttons go: map-controls="top-left|top-right|bottom-left|bottom-right" on the
// element (a host page with its own panels moves them out of the way); top right by default.
const CORNERS = ["top-left", "top-right", "bottom-left", "bottom-right"];

/** One map's shared state (types.ts Shared): its popup, the highlighted tile feature, and what it emits. */
function shared(map: MapValue, b: MapBlock, ctx: BlockCtx, box: HTMLElement): Shared {
  // Every param this map can emit: a selection sets its own and clears the others.
  const firstParams = b.points.features.concat(b.shapes.features).find((f) => f.properties.params)?.properties;
  const emitted = new Set([...Object.keys(((firstParams && firstParams.params) || {}) as object),
    ...(b.overlays || []).flatMap((o) => Object.keys(o.emit || {})), ...(b.draw ? [b.draw] : [])]);
  const withCleared = (own: Params | null): Params | null => own ? {...Object.fromEntries([...emitted].map((k) => [k, null])), ...own} : null;
  let selected: { source: unknown; sourceLayer: unknown; id: unknown } | null = null;   // a highlighted tile feature
  const s: Shared = {
    map, b, ctx, box, drawing: false, drewAt: 0, popup: null,
    closePopup() { s.popup?.remove(); s.popup = null; },
    highlight(f) {
      if (selected) map.setFeatureState(selected, {selected: false});
      selected = f && f.id !== undefined ? {source: f.source, sourceLayer: f.sourceLayer, id: f.id} : null;
      if (selected) map.setFeatureState(selected, {selected: true});
    },
    emit(row, own) { ctx.select(b, row, null, withCleared(own)); },
  };
  return s;
}

export async function mount(box: HTMLElement, b: MapBlock, ctx: BlockCtx): Promise<void> {
  const root = ctx.host.shadowRoot!;
  const css = await sheet();
  if (!root.adoptedStyleSheets.includes(css)) root.adoptedStyleSheets = [...root.adoptedStyleSheets, css];
  let dark = ctx.dark();
  const lookNow = () => look(ctx, dark);
  const drill = drilling(b);
  const hexOverlays = hexOverlaysOf(b);
  const h3 = hexOverlays.length ? await import(new URL("/static/vendor/h3-js-4.5.0/h3-js.es.js", import.meta.url).href) : null;
  const map = new maplibregl.Map({container: box, style: style(b, lookNow(), drill.tilesFor), attributionControl: {compact: true},
    // Tenant maps get their tiles from the widget server's tile gateway, with the page's tenant token.
    // Dataset tiles in a gallery or notebook preview come from the gallery's route, with the viewer's sign-in.
    transformRequest: (url: string) => {
      if (url.includes("/gallery-api/v1/tiles/")) return {url, credentials: "include"};
      const headers = ctx.auth && ctx.auth(url); return headers ? {url, headers} : undefined;
    },
    // A map in a scrolling page needs Ctrl to zoom with the wheel; one filling its element (fill) is the page.
    cooperativeGestures: !ctx.host.hasAttribute("fill"), maxZoom: 18, ...initialView(b)});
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
  box.style.containerType = "inline-size";    // the key folds on a narrow map (legend.ts)
  box.style.containerName = "pgmap";

  const s = shared(map, b, ctx, box);
  const layers = layerSwitch(s, corner, lookNow);
  layers.show();
  watchTileErrors(s);
  if (hexOverlays.length) wireHexagons(map, hexOverlays, h3);
  map.once("load", () => fit(map, b));
  const sized = new ResizeObserver(() => map.resize());
  sized.observe(box);
  wireClicks(s, drill);
  drill.attach(s);

  const {nav, hint} = toolbar();
  const groups: HTMLElement[] = [];
  if (drill.active) groups.push(group(tool(ICONS.home, "Back to all areas", () => drill.goTo(0))));
  if (b.draw) groups.push(drawTool(s, b.draw, hint));
  if (groups.length) {
    nav.append(...groups);
    box.append(nav, hint);
  }

  ctx.add({
    resize: () => map.resize(),
    // Read in the frame just drawn, while its WebGL buffer still holds the picture.
    snapshot: () => new Promise((ok) => {
      map.once("render", () => { try { ok([[map.getCanvas(), map.getCanvas().toDataURL("image/png")]]); } catch { ok([]); } });
      map.triggerRepaint();
    }),
    theme: (d: boolean) => {
      if (d === dark) return;
      dark = d;
      const keep = map.getSource("selection")?.serialize?.().data;
      requestAnimationFrame(() => {
        map.setStyle(style(b, lookNow(), drill.tilesFor));
        layers.show();
        map.once("styledata", layers.apply);
        if (keep) map.once("styledata", () => map.getSource("selection")?.setData(keep));
      });
    },
    dispose: () => { sized.disconnect(); map.remove(); },
  });
}
