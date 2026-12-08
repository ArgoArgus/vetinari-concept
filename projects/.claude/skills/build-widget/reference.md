# Widget API reference (playground_helpers.widgets)

## @widget

```python
@widget(title, params={...}, description=None, name=None, cache=300, timeout=20, columns=2, requires=(),
        category=None, kind=None, tags=(), emits=())
```
- `category`: one of `CATEGORIES`: Outlets, Areas & markets (the gallery groups by it).
- `kind`: `picker` (people select something; other widgets follow it), `detail` (one thing, by id),
  `summary` (figures for a set or an area).
- `tags`: lowercase keywords (sources, `map`, `live`...). `emits`: the params its blocks' `emit=` produce;
  render warns when they differ. The gallery links pickers to the widgets that take what they emit.
- `name`: defaults to the function name with `_` → `-` (`outlet_profile` → `outlet-profile`).
- `description`: defaults to the docstring.
- `cache`: seconds a result is reused for the same parameters. `timeout`: render limit (≤ 60 s).
- `columns`: layout grid (1-3). `requires`: sources/stores it can't work without (gallery badge).
- `tenant=True`: customers' (tenants') pages may show it, scoped to each tenant (see "Tenants" below). Only
  accepted when every `UUID` param has `scope=`.

## Param

```python
Param(type, example=..., default=None, label=None, help="", choices=None, lookup=None, pattern=None, max_length=200,
      scope=None)
```
`scope`: `"location"` (a location id: `Param(UUID, scope="location")`), `"boundary"` (a boundaries_africa id:
in the tenant's countries and provinces), `"admin_1"` (a province) or
`"country"` (ISO code), for inputs that pick data a tenant may or may not see.
`tenant_lookup=True`: an unscoped param whose lookup keeps to `scope()` itself (e.g. the categories of the
tenant's location types); tenants get no values from other unscoped lookups. Prefer `lookup=` over hard-coded
`choices=` for anything that is data (provinces, categories, regions): it stays right as the data changes and
can follow the tenant.
Types: `int`, `float`, `str`, `bool`, `datetime.date`, `UUID` (`"uuid"`). A default makes it optional.
`lookup(q, limit)` returns (value, label) rows. Attribute in the page: `location_id` → `location-id`.
Reserved names: name, theme, key, embed_key, api, ref, params, loading, data_layout, anything starting with `_`.

## query

```python
query(target, sql, *, max_rows=10_000, stores=(), **values) -> pandas.DataFrame
```
| target | |
|---|---|
| a registered source (`"warehouse"`; Postgres or MySQL) | that database, read-only |
| `"curated"` | the sandbox's curated schema |
| `"duckdb"` | `s3://curated/...` files, plus `stores=["motion"]` and `store_path("motion", ...)` |

`%(name)s` placeholders in every target; lists work (`= any(%(ids)s)` in Postgres, `read_parquet(%(files)s)` in DuckDB).
DuckDB has `spatial` loaded (`ST_X(geometry)`), and quote `day` etc. as aliases (`as d`).
`available(name)` → whether a source/store is connected. Errors: `SourceUnavailable` (gallery shows
"not connected"), `WidgetDataTooLarge`, `ParamError`, `WidgetError`.

## Blocks (all take `title=`, `span=1|2|3|"full"`)

| Block | Arguments |
|---|---|
| `Kpi(data, value, label=None, caption=None, format=None)` | first row; `value`/`label`/`caption`/`format` may be lists; `Kpi(42, label="Answer")` for a plain value |
| `Chart(data, kind="bar", x=None, y=None, series=None, stack=False, horizontal=False, height=240, format=None, option=None)` | kinds: bar, line, area, scatter, pie; `series` pivots long data (one row per x and series) |
| `Table(data, columns=None, format=None, page_size=10)` | `columns`: list or `{col: label}`; `format`: `{col: fmt}` |
| `Map(data, lat=None, lon=None, geometry=None, label=None, color=None, popup=(), overlays=(), center=None, layers=(), height=320, zoom=None, fullscreen=True)` | lat/lon guessed from lat/lng/latitude...; `color` by category; `geometry` shapely/GeoJSON/WKB; a full-screen button unless `fullscreen=False` |
| `List(data, label, subtitle=None, value=None, badge=None, format=None, limit=50)` | also `Items` |
| `Tiles(server, source, kind="points"\|"heatmap"\|"hexagons"\|"line"\|"fill", filters=None, color=None, colors=None, weight=None, minzoom=None, label=None, popup=(), paint=None, filter=None)` | vector tiles from a registered tile server, in `Map(overlays=[...])`; the browser fetches them; clicks fire select with the feature's properties. `kind="hexagons"` with `weight="count"` on `locations_heatmap_tile` draws its H3 cells as hexagons coloured by count (a click shows it). See `widgets/outlet_map.py` |
| `Tiles("curated", dataset, filters=None, color=None, colors=None, label=None, popup=(), emit=None, minzoom=None, opacity=None)` | every row of a registered curated parquet as dots (no cap: tens or hundreds of thousands), tiles cut by the widget server. Register the dataset first (below). `filters`: `{column: value or [values]}` on its declared filters; `color`/`label`/`popup`/`emit` name its declared properties. No point is dropped or clustered at any zoom; below the dataset's `low_zoom` tiles carry only each point's colour, and a click fetches the rest of that point |
| `Carousel(data, src, caption=None, height=320, fit="cover"\|"contain")` | images one at a time (arrows, thumbnails, swipe); `src` = https URLs (others left out with a warning); spans full width; the layout lists `image_hosts` for the host page's CSP `img-src`. See `widgets/outlet_photos.py` |
| `Empty(message)` | nothing to show, and why; the render is marked empty, so host pages can hide the widget (`empty="hide"`) |
| `Text(markdown)` | paragraphs, **bold**, *italic*, `code`, "- " lists, https links |
| `Layout(blocks, columns=None)` | to override the grid |

Formats: `int`, `number`, `decimal:N`, `percent[:N]` (0.25 → 25%), `currency:ZAR`, `date`, `datetime`.
Caps: tables 1,000 rows, charts 5,000 points, maps 5,000 features, carousels 60 images, 1 MB per render.
More points than a map's 5,000: write them to a parquet in curated with a pipeline asset, register it, and
draw it with `Tiles("curated", ...)`:

```python
# widgets/datasets.py: one registration per curated parquet (reviewed like any change)
from playground_helpers.widgets import dataset

dataset("tz_poi_master", "tz_poi_master/tz_poi_master.parquet",      # path under s3://curated/
        id="poi_id", lat="lat", lon="lon",                          # unique id and position (WGS84) columns
        properties=["outlet_type", "channel", "location_confidence", "location_spread_m"],
        filters=["outlet_type", "channel"],                          # what a map may filter on
        low_zoom=10)          # below this zoom, tiles carry only the colour property (kept small)
        # tenant_scope={"countries": "<ISO2 column>", "location_types": "<type column>"} lets tenant
        # embeds show it, limited to their entitlements; without it, tenant embeds are refused.

# in the widget
Map(overlays=[Tiles("curated", "tz_poi_master", filters={"outlet_type": outlet_type}, color="outlet_type",
                    colors={"Bar": "#d62728"}, label="outlet_type", popup=["channel"],
                    emit={"poi_id": "poi_id"})], center=(35, -6), zoom=5)
```

`run()` loads `widgets/datasets.py` next to the widget file; `.png()` cuts the dataset's tiles in the kernel,
as the server would, and lists anything that failed in `.errors` (and the caption). The notebook preview
(the drawn widget under a cell) takes dataset tiles from the gallery: sign in at
https://widgets.playground.localhost once in that browser.

## Composition

Make each widget useful alone (its own parameters, a lookup for the id), then let it compose:

- `emit={param: column}` on `Table`, `List`, `Chart`, `Map`, `Carousel` (and `{param: property}` on `Tiles`): a click puts
  those values on `pg-widget:select` as `params`; a widget with `follow="#id"` takes the ones it accepts.
- `Map(draw="area")`: a draw tool; the shape is emitted as `area` = `"lon lat,lon lat,..."` (others cleared).
- `Tiles(..., drill="parent_id")`: clicking a boundary drills into its children, with a breadcrumb.

Examples: `widgets/area_select.py` (only emits), `widgets/product_breakdown.py` (follows `boundary_id`/`area`,
emits `category`, caps live queries and falls back to a curated table for big areas).

## Tenants

A tenant is a customer we show data to: an M360 subscription, or one defined in
`pipelines/pipelines/tenants/<id>.yaml`. The `entitlements` pipeline turns both into grants (countries,
provinces, location types, survey fields, datasets, widgets) in the sandbox schema `entitlements`. On a
tenant page (tenant embed + token):
- scoped params are checked; out of scope answers `not_found`, like an id that doesn't exist;
  a tenant with one country/province gets it filled in for empty `country`/`admin_1` params;
- `query()` returns survey fields (`location_features` columns) the tenant may not view as `None`;
- `query("tenant", sql, dataset="accounts")` reads `accounts` in the tenant's own schema (`tenant_<id>`), as
  the tenant's database role: Postgres refuses any other tenant's schema, whatever the SQL says.
  `%(tenant_id)s`, if the SQL uses it, is bound by the platform (never passed by the widget).
- `scope()` is the tenant's Scope inside a tenant render (`None` otherwise): `.country_code`,
  `.countries`, `.admin_1`, `.location_types`, `.viewable(col)`, `.datasets`, `.name`. Compute every
  aggregate (averages, "higher than N% of") within it;
- `Tiles(...)` go through the widget server's tile gateway (country/province forced);
  `Tiles("curated", ...)` only for datasets registered with `tenant_scope` (its columns forced to the
  tenant's countries, provinces, location types); others are refused for tenants;
- lookups are filtered to the tenant: make them filter by `scope()` in SQL too, so the first page of
  results is in scope (see `_within()` in `widgets/outlet_profile.py`);
- ids a render emits are checked again; a leak drops the render (`scope_violation`).
Examples: `widgets/outlet_indices.py` (peers within scope), `widgets/account_outlets.py` (tenant data).

## run (notebooks)

```python
run(path_or_function, params=None, *, lookups=False, quiet=False, tenant=None, **values) -> Result
run("~/projects/widgets/file.py::widget-name", ...)   # a file with several widgets
run(path, tenant="playground:demo-brewing", location_id=...)   # as a tenant would see it (list_tenants())
```
`Result.json` is exactly what the server returns; `.blocks`, `.warnings`, `.summary()`.
