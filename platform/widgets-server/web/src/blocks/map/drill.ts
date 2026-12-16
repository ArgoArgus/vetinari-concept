/** Drilling (Tiles(drill="parent_id")): a click on an area loads its children (the overlay's tiles get
 *  parent_id=<the area>), frames them, and adds it to the trail at the bottom left (All areas › ... › here), whose
 *  entries go back up. A level that only repeats its parent (one child of the same name) is skipped. */

import type {MapBlock, Overlay} from "../../embed/types";
import type {Crumb, MapValue, Shared} from "./types";
import {extent, withParam} from "./util";
import {home} from "./view";

export interface Drill {
  /** an overlay's tiles at the level drilled to (the map's style asks, from before the map exists) */
  tilesFor(o: Overlay): string[];
  /** any overlay drills */
  active: boolean;
  /** start: the trail control on the map */
  attach(s: Shared): void;
  drillInto(f: MapValue): void;
  /** back to the first n levels (0: all areas) */
  goTo(n: number): void;
}

export function drilling(b: MapBlock): Drill {
  const trail: Crumb[] = [];
  const drillable = (b.overlays || []).map((o, i): [Overlay, string] => [o, `overlay-${i}`]).filter(([o]) => o.drill);
  const tilesFor = (o: Overlay): string[] => (o.drill && trail.length ? o.tiles.map((t) => withParam(t, o.drill!, trail[trail.length - 1].id)) : o.tiles);
  let s: Shared;
  const crumbs = document.createElement("div");
  crumbs.className = "maplibregl-ctrl pg-crumbs";
  const reload = () => {
    for (const [o, id] of drillable) s.map.getSource(id)?.setTiles(tilesFor(o));
    renderCrumbs();
  };
  const children = (): MapValue[] => {
    const seen = new Map<unknown, MapValue>();
    for (const [o, id] of drillable) {
      if (o.kind !== "fill") continue;
      for (const f of s.map.querySourceFeatures(id, {sourceLayer: o.layer})) {
        if (!seen.has(f.properties.id)) seen.set(f.properties.id, f);
      }
    }
    return [...seen.values()];
  };
  // After a drill, frame the children. Drilled tiles can take a few seconds: check whenever a source finishes
  // loading, until the new level's features (parent_id = the clicked one) are there.
  let settling: (() => void) | null = null;
  const settle = () => {
    const map = s.map;
    if (settling) map.off("sourcedata", settling);
    const last = trail[trail.length - 1];
    const started = Date.now();
    settling = () => {
      const kids = children().filter((f) => !last || f.properties.parent_id === last.id);
      if (!kids.length) {
        if (Date.now() - started > 10000) { map.off("sourcedata", settling); settling = null; }
        return;
      }
      if (!drillable.every(([, id]) => map.isSourceLoaded(id))) return;
      map.off("sourcedata", settling); settling = null;
      if (kids.length === 1 && last && kids[0].properties.name === last.name && kids[0].properties.has_children) {
        trail.push({id: kids[0].properties.id, name: last.name, skip: true});
        reload(); settle(); return;
      }
      const bb = extent(kids.map((f) => f.geometry));
      if (bb) map.fitBounds(bb, {padding: 24, duration: 400, maxZoom: 15});
    };
    map.on("sourcedata", settling);
  };
  const drillInto = (f: MapValue) => {
    if (trail.length && trail[trail.length - 1].id === f.properties.id) return;
    trail.push({id: f.properties.id, name: f.properties.name});
    setTimeout(() => s.closePopup(), 0);   // the drilled-into area's popup is now in the way
    const bb = extent([f.geometry]);
    if (bb) s.map.fitBounds(bb, {padding: 24, duration: 0, maxZoom: 15});
    s.highlight(null);
    reload(); settle();
  };
  const goTo = (n: number) => {     // keep the first n trail entries
    trail.length = n;
    while (trail.length && trail[trail.length - 1].skip) trail.pop();
    reload();
    if (trail.length) settle();
    else home(s.map, b);
  };
  const renderCrumbs = () => {
    const shown = trail.map((t, i): [Crumb, number] => [t, i]).filter(([t]) => !t.skip);
    const items: [Crumb, number][] = [[{name: "All areas"}, -1], ...shown];
    crumbs.replaceChildren(...items.flatMap(([t, i], k) => {
      const last = k === items.length - 1;
      const node = document.createElement(last ? "span" : "button");
      node.textContent = t.name;
      node.className = last ? "here" : "crumb";
      if (!last) { (node as HTMLButtonElement).type = "button"; node.onclick = () => goTo(i + 1); }
      const sep = document.createElement("span");
      sep.className = "sep"; sep.textContent = "›";
      return k ? [sep, node] : [node];
    }));
  };
  return {
    tilesFor, active: drillable.length > 0, drillInto, goTo,
    attach(shared) {
      s = shared;
      if (!drillable.length) return;
      s.map.addControl({onAdd: () => crumbs, onRemove: () => crumbs.remove()}, "bottom-left");
      renderCrumbs();
    },
  };
}
