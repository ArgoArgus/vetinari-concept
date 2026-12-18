/** What the widget API sends the page: a widget's render (its blocks) and a dashboard (its layout and filters).
 *  The shapes come from the Python side: playground_helpers.widgets._blocks (blocks) and
 *  playground_widgets_server.dashboards (dashboards); a field added there is added here. */

export type Params = Record<string, unknown>;

// --- a widget's render ---------------------------------------------------------------------------

interface BlockBase {
  title?: string | null;
  span?: number | "full";
  /** {param: column}: what a click on a row (a bar, a point, a feature) emits */
  emit?: Record<string, string> | null;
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
  page_size?: number;
}

export interface CarouselItem { src: string; caption?: string | null; params?: Params | null }
export interface CarouselBlock extends BlockBase {
  type: "carousel";
  items: CarouselItem[];
  height?: number;
  fit?: "cover" | "contain";
}

/** A block's rows as the API sends them: column names, and rows in that order. */
export interface DataTable { columns: string[]; rows: unknown[][] }

export type ChartKind = "bar" | "line" | "area" | "scatter" | "pie" | "treemap" | "sunburst" | "sankey" | "graph" | "heatmap"
  | "radar" | "gauge" | "funnel";

/** A chart (Chart in _blocks.py; drawn by blocks/chart.ts). Every kind sends the fields up to `labels`; the
 *  others come with the kinds that read them. */
export interface ChartBlock extends BlockBase {
  type: "chart";
  kind: ChartKind;
  height: number;
  data: DataTable;
  format: string | null;
  /** x against y (empty for the shaped kinds below); with `series`, y is the series' names */
  x: string | null;
  y: string[];
  series: string | null;
  stack: boolean;
  horizontal: boolean;
  /** raw ECharts option merged over the generated one */
  option: unknown;
  /** name -> colour (a heatmap: low / mid / high) */
  colors: Record<string, string> | null;
  /** column -> the column holding its display text */
  labels: Record<string, string> | null;
  /** series shown by their label: label -> the value a click emits */
  series_keys?: Record<string, string>;
  /** x against y without series: a bubble size and a point label */
  size?: string | null;
  label?: string | null;
  /** treemap, sunburst: the levels, top first; their value (also gauge's) */
  path?: string[];
  value?: string;
  /** sankey, graph: one row per link; nodes, one row each, by `node` (size and group colour them) */
  source?: string;
  target?: string;
  nodes?: DataTable;
  node?: string;
  group?: string | null;
  /** heatmap: the columns of each cell */
  cells?: { x: string; y: string; value: string };
  /** gauge: its top */
  max?: number;
}

// GeoJSON, as much of it as the maps read.
export type Position = number[];
export type Coords = Position | Coords[];
export interface Geometry { type: string; coordinates: Coords }
export interface Feature { type: "Feature"; id?: string | number; properties: Record<string, unknown>; geometry: Geometry | null }
export interface FeatureCollection { type: "FeatureCollection"; features: Feature[] }
/** [[west, south], [east, north]] */
export type Bounds = [[number, number], [number, number]];

/** A vector tile overlay on a map (Tiles(...) in _blocks.py, or a dataset's points). */
export interface Overlay {
  kind: string | null;
  tiles: string[];
  layer: string;
  server: string | null;
  private?: boolean;
  name?: string | null;
  source?: string | null;
  fields?: string[] | null;
  filters?: Record<string, unknown>;
  color?: string | null;
  colors?: Record<string, string> | null;
  weight?: string | null;
  minzoom?: number | null;
  maxzoom?: number | null;
  label?: string | null;
  popup?: string[] | null;
  opacity?: number | null;
  /** MapLibre paint and filter, as plain JSON */
  paint?: Record<string, unknown> | null;
  filter?: unknown;
  emit?: Record<string, string> | null;
  /** the boundary level a click drills into */
  drill?: string | null;
  /** a dataset's points: which dataset, its id property, and whether it thins out at low zoom */
  dataset?: string;
  id_field?: string | null;
  low_zoom?: unknown;
}

/** A map (Map in _blocks.py; drawn by blocks/map.ts). */
export interface MapBlock extends BlockBase {
  type: "map";
  height: number;
  points: FeatureCollection;
  shapes: FeatureCollection;
  overlays: Overlay[];
  /** raw MapLibre layers added on top */
  layers: Record<string, unknown>[];
  basemap: { light?: { tiles?: string[]; attribution?: string }; dark?: { tiles?: string[]; attribution?: string } } | null;
  name: string | null;
  format: string | null;
  legend: boolean;
  /** coloured by a column (colors: value -> colour) rather than shaded */
  colored: boolean;
  colors: Record<string, string> | null;
  shade_by: string | null;
  shade_colors: string[] | null;
  shade_range?: [number, number] | null;
  size_by: string | null;
  size_range?: [number, number] | null;
  bounds: Bounds | null;
  focus: Bounds | null;
  center: [number, number] | null;
  zoom: number | null;
  fullscreen: boolean;
  /** a drawn area: the parameter it sets */
  draw: string | null;
}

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
  /** Its canvases as images, for a PNG of the widget (a WebGL canvas reads back blank outside its own frame). */
  snapshot?(): Promise<[HTMLCanvasElement, string][]>;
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

/** What a dashboard lets its viewers export (set in the builder's Export section). */
export interface ExportSettings {
  pdf?: boolean;
  orientation?: "landscape" | "portrait";
  /** Item ids left out unless the viewer ticks them. */
  leave_out?: string[];
}

export interface DashboardLayout {
  title?: string;
  description?: string;
  audience?: string;
  export?: ExportSettings;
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
