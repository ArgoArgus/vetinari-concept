Anonymous phone movement aggregated to H3 cells (the "lake" bucket), per
country. Read-only S3 store: `s3_setup(con, store="motion")` in DuckDB.

Datasets: `h3_motion_day_parts` (per day), `h3_motion_week_day_parts`,
`h3_motion_month_day_parts`, `h3_motion_year_day_parts`; also
`home_locations*`, `visit_destinations`, `location_profiles`.

Each row: `h3_index` (an H3 cell; join to `warehouse.locations.h3_l10` at
`h3_resolution=10`), `event_date`, `day_part` (Morning, Afternoon, Early
Evening...), `motion` (stationary or moving), `event_count`,
`unique_devices`, durations. `unique_devices` is per cell, day part and
motion: don't add it up over cells (upper bound only).

Don't glob the folders: each partition keeps several versions under
`_versions/`, and globbing reads them all (double counts). Read the index:
1. `_index/<dataset>/country=<CC>/CURRENT.csv`: one row per month,
   `month` and `manifest_key`, the current manifest;
2. that manifest (CSV): one row per file, with `day`, `h3_resolution` and
   `s3_key` (keys start with the bucket name `lake/`).
`pipelines/pipelines/sources/motion.py` (`motion_day_files`) does this for
`h3_motion_day_parts`; reuse it.

Size: a country-day at resolution 10 is up to a few hundred MB; read one day
or a few at a time, and keep `SET memory_limit` in DuckDB (pipelines use 2GB).
