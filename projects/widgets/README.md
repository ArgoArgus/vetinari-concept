# Widgets

Each `.py` file here holds one or more widgets: Python functions decorated with
`@widget` that read data and return built-in blocks. What is on `main` is live
at https://widgets.playground.localhost (gallery, signed in) within ~20 seconds
of a merge, and any web app with an embed key shows it:

```html
<script type="module" src="https://widgets.playground.localhost/embed.js?key=<embed key>"></script>
<pg-widget name="outlet-profile" location-id="019e725e-6607-70c7-b94e-0199184c269b"></pg-widget>
```

Grouped by category; *kind* is the widget's role when widgets are composed
(picker: you select something and others follow it; detail: one thing by
id; summary: figures for a set or an area). *Tenants*: ✓ for widgets marked
`tenant=True`, which customers' pages may show, scoped to each tenant's
entitlements (see "Tenants" below).

| Category | Widget | Kind | Takes → emits | Reads | Tenants |
|---|---|---|---|---|---|
| Outlets | `outlet-map` | picker | → `location_id` | tile server `martin` (heatmap, then outlets) | ✓ |
| | `account-outlets` | picker | → `location_id` | `accounts` in the tenant's own schema | ✓ only |
| | `outlet-profile` | detail | `location_id` | `warehouse` (`location_features`) | ✓ |
| | `outlet-photos` | detail | `location_id` | `warehouse` (`location_features` photo URLs) | ✓ |
| | `outlet-foot-traffic` | detail | `location_id` | `warehouse` + store `motion` | ✓ |
| | `outlet-indices` | detail | `location_id` | `warehouse` (`location_indices`) | ✓ |
| | `radar` | picker | `country`, `outlet_type`, `warehouse`, `movement`, `day_part` → `poi_id`, `location_id` | curated parquets `<cc>_poi_master`, `warehouse_locations` (datasets.py); tile server `martin` (movement) | internal |
| Areas & markets | `area-select` | picker | → `boundary_id`, `area` | `martin` boundaries (drill-down) | ✓ |
| | `product-breakdown` | summary | `boundary_id` or `area` → `category` | `warehouse` (`location_products`) | ✓ |
| | `bread-outlets` | summary | `country`, `verified` | curated `bread_outlets` (from the warehouse) | internal |

Start a new one with Claude Code (the `build-widget` skill) or
`copier copy /opt/playground/templates/widget ~/projects`, and try it in a
notebook with `playground_helpers.widgets.run(...)` before opening a pull
request. Files starting with `_` are ignored; widgets can't import each other
(share code through `playground_helpers`). Docs: https://widgets.playground.localhost/docs

## Tenants

A tenant is a customer we show data to: an M360 subscription, or one we
define in `pipelines/pipelines/tenants/<id>.yaml`. The `entitlements`
pipeline turns both into grants (countries, provinces, location types, survey
fields, datasets, widgets). A page that shows a tenant its data uses a tenant
embed and a tenant token, and then:

- inputs marked `Param("uuid", scope="location")` (or `scope="boundary"`,
  `"admin_1"`, `"country"`) must be in the tenant's scope, or the widget answers
  "not found", as for an id that doesn't exist;
- `query()` returns survey fields the tenant may not view as empty;
- `query("tenant", ..., dataset="accounts")` reads data curated for that
  tenant only (the platform binds `%(tenant_id)s`);
- map tiles come through the widget server's tile gateway, which forces the
  tenant's country and provinces onto Martin's query;
- ids a render emits (clicks) are checked again; a render that would leak
  is dropped.

Mark a widget `@widget(tenant=True)` once every id it takes is scoped and any
aggregate it shows (averages, "higher than N% of …") is computed within
`scope()`. Test it as a tenant: `run(path, tenant="playground:demo-brewing")`
(`list_tenants()` lists them).
