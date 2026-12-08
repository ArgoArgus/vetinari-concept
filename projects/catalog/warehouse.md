Outlets (shops, bars, salons...) surveyed in the field, across Africa.
Read-only Postgres with PostGIS; the useful schema is `warehouse`.

- `warehouse.locations`: one row per outlet. `id` (uuid) is the location id
  every widget takes (`location_id`). Keep `enabled` rows only.
  `start_latitude`/`start_longitude` are its position (`geom` is the same
  point); `h3_l8`, `h3_l10` its H3 cells (resolution 8 and 10), which join to
  the motion store's `h3_index`.
- `warehouse.location_geometry` (`location_id` = `locations.id`): where it is.
  Country = `split_part(iso3166_2, '-', 1)` (ZA, BW...; there is no country
  column), province = `admin_1`, district = `admin_2`, `formatted_address`.
- `warehouse.location_segmentation` (`id` = `locations.location_segmentation_id`):
  `location_type` (Bar or Pub, Fast Food, Distributor...).
- `warehouse.verification_statuses` (`id` = `locations.verification_status_id`):
  `name = 'Verified'` for verified outlets; most views show verified only.
- `warehouse.location_products` (`location_id`): one row per product an outlet
  sells: `product`, `product_sub_category`, `product_category`.
- `warehouse.location_features` (`location_id`): the field survey (trading
  hours, size, seating, drinks, payment...): one row per outlet.
- `warehouse.location_indices` (`location_id`): seven 0-10 scores per outlet (footfall, volume
  potential, size, image, sophistication, digital presence, distribution),
  each against outlets of the same type.
- `warehouse.boundaries_africa`: administrative areas with `geom`;
  `admin_level` 0 country, 1 province, 2 district, 3 suburb, 4 ward;
  `parent_id` is the area it lies in. `boundary_id` in widgets is its `id`.

Speed: `locations.id` is indexed; counting over a whole country is a few
seconds, a province or smaller is quick. Spatial filters (`ST_Within(geom,
...)`) on a district or smaller are fine live; larger areas belong in a
pipeline asset (curated).

The other schemas (`m360_*`, `qa`, `matching`, `enrichment`, `debug`) are operational: not used by the team's code yet.

Map tiles of these tables (for widgets' `Tiles(...)` and maps in apps) are on
the `martin` tile server: `locations_tile`, `locations_heatmap_tile`,
`boundaries_africa_tile` (`tile_servers()` lists their fields).

Movement heatmap: Martin's `h3_r10_<part of day>_mv` tiles (points, no
parameters; `avg_daily_unique_devices`, from zoom 10), drawn as in its styles
`movement-h3-<part>-heatmap` (`/catalog` lists the styles, `/style/<name>` gives
one). `movement_tile` is the same as hexagons for at most 7 days. Neither has
Kenya, and both end months ago (`last_event_date`).
