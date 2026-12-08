---
name: build-pipeline
description: Build a Dagster pipeline asset for the Data Playground (a module in pipelines/pipelines/assets/ that reads sources, stores or curated and writes a table to curated, daily or on demand). Use when someone asks for a pipeline, an asset, a scheduled job, a table in curated, or data that has to be prepared, joined, aggregated or enriched (LLM) before an app or widget can show it quickly.
---

# Building a pipeline asset

A pipeline asset is a function in `pipelines/pipelines/assets/<file>.py` that
Dagster runs as the `pipelines` identity: it reads sources, stores and
`curated`, and writes its own table(s) to `curated`, where apps, widgets and
everyone can read them. Dagster loads every module in that folder; nothing
else needs changing. It runs daily at 06:00 (`all_assets_job`: every group
except `rugby`) or when someone clicks Materialize in https://dagster.playground.localhost.

**Choose it** when a live query would be slow or repeated (country-wide
counts, several days of the motion store, joins across sources), when the
result needs an LLM, or when an app or widget needs a table that doesn't
exist yet. A district-sized query that takes a second or two can stay live
in the widget or app instead.

## Where you work

Through the **playground-jupyter** MCP server, in the person's kernel and
their clone at `~/projects` on the server (CLAUDE.md, "Where things run").
Files in this local folder don't run.

## Steps

0. **Start from an up-to-date clone**: `from playground_helpers import update_projects; update_projects()`.

1. **Pin down the ask** in one or two questions at most (skip what they said):
   what one row of the output is (an outlet, an area and day, a match...), its
   columns, which data it comes from, and how fresh it must be (daily, or on
   demand). Name the asset and its table the same: lowercase with underscores.

2. **Find the data** with `execute_code`, starting from nothing:
   ```python
   from playground_helpers import describe
   describe()                         # every source, store and sandbox schema
   describe("warehouse")              # a source's tables; describe("warehouse.<table>") for one table
   describe("motion/<dataset>")       # a store's layout, columns and sample rows
   describe("curated")                # what pipelines already publish (reuse it: deps=[...])
   ```
   Each prints the team's notes from `catalog/<name>.md` under the structure:
   read them, they hold the joins, codes and traps. Prototype the query in the
   kernel with a `LIMIT` or one small area, and time it.

3. **Write the asset.** Scaffold from the clone's root, or follow
   `pipelines/pipelines/assets/bread.py` (a warehouse query) or `rugby.py`
   (several assets, the motion store, partitions, an LLM):
   ```python
   import pathlib, subprocess
   subprocess.run(["copier", "copy", "--defaults", "-d", "asset_name=<name>", "-d", "source=<warehouse|curated>",
                   "-d", "description=<one sentence>", "/opt/playground/templates/pipeline-asset",
                   str(pathlib.Path("~/projects").expanduser())], check=True)
   ```
   Rules:
   - Write the asset's own tables through `schema = target_schema()`:
     `sb."{schema}".<table>` with `duckdb_with_sandbox()`, or
     `"{schema}".<table>` with psycopg. It is `curated` in Dagster and the
     person's own schema in a notebook, which is what makes step 4 possible.
   - Read upstream assets from `sb.curated.<table>` and list them in
     `deps=[...]`; read sources with `source_creds("<source>")`, stores with
     `s3_setup(con, store="<store>")`.
   - Drop and create the table (or delete and insert one partition), and
     return `dg.MaterializeResult(metadata={"rows": ...})`.
   - Don't add `from __future__ import annotations` (Dagster then can't see
     the `context` type). Set `SET memory_limit = '2GB'` in DuckDB for big reads.
   - The motion store: use `pipelines/sources/motion.py` (`motion_day_files`),
     never a glob (see `catalog/motion.md`). LLM calls: `llm_chat(...)`.

4. **Test it as Dagster will run it**, and fix until it says `ok`:
   ```python
   from playground_helpers import check
   check("~/projects/pipelines/pipelines/assets/<file>.py")              # ::<asset> for one of several
   check("~/projects/pipelines/pipelines/assets/<file>.py::<asset>", partition="<key>")
   ```
   It materialises the asset in the kernel into the person's own schema and
   shows the metadata, or the first error with its line and a hint. Then look
   at the result: `query` it from `"<user>".<table>` (the person's schema) and
   check the row count, a few rows, nulls and duplicates of the key.

5. **Write down what you learnt**: add the new table to `catalog/curated.md`
   (one line: what a row is, which asset), and anything non-obvious about the
   sources to their notes (`catalog/<source>.md`).

6. **Deliver**:
   ```python
   from playground_helpers import deliver
   deliver(["pipelines/pipelines/assets/<file>.py", "catalog/curated.md"], "<title>",
           "<what the table holds, from what; check() result and row count>\n\n"
           "After merging: materialise it once in Dagster (Assets -> <asset> -> Materialize).")
   ```
   Give the person the link it returns.

7. **Merge only when the person says so.** Dagster picks the merged asset up
   within a few minutes (its image is rebuilt from main); then it has to be
   materialised once before apps and widgets see the table.

## Don'ts

- Don't write `curated`, `entitlements` or tenant schemas by name: through
  `target_schema()` only.
- Don't paste values into SQL: placeholders (`%s`, `?`) only.
- No pip installs or downloads: pods have no internet; the pipeline image has
  a fixed set of packages (pandas, duckdb, psycopg, dlt, geopandas, h3...).
- Nothing personal from a source into curated without the person confirming
  it may be shared: curated is readable by every app and widget.
