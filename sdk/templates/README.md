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
copier copy --defaults -d widget_name=site_card -d param_name=site_id -d param_type=int -d example=17 \
    /opt/playground/templates/widget ~/projects       # widgets/<name>.py

`param_type` is `uuid` (the default, for warehouse ids such as a location's), `int` or
`str`; `example` must be a value of that type.
```

A widget is a Python function that reads data (sources, stores, curated) and
returns built-in blocks; the widget server at widgets.playground.localhost
hosts it and any web page shows it with `<pg-widget>`. Try it with
`playground_helpers.widgets.run(...)` in a notebook first. The skill
`build-widget` in the projects repository walks Claude Code through it.
