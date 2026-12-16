/** What the widget API sends the page: a widget's render (its blocks) and a dashboard (its layout and filters).
 *  The shapes come from the Python side: playground_helpers.widgets._blocks (blocks) and
 *  playground_widgets_server.dashboards (dashboards); a field added there is added here. */

export type Params = Record<string, unknown>;

// --- a widget's render ---------------------------------------------------------------------------

interface BlockBase {
  title?: string | null;
  span?: number | "full";
}

export interface KpiItem {
  label?: string | null;
  value: unknown;
  format?: string | null;
  caption?: string | null;
  delta?: number | null;
  delta_format?: string | null;
  good?: "up" | "down";
  spark?: (number | null)[];
}
export interface KpiBlock extends BlockBase { type: "kpi"; items: KpiItem[] }

export interface TextBlock extends BlockBase { type: "text"; markdown: string; kind?: "text" | "finding" }

export interface EmptyBlock extends BlockBase { type: "empty"; message: string }

export interface ListItem {
  label: unknown;
  subtitle?: unknown;
  value?: unknown;
  badge?: unknown;
  tone?: string | null;
  color?: string | null;
  params?: Params | null;
}
export interface ListBlock extends BlockBase { type: "list"; items: ListItem[]; bar?: boolean; format?: string | null }

export interface TableColumn { key: string; label: string; format?: string | null; hidden?: boolean }
export interface TableBlock extends BlockBase {
  type: "table";
  columns: TableColumn[];
  rows: unknown[][];
  emit?: Record<string, string> | null;
  page_size?: number;
}

export interface CarouselItem { src: string; caption?: string | null; params?: Params | null }
export interface CarouselBlock extends BlockBase {
  type: "carousel";
  items: CarouselItem[];
  height?: number;
  fit?: "cover" | "contain";
}

/** Charts and maps are drawn by their own bundles (blocks/chart.ts, blocks/map.ts), which read the rest. */
export interface ChartBlock extends BlockBase { type: "chart"; height?: number; [field: string]: unknown }
export interface MapBlock extends BlockBase { type: "map"; height?: number; [field: string]: unknown }

export type Block = KpiBlock | TextBlock | EmptyBlock | ListBlock | TableBlock | CarouselBlock | ChartBlock | MapBlock;
export type BlockType = Block["type"];

export interface Render {
  widget?: string;
  title?: string | null;
  columns?: number;
  blocks: Block[];
  warnings?: string[];
  empty?: boolean;
  empty_message?: string | null;
  params?: Params;
  revision?: string;
  ref?: string;
  cached?: boolean;
  tile_hosts?: string[];
}

/** The API's error body (and the codes the page makes itself: network, bad_layout, no_name, ...). */
export interface ApiError {
  code?: string;
  message?: string;
  error_id?: string;
  source?: string;
  traceback?: string;
  retry_after?: number;
}

// --- what a block draws with ---------------------------------------------------------------------

/** What a block's lifecycle can hook: a map or chart resizes, follows the theme, and is cleaned up. */
export interface Instance {
  resize?(): void;
  theme?(dark: boolean): void;
  dispose?(): void;
}

export interface BlockCtx {
  dark(): boolean;
  palette(): string[];
  host: HTMLElement;
  fmt(value: unknown, format?: string | null): string;
  layout: Render;
  /** Headers for a request to this server's tile gateway (null for any other URL). */
  auth(url: string): Record<string, string> | null;
  add(inst: Instance): void;
  select(block: Block, row: unknown, index: number | null, params?: Params | null): void;
  /** Start a block's own bundle when it is drawn; a failure shows in the block. */
  lazy(box: HTMLElement, start: () => Promise<unknown>): void;
}

// --- a dashboard ---------------------------------------------------------------------------------

/** How an item's parameter gets its value: fixed, a filter's, or the latest selection in another item. */
export type Binding = { value: unknown } | { filter: string } | { from: string | string[]; param?: string };

export interface ItemSpec {
  id: string;
  kind?: "filters";
  widget?: string;
  filters?: string[];
  x?: number;
  y?: number;
  w?: number;
  h?: number | "fill" | "auto";
  z?: number;
  attrs?: Record<string, unknown>;
  params?: Record<string, Binding | null>;
}

export interface DrawerState {
  id: string;
  title?: string;
  when?: { from: string | string[]; param: string | string[] } | null;
  items?: ItemSpec[];
}

export interface DrawerSpec {
  width?: number;
  mode?: "push" | "overlay";
  open?: boolean;
  states: DrawerState[];
}

export interface DeviceLayout {
  canvas?: ItemSpec[];
  top?: { items?: ItemSpec[] };
  left?: DrawerSpec;
  right?: DrawerSpec;
  derived_from?: string;
}

export interface DashboardLayout {
  title?: string;
  description?: string;
  audience?: string;
  layouts: Record<string, DeviceLayout>;
}

export interface Filter {
  id: string;
  label?: string;
  dimension?: string | null;
  values?: string[];
  lookup?: { widget: string; param: string };
  /** param -> the filter that sets it (a Subcategory dropdown asks its lookup with the chosen Category). */
  depends?: Record<string, string>;
  /** Set by a selection in these items (a click on a chart narrows the page). */
  follow?: { from: string | string[]; param: string };
  labels?: Record<string, string>;
  default?: string | null;
}

export interface Dashboard {
  name: string;
  title?: string;
  version?: number;
  layout: DashboardLayout;
  filters?: Filter[];
  /** Widgets it uses that this viewer can't (gone, or internal on a tenant dashboard): left out. */
  unavailable?: string[];
  /** widget -> its required parameters: a widget waits, hidden, until it has them. */
  needs?: Record<string, string[]>;
}

export type Device = "desktop" | "tablet" | "phone";
