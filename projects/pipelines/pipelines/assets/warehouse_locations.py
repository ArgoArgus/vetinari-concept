"""The warehouse's locations in Radar's countries as parquet,
s3://curated/warehouse_locations/warehouse_locations.parquet, so widgets can draw every one of them as a dot
(a widget's live map stops at 5,000 points; each country has more).

One row per enabled location, verified or not (verification_status). One quick query on the warehouse, so one
unpartitioned run. The radar widget reads it.
"""

import dagster as dg
import duckdb
import pandas as pd
import psycopg

from playground_helpers import s3_setup, source_creds, target_schema

COUNTRIES = ["TZ", "KE", "ZA"]     # the countries of the radar widget
NAME = "warehouse_locations"

SQL = """
    SELECT l.id::text AS location_id, l.name, s.location_type,
           split_part(g.iso3166_2, '-', 1) AS country,
           coalesce(v.name, 'Unverified') AS verification_status,
           l.start_latitude::float8 AS lat, l.start_longitude::float8 AS lon
    FROM warehouse.locations l
    JOIN warehouse.location_geometry g ON g.location_id = l.id
    LEFT JOIN warehouse.location_segmentation s ON s.id = l.location_segmentation_id
    LEFT JOIN warehouse.verification_statuses v ON v.id = l.verification_status_id
    WHERE l.enabled AND split_part(g.iso3166_2, '-', 1) = ANY(%s)
      AND l.start_latitude IS NOT NULL AND l.start_longitude IS NOT NULL
"""


@dg.asset(
    group_name="warehouse",
    kinds={"postgres", "parquet"},
    description=f"Enabled warehouse locations in {', '.join(COUNTRIES)}: name, type, verification and position, as "
                f"parquet in the curated bucket: s3://curated/{NAME}/{NAME}.parquet. One row per location_id.",
)
def warehouse_locations(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    # The curated bucket in Dagster; in a notebook, the person's own bucket (as target_schema() does for tables).
    schema = target_schema()
    target = f"s3://{'curated' if schema == 'curated' else f'user-{schema}'}/{NAME}/{NAME}.parquet"

    with psycopg.connect(source_creds("warehouse").dsn) as conn:
        conn.read_only = True
        cur = conn.execute(SQL, (COUNTRIES,))
        rows = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
    ids = rows["location_id"].nunique()
    missing = sorted(set(COUNTRIES) - set(rows["country"]))
    if ids != len(rows) or missing:
        raise dg.Failure(f"{len(rows):,} rows, {ids:,} distinct location_id, countries without any: {missing}; "
                         "expected one row per location, in every country. The parquet was not replaced.")

    con = s3_setup(duckdb.connect())
    con.register("rows_df", rows)
    con.execute(f"COPY (SELECT * FROM rows_df) TO '{target}' (FORMAT parquet, COMPRESSION zstd)")
    written = con.execute(f"SELECT count(*) FROM read_parquet('{target}')").fetchone()[0]
    if written != len(rows):
        raise dg.Failure(f"{target} holds {written:,} rows, the warehouse {len(rows):,}")
    per_country = {c: int(n) for c, n in rows["country"].value_counts().items()}
    context.log.info(f"{len(rows):,} locations written to {target}: {per_country}")
    return dg.MaterializeResult(metadata={"rows": len(rows), "path": target,
                                          "per_country": dg.MetadataValue.json(per_country)})
