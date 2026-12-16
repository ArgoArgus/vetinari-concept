# Widget API reference (playground_helpers.widgets)

## @widget

```python
@widget(title, params={...}, description=None, name=None, cache=300, timeout=20, columns=2, requires=(),
        category=None, kind=None, tags=(), emits=())
```
- `category`: the team's own words for what it is about (the gallery groups by it); reuse an existing one.
- `kind`: `picker` (people select something; other widgets follow it), `detail` (one thing, by id),
  `summary` (figures for a set or an area).
- `tags`: lowercase keywords (sources, `map`, `live`...). `emits`: the params its blocks' `emit=` produce;
  render warns when they differ. The gallery links pickers to the widgets that take what they emit.
- `name`: defaults to the function name with `_` → `-` (`station_card` → `station-card`).
- `description`: defaults to the docstring.
- `cache`: seconds a result is reused for the same parameters. `timeout`: render limit (≤ 60 s).
- `columns`: layout grid (1-3). `requires`: sources/stores it can't work without (gallery badge).
- `tenant=True`: customers' (tenants') pages may show it, scoped to each tenant (see "Tenants" below). Only
  accepted when every id param (type `UUID`, or named `id` or `*_id`) has `scope=`.

## Param

```python
Param(type, example=..., default=None, label=None, help="", choices=None, lookup=None, pattern=None, max_length=200,
      scope=None)
```
`scope`: the name of a scope kind declared in `widgets/scopes.py` (`Param(str, scope="station")`), for
inputs that pick data a tenant may or may not see (see "Tenants" below).
`tenant_lookup=True`: an unscoped param whose lookup keeps to `scope()` itself (e.g. categories within the
tenant's grants); tenants get no values from other unscoped lookups. Prefer `lookup=` over hard-coded
`choices=` for anything that is data (regions, categories): it stays right as the data changes and can
follow the tenant.
Types: `int`, `float`, `str`, `bool`, `datetime.date`, `UUID` (`"uuid"`). A default makes it optional.
`lookup(q, limit)` returns (value, label) rows. A lookup may also take the widget's other parameters by name
(`def pick_sub(q, limit, category=None)`): they arrive converted (None when unset), and a dashboard's dropdown
on it follows the filter bound to them (a Subcategory that lists the chosen Category's lines).
Attribute in the page: `station_id` → `station-id`.
Reserved names: name, theme, key, embed_key, api, ref, params, loading, data_layout, anything starting with `_`.

## query

```python
query(target, sql, *, max_rows=10_000, stores=(), **values) -> pandas.DataFrame
```
| target | |
|---|---|
| a registered source (`"<source>"`; Postgres or MySQL) | that database, read-only |
| `"curated"` | the sandbox's curated schema |
| `"duckdb"` | `s3://curated/...` files, plus `stores=["<store>"]` and `store_path("<store>", ...)` |

`%(name)s` placeholders in every target; lists work (`= any(%(ids)s)` in Postgres, `read_parquet(%(files)s)` in DuckDB).
DuckDB has `spatial` loaded (`ST_X(geometry)`), and quote `day` etc. as aliases (`as d`).
`available(name)` → whether a source/store is connected. Errors: `SourceUnavailable` (gallery shows
"not connected"), `WidgetDataTooLarge`, `ParamError`, `WidgetError`.

## Blocks (all take `title=`, `span=1|2|3|"full"`)

| Block | Arguments |
|---|---|
| `Kpi(data, value, label=None, caption=None, format=None, delta=None, delta_format="percent:1", good="up", spark=None)` | first row; `value`/`label`/`caption`/`format` may be lists; `Kpi(42, label="Answer")` for a plain value. `delta`: columns of a change (0.12 = +12%) shown as a coloured arrow; `good="down"` where a rise is bad (costs, stock-outs); `spark`: columns holding a list of numbers, drawn as a sparkline. `None` in a list leaves that item without |
| `Chart(data, kind="bar", x=None, y=None, series=None, stack=False, horizontal=False, height=240, format=None, option=None, colors=None, labels=None)` | kinds: bar, line, area, scatter, pie, funnel, radar (`x` the axes, `y` the series); `series` pivots long data (one row per x and series). `colors={name: "#hex"}` fixes a series', slice's or node's colour (one category, one colour, in every chart). `labels={column: label column}` shows names while clicks select ids. A scatter takes `size=` (bubbles) and `label=` (named in its tooltip); a chart without `series` may emit any column of its data |
| `Chart(data, kind="treemap"\|"sunburst", path=[cols], value=)` | a hierarchy: `path` top level first; a click selects the node and its parents (`emit={"category": "category", "subcategory": "subcategory"}`) |
| `Chart(links, kind="sankey"\|"graph", source=, target=, value=, nodes=None, node=None, size=None, group=None)` | flows (sankey) or a force-laid network (graph, draggable): one row per link. `nodes`: a frame of one row per node (`node` its name, `size`, `group` its colour, any other columns); a click on a node emits its row's non-empty columns (a region node emits `region`, not `category`) |
| `Chart(cells, kind="heatmap", x=, y=, value=, colors={"low", "mid", "high"})` | one row per cell; a diverging scale with `mid`; a click selects the cell's x and y |
| `Chart(row, kind="gauge", value=, max=100)` | one figure against a maximum |
| `Table(data, columns=None, format=None, page_size=10)` | `columns`: list or `{col: label}`; `format`: `{col: fmt}` |
| `Map(data, lat=None, lon=None, geometry=None, label=None, color=None, colors=None, size=None, shade=None, shade_colors=None, format=None, legend=True, popup=(), overlays=(), center=None, layers=(), height=320, zoom=None, fullscreen=True)` | lat/lon guessed from lat/lng/latitude...; `color` by category (`colors={value: "#hex"}` fixes them); `size` draws bubbles by a number (by area); `shade` colours points and shapes light to dark by a number (`shade_colors=[low, high]`); a legend says what they mean; `geometry` shapely/GeoJSON/WKB; a full-screen button unless `fullscreen=False` |
| `List(data, label, subtitle=None, value=None, badge=None, format=None, limit=50, bar=False, color=None, tone=None)` | also `Items`. `bar=True`: a bar per item, its value against the largest (ranked bars); `color`: a column of `#hex` per item; `tone`: a column of "good"/"bad" colouring the badge (e.g. "+12%") |
| `Tiles(server, source, kind="points"\|"heatmap"\|"hexagons"\|"line"\|"fill", filters=None, color=None, colors=None, weight=None, minzoom=None, label=None, popup=(), paint=None, filter=None)` | vector tiles from a registered tile server, in `Map(overlays=[...])`; the browser fetches them; clicks fire select with the feature's properties. `kind="hexagons"` with `weight="count"` on a heatmap source (points with `h3_index` and `count`) draws its H3 cells as hexagons coloured by count (a click shows it) |
| `Tiles("curated", dataset, filters=None, color=None, colors=None, label=None, popup=(), emit=None, minzoom=None, opacity=None)` | every row of a registered curated parquet as dots (no cap: tens or hundreds of thousands), tiles cut by the widget server. Register the dataset first (below). `filters`: `{column: value or [values]}` on its declared filters; `color`/`label`/`popup`/`emit` name its declared properties. No point is dropped or clustered at any zoom; below the dataset's `low_zoom` tiles carry only each point's colour, and a click fetches the rest of that point |
| `Carousel(data, src, caption=None, height=320, fit="cover"\|"contain")` | images one at a time (arrows, thumbnails, swipe); `src` = https URLs (others left out with a warning); spans full width; the layout lists `image_hosts` for the host page's CSP `img-src` |
| `Empty(message)` | nothing to show, and why; the render is marked empty, so host pages can hide the widget (`empty="hide"`) |
| `Text(markdown)` | paragraphs, **bold**, *italic*, `code`, "- " lists, https links |
| `Layout(blocks, columns=None)` | to override the grid |

Formats: `int`, `number`, `decimal:N`, `percent[:N]` (0.25 → 25%), `currency:EUR` (any ISO code; `currency` alone: a plain number), `compact` (1.2K, 3.4M), `currency:ZAR:compact`, `date`, `datetime`.
Caps: tables 1,000 rows, charts 5,000 points, maps 5,000 features, carousels 60 images, 1 MB per render.
More points than a map's 5,000: write them to a parquet in curated with a pipeline asset, register it, and
draw it with `Tiles("curated", ...)`:

```python
# widgets/datasets.py: one registration per curated parquet (reviewed like any change)
from playground_helpers.widgets import dataset

stations = dataset("stations", "stations/stations.parquet",   # path under s3://curated/
                   id="station_id", lat="lat", lon="lon",       # unique id and position (WGS84) columns
                   properties=["name", "kind", "region"],
                   filters=["kind", "region"],                  # what a map may filter on
                   low_zoom=10)   # below this zoom, tiles carry only the colour property (kept small)
                   # tenant_scope={"region": "region"} lets tenant embeds show it, each limited to its grants
                   # of the dimension (here region, matched against the column region); without it,
                   # tenant embeds are refused.

# in the widget
Map(overlays=[Tiles("curated", "stations", filters={"kind": kind}, color="kind",
                    colors={"depot": "#d62728"}, label="name", popup=["region"],
                    emit={"station_id": "station_id"})], center=(28.0, -26.2), zoom=9)
```

`run()` loads `widgets/datasets.py` next to the widget file; `.png()` cuts the dataset's tiles in the kernel,
as the server would, and lists anything that failed in `.errors` (and the caption). The notebook preview
(the drawn widget under a cell) takes dataset tiles from the gallery: sign in at
https://widgets.<domain> once in that browser.

## Composition

Make each widget useful alone (its own parameters, a lookup for the id), then let it compose:

- `emit={param: column}` on `Table`, `List`, `Chart`, `Map`, `Carousel` (and `{param: property}` on `Tiles`): a click puts
  those values on `pg-widget:select` as `params`; a widget with `follow="#id"` takes the ones it accepts.
- `Map(draw="area")`: a draw tool; the shape is emitted as `area` = `"lon lat,lon lat,..."` (others cleared).
- `Tiles(..., drill="parent_id")`: clicking an area drills into its children (features carrying their parent's id), with a breadcrumb.

A typical pair: a picker that only emits (`region`), and a breakdown that follows it and emits
`station_id`; cap live queries and fall back to a curated table for big selections.

## Widgets in dashboards (and with follow=)

Dashboards (built in the gallery) and `follow=` wire widgets together by parameter **names**: a click emits
`{name: value}`, the widgets that take that name follow it, and a dashboard filter sets the parameters bound to
it. A widget works in them when it keeps these rules:

1. **One name, one meaning.** The same thing has the same parameter name, type and scope kind in every widget
   (`station_id`, `UUID`, `scope="station"` everywhere; not `id`, `station`, `stationId`). Before naming a
   parameter, look at what the existing widgets take and emit (the gallery's widget pages: Takes, Emits,
   Drives, Follows). Emit exactly the names other widgets take: `emit={"station_id": "station_id"}`.
2. **Each kind does its job.** A `picker` emits what people select (`emits=[...]` and `emit=` on the block
   they click). A `detail` takes one id (required, `scope=` for tenants, a `lookup` so it works on its own).
   A `summary` takes the filters of what it summarises (`region`, `kind`...), so a dashboard filter narrows it
   along with the map next to it.
3. **Filters are optional, and shared.** A filter-like parameter has a default (`None`: everything), the same
   name, type and `choices` (or `lookup`) as in the other widgets over the same data, and stays within
   `scope()` for a tenant. If a picker narrows by region and type, every widget over the same data takes
   `region` and the type too.
4. **Only ids are required.** A dashboard holds a widget back until its required parameters are given (a card
   waits for a pick); everything else has a default.
5. **Fit a drawer.** Readable at 380 px wide (blocks stack to one column under 520 px): no fixed heights over
   ~460 px except maps (dashboards stretch those with `fill`), and the title isn't repeated in a `Text` (the
   header shows it; dashboards often hide the header).
6. **Empty says what to do.** `Empty("Select a ward or draw an area on the map.")`, not a blank or an error.

The gallery checks how a revision's widgets connect and lists what breaks under "To tidy" (and `check()` for
the widget it checks): a name emitted that no widget takes (with the likely intended one), an id that nothing
emits and has no lookup, a name with different types or scope kinds in different widgets, a picker that emits
nothing, a detail without an id. The dashboard builder warns about the wiring a layout leaves out: a widget
that takes what another emits but doesn't follow it, one that takes what a filter sets on the others but isn't
bound to it, a drawer state none of whose widgets uses the selection that opens it.

## Tenants

A tenant is a customer we show data to. What each may see is data the team keeps in the sandbox schema
`entitlements` (written by a pipeline asset; see `widgets/README.md`): `tenants`, `grants` (tenant,
dimension, value; `*` = every value) and `governed_columns`. Dimensions are the team's own names
(`region`...); `widget`, `dataset` and `column` are the platform's. What a dimension means for widgets is
declared in `widgets/scopes.py`:

```python
from playground_helpers.widgets import query, scope_kind, tile_scope

region = scope_kind("region")                       # direct: the value is checked against grants of region
station = scope_kind("station", params=["station_id"], resolve=lambda ids: query(
    "transit", "select station_id, region from public.stations where station_id = any(%(ids)s)", ids=ids))
                                                    # resolved: id, then one column per dimension
sites = tile_scope("tiles", "sites", params=["kind"], force={"region": "region"}, check={"kind": "site_kind"})
```

On a tenant page (tenant embed + token):
- scoped params are checked; out of scope (or unknown to the resolver) answers `not_found`, like an id
  that doesn't exist; a tenant with exactly one value of a direct kind's dimension gets it filled in for
  an empty param;
- `query()` returns governed columns the tenant isn't granted (`column` grants) as `None`;
- `query("tenant", sql, dataset="accounts")` reads `accounts` in the tenant's own schema (`tenant_<id>`), as
  the tenant's database role: Postgres refuses any other tenant's schema, whatever the SQL says.
  `%(tenant_id)s`, if the SQL uses it, is bound by the platform (never passed by the widget).
- `scope()` is the tenant's Scope inside a tenant render (`None` otherwise): `.tenant`, `.name`,
  `.values(dim)` (`("*",)` = all), `.allows(dim, value)`, `.only(dim)`, `.viewable(col)`, `.datasets`.
  Compute every aggregate (averages, "higher than N% of") within it;
- `Tiles(server, source)` go through the widget server's tile gateway, by the source's `tile_scope`
  (`force`: set from the grants; `check`: must be granted; others refused); sources without one are refused;
  `Tiles("curated", ...)` only for datasets registered with `tenant_scope`;
- lookups are filtered to the tenant: filter them by `scope()` in SQL too, so the first page of results is
  in scope;
- ids a render emits (params a kind carries) are checked again; a leak drops the render (`scope_violation`).

## run (notebooks)

```python
run(path_or_function, params=None, *, lookups=False, quiet=False, tenant=None, **values) -> Result
run("~/projects/widgets/file.py::widget-name", ...)   # a file with several widgets
run(path, tenant="<tenant id>", station_id=...)   # as a tenant would see it (list_tenants())
```
`Result.json` is exactly what the server returns; `.blocks`, `.warnings`, `.summary()`.
