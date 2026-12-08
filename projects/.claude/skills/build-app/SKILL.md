---
name: build-app
description: Build a marimo app for the Data Playground (an interactive page in apps/ with charts, maps, tables and filters that the team opens in the app gallery). Use when someone asks for an app, a dashboard, an interactive report or a tool for people in the team. For something another product embeds, build a widget instead (build-widget); for data that must be prepared first, a pipeline (build-pipeline).
---

# Building an app

An app is one marimo notebook in `apps/<name>.py`. Once merged it is in the
gallery at https://apps.playground.localhost within ~15 seconds, run by the
app server as its own identity, which reads the registered sources and
stores, `curated` and `team`, and writes nothing. It never sees the person's
own schema or bucket: what works in their notebook can fail in the gallery,
which is why step 4 matters.

## Where you work

Through the **playground-jupyter** MCP server, in the person's kernel and
their clone at `~/projects` on the server. Files in this local folder don't
run. (The **playground-marimo** server only reaches notebooks the person has
open in marimo.)

## Steps

0. **Start from an up-to-date clone**: `from playground_helpers import update_projects; update_projects()`.

1. **Pin down the ask** in one or two questions at most (skip what they said):
   who uses it and what they decide with it, the controls (country, date
   range, a search...), and the views (figures, charts, a map, a table).

2. **Find the data** with `execute_code`:
   ```python
   from playground_helpers import describe
   describe()                         # every source, store and sandbox schema
   describe("warehouse.<table>")      # columns, keys, sample rows, and the team's notes
   describe("curated")                # tables pipelines already prepared
   ```
   Read the notes (`catalog/<name>.md`) printed with them. Time the queries
   the app will run with real filter values: each interaction should answer in
   a second or two. Slower (country-wide aggregates, many days of motion data)
   belongs in a pipeline asset first: build it with the build-pipeline skill,
   then read its table from `curated`.

3. **Write the app.** Scaffold it, or copy the closest app in `apps/`
   (`bread_outlets.py`: a chart and filters; `rugby_bars.py`: a map;
   `widgets_in_an_app.py`: the team's widgets inside an app):
   ```python
   import pathlib, subprocess
   subprocess.run(["copier", "copy", "--defaults", "-d", "app_name=<name>", "-d", "title=<Title>",
                   "-d", "table=<curated.table>", "/opt/playground/templates/marimo-app",
                   str(pathlib.Path("~/projects").expanduser())], check=True)
   ```
   marimo rules: every cell is a function; each variable is defined in one
   cell only (prefix cell-private names with `_`); controls are `mo.ui.*`
   (`mo.ui.dropdown`, `mo.ui.date_range`, `mo.ui.text`) and the cells that
   use `.value` re-run when they change. Reading data:
   - `curated` and `team`: `psycopg.connect(sandbox_url())`;
   - a source: `psycopg.connect(source_creds("warehouse").dsn)`;
   - a store: `s3_setup(con, store="<store>")` in DuckDB.
   Charts: Altair; cast int64 counts to float (they reach the browser as
   BigInt, which Vega can't plot), convert dates with `pd.to_datetime`, and
   don't use `cornerRadiusEnd` (marimo 0.25 draws no bars). Maps: Plotly
   `px.scatter_map(..., map_style="white-bg")` with
   `fig.update_layout(map_layers=[basemap().plotly_layer()])`, shown with
   `mo.ui.plotly`.

4. **Test it as the app server will run it**, and fix until it says `ok`:
   ```python
   from playground_helpers import check
   check("~/projects/apps/<name>.py")
   ```
   It runs every cell with the app server's access and shows the first error
   with its line and a hint ("permission denied for schema <user>" means the
   app reads the person's own data: move it to `team`, or build a pipeline).

5. **Write down what you learnt** about the data in `catalog/<name>.md`.

6. **Deliver**:
   ```python
   from playground_helpers import deliver
   deliver(["apps/<name>.py"], "<title>", "<who it is for, what it shows, from which data; check() ok>")
   ```
   Give the person the link. Merge only when they say so; the app then shows
   in the gallery at https://apps.playground.localhost.

## Don'ts

- No writes from an app: it can't (no table, no file). Data an app needs
  prepared comes from a pipeline asset.
- No personal data or the person's own schema or bucket in an app: everyone
  in the team can open it.
- No pip installs or downloads: the app server has the notebook image's
  packages and no internet.
