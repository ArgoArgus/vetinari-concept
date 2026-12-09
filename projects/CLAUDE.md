# Working on playground/projects with Claude Code

This repository holds the team's Dagster pipelines (`pipelines/`), marimo
apps (`apps/`) and embeddable widgets (`widgets/`). What is on `main` runs:
apps are served at https://apps.<domain> and widgets at
https://widgets.<domain> within seconds of a merge, and every
merge rebuilds the pipelines image for https://dagster.<domain>.

## Where things run

You run on the person's computer; the data lives in the cluster and is only
reachable from there. Two MCP servers reach into the person's own notebook
server, as that person:

- **playground-jupyter**: their JupyterLab. Run Python in a kernel
  (`execute_code`), and list, read, edit and run notebooks and files.
- **playground-marimo**: the marimo editor in their JupyterLab. List the open
  marimo notebooks and run code in their kernels. It only sees notebooks the
  person has open in the browser.

Explore, prototype and test through these. Write files into the person's
clone at `~/projects` on the server (in a kernel: `pathlib.Path("~/projects").expanduser()`),
and deliver with git from there (see below). This local folder is for reading
the conventions and the existing code; changes made here don't run. `git pull`
here brings it up to date; git logs in with the person's token from OpenBao,
but the first pull in a session asks the person for their Keycloak password,
which you can't answer: if it fails for that reason, ask them to run
`git pull` once in their terminal.

## Getting at data (playground_helpers)

Nobody types passwords: the helpers read each identity's credentials from
OpenBao.

```python
from playground_helpers import (list_sources, list_stores, source_creds, s3_setup, store_path,
                                sandbox_url, llm_chat, basemap)
describe()                            # what every source, store and sandbox schema holds;
describe("<source>.<table>")          #   one table or store folder: columns, keys, samples, team notes
list_sources(), list_stores()        # what is registered
source_creds("<source>").dsn          # read-only login (psycopg, DuckDB ATTACH ... (TYPE postgres))
source_creds("<source>").url          # SQLAlchemy / pandas
con = s3_setup(duckdb.connect())      # the platform's own buckets (team, curated, user-<you>)
s3_setup(con, store="partner")        # a registered outside bucket
con.sql(f"SELECT * FROM '{store_path('partner', '*.parquet')}' LIMIT 10")
sandbox_url()                          # the sandbox Postgres as this identity
basemap("light").plotly_layer()        # map tiles (Mapbox; CARTO if no token)
```

Files people upload (CSV, TSV, Excel, Parquet) are in their buckets: their
own `user-<user>`, or the shared `team`. Read them with the `playground://`
filesystem, which brings the caller's keys (no storage options needed):
`pd.read_csv("playground://user-<user>/sales.csv")`, `pd.read_excel(...)`,
or in DuckDB after `s3_setup`: `SELECT * FROM read_xlsx('s3://team/x.xlsx')`.
List them with `fsspec.filesystem("playground").ls("user-<user>")`.

DuckDB needs `LOAD postgres` / `LOAD httpfs` / `LOAD excel` (preinstalled;
pods have no internet, so nothing can be pip-installed or downloaded).

## Identities decide what is allowed

| Who                     | Reads                                           | Writes                       |
| ----------------------- | ----------------------------------------------- | ---------------------------- |
| a person (notebook)     | sources, stores, `team`, `curated`, own schema  | own schema, `team`, own bucket |
| a pipeline (Dagster run) | sources, stores, `team`, `curated`             | `curated`, the curated bucket |
| an app                  | sources, stores, `team`, `curated`              | nothing                      |
| a widget (widget server) | sources, stores, `curated` (not `team`)        | nothing                      |

So an app can read a source or store live (read-only), or `curated` data a
pipeline asset has shaped; it can't read anyone's own schema or bucket. A
widget can read sources and stores live (read-only), but not `team` or
anyone's own schema or bucket. When testing in the person's kernel, write to their own schema
(`<user>.<table>`), never `curated` (it's refused anyway).

## Starting point

The repository starts empty: no sources registered, nothing in `curated`, no
apps, widgets or assets. `describe()` shows what there is now; build on that,
and add a note to `catalog/` for every source or table you come to understand.

## Building

- **Pipeline asset**: one module in `pipelines/pipelines/assets/` (Dagster
  loads every module there; no other change). Start from
  `copier copy --defaults -d asset_name=<name> /opt/playground/templates/pipeline-asset ~/projects`
  (the template shows the pattern): `duckdb_with_sandbox()` (`pipelines/sandbox.py`)
  attaches the sandbox as `sb`; write the asset's own tables to `sb."{schema}".<table>` with
  `schema = target_schema()` (curated when Dagster runs it, the person's own
  schema in a notebook, so it can be tested there), read upstream assets from
  `sb.curated.<table>`, and return `dg.MaterializeResult(metadata={...})`. Don't add
  `from __future__ import annotations` to asset modules (Dagster can't then
  see the `context` type).
- **App**: one marimo file in `apps/`. Start from
  `copier copy --defaults -d app_name=<name> /opt/playground/templates/marimo-app ~/projects`
  (the template shows the pattern). Read with `psycopg.connect(sandbox_url())`;
  convert `datetime.date` columns with `pd.to_datetime` before Altair. Keep
  it to `curated` and `team`. For maps use Plotly `px.scatter_map(...,
  map_style="white-bg")` with `fig.update_layout(map_layers=[basemap().plotly_layer()])`
  and show it with `mo.ui.plotly` (the viewer's browser loads the tiles).
- **Widget**: use the `build-widget` skill (`.claude/skills/build-widget/`):
  one function in `widgets/` returning blocks, tested with
  `playground_helpers.widgets.run(...)` in the person's kernel, delivered
  with a gallery preview link in the pull request.
  Widgets shown to customers (tenants) are scoped by the team's own
  dimensions, declared in `widgets/scopes.py`: see `widgets/README.md`
  ("Tenants") before making one tenant-safe.
- Pipelines and apps have skills too: `build-pipeline` and `build-app`. All
  three start the same way, from nothing known about the data:
  `update_projects()`, then `describe()` to see what the sources, stores and
  sandbox hold (with the team's notes in `catalog/`), and end with `check()`
  and `deliver(paths, title, body)`, which opens the pull request.
- **Test** in the person's kernel before delivering, with one call for any of
  the three: `from playground_helpers import check`, then
  `check("~/projects/<apps|widgets|pipelines/pipelines/assets>/<name>.py")`.
  The folder picks the test, and each runs as the platform will:
  - app: every cell as the app server runs it (sources, stores, curated and
    team; the person's own schema and bucket refused);
  - widget: rendered as the widget server does, with its example params
    (`check(path, <param>=...)` for others, `path::<name>` for one of several);
    `check(...).png()` returns a picture of it, which you can look at through
    MCP;
  - asset: materialised by Dagster in the kernel, writing to the person's own
    schema (`path::<asset>` for one of several, `partition=` for a partition;
    the last one otherwise). Query the result there.

  It prints `ok` with what it produced, or `FAILED` with the first error, the
  line in the file and a hint; it never raises for a failure in the code, so
  read its text (through MCP too) and fix until it is `ok`. A plain run in the
  kernel has the person's wider access, so it can pass where the platform fails.

## Delivering

`main` takes changes only through a pull request. From a kernel, in one call:
`deliver(["widgets/x.py", ...], "<title>", "<body>")` (from `playground_helpers`)
makes the branch `<user>/<title slug>`, commits only those paths, pushes and
opens the pull request, returning its link; `update_projects()` before new
work puts the clone on an up-to-date `main`. By hand:

```python
import subprocess
def git(*a): return subprocess.run(["git", "-C", str(projects), *a], capture_output=True, text=True)
git("switch", "-c", f"{user}/<topic>"); git("add", "-A"); git("commit", "-m", "<what and why>")
git("push", "-u", "origin", "HEAD")   # prints the link to open the pull request
```

git in the pod already knows the person and gets their token from OpenBao.
To open the pull request without the browser, use Gitea's API with the same
token (`bao kv get -mount=kv -field=token playground/git/<user>`):
`POST http://gitea.vetinari.svc:3000/api/v1/repos/playground/projects/pulls`
with `{"head": "<branch>", "base": "main", "title": ..., "body": ...}` and
header `Authorization: token <token>`. In the demo no approval is needed: the
person (or you, if they ask) can merge it with
`POST .../pulls/<number>/merge` and `{"Do": "merge", "delete_branch_after_merge": true}`.

After the merge, the pipeline's new asset has to be materialised once in
Dagster (Assets → the asset → Materialize) before an app on top of it has
data.
