# Data Playground demo

A proof of concept of the Data Playground: notebooks, a SQL sandbox, object
storage, pipelines, apps and an LLM gateway, wired together with one sign-in
(Keycloak) and one secret store (OpenBao). It is a set of Helm charts
(`charts/`) installed into one namespace, `vetinari`: on a local k3d cluster
by Tilt, and on the shared dev cluster by Helmsman (below). `DEMO.md` has the
10-minute walkthrough and every difference from production.

It starts clean: no sources, data, pipelines, apps or widgets. The team adds
them through the projects repository (`projects/` seeds it) and
`task ctl -- add-source`; a demo set to seed example data and widgets is
for later. `OUTSTANDING.md` lists what is still open.

## Prerequisites

- Docker (Docker Desktop, OrbStack or Colima) and [devbox](https://www.jetify.com/devbox).
  Every other tool (k3d, ctlptl, kubectl, helm, tilt, task, mkcert, uv, bao,
  psql, ...) is pinned in `devbox.json`.
- Memory: about 7 GiB for the cluster with everything up and one notebook
  server running (see "Measured resources"). Smaller subsets are below.
- Optional: an Anthropic API key. Without one, the LLM gateway's
  `chat-default` endpoint answers from a small stub.

## Bring it up

```bash
devbox shell
export ANTHROPIC_API_KEY=...   # optional; read by Tilt, written to OpenBao, never to disk or a Helm value
task up                        # creates the k3d cluster (ctlptl), then `tilt up`
```

Tilt builds the images and installs the charts in order (`charts/vetinari-*`,
next section but one); each chart's setup steps run in the cluster as Helm
hook Jobs. On the workstation Tilt only makes the certificate, sets the
CoreDNS key and puts your Anthropic and Mapbox keys into OpenBao.

`task up` is for the first bring-up: `ctlptl apply` can delete and recreate
a cluster that no longer matches `deploy/local/cluster.yaml`, volumes and all.
Afterwards use `task stop` to free the workstation's memory and `task start` to
bring the same cluster back (it never creates or recreates one).

### If the cluster won't start

The cluster is one k3d node, `k3d-playground-server-0`, on the
`k3d-playground` Docker network. Nothing sets its address: Docker assigns
one when the cluster is made (`docker inspect k3d-playground-server-0`
shows it), so it differs between machines. But it must not change
afterwards, because k3s's embedded etcd and the Node object remember it, and
Docker only holds an address while its container runs. So:

- **"Address already in use" when the node starts**: the node has a fixed
  address (set by the `docker network connect --ip` recovery below), and
  another container took it while the node was stopped (typically k3d's
  helper `k3d-playground-tools`, which `k3d cluster start` starts first).
  `task start` avoids this by starting the node itself; by hand:
  `docker stop k3d-playground-tools`, then start the node.
- **The API answers EOF or connection refused**: the load balancer still
  has an old address; `docker restart k3d-playground-serverlb`.
- **The load balancer keeps restarting** (`docker logs k3d-playground-serverlb`:
  `host not found in upstream "k3d-playground-agent-0:443"`): its node list,
  `/etc/confd/values.yaml` in that container, names a node that no longer
  exists. `task start` drops such names before starting it; by hand, copy the
  file out with `docker cp`, delete those lines, copy it back and start the
  container. Remove nodes with `k3d node delete`, which updates the list.
- **The server container is up but k3s exits** ("this server is not a member
  of the etcd cluster"): the node came back with another address (Docker gave
  its old one to another container, or a Docker restart reshuffled them). Run
  k3s once with its usual arguments plus `--cluster-reset` in the server
  container, reconnect it to the network with
  `docker network connect --ip <its address>` (which fixes the address from
  then on), and patch the Node's `status.addresses` to that address while the
  API is up.

None of these needs `task up` or `task reset`, which can recreate the
cluster and lose its volumes.

The Tilt UI is at <http://localhost:10350>. The first bring-up pulls and
builds several GB of images; on a slow disk that takes a while. When every
resource is green, run `task check`.

Some systems don't resolve `*.localhost` subdomains for command-line tools
(browsers always do): `task hosts` prints `/etc/hosts` lines, and
`task hosts INSTALL=1` adds them.

## URLs and logins

| What        | URL                                     | Notes                                       |
| ----------- | --------------------------------------- | ------------------------------------------- |
| Home        | https://home.playground.localhost       | start here: links to everything below, per person |
| JupyterHub  | https://hub.playground.localhost        | notebooks (JupyterLab and marimo)           |
| CloudBeaver | https://sql.playground.localhost        | SQL in the browser                          |
| Dagster     | https://dagster.playground.localhost    | pipelines                                   |
| MLflow      | https://mlflow.playground.localhost     | experiments and runs                        |
| Apps        | https://apps.playground.localhost       | marimo apps                                 |
| Widgets     | https://widgets.playground.localhost    | embeddable widgets: gallery, previews, docs; developers: `/static/integration.html` (public) |
| Gitea       | https://git.playground.localhost        | the projects repository, `playground/projects` |
| Keycloak    | https://auth.playground.localhost       | sign-in                                     |
| OpenBao     | https://bao.playground.localhost        | secrets; root token (demo-only): `kubectl -n vetinari get secret openbao-root` |
| Sandbox     | `task sandbox`, then `localhost:5432`   | Postgres, `sslmode=require` (a port-forward) |

Demo users, passwords **demo-only**: `jaco` / `demo` (admin) and
`second` / `demo`. Database passwords come from OpenBao:
`bao read -field=password db-sandbox/static-creds/jaco` (in a JupyterLab
terminal, already signed in).

## Commands

| Command                       | What it does                                                                 |
| ----------------------------- | ---------------------------------------------------------------------------- |
| `task up`                     | create the cluster and registry (ctlptl), make the certificate, `tilt up` (first bring-up only) |
| `task start`                  | start the existing cluster and registry, keeping their volumes, then `tilt up` |
| `task stop`                   | stop the cluster and registry (volumes kept)                                  |
| `task down`                   | `tilt down`, then delete the cluster                                          |
| `task reset`                  | `down`, then `up`                                                             |
| `task test`                   | unit tests (helpers, playgroundctl, widget server), no cluster, seconds       |
| `task validate`               | static checks of the deployment, no cluster: charts (lint, render for both targets, schemas), Tiltfile, Helmsman file, shell scripts |
| `task check`                  | the end-to-end check (below); `task check -- --quick` skips the git workflow |
| `task ci`                     | headless: cluster, `tilt ci` with the stub LLM, then `task check`             |
| `task onboard USER=carol`     | onboard a person (`playgroundctl onboard`)                                    |
| `task ctl -- add-source …`    | register an outside database or bucket (below); `task ctl -- sources` lists them |
| `task ctl -- add-embed …`     | let a web app show widgets (below); `task ctl -- embeds` lists the keys       |
| `task ctl -- projects-sync`   | compare `projects/` here with Gitea's `main`: `--push` opens a pull request with the platform's guidance, `--pull` brings the rest here |
| `task ctl -- tenants [ID]`    | the tenants (`entitlements.tenants`) and their grants (below)                 |
| `task mcp [FOR=second]`       | connect your local Claude Code to your notebook server over MCP (below)       |
| `task hosts [INSTALL=1]`      | `/etc/hosts` lines for `*.playground.localhost`                               |
| `task sandbox`                | forward the sandbox Postgres to `localhost:5432`                              |
| `task dev:…`                  | the same against the shared dev cluster (next section but one)                |

## Subsets for smaller workstations

The playground is eight charts, installed in this order; each needs the ones
before it.

```bash
task up -- -- --only workspace         # tilt up -- --only workspace: base … workspace
task check -- --only 2-workspace       # checks only what is up
```

| Chart                | Adds                                                                                   | Check layer |
| -------------------- | -------------------------------------------------------------------------------------- | ----------- |
| `vetinari-base`      | our Traefik and every route, the wildcard Ingress, certificate and CA, NetworkPolicies  | `0-stand-ins` |
| (External Secrets)   | the upstream chart, its own release (it brings CRDs)                                    | `0-stand-ins` |
| `vetinari-secrets`   | OpenBao (persistent, unsealed by its static seal), its setup, External Secrets' store   | `0-stand-ins` |
| `vetinari-identity`  | Keycloak, the sandbox Postgres, SeaweedFS, OpenBao's platform setup, onboarding         | `1-identity-and-storage` |
| `vetinari-llm`       | MLflow and the LLM gateway (and its stub)                                                | `1-identity-and-storage` |
| `vetinari-workspace` | JupyterHub, oauth2-proxy, the home page, CloudBeaver, Gitea, the files page, the egress proxy | `2-workspace` |
| `vetinari-pipelines` | Dagster, and CI for the pipelines image (Gitea Actions and rootless BuildKit)           | `3-pipelines` |
| `vetinari-apps`      | the marimo app server                                                                   | `4-apps` |
| `vetinari-widgets`   | the widget server and its embed keys                                                    | `5-widgets` |

On k3d, Tilt also installs what a real cluster provides: an ingress
controller (Traefik in `kube-system`, standing in for the cluster's) and the
CloudNativePG operator.

## The shared dev cluster

The same charts, deployed with Helmsman (`deploy/helmsman.yaml`); afterwards
nothing runs on the workstation. Settings go in `.envrc.local` (never
committed): `VETINARI_DEV_KUBECONFIG`, `VETINARI_DEV_CONTEXT`,
`VETINARI_DEV_REGISTRY` (a registry the cluster pulls from), and optionally
`VETINARI_DEV_DOMAIN` (default `vetinari.home.arpa`, a wildcard DNS name for
the cluster's ingress) and `VETINARI_DEV_INGRESS_CLASS`.

```bash
task dev:deploy                  # certificate, images (pushed to the registry), CoreDNS key, then helmsman --apply
task dev:deploy -- --show-diff   # extra arguments go to helmsman
task dev:check                   # the end-to-end check against it
task dev:clean                   # remove it all (lists what goes and asks first)
```

The cluster must provide an ingress controller and the CloudNativePG
operator. Everything else goes into the namespace `vetinari`; the few things
outside it are listed in `deploy/cluster-scoped.md`. `task dev:up` runs
Tilt against the same cluster, for working on it.

## Uploading files (CSV, TSV, Excel, Parquet, ...)

In JupyterLab the left sidebar has a panel per bucket (jupyter-fs):
**Bucket user-&lt;you&gt;** (only you), **Bucket team** (everyone) and **Bucket
curated** (read-only for people). Drag files from your computer into a panel,
or use its upload button; downloading, renaming and deleting work there too.
Right-click a file for code that reads it (**Read with pandas**, **Query with
DuckDB**, **Copy S3 path**).

The panels and notebook code use the `playground://` filesystem from
`playground_helpers`, which brings the person's own S3 keys from OpenBao:

```python
pd.read_csv("playground://user-jaco/sales.csv")
pd.read_excel("playground://team/targets.xlsx")
con = s3_setup(duckdb.connect())
con.sql("SELECT * FROM read_xlsx('s3://user-jaco/targets.xlsx')")
```

Apps read only `curated` and `team`: to use an uploaded file in an app, put
it in `team`, or have a pipeline publish it to `curated`.

## Outside databases and buckets

The platform ships no sample data: it works on real sources outside it,
added with one command each (Postgres or MySQL databases, S3-compatible
buckets). The password or secret key is asked for at a prompt (or read from
stdin with `--secret-stdin`) and goes only to OpenBao:

```bash
task ctl -- add-source billing --host db.example.com --database dw --user reader
task ctl -- add-source crm --kind mysql --host mysql.example.com --database crm --user reader   # port 3306
task ctl -- add-store partner --bucket partner-exports --region eu-west-1 --access-key-id AKIA...
task ctl -- add-store lake --bucket lake --endpoint https://data-s3.example.com   # no keys: anonymous reads
task ctl -- sources                     # what is registered, and whether OpenBao still has the logins
task ctl -- remove-source billing
```

The passwords and keys are kept in OpenBao (on its volume); what is
registered, without secrets, is mirrored in a ConfigMap, from which the
network rules and the egress allow-list are re-applied at every install of
`vetinari-workspace`. Should OpenBao lose its data, `task ctl -- sources
--check` lists the `add-source` / `add-store` commands to run again.

Without `--access-key-id` a store is registered without keys (the bucket must
allow anonymous listing and reads). Addressing defaults to virtual-host style
(`bucket.host`) for AWS and path style (`host/bucket`) for any other endpoint
(MinIO, SeaweedFS, Ceph); `--url-style` overrides it. A host that only your
VPN or office network resolves works if Windows resolves it: the cluster's
DNS goes through Docker Desktop, even when WSL itself can't.

Before saving, each command tries the source from inside the cluster:
name resolution, the network path, the login, whether it is read-only, and
what it can read. It then sets up access:

- **a database** gets a NetworkPolicy for its addresses (notebooks, pipeline
  runs, CloudBeaver and the widget server only); `task ctl -- sync-outside` re-resolves them if
  a managed database moves;
- **a bucket** is reached through the egress proxy, whose allow-list gets its
  host names. Nothing else on the internet is reachable.

In notebooks, pipelines, apps and widgets (read-only):
`source_creds("billing").dsn` (`.url` for SQLAlchemy and pandas, MySQL
too), `s3_setup(con, store="partner")`,
`store_path("partner", "*.parquet")`, `list_sources()`, `list_stores()`.

The logins are kept in OpenBao; `sources --check` says if any is missing.

### Tile servers (vector tiles for maps)

A tile server (Martin, or anything with a TileJSON catalog) is registered
like a source, but nothing in the cluster reads it: the viewer's browser
fetches the tiles. The platform keeps its URL and catalog (sources and layer
names) in OpenBao at `kv/playground/public/tiles`, which every identity reads.

```bash
task ctl -- add-tiles tiles --url https://tiles.example.com --ip 10.0.0.12
task ctl -- tiles                      # servers and their sources
```

`--ip` is for servers on private DNS that WSL can't resolve (the office DNS
gives `tiles.example.com` 10.0.0.12; browsers on Windows resolve
it themselves). Use them in widgets with `Map(overlays=[Tiles("tiles",
"sites_heatmap", kind="heatmap", ...)])` and in notebooks and apps with Plotly:
`fig.update_layout(map_layers=[basemap().plotly_layer(), vector_tiles("tiles", "sites", region="north").plotly_layer()])`.
Tenants' maps get a source's tiles only through the widget server's tile
gateway, by the source's `tile_scope(...)` in the projects repository (below).

## Claude Code over MCP

Your notebook server offers two MCP endpoints for agents on your workstation:
Jupyter (`jupyter-mcp-server`: notebooks, files, running code in a kernel)
and marimo (the open marimo notebooks and their kernels). Code runs in your
pod as you, with your access to sources, sandbox and buckets.

```bash
task hosts INSTALL=1                  # once: Node needs *.playground.localhost in /etc/hosts here
task mcp                              # signs in, makes a 7-day token, clones playground/projects, registers both
cd ../playground-projects
direnv allow                          # once: its .envrc makes Claude Code trust the demo's certificates
claude                                # its CLAUDE.md explains the platform to Claude
```

Node, and so Claude Code, ignores the system's trusted certificates and
reads `NODE_EXTRA_CA_CERTS` only at startup. Claude Code doesn't take it from
a project's settings, and an export inside `devbox shell` ends with that
subshell. So `task mcp` writes it into the clone's `.envrc` (kept out of git),
and direnv sets it in every shell there. Restart a Claude Code session that
was already open. Without direnv, export it yourself before starting
`claude`: `export NODE_EXTRA_CA_CERTS=<this repo>/.certs/ca/rootCA.pem`.

`task mcp` registers the servers for that clone only (`SCOPE=user` for every
directory). The token can only reach your own server; revoke it on
JupyterHub's Token page. marimo's endpoint only sees notebooks you have open
in the marimo editor.

### git in the workstation clone

Gitea has no password of its own for a person (they sign in to the web UI
with **Sign in with keycloak**); git uses their Gitea token. `task mcp` sets
up the clone so `git pull` and `git push` fetch that token from OpenBao when
needed: the first time, git asks for your Keycloak password (demo: `demo`),
and git's in-memory cache remembers the result for 8 hours. Nothing is stored
on disk. For a clone made another way: `task git-login [FOR=second]
[DIR=path]`. The helper is `platform/git-credential/git-credential-playground`
(python3, standard library only); `git credential-cache exit` forgets the
cached token.

## Widgets

A widget is a Python function in `widgets/` of the projects repository that
reads data (any source or store, and curated) and returns built-in blocks:
figures, charts, tables, maps, lists, text. The widget server at
https://widgets.playground.localhost hosts what is on `main` (git-sync, live
within ~20 s of a merge), and any web page shows one with:

```html
<script type="module" src="https://widgets.playground.localhost/embed.js?key=pgw_..."></script>
<pg-widget name="station-card" station-id="42" theme="auto"></pg-widget>
```

The platform ships no widgets: the team adds them, and with them what they
need (curated datasets, scope kinds). Who reads what about it:

| Reader | Where |
| --- | --- |
| data scientists (writing widgets) | `widgets/README.md` in the projects repository, the `build-widget` skill, the gallery's `/docs`, the SDK's docstrings (`playground_helpers.widgets`) |
| developers (showing them in an app) | `https://widgets.playground.localhost/static/integration.html` (public): keys, attributes, theming, events, composition, tenant tokens, CSP |
| platform maintainers | this section, the tenancy contract in `charts/vetinari-identity/files/config/sandbox-bootstrap.sql`, `platform/widgets-server/` |

- **Gallery** (signed in): every widget with a parameter form, a live
  preview in light or dark and in example host styles, snippets for plain
  HTML, React and Razor + htmx, and previews of branches and pull requests.
  Authoring docs at `/docs`.
- **Embed keys**: a web app gets one per origin(s):
  `task ctl -- add-embed station-console --origin https://console.example --widget station-card --tenant`
  (`--unscoped` instead for an internal tool: no tenant, any id; there is no default)
  (or `--all-widgets`); `task ctl -- remove-embed station-console` revokes it
  within 15 s. Run `add-embed` again to change a key: `--origin` and `--widget`
  add (`--origin http://localhost:5173` for a dev server), `--remove-origin`
  and `--remove-widget` take away, `--replace` sets the lists exactly; it
  prints what changed. A tenant embed's server secret is kept unless you pass
  `--rotate-secret`.
- **Tenants** (customers seeing their own data): a mechanism, with no
  assumption about the data. The bootstrap makes the contract in the sandbox
  schema `entitlements`, owned by the `pipelines` role, empty:
  `tenants` (id, name, provider, validity, version), `grants` (tenant,
  dimension, value; `*` for every value) and `governed_columns`. The team
  fills it with a pipeline asset from wherever subscriptions are kept (so a
  change is reviewed), and declares in `widgets/scopes.py` what its
  dimensions mean: `scope_kind(...)` for widget inputs (checked directly
  against a dimension, or resolved by a function from an id to its dimension
  values) and `tile_scope(...)` for tile sources tenants may see. `widget`,
  `dataset` (tables in the tenant's own schema, `tenant_<id>`, made by
  `entitlements.ensure_tenant`) and `column` (governed columns) are the
  platform's own dimensions. A tenant embed
  (`task ctl -- add-embed my-app --origin ... --all-widgets --tenant --secret-to ns/secret`)
  needs a tenant token on every call, from the app's backend
  (`POST /api/v1/tenant-token` with the embed's secret) or issued for a page
  without one (`task ctl -- tenant-token <tenant> --embed <name> --days 30`,
  `tenant-tokens`, `revoke-token`). Widgets marked `tenant=True` are then
  scoped: inputs checked, emitted ids checked again, governed columns
  masked, tiles through the tile gateway. The gallery's **Tenants** page
  (signed in) lists every tenant with its grants and previews any tenant-safe
  widget as that tenant; `task ctl -- tenants` lists them too.
- **Writing one**: in `../playground-projects`, ask Claude Code (the
  `build-widget` skill explores and tests in your notebook and opens a pull
  request with a preview link), or `copier copy /opt/playground/templates/widget ~/projects`
  and `check(...)` or `playground_helpers.widgets.run(...)` in a notebook.
  Every widget's gallery page has Notebook and marimo snippets.
- **Composition**: widgets emit parameters when you click in them (`emit=`),
  and `<pg-widget follow="#other">` takes them, with no page code.

## The end-to-end check

`task check` (or the `task-check` button in Tilt) prints one line per check
and exits non-zero on any failure:

1. every URL answers through Traefik with a valid certificate;
2. jaco's Keycloak token logs in to OpenBao; jaco reads their own sandbox
   password, not second's;
3. from the workstation, over TLS: a table in jaco's schema, one in `team`, and
   writing `curated` is denied;
4. jaco's S3 keys write and read `s3://user-jaco/check.parquet`; listing
   `user-second` is denied;
5. `source_creds(...)` gives a working read-only login on an outside
   database (a throwaway one the check registers with `add-source` in the
   sandbox Postgres and removes again), and writing with it is denied;
6. Dagster's code location loads (the team's assets, none in a clean
   install), and people can't write `curated`;
7. `chat-default` answers through MLflow's gateway (and which: Claude or the stub);
8. neither jaco's nor the pipelines' OpenBao token can read the Anthropic key;
9. the app server runs an app made from the template (the platform bot
   commits it and removes it again);
10. MLflow has the runs this check made;
11. the projects workflow: second renders the templates, opens a pull
    request and merges it, the app and asset go live, and the asset
    materialises into `curated` as the pipelines role;
12. widgets, on fixture widgets and a check embed key (both removed
    afterwards): the gallery is behind the sign-in and the API behind embed
    keys, every widget renders, the server's identity reads sources and
    curated but nothing personal, and a real browser draws them in a host
    page; tenants, on two fixture tenants in the contract tables: tokens,
    and each tenant sees only what it is granted.

The milestone proofs are in `tests/milestones/`, one script per milestone
(`m2-stand-ins.sh` to `m10-widgets.sh`, and `projects-workflow.sh`). They
expect the local k3d cluster.

## Repository layout

Code and deployment are kept apart, as in a mono repository and its
`*-kubernetes` repository. Each component that becomes an image is one
folder with its source and its `Dockerfile`.

Code, in three folders standing for three repositories with different owners:

- `platform/`: the platform team's components. `ops` is the image the charts'
  setup jobs and the CI runner run, with `playgroundctl` (onboarding and the
  platform's admin tasks). `widgets-server` is the widget server, and `mlflow`
  MLflow with its extras. `check` is `task check` and the milestone proofs'
  logic, and `git-credential` is git's helper for a workstation clone.
- `sdk/`: what data scientists use but don't change: `playground_helpers`,
  the notebook and pipeline-base images, and the copier templates.
- `projects/`: what data scientists own: pipelines, apps and widgets. At
  bring-up it is pushed to Gitea as `playground/projects`; from then on,
  changes go through pull requests there (see `projects/README.md`).

Deployment, also the platform team's:

- `charts/`: one Helm chart per part, sharing `vetinari-lib`.
- `deploy/`: how the charts are installed. That covers Helmsman for the dev
  cluster, the image push, the certificate, the CoreDNS key, the workstation
  steps that put keys into OpenBao, and `validate.sh`. `deploy/local/` has the
  k3d cluster and what Tilt installs in it in place of the cluster's own
  services. The `Tiltfile` at the top reads its settings from
  `deploy/settings.Tiltfile`.

`tests/milestones/` holds the milestone proofs.

Every pinned version is in `platform/versions.yaml`.

## Measured resources

Measured on 2026-11-15 on the reference workstation (WSL2, Docker Desktop, 16 GB
RAM, HDD-backed Docker disk), everything up, idle, one notebook server
running (jaco's), LLM in stub mode.

- **The two k3d nodes: 7.4 GiB** (`docker stats`: server 3.9 GiB, agent
  3.5 GiB; the cluster has been one node since 2026-11-19, which also
  halved the image storage, 72 GB to 38 GB, as images were kept on both). Of that, **3.6 GiB is pods** (`kubectl top`); the rest is k3s
  itself (API server, etcd, kubelet, containerd) and file cache charged to
  the node containers.
- **Pods by layer** (memory, idle):

  | Layer                    | Pods                                                                                       | Memory   |
  | ------------------------ | ------------------------------------------------------------------------------------------ | -------- |
  | `0-stand-ins`            | MLflow 225, embeddings 170, gateway 100, External Secrets 130, OpenBao 79, CNPG 63, Traefik 62, stub 11 (since then the MySQL and Postgres stand-in sources, 81 MiB, and the embedding model are gone, and the gateway is `mlflow server`) | 0.8 GiB |
  | `1-identity-and-storage` | Keycloak 554, SeaweedFS 120, sandbox 119, Keycloak's database 94                           | 0.9 GiB  |
  | `2-workspace`            | one notebook server 397, hub 183 + proxy 41, CloudBeaver 176, Gitea 164, oauth2-proxy 22   | 1.0 GiB  |
  | `3-pipelines`            | Dagster code server 211, daemon 161, webserver 153 (a run adds a pod of 300-500 MiB while it runs) | 0.5 GiB |
  | `4-apps`                 | marimo app server 385 (each open app adds a kernel)                                         | 0.4 GiB  |
  | `5-widgets`              | widget server 709 (supervisor + 2 workers, after rendering the then example widgets)     | 0.7 GiB  |

  Each further notebook server adds about 400 MiB (limit 2 GB).
- **CPU at rest** is low except Dagster's code server, which uses about 0.2
  of a core servicing the webserver's and daemon's polling.
- **Disk**: the images live in Docker's disk: the notebook image is about
  7 GB unpacked, the pipelines image about 0.8 GB, and each rebuild of the
  pipelines image (one per merge that touches `pipelines/`) adds a small
  layer. PVCs take a few hundred MB.
- **Timing**: `task check` takes about 4 to 5 minutes, most of it one
  Dagster run and two rebuilds of the pipelines image for the git workflow
  (`--quick` skips the rebuilds).

## Troubleshooting

- **A resource is red in Tilt**: click it for the log. Re-run a script
  resource with its ↻ button. Avoid the trigger on Helm and Kubernetes
  resources: Tilt deletes and re-creates them, PVCs included.
- **A setup step failed**: each chart's steps are Jobs named after the step
  (`kubectl -n vetinari get jobs`); its log is the step's log. They're
  idempotent: upgrading the chart (Tilt: save a file in it; dev: `task
  dev:deploy`) runs them again.
- **OpenBao's data**: it keeps it on its volume, unsealed at every start by
  the key in the Secret `openbao-unseal`, which outlives an uninstall of the
  chart. Losing that Secret means losing what OpenBao holds.
- **Image push fails with "error getting credentials"** (WSL with Docker
  Desktop): Docker Desktop's credential helper sometimes fails silently when
  Tilt calls it under load. A manual `docker push` works; in Tilt, save any
  file in the failed image's build context to rebuild.
- **Slow disk**: first pulls and database starts can take minutes; the
  CNPG operator may log lost leader elections and recover by itself.
