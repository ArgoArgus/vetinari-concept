"""Finding the files of h3_motion_day_parts in the motion store.

Reading order: the country's CURRENT.csv (one manifest per month), then the
month's manifest (one row per file, with its day and H3 resolution).
"""

import datetime as dt

import duckdb

from playground_helpers import store_path

INDEX = "_index/h3_motion_day_parts"


def _s3(key: str) -> str:
    # Keys in the index start with the bucket name ("lake/...").
    return store_path("motion", key.split("/", 1)[1])


def motion_day_files(con: duckdb.DuckDBPyConnection, country: str, days: list[dt.date],
                     resolution: int = 10) -> dict[dt.date, list[str]]:
    """The parquet files for each day (a day without data is left out).

    `con` must have the motion store set up (s3_setup(con, store="motion")).
    """
    current = con.execute(
        f"SELECT month, manifest_key FROM read_csv('{store_path('motion', f'{INDEX}/country={country}/CURRENT.csv')}')"
    ).fetchall()
    manifests = {month: key for month, key in current}
    out: dict[dt.date, list[str]] = {}
    for month in sorted({d.strftime("%Y-%m") for d in days}):
        if month not in manifests:
            continue
        wanted = [d for d in days if d.strftime("%Y-%m") == month]
        rows = con.execute(
            f"SELECT day::DATE, s3_key FROM read_csv('{_s3(manifests[month])}') "
            "WHERE h3_resolution = ? AND day::DATE IN (SELECT unnest(?::DATE[]))",
            [resolution, wanted],
        ).fetchall()
        for day, key in rows:
            out.setdefault(day, []).append(_s3(key))
    return out
