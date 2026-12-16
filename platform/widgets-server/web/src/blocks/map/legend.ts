/** The map's key, which is also its layer switch: what each layer's colours, shading and sizes mean, and (with
 *  more than one layer) a box to turn each off and on. layerGroups is pure (the tests read it). */

import type {MapBlock} from "../../embed/types";
import type {LayerGroup, Look, Shared} from "./types";
import {HEAT, HEX, paints} from "./style";
import {esc, labelOf} from "./util";

/** The map's layers: the widget's own points and shapes, and each overlay (by name: a tenant's map draws one
 *  overlay per granted region and type, all of one source, as one layer). [{key, name, ids, parts (html)}] */
export function layerGroups(b: MapBlock, look: Look): LayerGroup[] {
  const {dark, fmt, primary} = look;
  const p = paints(b, look);
  const groups: LayerGroup[] = [];
  const own = b.points.features.length + b.shapes.features.length;
  if (own) {
    const parts: string[] = [];
    if (p.cats.length > 1) parts.push(...p.cats.slice(0, 10).map(([c, col]) =>
      `<span class="i"><i style="background:${col}"></i>${esc(String(c))}</span>`));
    if (p.shaded && b.shade_range) parts.push(`<span class="i g"><b>${esc(String(b.shade_by || "").replace(/_/g, " "))}</b>` +
      `${esc(fmt(b.shade_range[0], b.format))}<i class="ramp" style="background:linear-gradient(90deg,${p.range![0]},${p.range![1]})"></i>` +
      `${esc(fmt(b.shade_range[1], b.format))}</span>`);
    if (b.size_by && b.size_range) parts.push(`<span class="i"><i class="o s"></i><i class="o l"></i>` +
      `up to ${esc(fmt(b.size_range[1], b.format))}</span>`);
    groups.push({key: "own", name: b.name || "", ids: ["points", "shapes-fill", "shapes-line", "shapes-points"], parts});
  }
  const byName = new Map<string, LayerGroup>();
  (b.overlays || []).forEach((o, i) => {
    const name = o.name || labelOf(String(o.source || `layer ${i + 1}`));
    if (!byName.has(name)) {
      const parts: string[] = [];
      if (o.kind === "heatmap" || o.kind === "hexagons") {
        const ramp = (o.kind === "heatmap" ? HEAT : HEX)[dark ? "dark" : "light"];
        parts.push(`<span class="i">fewer<i class="ramp" style="background:linear-gradient(90deg,${ramp.slice(1).join(",")})"></i>more</span>`);
      } else if (o.colors && o.color) {
        parts.push(...Object.entries(o.colors).slice(0, 8).map(([v, col]) =>
          `<span class="i"><i class="${o.kind === "fill" ? "f" : "d"}" style="background:${esc(col)}"></i>${esc(labelOf(v))}</span>`));
      } else {
        const col = o.color && /^(#|rgb)/.test(o.color) ? o.color : primary;
        parts.push(`<span class="i"><i class="${o.kind === "fill" ? "f" : "d"}" style="background:${esc(col)}"></i></span>`);
      }
      byName.set(name, {key: `o:${name}`, name, ids: [], parts});
    }
    byName.get(name)!.ids.push(`overlay-${i}`, `overlay-${i}-hex`);
  });
  return [...groups, ...byName.values()];
}

/** The legend, which is also the layer switch: what each layer's colours, shading and sizes mean, and (with more
 *  than one layer) a box to turn each off and on. In a corner the controls don't use. */
function legend(box: HTMLElement, b: MapBlock, look: Look, corner: string, hidden: Set<string>,
                onToggle: (g: LayerGroup, on: boolean) => void): HTMLDivElement | null {
  const dark = look.dark;
  box.querySelectorAll(".pg-map-legend").forEach((n) => n.remove());
  if (b.legend === false) return null;
  const groups = layerGroups(b, look).filter((g) => g.parts.length || g.name);
  if (!groups.length || (groups.length === 1 && !groups[0].parts.length)) return null;
  const switchable = groups.length > 1;
  const n = document.createElement("div");
  n.className = `pg-map-legend${switchable ? " layers" : ""}`;
  // On a narrow map (a phone; a container query on the map's own width) the key folds behind one button,
  // folded at first, so it doesn't cover the map; on a wide one the button isn't shown.
  const head = document.createElement("button");
  head.type = "button"; head.className = "head";
  head.textContent = "Map key";
  head.setAttribute("aria-expanded", "false");
  head.onclick = () => { const open = n.classList.toggle("open"); head.setAttribute("aria-expanded", String(open)); };
  n.append(head);
  for (const g of groups) {
    const row = document.createElement(switchable ? "label" : "div");
    row.className = `row${hidden.has(g.key) ? " off" : ""}`;
    if (switchable) {
      const cb = document.createElement("input");
      cb.type = "checkbox"; cb.checked = !hidden.has(g.key);
      cb.setAttribute("aria-label", `Show ${g.name || "this layer"}`);
      cb.onchange = () => { row.classList.toggle("off", !cb.checked); onToggle(g, cb.checked); };
      row.append(cb);
    }
    const body = document.createElement("span");
    body.className = "body";
    body.innerHTML = (g.name ? `<b>${esc(g.name)}</b>` : "") + g.parts.join("");
    row.append(body);
    n.append(row);
  }
  const [v, h] = (corner === "top-left" ? "bottom-left" : "top-left").split("-");
  n.dataset.corner = `${v}-${h}`;
  Object.assign(n.style, {position: "absolute", [v]: "8px", zIndex: 2, display: "flex", flexDirection: "column",
    gap: "4px", maxWidth: "min(70%, 420px)", padding: "6px 9px", borderRadius: "8px", font: "11px/1.3 var(--_font, system-ui, sans-serif)",
    background: dark ? "rgba(17,17,17,.82)" : "rgba(255,255,255,.9)", color: dark ? "#e5e5e5" : "#262626",
    boxShadow: "0 1px 4px rgba(0,0,0,.18)", backdropFilter: "blur(4px)"});
  return n;
}

const LEGEND_CSS = `.pg-map-legend .i { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; }
.pg-map-legend .row { display: flex; align-items: flex-start; gap: 6px; }
.pg-map-legend .row .body { display: flex; flex-wrap: wrap; align-items: center; gap: 3px 10px; }
.pg-map-legend.layers .row { cursor: pointer; }
.pg-map-legend .row.off .body { opacity: .45; }
.pg-map-legend { pointer-events: none; }
.pg-map-legend.layers .row { pointer-events: auto; }
/* (all: unset would reset pointer-events to the panel's none: it is set again after it) */
.pg-map-legend .head { all: unset; pointer-events: auto; cursor: pointer; font-weight: 600; display: none; align-items: center;
  gap: 6px; padding: 4px 2px; }
.pg-map-legend .head::after { content: ""; width: 5px; height: 5px; border: solid currentColor; border-width: 0 1.5px 1.5px 0;
  transform: rotate(45deg); margin-top: -3px; }
.pg-map-legend.open .head::after { transform: rotate(225deg); margin-top: 2px; }
@container pgmap (max-width: 560px) {
  .pg-map-legend .head { display: inline-flex; }
  .pg-map-legend:not(.open) .row { display: none; }
}
.pg-map-legend input { margin: 1px 0 0; accent-color: var(--_accent, #007BC2); cursor: pointer; }
.pg-map-legend .i > i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; }
.pg-map-legend .i > i.d { border-radius: 50%; }
.pg-map-legend .i > i.f { opacity: .55; }
/* the legend's corner, clear of a drawer over the map (--pg-inset-*: set by a dashboard) */
.pg-map-legend[data-corner$="left"] { left: calc(8px + var(--pg-inset-left, 0px)); }
.pg-map-legend[data-corner$="right"] { right: calc(8px + var(--pg-inset-right, 0px)); }
.pg-map-legend .i > i.ramp { width: 64px; height: 8px; border-radius: 4px; }
.pg-map-legend .i > i.o { border-radius: 50%; border: 1.5px solid currentColor; background: transparent; opacity: .7; }
.pg-map-legend .i > i.o.s { width: 6px; height: 6px; } .pg-map-legend .i > i.o.l { width: 14px; height: 14px; }
.pg-map-legend b { font-weight: 600; margin-right: 2px; }`;

/** The key on the map, and the layers it turned off: kept across a restyle (a theme change) and the key's redraws.
 *  show() draws the key again (for the theme now); apply() hides the layers turned off (after a restyle). */
export function layerSwitch(s: Shared, corner: string, lookNow: () => Look): { show(): void; apply(): void } {
  const {map, b, box} = s;
  const root = s.ctx.host.shadowRoot!;
  const hidden = new Set<string>();
  const apply = () => {
    for (const g of layerGroups(b, lookNow())) for (const id of g.ids)
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", hidden.has(g.key) ? "none" : "visible");
  };
  const toggle = (g: LayerGroup, on: boolean) => {
    if (on) hidden.delete(g.key); else hidden.add(g.key);
    apply();
    if (!on) s.popup?.remove();
  };
  const show = () => {
    const n = legend(box, b, lookNow(), corner, hidden, toggle);
    if (!n) return;
    if (!root.querySelector("style[data-pg-map-legend]")) {
      const st = document.createElement("style"); st.dataset.pgMapLegend = ""; st.textContent = LEGEND_CSS; root.append(st);
    }
    box.append(n);
  };
  return {show, apply};
}
