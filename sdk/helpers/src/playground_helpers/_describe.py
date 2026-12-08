"""What is in the data: describe() for people and agents who don't know the sources yet.

    from playground_helpers import describe
    describe()                                   # every source, store and sandbox schema, at a glance
    describe("warehouse")                        # a source: its schemas and tables, with row counts
    describe("warehouse.warehouse")              # one schema: every table with its columns
    describe("warehouse.locations")              # one table (schema optional when the name is unique):
                                                 #   columns, keys, indexes, a few sample rows
    describe("curated"), describe("curated.bread_outlets")      # the sandbox schemas: curated, team, yours
    describe("motion"), describe("motion/h3_motion_day_parts")  # a store: folders, partition keys,
                                                                #   file columns, sample rows

Structure comes from the systems themselves (catalogs, listings, file
footers); meaning comes from the team's notes in ~/projects/catalog/<name>.md,
shown with it. When you learn something a newcomer would need (what a table
holds, the join keys, units, gotchas), add it to that note in your pull request.

The text form is what an agent reads through MCP; `.data` holds the same as
dicts. Everything is read with your own logins, so you see what you may read.
"""

from __future__ import annotations

import datetime as _dt
import decimal
from dataclasses import dataclass, field
from pathlib import Path

from . import _bao

SANDBOX = ("curated", "team")
NOTES = Path("~/projects/catalog")
SAMPLE_ROWS = 3
WIDTH = 60          # longest value shown in a sample


@dataclass
class Description:
    """What describe() returns: readable text (its repr) and the same as data."""

    title: str
    lines: list[str] = field(default_factory=list)
    data: dict = field(default_factory=dict)

    def __str__(self) -> str:
        return "\n".join([self.title, *self.lines])

    __repr__ = __str__

    def _repr_markdown_(self) -> str:
        return f"```\n{self}\n```"

    def _mime_(self):     # marimo
        return "text/markdown", self._repr_markdown_()


def describe(what: str | None = None) -> Description:
    """See the module docstring."""
    if what is None:
        return _overview()
    what = what.strip()
    from .credentials import list_sources, list_stores
    if "/" in what or what in list_stores():
        store, _, path = what.partition("/")
        if store not in list_stores():
            raise _bao.PlaygroundError(f"no store {store!r} (stores: {', '.join(list_stores()) or 'none'})")
        return _store(store, path.strip("/"))
    name, _, rest = what.partition(".")
    if name in list_sources():
        return _database(name, rest)
    if name in (*SANDBOX, _own_schema()):
        return _database(None, what)
    raise _bao.PlaygroundError(
        f"nothing called {name!r}: describe() lists the sources ({', '.join(list_sources())}), stores "
        f"({', '.join(list_stores())}) and sandbox schemas ({', '.join((*SANDBOX, _own_schema()))})")


def _own_schema() -> str:
    try:
        return _bao.identity().sandbox_role if _bao.mode() == "notebook" else ""
    except _bao.PlaygroundError:
        return ""


def _notes(name: str) -> list[str]:
    f = (NOTES / f"{name}.md").expanduser()
    if not f.is_file():
        return [f"(no notes yet: add what you learn to ~/projects/catalog/{name}.md)"]
    text = f.read_text().strip()
    return ["notes (~/projects/catalog/" + f"{name}.md):", *("  " + l for l in text.splitlines())]


def _short(v) -> str:
    if isinstance(v, (bytes, memoryview)):
        return f"<{len(bytes(v))} bytes>"
    if isinstance(v, (_dt.date, _dt.datetime, decimal.Decimal)):
        v = str(v)
    s = repr(v) if not isinstance(v, str) else v
    return s if len(s) <= WIDTH else s[:WIDTH - 1] + "…"


def _rows(n) -> str:
    if n is None or n < 0:
        return "rows ?"
    for unit, size in (("bn", 1e9), ("m", 1e6), ("k", 1e3)):
        if n >= size:
            return f"~{n / size:.1f}{unit} rows"
    return f"~{int(n)} rows"


# --- databases (registered sources, and the sandbox) -------------------------------------------------------------

def _connect(source: str | None):
    """A DB-API connection and its kind: a registered source, or the sandbox (source None)."""
    if source is None:
        import psycopg
        from .credentials import sandbox_url
        return psycopg.connect(sandbox_url(), autocommit=True), "postgres"
    from .credentials import source_creds
    c = source_creds(source)
    if c.kind == "mysql":
        import pymysql
        return pymysql.connect(host=c.host, port=int(c.port), user=c.username, password=c.password,
                               database=c.database, ssl=c.ssl, read_timeout=30), "mysql"
    import psycopg
    return psycopg.connect(c.dsn, autocommit=True), "postgres"


def _q(con, sql: str, args=()) -> list[tuple]:
    cur = con.cursor()
    cur.execute(sql, args)
    return list(cur.fetchall())


TABLES_PG = """
    SELECT n.nspname, c.relname, c.relkind,
           CASE WHEN c.reltuples >= 0 THEN c.reltuples::bigint ELSE st.n_live_tup END,
           obj_description(c.oid, 'pg_class')
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    LEFT JOIN pg_stat_all_tables st ON st.relid = c.oid
    WHERE c.relkind IN ('r', 'v', 'm', 'p', 'f') AND NOT c.relispartition
      AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg\\_%%'
      AND has_schema_privilege(n.oid, 'USAGE') {extra}
    ORDER BY 1, 2"""
COLUMNS_PG = """
    SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull, col_description(c.oid, a.attnum)
    FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = %s {extra} AND a.attnum > 0 AND NOT a.attisdropped AND c.relkind IN ('r', 'v', 'm', 'p', 'f')
    ORDER BY c.relname, a.attnum"""
KIND = {"v": "view", "m": "materialized view", "f": "foreign table"}


def _tables(con, kind: str, schema: str | None = None) -> list[tuple]:
    """(schema, table, kind, rows estimate, comment)."""
    if kind == "mysql":
        sql = ("SELECT table_schema, table_name, IF(table_type = 'VIEW', 'v', 'r'), table_rows, table_comment "
               "FROM information_schema.tables WHERE table_schema NOT IN "
               "('mysql', 'information_schema', 'performance_schema', 'sys')" +
               (" AND table_schema = %s" if schema else "") + " ORDER BY 1, 2")
        return _q(con, sql, (schema,) if schema else ())
    return _q(con, TABLES_PG.format(extra="AND n.nspname = %s" if schema else ""), (schema,) if schema else ())


def _columns(con, kind: str, schema: str, table: str | None = None) -> list[tuple]:
    """(table, column, type, not null, comment)."""
    if kind == "mysql":
        sql = ("SELECT table_name, column_name, column_type, is_nullable = 'NO', column_comment "
               "FROM information_schema.columns WHERE table_schema = %s" + (" AND table_name = %s" if table else "") +
               " ORDER BY table_name, ordinal_position")
        return _q(con, sql, (schema, table) if table else (schema,))
    return _q(con, COLUMNS_PG.format(extra="AND c.relname = %s" if table else ""), (schema, table) if table else (schema,))


def _database(source: str | None, rest: str) -> Description:
    """A source (or the sandbox, source None): the whole thing, one schema, or one table."""
    label = source or "sandbox"
    con, kind = _connect(source)
    try:
        parts = [p for p in rest.split(".") if p] if rest else []
        tables = _tables(con, kind)
        schemas = sorted({t[0] for t in tables})
        if source is None:     # the sandbox: only curated, team and your own schema
            schemas = [s for s in schemas if s in (*SANDBOX, _own_schema())]
            tables = [t for t in tables if t[0] in schemas]
        if not parts:
            return _source_overview(source, kind, tables)
        if len(parts) == 1 and parts[0] in schemas:
            return _schema(con, kind, label, parts[0], [t for t in tables if t[0] == parts[0]])
        if len(parts) == 1:
            hits = [t for t in tables if t[1] == parts[0]]
            if len(hits) != 1:
                where = f" (in {', '.join(t[0] for t in hits)}: name the schema)" if hits else ""
                raise _bao.PlaygroundError(f"{label}: no schema or single table {parts[0]!r}{where}")
            schema, table = hits[0][0], hits[0][1]
        else:
            schema, table = parts[0], parts[1]
        row = next((t for t in tables if t[0] == schema and t[1] == table), None)
        if row is None:
            raise _bao.PlaygroundError(f"{label}: no table {schema}.{table} that you can read")
        return _table(con, kind, source, schema, table, row)
    finally:
        con.close()


def _source_overview(source: str | None, kind: str, tables: list[tuple]) -> Description:
    title = f"{source} ({kind} source)" if source else "the sandbox (postgres): curated, team and your own schema"
    d = Description(title)
    if source:
        from .credentials import SOURCE_REGISTRY, _registered
        desc = (_registered(SOURCE_REGISTRY, source).get("description") or "").strip()
        if desc:
            d.lines.append(desc)
    by_schema: dict[str, list[tuple]] = {}
    for t in tables:
        by_schema.setdefault(t[0], []).append(t)
    for schema, ts in by_schema.items():
        d.lines.append(f"{schema}: {len(ts)} tables")
        for _, name, k, rows, comment in ts:
            d.lines.append(f"  {name:34} {_rows(rows):>14}" + (f"  {KIND[k]}" if k in KIND else "") +
                           (f"  -- {comment}" if comment else ""))
    d.lines += [f"next: describe(\"{source or ''}{'.' if source else ''}<schema>\") for columns, "
                f"describe(\"{source + '.' if source else ''}<table>\") for one table"] + _notes(source or "sandbox")
    d.data = {"source": source, "kind": kind, "tables": [dict(zip(("schema", "table", "kind", "rows", "comment"), t))
                                                         for t in tables]}
    return d


def _schema(con, kind: str, label: str, schema: str, tables: list[tuple]) -> Description:
    cols = _columns(con, kind, schema)
    d = Description(f"{label}: schema {schema}, {len(tables)} tables")
    by_table: dict[str, list[tuple]] = {}
    for c in cols:
        by_table.setdefault(c[0], []).append(c)
    for _, name, k, rows, comment in tables:
        d.lines.append(f"{name} ({_rows(rows)}{', ' + KIND[k] if k in KIND else ''})" + (f" -- {comment}" if comment else ""))
        d.lines.append("  " + ", ".join(f"{c[1]} {c[2]}" for c in by_table.get(name, [])))
    d.data = {"schema": schema, "tables": {t: [{"column": c[1], "type": c[2], "not_null": c[3], "comment": c[4]}
                                                 for c in cs] for t, cs in by_table.items()}}
    return d


def _table(con, kind: str, source: str | None, schema: str, table: str, row: tuple) -> Description:
    label = f"{source}.{schema}.{table}" if source else f"{schema}.{table}"
    d = Description(f"{label} ({_rows(row[3])}{', ' + KIND[row[2]] if row[2] in KIND else ''})")
    if row[4]:
        d.lines.append(row[4])
    cols = _columns(con, kind, schema, table)
    d.lines.append("columns:")
    for _, name, typ, notnull, comment in cols:
        d.lines.append(f"  {name:32} {typ}{' not null' if notnull else ''}" + (f"  -- {comment}" if comment else ""))
    keys: list[str] = []
    if kind == "postgres":
        rel = f'"{schema}"."{table}"'
        keys = [r[0] for r in _q(con, "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                                      "WHERE conrelid = %s::regclass AND contype IN ('p', 'f', 'u') ORDER BY contype",
                                 (rel,))]
        indexes = [r[0].split(" USING ", 1)[-1] for r in
                   _q(con, "SELECT indexdef FROM pg_indexes WHERE schemaname = %s AND tablename = %s", (schema, table))]
        if keys:
            d.lines += ["keys:", *("  " + k for k in keys)]
        if indexes:
            d.lines += ["indexes (a query on these columns is fast):", *("  " + i for i in indexes)]
        con.cursor().execute("SET statement_timeout = '8s'")
        sample_sql = f'SELECT * FROM "{schema}"."{table}" LIMIT {SAMPLE_ROWS}'
    else:
        sample_sql = f"SELECT * FROM `{schema}`.`{table}` LIMIT {SAMPLE_ROWS}"
    try:
        cur = con.cursor()
        cur.execute(sample_sql)
        names = [c[0] for c in cur.description]
        sample = cur.fetchall()
        d.lines.append(f"sample ({len(sample)} rows):")
        for r in sample:
            d.lines.append("  " + ", ".join(f"{n}={_short(v)}" for n, v in zip(names, r)))
    except Exception as e:  # noqa: BLE001  (a slow view or a refused table: say so, keep the rest)
        d.lines.append(f"sample: not read ({str(e).splitlines()[0][:120]})")
    d.lines += _notes(source or schema)
    d.data = {"table": label, "rows": row[3], "keys": keys,
              "columns": [{"column": c[1], "type": c[2], "not_null": c[3], "comment": c[4]} for c in cols]}
    return d


# --- stores (outside object stores) -------------------------------------------------------------------------------

def _store(store: str, path: str) -> Description:
    from .credentials import STORE_REGISTRY, _registered, s3_filesystem, store_path
    fs = s3_filesystem(store)
    root = store_path(store).replace("s3://", "").rstrip("/")
    base = f"{root}/{path}".rstrip("/") if path else root
    d = Description(f"{store}/{path}" if path else f"{store} (store: s3://{root})")
    if not path:
        desc = (_registered(STORE_REGISTRY, store).get("description") or "").strip()
        if desc:
            d.lines.append(desc)
    entries = fs.ls(base, detail=True)
    dirs = sorted(e["name"].rsplit("/", 1)[-1] for e in entries if e["type"] == "directory")
    files = [e for e in entries if e["type"] != "directory"]
    if not path or (dirs and "=" not in dirs[0]):
        d.lines.append(f"{len(dirs)} folders" + (f", {len(files)} files" if files else "") + ":")
        d.lines += [f"  {x}" for x in dirs[:60]] + (["  ..."] if len(dirs) > 60 else [])
        d.lines.append(f'next: describe("{store}/{path + "/" if path else ""}<folder>") for its layout and columns')
        d.lines += _notes(store)
        d.data = {"store": store, "path": path, "folders": dirs, "files": [f["name"] for f in files]}
        return d
    # a dataset: follow the partition folders (key=value) down to the files, along the last value of each
    keys, extra, here = [], [], base
    for _ in range(12):
        entries = [e for e in fs.ls(here, detail=True) if e["name"].rstrip("/") != here.rstrip("/")]
        sub = sorted(e["name"].rstrip("/").rsplit("/", 1)[-1] for e in entries if e["type"] == "directory")
        files = [e for e in entries if e["type"] != "directory" and not e["name"].endswith("/")]
        if sub and "=" in sub[0] and not extra:
            key = sub[0].split("=", 1)[0]
            values = [s.split("=", 1)[1] for s in sub]
            keys.append({"key": key, "count": len(values), "first": values[0], "last": values[-1]})
            here = f"{here}/{sub[-1]}"
        elif sub and not files:          # not partitions, and no files yet: a layout of the store's own
            extra.append(sub[-1])
            here = f"{here}/{sub[-1]}"
        else:
            break
    if keys:
        d.lines.append("partitioned by: " + " / ".join(
            f"{k['key']}= ({k['count']} values, {k['first']} .. {k['last']})" for k in keys))
    if extra:
        d.lines.append("then folders of the store's own: " + "/".join(extra) +
                       " (versions or runs: check the notes for how to pick files, rather than globbing)")
    if keys or extra:
        d.lines.append(f"  e.g. s3://{here}/")
    data_files = [f for f in files if not f["name"].rsplit("/", 1)[-1].startswith(("_", "."))]
    size = sum(f.get("size") or 0 for f in data_files)
    d.lines.append(f"files in that folder: {len(data_files)}, {size / 1e6:.1f} MB" +
                   (f" (e.g. {data_files[0]['name'].rsplit('/', 1)[-1]})" if data_files else ""))
    parquet = next((f["name"] for f in data_files if f["name"].endswith(".parquet")), None)
    columns: list[dict] = []
    if parquet:
        import pyarrow.parquet as pq
        with fs.open(parquet) as fh:
            pf = pq.ParquetFile(fh)
            d.lines.append(f"columns (from {parquet.rsplit('/', 1)[-1]}, {pf.metadata.num_rows:,} rows):")
            for f_ in pf.schema_arrow:
                columns.append({"column": f_.name, "type": str(f_.type)})
                d.lines.append(f"  {f_.name:32} {f_.type}")
            sample = pf.read_row_group(0).slice(0, SAMPLE_ROWS).to_pylist() if pf.num_row_groups else []
        d.lines.append(f"sample ({len(sample)} rows):")
        d.lines += ["  " + ", ".join(f"{k}={_short(v)}" for k, v in r.items()) for r in sample]
        glob = "/".join([path, *(["*"] * (len(keys) + len(extra))), "*.parquet"])
        d.lines.append(f"read it (DuckDB): s3_setup(con, store=\"{store}\"), then read_parquet(store_path(\"{store}\", "
                       f"\"{glob}\"){', hive_partitioning=true' if keys else ''})" +
                       (" -- or the files the notes say to read" if extra else ""))
    d.lines += _notes(store)
    d.data = {"store": store, "path": path, "partitions": keys, "columns": columns, "example_folder": f"s3://{here}"}
    return d


# --- everything at a glance --------------------------------------------------------------------------------------

def _overview() -> Description:
    from .credentials import STORE_REGISTRY, SOURCE_REGISTRY, _registered, list_sources, list_stores
    d = Description("What you can read (describe(\"<name>\") for more):")
    d.lines.append("sources (databases outside the platform, read-only):")
    for s in list_sources():
        e = _registered(SOURCE_REGISTRY, s)
        try:
            con, kind = _connect(s)
            try:
                tables = _tables(con, kind)
            finally:
                con.close()
            schemas: dict[str, int] = {}
            for t in tables:
                schemas[t[0]] = schemas.get(t[0], 0) + 1
            what = ", ".join(f"{k} ({v})" for k, v in schemas.items())
            d.lines.append(f"  {s} ({e.get('kind')}): {len(tables)} tables in {what}")
        except Exception as ex:  # noqa: BLE001
            d.lines.append(f"  {s} ({e.get('kind')}): not reachable now ({str(ex).splitlines()[0][:100]})")
        if e.get("description"):
            d.lines.append(f"    {e['description']}")
    d.lines.append("stores (object stores outside the platform, read-only):")
    for s in list_stores():
        e = _registered(STORE_REGISTRY, s)
        d.lines.append(f"  {s}: s3://{e.get('bucket')}/{e.get('prefix', '')}" +
                       (f" -- {e['description']}" if e.get("description") else ""))
    d.lines.append("sandbox (postgres): curated (what pipelines publish), team (shared), "
                   f"{_own_schema() or 'your own schema'} (yours):")
    try:
        con, kind = _connect(None)
        try:
            for schema in (*SANDBOX, _own_schema()):
                if schema:
                    ts = _tables(con, kind, schema)
                    d.lines.append(f"  {schema}: " + (", ".join(t[1] for t in ts) or "(empty)"))
        finally:
            con.close()
    except Exception as ex:  # noqa: BLE001
        d.lines.append(f"  not reachable now ({str(ex).splitlines()[0][:100]})")
    notes = sorted(p.stem for p in NOTES.expanduser().glob("*.md")) if NOTES.expanduser().is_dir() else []
    d.lines.append("team notes on the data: " + (", ".join(f"catalog/{n}.md" for n in notes) if notes else
                                                 "none yet (~/projects/catalog/<name>.md)"))
    d.data = {"sources": list_sources(), "stores": list_stores(), "notes": notes}
    return d
