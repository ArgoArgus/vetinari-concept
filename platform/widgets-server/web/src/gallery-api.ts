/** What the gallery API (/gallery-api/v1, signed-in staff) answers, for the gallery pages and the dashboard
 *  builder. The shapes come from the Python side: a widget and its parameters from playground_helpers.widgets
 *  (_widget.py describe, _params.py describe), tenants from _scope.py list_tenants, embed keys from
 *  playground_widgets_server/embeds.py; a field added there is added here. */

/** A widget parameter. */
export interface ParamMeta {
  name: string;
  type: string;
  label: string;
  help: string | null;
  required: boolean;
  default: unknown;
  example: unknown;
  choices: unknown[] | null;
  /** value -> what a person reads */
  choice_labels?: Record<string, string>;
  has_lookup: boolean;
  /** the widget parameters its lookup's options depend on */
  lookup_params?: string[];
  /** its HTML attribute on <pg-widget> (snake_case as kebab-case) */
  attribute: string;
  /** the tenant grant dimension that scopes it */
  scope: string | null;
}

/** A widget, as /widgets lists it. */
export interface WidgetMeta {
  name: string;
  title: string;
  description: string | null;
  category: string | null;
  kind: string | null;
  tags: string[];
  /** the parameters its clicks emit */
  emits: string[];
  /** safe on a tenant's page */
  tenant: boolean;
  /** the tenant's own files it needs: tenants without them aren't offered it */
  tenant_files: string[];
  /** param -> the grant dimension scoping it */
  scoped: Record<string, string>;
  params: ParamMeta[];
  /** the sources or stores it can't work without */
  requires: string[];
  cache: number;
  timeout: number;
  columns: number;
  module: string;
}

/** One widget (/widgets/<name>): its list entry, the ref it was read at, and an example of its parameters. */
export interface WidgetDetail extends WidgetMeta {
  ref: string;
  revision: string;
  example: Record<string, unknown>;
}

/** What the server has connected, for the "requires" chips. */
export interface Available { sources?: string[]; stores?: string[]; tiles?: string[] }

/** /widgets: every widget at a ref, what didn't load, and how the gallery groups them. */
export interface WidgetList {
  ref: string;
  revision: string;
  widgets: WidgetMeta[];
  problems: { file: string; error: string; warning?: boolean }[];
  categories?: Record<string, string>;
  kinds?: Record<string, string>;
  examples: Record<string, Record<string, unknown>>;
  available: Available;
}

/** /refs: what a page can be read at besides main. */
export interface Refs {
  pulls: { ref: string; number: number; title: string; author: string }[];
  branches: { name: string }[];
}

/** A lookup's option. */
export interface LookupRow { value: string; label: unknown }

/** A tenant (/tenants); staff also get its state and how many values each dimension grants ("all" for every one). */
export interface Tenant {
  tenant: string;
  name: string;
  provider: string;
  current?: boolean;
  active?: boolean;
  starts?: string | null;
  ends?: string | null;
  external_id?: string | null;
  synced_at?: string | null;
  grants?: Record<string, number | "all">;
}

/** One tenant (/tenants/<id>): what it may see. */
export interface TenantDetail {
  tenant: string;
  name: string;
  starts?: string;
  ends?: string;
  grants: Record<string, string[] | "all">;
  columns: string[] | "all";
  hidden_columns?: number;
  datasets: string[];
  data_schema?: string;
  widgets: string[] | string;
  dashboards?: { name: string; title: string; version?: number | null; rules: string[] }[];
  widgets_usable: string[];
  widgets_internal: string[];
  /** its own files (the tenants bucket, tenants/tenant_<id>/) */
  files?: { name: string; size: number; modified: string }[];
  /** granted widgets it can't use for want of these files */
  widgets_missing_files?: Record<string, string[]>;
}

/** An embed key (/embeds): which origins may use it, for which widgets, tenants and dashboards. */
export interface Embed {
  name: string;
  key: string;
  origins: string[];
  widgets: string[];
  description: string | null;
  /** scoped to tenants (a tenant embed) or internal */
  tenant: boolean;
  tenants: string[];
  dashboards: string[];
}
