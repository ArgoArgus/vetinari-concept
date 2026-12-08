What the team's pipelines publish (sandbox schema `curated`): apps, widgets
and everyone may read it; only Dagster writes it. Each table is made by the
pipeline asset of the same name in `pipelines/pipelines/assets/`, whose
docstring says what it holds.

- `bread_outlets` (bread.py): enabled outlets per country, province, location
  type and verification, and how many sell bread.
- `rugby_*` (rugby.py): Springbok matches (`rugby_events`), bar-type outlets in
  ZA (`rugby_bars`), motion around them per match (`rugby_bar_activity`,
  partitioned by match), uplift against normal days (`rugby_bar_uplift`,
  `rugby_bar_type_uplift`) and the LLM's reading of it (`rugby_sentiment`).
- Parquets, not tables: `s3://curated/<cc>_poi_master/<cc>_poi_master.parquet`
  for `tz`, `ke` and `za` (poi_master.py), one row per outlet (`poi_id`, unique
  across the three) with its type, channel and location, from
  `team/<CC>_poi_master` (CSV; Excel for ZA). Names, customers and store codes
  are left out on purpose. `location_confidence` is HIGH, MEDIUM or LOW.
  Outlet types differ per country (spazas and taverns are ZA only; dukas are
  TZ and KE). Widgets: `query("duckdb", "select ... from 's3://curated/...'")`.
- Parquet: `s3://curated/warehouse_locations/warehouse_locations.parquet`
  (warehouse_locations.py), one row per enabled warehouse location in TZ, KE
  and ZA (`location_id`), verified or not (`verification_status`). Its
  `location_type` values are not the `outlet_type` values of the POI masters.

A table appears after its asset is merged and materialised once in Dagster.
