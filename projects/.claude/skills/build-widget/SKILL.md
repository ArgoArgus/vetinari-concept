---
name: build-widget
description: Build an embeddable widget for the Data Playground (a Python function in widgets/ that shows data for an id or a selection, embeddable in any web app with <pg-widget>). Use when someone asks for a widget, an embeddable view, a card or panel for another app, or "something our app can show for a customer, a place or an order".
---

# Building a widget

A widget is a Python function in `widgets/<file>.py` of this repository. It
takes parameters (usually an id), reads data, and returns built-in blocks
(`Kpi`, `Chart`, `Table`, `Map`, `List`, `Carousel`, `Text`). On `main` it is live at
https://widgets.<domain> within ~20 seconds of the merge, and any
web app shows it with:

```html
<script type="module" src="https://widgets.<domain>/embed.js?key=<embed key>"></script>
<pg-widget name="<widget-name>" station-id="<id>" theme="auto"></pg-widget>
```

Read `reference.md` (next to this file) for the full API. The existing
widgets in `widgets/` are good models, once there are some.

## Where you work

As for everything in this repo (see CLAUDE.md): explore, write and test through
the **playground-jupyter** MCP server, in the person's kernel and their clone
at `~/projects` on the server. Files in this local folder don't run.

## Steps

0. **Start from an up-to-date clone**: `from playground_helpers import update_projects; update_projects()`.

1. **Pin down the ask** in one or two questions at most: which id the widget is
   about (a customer id, a place, a region...), what the viewer should
   learn from it, and roughly which blocks (figures, a chart, a table, a map).
   If the person already said, don't ask. Decide its place in the catalogue:
   `category` (the team's own: reuse an existing one when it fits), `kind`
   (`picker`: people select something in it; `detail`: about one thing, by
   id; `summary`: figures for a set or an area), a few `tags`, and `emits` if
   clicks in it should drive other widgets. Look at the existing widgets in
   that category first: reuse their parameter names (the same `<thing>_id`
   for the same thing) so the new widget composes with them, and take the
   filters the widgets over the same data take (`region`, a type...), optional.
   reference.md, "Widgets in dashboards", has the rules a widget keeps to work
   in dashboards; follow them.

2. **Find the data** with `execute_code`:
   ```python
   from playground_helpers import describe
   describe()                         # every source, store and sandbox schema
   describe("<source>")               # a source's tables; describe("<source>.<table>"): columns, keys, samples
   describe("curated")                # tables pipelines already prepared
   ```
   Read the team's notes printed with them (`catalog/<name>.md`): joins,
   codes and traps. Try the queries with `query(...)` from
   `playground_helpers.widgets`.
   Widgets may read every source and store, and `curated`; **not** `team`, the
   person's own schema or bucket (the server can't). Pick an `example` id that
   has data, and check the queries for one id are fast (an index on the id; a
   few seconds at most).

3. **Scaffold** in the kernel, from the clone's root:
   ```python
   import pathlib, subprocess
   subprocess.run(["copier", "copy", "--defaults", "-d", "widget_name=<name>", "-d", "param_name=<id_name>",
                   "-d", "param_type=<int|str|uuid>", "-d", "example=<id>", "-d", "source=<source>",
                   "-d", "scope=<scope kind, or leave out>", "/opt/playground/templates/widget",
                   str(pathlib.Path("~/projects").expanduser())], check=True)
   ```
   `scope=<kind>` when customers' (tenants') pages should show it: the id is
   then checked against each tenant's grants by that scope kind, declared in
   `widgets/scopes.py` (declare it there first if it is new; see
   `widgets/README.md`, "Tenants"). A tenant widget may also read the tenant's own files (staff upload them to
   `tenants/tenant_<id>/`): `tenant_file("fleet.csv")` in `query("duckdb", ...)`, joined with curated data if
   useful, and `tenant_files=["fleet.csv"]` on `@widget` so tenants without that file aren't offered it
   ("A tenant's own files" in the README). Then write the widget into `~/projects/widgets/<name>.py` (replace
   the template's placeholder query and lookup). (Prototyping in the person's marimo notebook first is fine: `run(fn)` draws a widget defined in a
   cell, and `save_widget(fn, "<group>/<name>.py")` writes it here.) One widget per file; one that belongs with others
   goes in their folder (`widgets/<group>/<name>.py`), importing what they share from its `_<group>.py`
   (`widgets/README.md`). When there is nothing to
   show, return `Empty("why")`: host pages can hide an empty widget. Keep heavy lifting in SQL;
   aggregate before returning (10,000 rows per query at most).

4. **Test exactly as the server will run it**, and iterate until clean:
   ```python
   from playground_helpers.widgets import run
   r = run("~/projects/widgets/<name>.py", lookups=True)        # uses the example
   r = run("~/projects/widgets/<name>.py", <id_name>=<another id>)
   ```
   `run()` prints a summary (blocks, ms, size) and any warnings. In a notebook
   it reads curated as the widget server does, so a query that only works
   with the person's own rights fails here too. Fix warnings; keep a render
   under ~5 s (set `@widget(timeout=..., cache=...)` for slow outside sources).
   `r` shows the widget drawn when it is the last line of a JupyterLab cell.
   `check("~/projects/widgets/<name>.py", <id_name>=...)` does the same test
   and reports `ok`, or `FAILED` with the line and a hint, without raising.
   Its warnings include how the widget connects to the others (an emitted
   name no widget takes, an id nothing can give it, a name that means
   something else elsewhere): fix those too.

   **Look at it.** End the code you run with `r.png()` (or `check(...).png()`):
   through MCP you get the widget as a picture, as a page would draw it
   (`theme="dark"` for the dark theme, `width=` in pixels). Check the layout
   reads well (labels, empty spaces, chart scales, both themes) and fix it,
   at a drawer's width too (`width=380`).
   Map layers from registered tile servers are drawn; the caption names
   anything left out (Mapbox's basemap, which pods can't reach). If the
   picture has problems (`.errors`, also in the caption: a layer that didn't
   load, a script error), fix them before delivering: "ready" alone isn't
   enough for a map.

   A map with more than 5,000 points draws a
   registered curated parquet with `Tiles("curated", <dataset>)`: see
   reference.md, "More points than a map's 5,000". The dataset's pipeline
   asset has to be merged and materialised first.

5. **Deliver**, with what you learnt about the data added to `catalog/<name>.md`:
   ```python
   from playground_helpers import deliver
   d = deliver(["widgets/<name>.py"], "<Widget title> widget",
               "<what it shows, for which id; check() ok>\n\nPreview: https://widgets.<domain>/w/"
               "<widget-name>?_ref=<user>/<slug of the title>&<id_name>=<example>")
   ```
   The branch is `<user>/<the title in lowercase with dashes>` (`d.branch`);
   the preview link runs that branch's version in the gallery (it needs their
   sign-in). Give the person both links.

6. **Merge only when the person says so**, then point them at
   `https://widgets.<domain>/w/<widget-name>` (live within ~20 s),
   where the "Embed it" panel has snippets for plain HTML, React and Razor. A
   web app needs an embed key for its origin:
   `task ctl -- add-embed <app> --origin <https://app> --widget <widget-name> --tenant` (customers' pages; `--unscoped` only for internal tools)
   (a platform admin runs it).

## Don'ts

- No HTML or JavaScript in widgets: return blocks. For a chart the blocks
  can't express, pass a raw ECharts option (`Chart(..., option={...})`).
- Don't invent a new name for something another widget already takes or
  emits, and don't make a filter required: dashboards wire widgets by name.
- Don't paste values into SQL: `%(name)s` placeholders only (`%%` for a literal `%`).
- Don't read `team` or personal data: if the data isn't in a source or
  curated, a pipeline asset has to put it in curated first.
- Everything a widget shows can end up on other teams' pages: no personal
  data beyond what the requester confirmed is fine to show.
