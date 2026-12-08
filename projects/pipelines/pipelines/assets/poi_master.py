"""Outlets (points of interest) per country as parquet: the <CC>_poi_master files people upload to the team bucket
(Tanzania, Kenya: CSV; South Africa: Excel), each converted to s3://curated/<cc>_poi_master/<cc>_poi_master.parquet
by an asset of its own, so one can be materialised and checked before the others.

Every row is kept; of the columns, only the outlet's id, type and location are
(COLUMNS). The curated bucket is read by every app and widget, so the names,
the customers (clients, companies) and the store codes (one looks like a phone
number) stay in team until someone confirms they may be shared; add them to
COLUMNS then. South Africa's file has fewer columns than the others, but all of these.

Widgets can't read team, which is why the parquets go to curated. Read one in a
widget with query("duckdb", "select ... from 's3://curated/tz_poi_master/tz_poi_master.parquet'").
"""

import dagster as dg
import duckdb

from playground_helpers import s3_setup, target_schema

# Column -> type. Everything is read as text and cast here, so a bad value fails the run instead of being guessed at.
COLUMNS = {
    "poi_id": "VARCHAR",
    "outlet_type": "VARCHAR",
    "channel": "VARCHAR",
    "lat": "DOUBLE",
    "lon": "DOUBLE",
    "location_confidence": "VARCHAR",
    "location_spread_m": "DOUBLE",
}


def _reader(con: duckdb.DuckDBPyConnection, source: str) -> str:
    """The DuckDB table function that reads `source` (CSV, or Excel's first sheet) as text."""
    if source.endswith(".xlsx"):
        con.execute("LOAD excel")
        # By default the sheet is read up to its first empty row, which would silently lose what comes after it.
        return f"read_xlsx('{source}', header = true, all_varchar = true, stop_at_empty = false)"
    return f"read_csv('{source}', header = true, all_varchar = true)"


def _convert(context: dg.AssetExecutionContext, source: str, name: str) -> dg.MaterializeResult:
    # The curated bucket in Dagster; in a notebook, the person's own bucket (as target_schema() does for tables).
    schema = target_schema()
    target = f"s3://{'curated' if schema == 'curated' else f'user-{schema}'}/{name}/{name}.parquet"

    con = s3_setup(duckdb.connect())
    con.execute("SET memory_limit = '2GB'")
    select = ", ".join(f'CAST("{c}" AS {t}) AS "{c}"' for c, t in COLUMNS.items())
    some = ", ".join(f'"{c}"' for c in COLUMNS)      # rows with none of the columns are empty lines of a sheet
    con.execute(f"CREATE TABLE poi AS SELECT {select} FROM {_reader(con, source)} WHERE coalesce({some}) IS NOT NULL")

    rows, ids, unplaced = con.execute("""
        SELECT count(*), count(DISTINCT poi_id),
               count(*) FILTER (WHERE lat IS NULL OR lon IS NULL OR lat NOT BETWEEN -90 AND 90
                                OR lon NOT BETWEEN -180 AND 180)
        FROM poi""").fetchone()
    if not rows or ids != rows or unplaced:
        raise dg.Failure(f"{source}: {rows:,} rows, {ids:,} distinct poi_id, {unplaced:,} without a valid location; "
                         "expected one located row per poi_id. The parquet was not replaced.")

    con.execute(f"COPY poi TO '{target}' (FORMAT parquet, COMPRESSION zstd)")
    written = con.execute(f"SELECT count(*) FROM read_parquet('{target}')").fetchone()[0]
    if written != rows:
        raise dg.Failure(f"{target} holds {written:,} rows, {source} {rows:,}")
    context.log.info(f"{rows:,} outlets written to {target}")
    return dg.MaterializeResult(metadata={
        "rows": rows, "path": target, "columns": dg.MetadataValue.json(list(COLUMNS)),
        "outlet_types": con.execute("SELECT count(DISTINCT outlet_type) FROM poi").fetchone()[0],
    })


def _asset(country: str, file: str, name: str) -> dg.AssetsDefinition:
    @dg.asset(
        name=name,
        group_name="poi_master",
        kinds={"duckdb", "parquet"},
        description=f"Type and location of every outlet in team/{file} ({country}), as parquet in the curated "
                    f"bucket: s3://curated/{name}/{name}.parquet. One row per poi_id.",
    )
    def convert(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
        return _convert(context, f"s3://team/{file}", name)

    return convert


tz_poi_master = _asset("Tanzania", "TZ_poi_master.csv", "tz_poi_master")
ke_poi_master = _asset("Kenya", "KE_poi_master.csv", "ke_poi_master")
za_poi_master = _asset("South Africa", "ZA_poi_master.xlsx", "za_poi_master")
