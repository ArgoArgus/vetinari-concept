/** The builder's data: the dashboard layout as it edits it (the page's types, embed/types.ts, plus what only the
 *  editor sees), the widget catalogue, problems, rules and versions, as the gallery API sends them. */

import type {Binding, DrawerSpec, DrawerState, ItemSpec} from "../embed/types";

export type {Binding, DrawerSpec, DrawerState};

/** A canvas item: placed on the grid (x, y, w and h are always there). */
export type CanvasItem = ItemSpec & { x: number; y: number; w: number; h: number | "fill" | "auto" };
export type Item = ItemSpec;

export interface EditorDeviceLayout {
  canvas?: CanvasItem[];
  top?: { items?: Item[] };
  left?: DrawerSpec;
  right?: DrawerSpec;
  derived_from?: string;
}

/** A filter as the layout stores it (embed gets it with its options worked out). */
export interface EditorFilter {
  id: string;
  label?: string;
  dimension?: string;
  /** Its options from a widget parameter's choices or lookup (else automatic: what is bound to it). */
  options?: { widget: string; param: string };
  follow?: { from: string | string[]; param: string };
}

export interface EditorLayout {
  title?: string;
  description?: string;
  audience?: "tenant" | "internal";
  filters?: EditorFilter[];
  layouts: Record<string, EditorDeviceLayout>;
}

export interface ParamMeta {
  name: string;
  label?: string;
  type?: string;
  required?: boolean;
  default?: unknown;
  example?: unknown;
  choices?: unknown[] | null;
  has_lookup?: boolean;
}

/** A widget as the gallery API lists it. */
export interface WidgetMeta {
  name: string;
  title: string;
  description?: string;
  category?: string;
  kind?: string;
  tags?: string[];
  emits?: string[];
  tenant?: boolean;
  params?: ParamMeta[];
}

export interface Problem { level: "error" | "warning"; where?: string; message: string }

export interface Rule {
  tenants?: string[];
  provider?: string;
  grants?: { dimension: string; value: string; exactly?: boolean }[];
}
export interface Assignment { id: number; rule: Rule; describe?: string }

export interface VersionInfo { version: number; status: "draft" | "published" | "discarded"; by?: string; at?: string; note?: string }

/** What is selected: an item, a drawer, the top bar, or the History panel (null: the dashboard's settings). */
export type Sel = { kind: "item"; id: string } | { kind: "drawer"; side: "left" | "right" } | { kind: "top" } | { kind: "history" };

export interface Tenant { tenant: string; name: string; current?: boolean }
export interface Embed { name: string; dashboards?: string[] }

/** The palette's search and chips (kept while the editor redraws). */
export interface PaletteState { q: string; connects: boolean; unused: boolean; kind: string; internal: boolean; open: Set<string> }

export type Device = "desktop" | "tablet" | "phone";
