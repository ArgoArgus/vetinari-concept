# playground/projects

The team's pipelines, apps and widgets. It starts empty (no sources are
assumed): what the team builds here is what runs. What is on `main` runs:

- `apps/`: marimo apps, served at `https://apps.<domain>`. The
  app server pulls `main` every 10 seconds.
- `pipelines/`: the Dagster project, at `https://dagster.<domain>`.
  Every merge to `main` rebuilds the pipelines image and Dagster reloads it.
- `widgets/`: embeddable widgets, at `https://widgets.<domain>`, live
  within about 20 seconds of a merge; `widgets/README.md` covers them, the
  datasets maps draw and showing customers (tenants) their own data.
- `catalog/`: the team's notes on each source, store and table (`describe()`
  prints them).
- `Dockerfile`: the pipelines image (`FROM` the platform's pipeline base).
- `.gitea/workflows/pipelines-image.yaml`: when the pipelines image is built (every merge to main that changes the pipelines; the build itself is the platform's).

`main` is protected: changes arrive through a pull request (in the demo you
can merge your own; production would require a reviewer).

## From a notebook to an app or a pipeline

You have a clone in JupyterLab at `~/projects` (made when your server
starts). Git knows who you are and gets your token from OpenBao, so there are
no passwords to type.

1. Start from a template, in a JupyterLab terminal:

   ```bash
   cd ~/projects
   git switch -c my-change
   copier copy /opt/playground/templates/marimo-app .       # -> apps/<name>.py
   copier copy /opt/playground/templates/pipeline-asset .   # -> pipelines/pipelines/assets/<name>.py
   ```

2. Fill it in. A marimo notebook you already have is an app as it is: copy
   it into `apps/`. Open it in marimo from JupyterLab to try it.
3. Mind the identities: apps read the registered sources and stores, and
   `curated` and `team`, and write nothing; pipelines write `curated` (as
   `pipelines`). Neither can see your personal schema or bucket. Test what
   you built as the platform runs it, from a notebook:
   `from playground_helpers import check; check("~/projects/apps/<name>.py")`
   (or a file in `widgets/` or `pipelines/pipelines/assets/`; an asset writes
   to your own schema, through `target_schema()`).
4. Commit and push your branch, with the git panel on the left or in the
   terminal (`git add -A && git commit -m "..." && git push -u origin my-change`).
5. Open a pull request at
   <https://git.<domain>/playground/projects/pulls> and merge it.
6. Once it's merged, the app shows up in the gallery within
   about 15 seconds; a pipeline change shows up in Dagster once its image
   has been rebuilt (a minute or two).
