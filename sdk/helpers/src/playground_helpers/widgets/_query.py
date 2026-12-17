"""query(): read-only SQL against any source, curated or DuckDB, as a DataFrame.

One placeholder style everywhere: `%(name)s` (write a literal % as %%).
Values are always bound by the driver, never pasted into the SQL.

    query("transit", "select name from public.stations where id = %(id)s", id=station_id)
    query("curated", "select * from station_counts where region = %(r)s", r="north")
    query("duckdb", "select * from 's3://curated/some.parquet'")
    query("duckdb", "select * from read_parquet(%(files)s)", files=[...], stores=["lake"])

Every session is read-only and has a statement timeout. A query returning
more than `max_rows` rows raises WidgetDataTooLarge (pass a bigger
`max_rows` if you really mean it).

In a notebook, query() reads with the person's logins but sees what the
widget server sees: curated through `SET ROLE curated_reader` (not your own
schema or team), and DuckDB only the curated bucket and the stores you
name. A widget that works in your notebook works on the server.
"""

from __future__ import annotations

import os
import re
import threading
import time

from .. import _bao
from ..credentials import list_sources, list_stores, s3_setup, sandbox_url, source_creds, store_path
from ._errors import SourceUnavailable, WidgetDataTooLarge, WidgetError
from ._scope import NotForTenants, mask
from ._scope import scope as current_scope
from . import _tenant_files

MAX_ROWS = 10_000
STATEMENT_TIMEOUT_MS = int(os.environ.get("PLAYGROUND_WIDGET_STATEMENT_TIMEOUT_MS", "55000"))
DUCKDB_MEMORY = os.environ.get("PLAYGROUND_WIDGET_DUCKDB_MEMORY", "768MB")
CURATED_BUCKETS = {"curated"}
_PLACEHOLDER = re.compile(r"%\((\w+)\)s")


def _frame(columns, rows):
    import pandas as pd

    return pd.DataFrame.from_records(rows, columns=columns)


def _check_size(rows, max_rows: int, target: str):
    if len(rows) > max_rows:
        raise WidgetDataTooLarge(
            f"query on {target!r} returned more than {max_rows} rows; aggregate in SQL, add a LIMIT, "
            f"or pass max_rows= if you really need more")


def _notebook() -> bool:
    try:
        return _bao.mode() == "notebook"
    except _bao.PlaygroundError:
        return False


# --- Postgres (platform sources, registered sources, curated) ---------------------

def _pg(dsn: str, sql: str, params: dict, max_rows: int, target: str, *, as_curated: bool = False,
        search_path: str | None = None, role: str | None = None):
    import psycopg

    options = f"-c default_transaction_read_only=on -c statement_timeout={STATEMENT_TIMEOUT_MS}"
    try:
        con = psycopg.connect(dsn, options=options, connect_timeout=10, autocommit=True)
    except psycopg.OperationalError as e:
        raise SourceUnavailable(target, str(e).strip().splitlines()[0]) from None
    with con:
        cur = con.cursor()
        if as_curated:
            cur.execute("SET ROLE curated_reader")
            cur.execute("SET search_path = curated, public")
        if role:
            from psycopg import sql as pgsql

            cur.execute(pgsql.SQL("SET ROLE {}").format(pgsql.Identifier(role)))
        if search_path:
            from psycopg import sql as pgsql

            cur.execute(pgsql.SQL("SET search_path = {}").format(pgsql.Identifier(search_path)))
        cur.execute(sql, params)   # always a dict: %% means % with or without values
        if cur.description is None:
            raise WidgetError("query() is for SELECT statements")
        rows = cur.fetchmany(max_rows + 1)
        _check_size(rows, max_rows, target)
        return _frame([d.name for d in cur.description], rows)


# --- MySQL (sources registered with --kind mysql) ------------------------------

def _mysql(creds, sql: str, params: dict, max_rows: int, target: str):
    import pymysql

    try:
        con = pymysql.connect(host=creds.host, port=creds.port, user=creds.username, password=creds.password,
                              database=creds.database, connect_timeout=10, read_timeout=STATEMENT_TIMEOUT_MS // 1000,
                              ssl=creds.ssl)
    except pymysql.err.OperationalError as e:
        raise SourceUnavailable(target, str(e)) from None
    try:
        with con.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            cur.execute(f"SET SESSION MAX_EXECUTION_TIME = {STATEMENT_TIMEOUT_MS}")
            cur.execute(sql, params)
            if cur.description is None:
                raise WidgetError("query() is for SELECT statements")
            rows = cur.fetchmany(max_rows + 1)
            _check_size(rows, max_rows, target)
            return _frame([d[0] for d in cur.description], rows)
    finally:
        con.close()


# --- DuckDB (parquet/CSV in curated and in registered stores) -------------------

_duck_lock = threading.Lock()
_duck = None              # one connection per process: S3 setup and HTTP metadata are reused
_duck_stores: set[str] = set()


def _duckdb_connection(stores):
    import duckdb

    global _duck
    with _duck_lock:
        if _duck is None:
            con = duckdb.connect()
            for setting in (f"SET memory_limit = '{DUCKDB_MEMORY}'", "SET threads = 2",
                            "SET enable_http_metadata_cache = true", "SET enable_object_cache = true",
                            "LOAD spatial"):   # GeoParquet geometry columns, ST_X/ST_Y
                try:
                    con.execute(setting)
                except Exception:   # a setting this DuckDB version doesn't have
                    pass
            s3_setup(con)
            _duck = con
        for store in stores:
            if store not in _duck_stores:
                try:
                    s3_setup(_duck, store=store)
                except _bao.PlaygroundError as e:
                    raise SourceUnavailable(store, str(e)) from None
                _duck_stores.add(store)
        return _duck


def _duck_sql(sql: str) -> str:
    """%(name)s -> $name and %% -> %, outside quoted literals."""
    out, i, quote = [], 0, None
    while i < len(sql):
        ch = sql[i]
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            i += 1
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
        elif sql.startswith("%%", i):
            out.append("%")
            i += 2
        elif (m := _PLACEHOLDER.match(sql, i)):
            out.append("$" + m.group(1))
            i = m.end()
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _buckets(sql: str, params: dict) -> set[str]:
    found = set(re.findall(r"s3://([^/'\"\s]+)", sql))
    for v in params.values():
        for s in (v if isinstance(v, (list, tuple)) else [v]):
            if isinstance(s, str):
                found |= set(re.findall(r"s3://([^/'\"\s]+)", s))
    return found


def _urls(sql: str, params: dict) -> set[str]:
    found = set(re.findall(r"s3://[^'\"\s]+", sql))
    for v in params.values():
        for s in (v if isinstance(v, (list, tuple)) else [v]):
            if isinstance(s, str):
                found |= set(re.findall(r"s3://[^'\"\s]+", s))
    return found


def _store_bucket(store: str) -> str:
    return store_path(store).split("/")[2]


def _duckdb(sql: str, params: dict, max_rows: int, stores, scope=None):
    stores = list(stores)
    if _notebook():
        allowed = CURATED_BUCKETS | {_store_bucket(s) for s in stores} | {_tenant_files.BUCKET}
        outside = sorted(_buckets(sql, params) - allowed)
        if outside:
            raise WidgetError(
                f"the widget server can't read bucket(s) {', '.join(outside)}: widgets read 's3://curated/...', "
                f"the stores they name (stores=[...]) and, in a tenant render, the tenant's own files "
                f"(tenant_file()). Move other data to curated with a pipeline.")
        theirs = _tenant_files.outside(_urls(sql, params), scope)
        if theirs:
            raise WidgetError(
                f"{', '.join(theirs)}: a render reads only the files of the tenant it is for "
                f"({'none: this is an internal render' if scope is None else _tenant_files.folder_url(scope.data_schema or '')}); "
                "use tenant_file(name)")
    con = _duckdb_connection(stores)
    with _duck_lock:
        _tenant_files.use(con, scope)
    names = set(_PLACEHOLDER.findall(sql))
    cur = con.cursor()
    try:
        cur.execute(_duck_sql(sql), {k: v for k, v in params.items() if k in names} or None)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(max_rows + 1)
    finally:
        cur.close()
    _check_size(rows, max_rows, "duckdb")
    return _frame(cols, rows)


# --- the public function ----------------------------------------------------------------

def query(target: str, sql: str, *, max_rows: int = MAX_ROWS, stores=(), dataset: str | None = None, **params):
    """Run read-only SQL and return a pandas DataFrame.

    target: a source name (see list_sources()), "curated", "duckdb" (with
    stores=[...] for registered outside buckets), or "tenant": a dataset
    curated for the tenant this render is for, in that tenant's own schema
    (dataset="accounts" reads tenant_<id>.accounts, written `accounts` in the
    SQL). It runs as the tenant's database role, so no SQL can reach another
    tenant's schema; %(tenant_id)s, if the SQL uses it, is bound by the platform.

    In a tenant render, governed columns the tenant may not view come back
    as NULL, whatever the target.
    """
    s = current_scope()
    return mask(_query(target, sql, max_rows=max_rows, stores=stores, dataset=dataset, scope=s, **params), s)


def _query(target, sql, *, max_rows, stores, dataset, scope, **params):
    if target == "duckdb":
        return _duckdb(sql, params, max_rows, stores, scope)
    if stores:
        raise WidgetError("stores= only applies to query('duckdb', ...)")
    if dataset is not None and target != "tenant":
        raise WidgetError("dataset= only applies to query('tenant', ...)")
    if target == "tenant":
        if scope is None:
            raise WidgetError("query('tenant', ...) reads a tenant's own data, so it only runs in a tenant render "
                              "(in a notebook: run(..., tenant='<tenant id>'))")
        if not dataset or dataset not in scope.datasets:
            raise NotForTenants(f"tenant {scope.tenant} has no dataset {dataset!r}")
        if "tenant_id" in params:
            raise WidgetError("tenant_id is bound by the platform; don't pass it")
        if not scope.data_schema:
            raise NotForTenants(f"tenant {scope.tenant} has no schema of its own yet")
        values = {**params, **({"tenant_id": scope.tenant} if "%(tenant_id)s" in sql else {})}
        # As the tenant's own role (the widget server's login holds it without inheriting it); a person testing
        # in a notebook reads it as staff (team_writer) instead.
        return _pg(sandbox_url(), sql, values, max_rows, target, search_path=scope.data_schema,
                   role=None if _notebook() else scope.data_schema)
    if target == "curated":
        return _pg(sandbox_url(), sql, params, max_rows, target, as_curated=_notebook())
    try:
        creds = source_creds(target)
    except _bao.PlaygroundError as e:
        raise SourceUnavailable(target, str(e)) from None
    if creds.kind == "mysql":
        return _mysql(creds, sql, params, max_rows, target)
    return _pg(creds.dsn, sql, params, max_rows, target)


_available: dict[str, tuple[bool, float]] = {}


def available(name: str) -> bool:
    """True if `name` is a source, store or tile server this identity can use
    right now (registered and readable). For widgets that work with or without it."""
    hit = _available.get(name)
    if hit and hit[1] > time.time():
        return hit[0]
    try:
        from ..maps import tile_servers

        ok = (name in ("curated", "duckdb") or name in list_sources() or name in list_stores()
              or name in tile_servers())
    except _bao.PlaygroundError:
        ok = False
    _available[name] = (ok, time.time() + 60)
    return ok
