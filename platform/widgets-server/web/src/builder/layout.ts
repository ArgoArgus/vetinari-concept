/** What the builder knows about a layout without the page: the grid, the screens, the items of a device's layout
 *  and how a drawer state is named. No DOM, no state: the tests import it. */

import type {Device, DrawerState, EditorDeviceLayout, Item} from "./types";

export const GRID = 48, ROW = 8;
/** The screen each device is designed for (px). */
export const FRAME: Record<Device, [number, number]> = {desktop: [1280, 720], tablet: [820, 1000], phone: [390, 760]};
export const DEVICES: Device[] = ["desktop", "tablet", "phone"];
export const PANEL = 232;   // a drawer's editing panel beside the frame
export const TOP_H = 52;    // the top bar's height on the frame (in the page it is as tall as its filters need)
export const UNDO_LIMIT = 100;
/** An auto-height item's height in the layout (embed/dashboard/constants.ts AUTO_ROWS). */
export const AUTO_ROWS = 12;

/** Where an item is: "canvas", "top", or "<side>/<state id>". */
export interface Placed { spec: Item; where: string }

/** The items of a device layout: canvas, the top bar, then each drawer state. */
export function itemsOf(l: EditorDeviceLayout | undefined): Placed[] {
  const out: Placed[] = (l?.canvas || []).map((spec) => ({spec, where: "canvas"}));
  for (const spec of l?.top?.items || []) out.push({spec, where: "top"});
  for (const side of ["left", "right"] as const) for (const st of l?.[side]?.states || [])
    for (const spec of st.items || []) out.push({spec, where: `${side}/${st.id}`});
  return out;
}

/** A drawer state's name where it is listed: its title or id, the default one marked once. */
export function stateLabel(st: DrawerState): string {
  const name = st.title || st.id;
  return st.when ? name : /^default$/i.test(name) ? "Default" : `${name} (default)`;
}

export const when = (at: string | undefined): string => (at || "").slice(0, 16).replace("T", " ");
