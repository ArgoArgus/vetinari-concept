# The demo set: plan

Fake data to demo the playground with, kept apart from real data and real
sources. Agreed on 15 December 2026; `OUTSTANDING.md` (section 2) tracks it.

## Principles

- **Nothing demo lives in a real place.** Its own database server, bucket,
  sandbox schema, tenant ids, embeds, tile server and file names; one command
  removes all of it.
- **It enters through the same doors as real data.** The demo database is a
  source (`add-source`), the bucket a store (`add-store`), the tenants rows in
  `entitlements`, the widgets and pipeline commits in Gitea. The demo shows
  the real product, not a special case.
- **No cluster restart.** A new optional chart plus normal Helm upgrades and
  setup jobs. Never `deploy/local/cluster.yaml`, the k3d node, the existing
  Postgres clusters' specs, or `task up`/`reset`/`down`.
- **Opt-in.** Off unless asked for: `tilt up -- --demo` (or `task demo`)
  locally; a Helmsman app, disabled by default, on the dev cluster.

## Step 0: platform enablers (done)

1. Widgets: the server's discovery already finds `scope_kind`, `tile_scope`
   and `dataset` in any widget file; a single file's `run()` now also loads
   the `scopes_*.py` and `datasets_*.py` next to it. The demo ships
   `demo/scopes.py` and never edits the team's files.
2. `playgroundctl publish-projects [--from DIR] [--update]` (`--update`
   replaces files that differ on main) and `unpublish-projects --from DIR`.
   The demo's files live in `projects/` like everything else in the projects
   repository (`DEMO_FILES` in `playgroundctl/demo.py` lists them):
   `projects/` is the source, Gitea's main a copy of it.
3. The name `demo` is reserved (`RESERVED`, `playgroundctl/cli.py`).
4. Mapbox: Tilt already passes `MAPBOX_TOKEN` / `MAPBOX_TOKEN_FILE` to
   `deploy/mapbox-token.sh`; `task mapbox-token` puts the token in OpenBao
   without restarting Tilt.

## Step 1: the chart `vetinari-demo`

Installed after `vetinari-widgets`.

| Piece | What |
| ----- | ---- |
| `demo-db` | its own CNPG cluster on the PostGIS image, database `demo`, a read-only login `demo_reader`; registered as the source `demo` (`add-source --host demo-db-rw.vetinari.svc`) |
| bucket `demo` | in SeaweedFS, with its own identities (the seeder writes, `demo-reader` reads and lists); registered as the store `demo` |
| schema `demo` | in the sandbox, owned by `pipelines`, readable like `curated`: the pipeline's output. Made by the demo's job, not the core bootstrap, so removal is complete |
| seed job | a Helm hook, idempotent, keyed by a data version: generates the fake data deterministically (fixed random seed), writes it, registers the source, store, tenants and embeds, publishes the demo's files to Gitea, and launches the first pipeline run once CI has built the image |
| Martin (`demo.martin.enabled`, default off) | Martin on `demo-db`, its route `tiles-demo.<domain>` (the wildcard certificate covers it), a NetworkPolicy letting the widget server's tile gateway reach it, and `add-tiles demo-tiles` |

About 300 MiB more for `demo-db` and the job, about 50 MiB for Martin.

## Step 2: the data (Centurion, South Africa)

Locations spread over Centurion (roughly 25.78–25.95 °S, 28.08–28.26 °E),
in five regions (north, south, east, west, central) and four location types
(shop, kiosk, depot, station).

| Data | Where | Shape |
| ---- | ----- | ----- |
| `locations` | `demo-db` | about 500: `location_id` (uuid), name, `location_type`, `region`, lat, lon, `geom` (PostGIS) |
| `location_features` | `demo-db` | one per location: size, opening hours, parking, staff count, survey date, `owner_contact` (a governed column) |
| `location_measurement` (raw) | `demo-db` | monthly indices per location: `sophistication_index`, `size_index` (0–10), `(location_id, period_start, metric, value)` |
| `movement` | `s3://demo/movement/day=YYYY-MM-DD/*.parquet` | device pings `(device_id, ts, lat, lon)` from synthetic trajectories that pass and dwell near locations; 90 days ending on the seed date; a scale setting (default a few million rows) |
| `location_measurement` | sandbox, schema `demo`, written by the pipeline | `(location_id, period_start, metric, value, origin)`: the raw indices copied across (`origin = 'survey'`) plus visit metrics from movement (`visits`, `unique_visitors`, `avg_dwell_minutes`; `origin = 'movement'`) |

What the locations sell (added 16 Dec; the seed's product stage, made when missing without touching the
rest, so movement isn't made again):

| Data | Where | Shape |
| ---- | ----- | ----- |
| `product_categories` | `demo-db` | 7 categories, 30 lines (subcategories): labels, a colour per category, a unit price |
| `location_products` | `demo-db` | the lines each location sells (by type: kiosks airtime and snacks, stations fuel, depots building), its price against the market (100), lines added or dropped during the window |
| `product_sales` | `demo-db` | 24 complete months per location and line: revenue (rand), units, stock-out days. Southern-hemisphere seasons (cold drinks and ice cream in summer, paraffin in winter), a festive December and a lean January, load-shedding spells, a fuel price rise nine months ago, rising lines (energy drinks, money transfers) and falling ones |
| `product_affinity` | `demo-db` | lines bought together, per region and location type: baskets and lift |

## Step 3: the pipeline

One asset, `demo_location_measurement` (group `demo`), partitioned by day.
For each day it reads that day's movement Parquet from the `demo` store,
assigns pings to the location within a radius (DuckDB spatial, already in the
pipeline image), sessionises them into visits and replaces that day's
`movement` rows in `demo.location_measurement`; it also copies the raw
indices from the `demo` source. The seed job backfills it once; a demo
schedule, off by default, can refresh it. The template's conventions apply:
`target_schema("demo")`, row-count metadata.

## Step 4: widgets

All named `demo-*`; tenant-safe unless noted.

1. `demo-location-map` (picker): in-scope locations by type; Martin tiles
   when registered, plain points otherwise; emits `location_id`.
2. `demo-location-card` (detail): a location's features and latest indices;
   `owner_contact` masked for tenants without the grant.
3. `demo-visits-trend` (detail): `location_measurement` over time for a
   location or region.
4. `demo-region-summary` (summary): KPIs (locations, visits over the last 7
   days against the 7 before, average sophistication).
5. `demo-locations-admin` (internal, not tenant-safe): every location with its
   contact, to show what tenants don't see.

What they sell (`widgets/demo/products/`, 16 Dec), all tenant-safe, over the product tables, made for the
dashboard Category Pulse (`demo/dashboards/demo-category-pulse.json`): a pulse (six KPIs with year-on-year
deltas and two years' sparklines), the category mix (treemap or sunburst), the trend (stacked by category or
line; this year against last for one line), seasonality (a heatmap of each line's calendar months), the flow
from regions through types to categories (sankey), what is bought together (a force-laid network), a range
map (revenue bubbles, growth shading, or the gaps: locations that don't sell what most of their peers do,
sized by what they could take), top movers, price against takings (a bubble scatter with the market line),
a leaderboard, insights in words, and one location's range against its peers (gauge, radar, gaps).

The market on the map (`widgets/demo/market/`, 16 Dec), for the dashboard Market Map
(`demo/dashboards/demo-market-map.json`): the map first, the products as a way to slice it. Last week's
movement as heat under your locations (sized by what they take a month); choose a category or a line and the
map shows who sells it, who doesn't, and the busy ~400 m places (movement) with none of yours selling it
within ~600 m. The sidebar: what your locations sell (click a category to choose it), or for a choice, how
many sell it, the wards that are busy but have nowhere to buy it, and where it sells best; a ward or a drawn
area: its movement, pings per location serving it, what sells there against Centurion, and its locations.

`demo/scopes.py`: the kind `demo_location` (resolves to `region` and
`location_type`) and a `tile_scope` for Martin's region- and type-filtered
source.

## Step 5: tenants and embeds

| Tenant | Scope |
| ------ | ----- |
| `demo:harbor-foods` | regions north and central; types shop and kiosk; widgets map, card, trend, and `demo-visit-targets` on its own `targets.csv`; no `owner_contact` |
| `demo:summit-logistics` | every region; types depot and station; every tenant-safe widget; `owner_contact`; the dataset `visits_export` in its `tenant_` schema; its own `fleet.csv` |

Each also has its own file in its folder of the `tenants` bucket
(docs/tenant-storage-plan.md), written by the seed job as staff would upload it:
Summit's `fleet.csv` (vehicles and drivers per depot and station), Harbor Foods'
`targets.csv` (a weekly visit target per shop and kiosk). The widgets
`demo-fleet-coverage` and `demo-visit-targets` join them with our visits, and the
dashboards Fleet and Targets (each assigned to its one tenant) put them on the
M360 page as that tenant's own tab.

Both have `provider = 'demo'`. Embeds: `demo-internal` (unscoped, the demo
widgets) and `demo-tenants` (a tenant embed for `demo:*`, a fixed DEMO-ONLY
`--key`). The gallery's preview as a tenant (`?_tenant=`) shows the two
scopes side by side.

## Step 6: removal and checks

- `task demo:remove` (lists what goes, asks first): the demo's files in Gitea,
  the embeds, tenants and tenant schemas, the source and store, the schema
  `demo`, the bucket, and the chart (`demo-db`, Martin).
- A `demo` layer in `task check`: the data is there, the pipeline's output is
  there, each tenant sees exactly its scope, `owner_contact` is masked for
  Harbor Foods, and (with Martin) tiles come through the gateway for a tenant.

## Order

Step 0, then the chart and data, the pipeline, widgets and scopes, tenants
and embeds, Martin, the check layer, and the docs (DEMO.md, README,
OUTSTANDING). Each lands on the running cluster as it is done.

Mapbox: set a `pk.` token (`MAPBOX_TOKEN` or `MAPBOX_TOKEN_FILE` in
`.envrc.local`) and run `task mapbox-token`; the maps switch from CARTO to
Mapbox.
