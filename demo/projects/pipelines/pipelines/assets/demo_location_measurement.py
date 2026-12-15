"""DEMO: measurements per location over time, from the demo set's movement pings (docs/demo-plan.md).

Reads the source `demo` (the locations and their monthly survey indices, on demo-db) and the store
`demo` (device pings, Parquet per day), and writes demo.location_measurement in the sandbox:

    location_id, period ('day' or 'month'), period_start, metric, value, origin

- origin 'movement', per day: visits, unique_visitors, avg_dwell_minutes. A ping belongs to the
  nearest location within 75 m; a device's pings at one location with gaps under 20 minutes are one
  visit; days without visits count 0 (from the day a location opened).
- origin 'survey', per month: sophistication_index and size_index, copied from the source.

Materialised by Dagster's automation sensor (default_automation_condition_sensor) while it's missing
(not again after a failed run: that waits for the next night), and every night at 03:00
(Africa/Johannesburg). Part of the demo set, removed with it (playgroundctl demo-remove).
"""

import dagster as dg

from playground_helpers import s3_setup, sandbox_url, source_creds, store_path, target_schema

NEAR_M = 75            # a ping at most this far from a location is at it
GAP_MINUTES = 20       # a longer gap between a device's pings at a location starts a new visit
CELL = 0.001           # grid cell (degrees, ~110 m): a location is looked for in the ping's cell and the 8 around it
SAST_US = 2 * 3600 * 1_000_000   # Africa/Johannesburg is UTC+2 all year (no DST): local days without ICU
M_PER_DEG = 111_320.0
COS_LAT = 0.8998       # cos(25.86 S): metres per degree of longitude in Centurion, relative to latitude


def measurement_sql(pings: str, locations: str, survey: str) -> str:
    """The SELECT for location_measurement, over relations with
    pings (device_id, ts TIMESTAMPTZ, lat, lon), locations (location_id, lat, lon, opened_on DATE)
    and survey (location_id, period_start, metric, value, origin)."""
    return f"""
WITH lc AS (
  SELECT location_id::UUID AS location_id, lat, lon,
         floor(lat / {CELL})::BIGINT AS gy, floor(lon / {CELL})::BIGINT AS gx FROM {locations}),
near AS (   -- every location, once per cell around it
  SELECT lc.*, gy + dy AS cy, gx + dx AS cx FROM lc, range(-1, 2) a(dy), range(-1, 2) b(dx)),
p AS (
  SELECT device_id, ts, lat, lon, floor(lat / {CELL})::BIGINT AS cy, floor(lon / {CELL})::BIGINT AS cx
  FROM {pings}),
cand AS (
  SELECT p.device_id, p.ts, near.location_id,
         sqrt(((p.lat - near.lat) * {M_PER_DEG}) ** 2 + ((p.lon - near.lon) * {M_PER_DEG} * {COS_LAT}) ** 2) AS m
  FROM p JOIN near USING (cy, cx)),
at_loc AS (   -- each ping at its nearest location within {NEAR_M} m
  SELECT device_id, ts, arg_min(location_id, m) AS location_id FROM cand WHERE m <= {NEAR_M} GROUP BY device_id, ts),
marked AS (
  SELECT *, CASE WHEN ts - lag(ts) OVER w <= INTERVAL {GAP_MINUTES} MINUTE THEN 0 ELSE 1 END AS starts
  FROM at_loc WINDOW w AS (PARTITION BY device_id, location_id ORDER BY ts)),
numbered AS (
  SELECT *, sum(starts) OVER (PARTITION BY device_id, location_id ORDER BY ts ROWS UNBOUNDED PRECEDING) AS visit
  FROM marked),
visits AS (
  SELECT device_id, location_id, min(ts) AS started, max(ts) AS ended,
         make_timestamp(epoch_us(min(ts)) + {SAST_US})::DATE AS day
  FROM numbered GROUP BY device_id, location_id, visit),
daily AS (
  SELECT location_id, day, count(*) AS visits, count(DISTINCT device_id) AS unique_visitors,
         round(avg(greatest(epoch(ended - started) / 60.0, 1)), 1) AS avg_dwell_minutes
  FROM visits GROUP BY ALL),
days AS (   -- every location's days in the window, so a day without visits is a 0
  SELECT lc.location_id, d::DATE AS day
  FROM lc JOIN {locations} l ON l.location_id::UUID = lc.location_id,
       range((SELECT min(day) FROM visits), (SELECT max(day) FROM visits) + INTERVAL 1 DAY, INTERVAL 1 DAY) r(d)
  WHERE l.opened_on IS NULL OR d::DATE >= l.opened_on),
filled AS (
  SELECT days.location_id, days.day, coalesce(visits, 0) AS visits, coalesce(unique_visitors, 0) AS unique_visitors,
         avg_dwell_minutes
  FROM days LEFT JOIN daily USING (location_id, day))
SELECT location_id, 'day' AS period, day AS period_start, metric, value::DOUBLE AS value, 'movement' AS origin
FROM filled UNPIVOT (value FOR metric IN (visits, unique_visitors, avg_dwell_minutes))
UNION ALL
SELECT location_id::UUID, 'month', period_start, metric, value::DOUBLE, origin FROM {survey}
"""


@dg.asset(
    group_name="demo",
    kinds={"duckdb", "parquet", "postgres"},
    tags={"demo": "true"},
    # Not on_missing(): that fires only when an asset *becomes* missing, and this one is missing from the
    # start (the sensor's first look at it).
    automation_condition=(dg.AutomationCondition.missing() & ~dg.AutomationCondition.in_progress()
                          & ~dg.AutomationCondition.execution_failed())
    | dg.AutomationCondition.on_cron("0 3 * * *", cron_timezone="Africa/Johannesburg"),
    description="DEMO: visits per location per day from the demo movement pings, with the monthly survey "
                "indices (demo.location_measurement)",
)
def demo_location_measurement(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    import duckdb

    schema = target_schema("demo")          # demo when Dagster runs it; your own schema in a notebook
    con = duckdb.connect()
    con.execute("SET memory_limit = '1GB'")
    con.execute("LOAD postgres")
    con.execute(f"ATTACH '{sandbox_url()}' AS sb (TYPE postgres)")
    con.execute(f"ATTACH '{source_creds('demo').dsn}' AS src (TYPE postgres, READ_ONLY)")
    s3_setup(con, store="demo")
    con.execute(f"CREATE TEMP TABLE pings AS SELECT device_id, ts, lat, lon "
                f"FROM read_parquet('{store_path('demo', 'movement/day=*/*.parquet')}')")
    n_pings = con.sql("SELECT count(*) FROM pings").fetchone()[0]
    context.log.info(f"{n_pings:,} pings")
    sql = measurement_sql("pings", "src.public.locations", "src.public.location_measurement")
    con.execute(f'DROP TABLE IF EXISTS sb."{schema}".location_measurement')
    con.execute(f'CREATE TABLE sb."{schema}".location_measurement AS {sql}')
    rows, first, last = con.sql(
        f"SELECT count(*), min(period_start) FILTER (WHERE period = 'day'), max(period_start) FILTER (WHERE period = 'day') "
        f'FROM sb."{schema}".location_measurement').fetchone()
    return dg.MaterializeResult(metadata={"rows": rows, "pings": n_pings, "days": f"{first} to {last}",
                                          "table": f"{schema}.location_measurement"})
