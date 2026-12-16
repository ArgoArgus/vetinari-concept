/** The changes between two versions of a dashboard's layout, in words (what the publish dialog and the draft
 *  questions list). Pure: the tests import it. */

import {DEVICES, itemsOf, type Placed} from "./layout";
import type {EditorDeviceLayout, EditorLayout, Item} from "./types";

/** What layout b changes against layout a (the published one; null: none yet), in words (empty: nothing).
 *  itemTitle names an item (the builder's gives the widget's title). */
export function changes(a: EditorLayout | null, b: EditorLayout | null, itemTitle: (spec: Item) => string = (sp) => sp.widget || sp.id): string[] {
  if (!a) return b ? ["The first version"] : [];
  if (!b || JSON.stringify(a) === JSON.stringify(b)) return [];
  const out: string[] = [];
  const same = (x: unknown, y: unknown) => JSON.stringify(x ?? null) === JSON.stringify(y ?? null);
  for (const [k, label] of [["title", "Title"], ["description", "Description"], ["audience", "Who it's for"]] as const)
    if (!same(a[k], b[k])) out.push(`${label} changed`);
  const fa = new Map((a.filters || []).map((f) => [f.id, f])), fb = new Map((b.filters || []).map((f) => [f.id, f]));
  for (const [id, f] of fb) if (!fa.has(id)) out.push(`Filter "${f.label || id}" added`); else if (!same(fa.get(id), f)) out.push(`Filter "${f.label || id}" changed`);
  for (const [id, f] of fa) if (!fb.has(id)) out.push(`Filter "${f.label || id}" removed`);
  const where = (w: string) => (w === "canvas" ? "the canvas" : w === "top" ? "the top bar" : `the ${w.split("/")[0]} drawer (${w.split("/")[1]})`);
  type Spec = Placed["spec"] & { x?: number; y?: number; w?: number };
  const box = (sp: Spec) => [sp.x, sp.y, sp.w, sp.h, sp.z];
  const rest = (sp: Spec) => ({...sp, x: 0, y: 0, w: 0, h: 0, z: 0});
  for (const dev of DEVICES) {
    const la = a.layouts?.[dev], lb = b.layouts?.[dev];
    if (same(la, lb)) continue;
    const D = dev[0].toUpperCase() + dev.slice(1);
    if (!lb || lb.derived_from) { out.push(`${D} follows the desktop layout again`); continue; }
    if (!la || la.derived_from) { out.push(`${D} laid out by hand`); continue; }
    const ia = new Map(itemsOf(la).map((i) => [i.spec.id, i])), ib = new Map(itemsOf(lb).map((i) => [i.spec.id, i]));
    for (const [id, i] of ib) {
      const o = ia.get(id), name = itemTitle(i.spec);
      if (!o) { out.push(`${D}: ${name} added to ${where(i.where)}`); continue; }
      if (o.where !== i.where) out.push(`${D}: ${name} moved to ${where(i.where)}`);
      else if (!same(box(o.spec), box(i.spec))) out.push(`${D}: ${name} moved or resized`);
      if (!same(rest(o.spec), rest(i.spec))) out.push(`${D}: ${name}'s settings changed`);
    }
    for (const [id, i] of ia) if (!ib.has(id)) out.push(`${D}: ${itemTitle(i.spec)} removed from ${where(i.where)}`);
    // the regions themselves (their items are counted above)
    const shell = (l: EditorDeviceLayout, side: "left" | "right") => {
      const dr = l[side];
      return dr ? {...dr, states: (dr.states || []).map((st) => ({...st, items: null}))} : null;
    };
    if (!la.top && lb.top) out.push(`${D}: Top bar added`);
    else if (la.top && !lb.top) out.push(`${D}: Top bar removed`);
    for (const side of ["left", "right"] as const) {
      const sa = shell(la, side), sb = shell(lb, side);
      const label = `${side[0].toUpperCase() + side.slice(1)} drawer`;
      if (!sa && sb) out.push(`${D}: ${label} added`);
      else if (sa && !sb) out.push(`${D}: ${label} removed`);
      else if (sa && sb && !same(sa, sb)) {
        const was = out.length;
        if ((sa.mode || "overlay") !== (sb.mode || "overlay")) out.push(`${D}: ${label} now ${sb.mode === "push" ? "beside" : "over"} the canvas`);
        if ((sa.width || 380) !== (sb.width || 380)) out.push(`${D}: ${label} ${sa.width || 380}px → ${sb.width || 380}px wide`);
        if ((sa.open !== false) !== (sb.open !== false)) out.push(`${D}: ${label} ${sb.open === false ? "closed" : "open"} at first`);
        const sta = new Map(sa.states.map((x) => [x.id, x])), stb = new Map(sb.states.map((x) => [x.id, x]));
        for (const [id, st] of stb) if (!sta.has(id)) out.push(`${D}: ${label} state "${st.title || id}" added`);
          else if (!same(sta.get(id), st)) out.push(`${D}: ${label} state "${st.title || id}" changed (its title or when it shows)`);
        for (const [id, st] of sta) if (!stb.has(id)) out.push(`${D}: ${label} state "${st.title || id}" removed`);
        if (out.length === was) out.push(`${D}: ${label}'s states reordered`);
      }
    }
  }
  return out.length ? [...new Set(out)] : ["Other changes (order)"];
}
