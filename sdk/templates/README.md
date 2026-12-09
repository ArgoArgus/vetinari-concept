# Templates

Copier templates for the projects repository (`playground/projects` in Gitea).
They are in the notebook image at `/opt/playground/templates`. Run them from
the root of your clone (`~/projects` in JupyterLab):

```bash
cd ~/projects
copier copy /opt/playground/templates/marimo-app .       # apps/<name>.py
copier copy /opt/playground/templates/pipeline-asset .   # pipelines/pipelines/assets/<name>.py
copier copy /opt/playground/templates/widget .           # widgets/<name>.py
```

Then commit on a branch, push, and open a pull request in Gitea. See the
projects repository's README for the whole flow.

## widget

```bash
copier copy --defaults -d widget_name=station_card -d param_name=station_id -d param_type=str -d example=42 \
    /opt/playground/templates/widget ~/projects       # widgets/<name>.py
```

`param_type` is `str` (the default), `int` or `uuid`; `example` must be a
value of that type. `-d scope=<kind>` makes it tenant-safe: the id is then
checked against each tenant's grants by that scope kind, declared in
`widgets/scopes.py` (see `widgets/README.md`, "Tenants").

A widget is a Python function that reads data (sources, stores, curated) and
returns built-in blocks; the widget server at `https://widgets.<domain>`
hosts it and any web page shows it with `<pg-widget>`. The template's query
runs as it is (it shows the example id), so `check(...)` passes before you
replace it with yours. The skill `build-widget` in the projects repository
walks Claude Code through it.

## pipeline-asset

```bash
copier copy --defaults -d asset_name=station_daily -d source=transit \
    /opt/playground/templates/pipeline-asset ~/projects   # pipelines/pipelines/assets/<name>.py
```

`source` is `curated` (the default: other assets' tables) or a registered
source's name. The template's query runs as it is (it counts tables), so
replace it with yours.

## marimo-app

```bash
copier copy --defaults -d app_name=station_explorer -d table=curated.station_daily \
    /opt/playground/templates/marimo-app ~/projects       # apps/<name>.py
```

The app starts from one table in `curated` or `team`, and says so on the page
while that table doesn't exist yet.
