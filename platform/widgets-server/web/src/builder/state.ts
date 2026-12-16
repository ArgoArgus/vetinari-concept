/** The builder's state (one dashboard being edited) and what reads the layout: the items of a device's layout,
 *  finding one, new ids, which items emit a parameter, how an item or a drawer state is named. */

import type {Assignment, Device, EditorDeviceLayout, EditorLayout, Embed, Item, PaletteState, Problem, Sel, Tenant,
  VersionInfo, WidgetMeta, DrawerState} from "./types";

export const GRID = 48, ROW = 8;
/** The screen each device is designed for (px). */
export const FRAME: Record<Device, [number, number]> = {desktop: [1280, 720], tablet: [820, 1000], phone: [390, 760]};
export const DEVICES: Device[] = ["desktop", "tablet", "phone"];
export const PANEL = 232;   // a drawer's editing panel beside the frame
export const TOP_H = 52;    // the top bar's height on the frame (in the page it is as tall as its filters need)
export const UNDO_LIMIT = 100;
/** An auto-height item's height in the layout (embed/dashboard/constants.ts AUTO_ROWS). */
export const AUTO_ROWS = 12;

export interface State {
  name: string;
  editor: boolean;
  widgets: Map<string, WidgetMeta>;
  dims: Record<string, string[]>;
  providers: string[];
  tenants: Tenant[];
  embeds: Embed[];
  /** The dashboard as the API answered it (its assignments are the rules). */
  dash: { assignments?: Assignment[] } | null;
  layout: EditorLayout;
  version: number;
  status: "draft" | "published" | "discarded";
  published: { version: number; note?: string } | null;
  publishedLayout: EditorLayout | null;
  problems: Problem[];
  device: Device;
  mode: "edit" | "preview";
  sel: Sel | null;
  /** A drawer's state tab open in its editing panel. */
  tab: Partial<Record<"left" | "right", string>>;
  tenant: string | null;
  saving: string;
  saveTimer: ReturnType<typeof setTimeout> | undefined;
  scale: number;
  undo: EditorLayout[];
  redo: EditorLayout[];
  /** The canvas grid in screen px (for a drop from the palette). */
  geo: { col: number; row: number } | null;
  matched: string[];
  left: "add" | "layers";
  /** Inspector sections folded (by key). */
  closed: Set<string>;
  pal?: PaletteState;
  scrollTop?: number;
  /** A version from History, looked at in the preview without publishing or editing it. */
  viewing: (VersionInfo & { layout: EditorLayout }) | null;
  /** The draft that was there when the page opened (the first edit asks about it). */
  draftInfo: { version: number; by?: string; at?: string } | null;
  askDraft: boolean;
}

export const S: State = {
  name: document.body.dataset.name || "", editor: false, widgets: new Map(), dims: {}, providers: [], tenants: [], embeds: [],
  dash: null, layout: {layouts: {desktop: {canvas: []}}}, version: 0, status: "draft", published: null, publishedLayout: null,
  problems: [], device: "desktop", mode: "edit", sel: null, tab: {}, tenant: null, saving: "", saveTimer: undefined, scale: 1,
  undo: [], redo: [], geo: null, matched: [], left: "add", closed: new Set(["p-rest-item"]), viewing: null, draftInfo: null,
  askDraft: false,
};

/** A device's layout (the current device by default). */
export const lay = (dev: string = S.device): EditorDeviceLayout => S.layout.layouts[dev];
/** Whether a device follows the desktop layout (it has none of its own). */
export const derived = (dev: string = S.device): boolean => !lay(dev) || !!lay(dev).derived_from;
export const meta = (name: string | undefined | null): WidgetMeta | undefined => (name ? S.widgets.get(name) : undefined);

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

export const findItem = (id: string): Placed | undefined => itemsOf(lay()).find((i) => i.spec.id === id);

/** An id for a new item, from a widget's name (demo-category-mix -> mix, mix2, ...). */
export function newId(base: string): string {
  const taken = new Set(itemsOf(lay()).map((i) => i.spec.id));
  const stem = (base.replace(/^demo-/, "").split("-").slice(-1)[0] || "item").replace(/[^a-z0-9_-]/g, "") || "item";
  let id = stem, n = 2;
  while (taken.has(id)) id = `${stem}${n++}`;
  return id;
}

/** Items in this layout whose widget emits `param` (or anything, without one). */
export function emitters(param: string | null): Placed[] {
  return itemsOf(lay()).filter((i) => {
    const m = meta(i.spec.widget);
    return !!m && (m.emits || []).length > 0 && (!param || (m.emits || []).includes(param));
  });
}

/** What a filters item shows, in words: "Filters: Region, Type". */
export function filtersLabel(spec: Item): string {
  const all = S.layout.filters || [];
  const ids = spec.filters;
  const shown = Array.isArray(ids) ? all.filter((f) => ids.includes(f.id)) : all;
  return `Filters: ${shown.map((f) => f.label || f.id).join(", ") || "none yet"}`;
}

export const itemTitle = (spec: Item): string =>
  (spec.kind === "filters" ? filtersLabel(spec) : meta(spec.widget)?.title || spec.widget || spec.id);

/** A drawer state's name where it is listed: its title or id, the default one marked once. */
export function stateLabel(st: DrawerState): string {
  const name = st.title || st.id;
  return st.when ? name : /^default$/i.test(name) ? "Default" : `${name} (default)`;
}

export const when = (at: string | undefined): string => (at || "").slice(0, 16).replace("T", " ");
