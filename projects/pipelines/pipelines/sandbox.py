"""Small helpers for writing to the sandbox as the `pipelines` role."""

from __future__ import annotations

import duckdb

from playground_helpers import sandbox_url


def duckdb_with_sandbox(alias: str = "sb") -> duckdb.DuckDBPyConnection:
    """A DuckDB connection with the sandbox attached as `alias`."""
    con = duckdb.connect()
    con.execute("LOAD postgres")
    con.execute(f"ATTACH '{sandbox_url()}' AS {alias} (TYPE postgres)")
    return con
