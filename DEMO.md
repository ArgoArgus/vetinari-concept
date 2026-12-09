# Data Playground demo

A 15-minute click-through for stakeholders, then every way this demo differs
from production. Bring-up, commands and resource use are in the README.

Demo users (passwords are **demo-only**): `jaco` / `demo` (admin, in
`playground-admins`) and `second` / `demo`. The OpenBao dev root token is
`root` (**demo-only**).

## Before you start

- `task up` (first time) or `task start` (an existing cluster) has finished and every resource in the Tilt UI
  (<http://localhost:10350>) is green; `task check` passes (or press the
  `task-check` button in Tilt).
- Sign in once as jaco at <https://hub.playground.localhost> and start the
  server, so it is warm (the first start takes a minute or two).
- Have a second browser profile (or a private window) for second.
- The playground ships no sample data: register the real sources once
  (office network): `task ctl -- add-source warehouse ...`,
  `task ctl -- add-store motion ...`, `task ctl -- add-tiles martin ...`
  (README, "Outside databases and buckets"), then materialise
  `all_assets_job` in Dagster so `curated` has data.

## Walkthrough (about 18 minutes)

The story: a data scientist explores in a notebook with their own data and
credentials they never see, the team shares results, and anything that
should keep running becomes a pipeline or an app through a pull
request.

### 1. A notebook with no passwords in it (3 min, `https://hub.playground.localhost`)

What to show: one Keycloak sign-in gives a working environment; every
credential comes from OpenBao on demand and is scoped to the person.

1. Open `https://home.playground.localhost` and sign in as jaco: one page
   with every tool, what it is for, where jaco's data lives, and (for
   admins only) the admin consoles. Open **JupyterLab** from it; it opens
   with `examples/` and `projects/`.
2. Right-click `examples/walkthrough.py` → **Edit with marimo**, and run
   it. Walk through the cells:
   - `source_creds("warehouse")` reads the warehouse (outlets per country,
     province and type) with its read-only login, which OpenBao hands to the
     notebook: nobody types or stores the password, and writes are refused.
   - an MLflow run is logged (experiment `walkthrough-jaco`);
   - `llm_chat(...)` asks Claude (or the stub) through MLflow's gateway. The
     notebook never sees the Anthropic key; `llm_endpoints()` lists what the
     gateway offers;
   - a table goes to jaco's own schema and one to the shared `team` schema;
   - a GeoParquet file of outlet locations goes to jaco's bucket `user-jaco`.

   marimo's own AI works too, with no key: the chat panel, and "Generate with
   AI" or "Edit with AI" on a cell, go to Claude through the same gateway.
   And in marimo's Snippets panel, **Playground: my data** inserts one cell
   that connects to everything jaco may use (the sandbox, the registered
   sources and stores, jaco's buckets); marimo's data sources and storage
   panels then list them, and SQL cells can pick them as their engine.
3. Upload a file: open **Bucket user-jaco** in the left sidebar and drag a
   CSV or Excel file from the workstation into it. Right-click it → **Read with
   pandas** copies `pd.read_csv("playground://user-jaco/<file>")`; paste it
   into a notebook and run it. No keys anywhere: the filesystem fetches
   jaco's own S3 keys from OpenBao. (**Bucket curated** refuses uploads:
   only pipelines write there.)
4. Why it matters: no shared passwords, nothing to rotate by hand, and
   offboarding a person removes everything they had.

### 2. Workstation tools: psql or DBeaver (1 min)

1. In a JupyterLab terminal: `bao read -field=password db-sandbox/static-creds/jaco`.
2. On the workstation: `task sandbox` (a port-forward), then `psql "host=localhost port=5432
   dbname=sandbox user=jaco sslmode=require"` with that password (or the same
   in DBeaver). `\dt jaco.*` shows the table from step 1.

### 3. Query the sandbox in CloudBeaver (1 min, `https://sql.playground.localhost`)

What to show: nobody knows their database password. Each person's sandbox
login is generated and rotated by OpenBao, and they fetch it when they need
it, with the identity they already signed in with.

1. Open `https://sql.playground.localhost`. You land signed in through
   Keycloak (no second login); jaco is a CloudBeaver admin through the
   `playground-admins` group, second is a regular user.
2. Fetch your sandbox password. In JupyterLab
   (`https://hub.playground.localhost` → File → New → Terminal):
   ```bash
   bao read -field=password db-sandbox/static-creds/jaco
   ```
   No `bao login` needed: the notebook server exchanged your Keycloak token
   for an OpenBao token when it started. Point out that `demo` is the
   Keycloak password, not the database one, and that reading
   `db-sandbox/static-creds/second` as jaco is denied.
3. In CloudBeaver, open **Sandbox**, enter user `jaco` and the password from
   step 2 (once per CloudBeaver session; see "Differences from production").
4. Run, for example:
   ```sql
   SELECT current_user, * FROM team.outlets_by_country;
   SELECT * FROM jaco.outlets_by_province LIMIT 10;
   ```
   As second, the second query fails with `permission denied for schema
   jaco`: personal schemas are private, `team` is shared.

### 4. Pipelines and MLflow (2 min)

What to show: the team's curated data is produced by scheduled, observable
pipelines, including one that uses the LLM, and every run is recorded.

1. Open <https://dagster.playground.localhost> (Keycloak sign-in, no second
   password). Show the asset graph: warehouse → `bread_outlets`, the
   entitlements and tenant data, and the rugby group (warehouse and the
   motion store → bar activity per match → uplift, and the LLM's
   `rugby_sentiment`).
2. Launch `all_assets_job` (Jobs → all_assets_job → Launch run). It runs in
   its own pod as the `pipelines` identity, the only one allowed to write
   `curated`. The rugby assets are partitioned per match and run on demand
   (Assets → group rugby → Materialize).
3. Open <https://mlflow.playground.localhost>: `rugby_sentiment` logs its
   prompt, model and token counts per run; `walkthrough-jaco` has the
   notebook's run.

### 5. Open an app (1 min, `https://apps.playground.localhost`)

What to show: an app built in a notebook becomes a page anyone in the
playground can open, without giving them database or bucket access.

1. Open `https://apps.playground.localhost` (as second, for example). The
   gallery lists every app in `apps/` of the projects repository; open
   **Bread outlets** (from `curated.bread_outlets`): pick a country and the
   charts follow it. **Rugby and bars** shows the uplift around matches and
   the LLM's sentiment, with a map on a Mapbox basemap.
3. The app reads as the app server's own read-only identity, not the
   viewer's: the registered sources and stores (live data, read-only), and
   `curated` and `team`. So an app can be shared internally on live data
   without a pipeline first.
4. Apps can't see personal data: an app that reads `jaco.outlets_by_province` or
   lists `s3://user-jaco` fails. Viewers see only "An internal error
   occurred" with an id; the cause (`permission denied for schema jaco`) is
   in the app server's log (`kubectl -n vetinari logs deploy/marimo-apps`). An
   author catches this before publishing with `run_as_app(...)` (step 6).

### 6. From notebook to app, through a pull request (2 min, `https://git.playground.localhost`)

What to show: the path from exploration to something that keeps running is
short, and it goes through a pull request: it has history and can be
reviewed. Nobody deploys by hand and nobody needs cluster access.

1. As second, in JupyterLab: open a terminal and run
   ```bash
   cd ~/projects && git switch -c second/region-app
   copier copy /opt/playground/templates/marimo-app .
   ```
   Answer `region_app` and accept the defaults. Right-click
   `apps/region_app.py` → **Edit with marimo** to show it works against
   `curated`. Then, in any notebook cell,
   `from playground_helpers import run_as_app; run_as_app("~/projects/apps/region_app.py")`
   runs it as the app server will: it reads only `curated` and `team`, so an
   app that reads your own schema or a source fails here as it would in the
   gallery, with the cause shown (the gallery shows only "An internal error
   occurred").
2. Commit and push with the git panel (left sidebar) or
   `git add -A && git commit -m "Region app" && git push -u origin HEAD`.
   No password: git asks OpenBao for second's Gitea token. Pushing straight
   to `main` is refused.
3. Open <https://git.playground.localhost> (Keycloak sign-in), open the
   pull request from the link git printed. It can be merged straight away:
   the demo requires no approval (production would require a reviewer).
4. Merge it, as second. Within about 15 seconds
   `region_app` is in the app gallery.
5. The same works for a pipeline asset (`copier copy
   /opt/playground/templates/pipeline-asset .`): after the merge the
   pipelines image is rebuilt from `main` and the asset appears in Dagster
   in a minute or two.
6. Why it matters: one way to production for everyone, with the option of review and
   history, and the identities stay separate (apps read sources, stores,
   `curated` and `team` and write nothing; pipelines write `curated`; people
   own their schemas).

### 7. Add a real source, and let Claude Code build on it (4 min)

What to show: connecting a new system is one command and stays governed,
and an agent on a workstation can build a pipeline and an app on it, inside the
same rules as a person.

Before the demo: run `task mcp` once (it prints what Claude Code needs) and
open the marimo editor in JupyterLab as jaco.

1. In a terminal, add your real database and bucket:
   ```bash
   task ctl -- add-source warehouse --host <host> --database <db> --user <read-only user>
   task ctl -- add-store partner --bucket <bucket> --region <region> --access-key-id <key id>
   ```
   Type the password or secret key at the prompt. Point out what the command
   prints: it was tested from inside the cluster (reachable, login works,
   read-only, what it can read), the password went to OpenBao only, a network
   rule now lets notebooks, pipelines, apps and widgets reach that address, and
   the bucket's hosts were added to the egress proxy's allow-list.
2. In `../playground-projects`, start `claude` and ask, for example:
   "Explore the warehouse source and the partner bucket, then build a
   pipeline asset that joins them into curated, and a marimo app on top of
   it. Test both, then open a pull request."
3. Narrate what it does: it uses the Jupyter MCP server to run code in
   jaco's kernel (`list_sources()`, `source_creds("warehouse")`,
   `s3_setup(con, store="partner")`), so it works with jaco's access and no
   passwords; it writes the asset and app into jaco's clone, tests them, and
   pushes a branch.
4. Merge the pull request in Gitea (as jaco, no second login); materialise the
   new asset in Dagster; open the new app in the gallery.
5. Why it matters: the agent is held to the same identities and the same
   pull-request path as a person. It can't write `curated` itself or push
   straight to `main`, and its app reads only read-only data (sources,
   stores, `curated`, `team`), never anyone's own schema or bucket.

### 8. Widgets: from a question to another team's page (3 min, `https://widgets.playground.localhost`)

What to show: anyone can turn data into a small, styled view that other
products embed with one tag, and the data team stays in control of what is
shown and where.

1. Open the gallery (signed in). Point out the cards: each is a Python
   function in `widgets/`, reading a source (the warehouse, the motion
   store, Martin's tiles) or curated data. Open **outlet-profile**, search an
   outlet by name, flip the theme and the host style, and show the snippets
   for ../frontend (Razor) and ../mapping-demo (React).
2. Open https://embed-demo.playground.localhost in another tab: another
   team's app, nobody signed in; start on **How it fits together**, then the
   demos in the sidebar. The widgets render in its look (switch the style and
   Dark in the top bar); it works because the page's origin has an embed key,
   and the same key from any other site is refused. On **Areas**, click
   Gauteng, then Johannesburg (the map drills down to wards), or draw an area:
   the product breakdown follows, and clicking a category bar drives the
   second one. Open "How this page is wired": three elements and two `follow`
   attributes, no script. Then open its **React** page: the
   outlets map draws Martin's vector tiles (`locations_heatmap_tile`, then one
   dot per outlet from `locations_tile` when you zoom in) straight from
   the tile server in the browser; click an outlet and its
   profile (warehouse) and foot traffic (motion) appear beside it.
3. In `../playground-projects`, ask Claude Code: "Build a widget for a rugby
   bar by location id: how much busier it is on Springbok match days, with
   the LLM's take." The `build-widget` skill explores the curated rugby
   tables in jaco's kernel, writes and tests the widget with `run()`, and
   opens a pull request with a preview link.
4. Open the preview link (the gallery renders the branch), merge, and the
   widget is in the gallery and embeddable within ~20 seconds.
5. Why it matters: the same governed path as apps and pipelines (pull
   requests, read-only identities), but the result lands inside other
   products instead of in the playground.
6. Tenants (1 min): the embed demo is signed in as a tenant (top bar,
   remembered across pages): Outlets, Areas and React show only that
   tenant's outlets, fields and areas; React's bread section is the one
   internal tool, on an unscoped key per element (every embed key is `--tenant` or `--unscoped`, never by
   default). Open **Tenants**. The page's backend
   signs in as a tenant (an M360 SIT subscription, or Demo Brewing, which we
   define in `pipelines/pipelines/tenants/demo-brewing.yaml`) and hands the
   page a 10-minute token; switch tenant and the map's country, the outlet's
   survey fields and photos, and the accounts change. Press the three "Try to
   leak" buttons: another country's outlet answers "not found", a tile asked
   for Kenya comes back empty, Martin's raw table is refused. Then **Report**:
   Demo Brewing's accounts in a page with no backend and an issued token
   (`task ctl -- tenant-tokens`, `revoke-token` stops it). Internally, the
   gallery's **Tenants** page lists every tenant (M360 SIT and ours) with its
   grants and state, previews a widget as any of them, and edits our own
   tenants through a Gitea pull request.

### 9. Close: `task check`

Run `task check` (or the `task-check` button in Tilt). Every line is one
promise from the walkthrough, checked end to end, including a pull request
opened and merged by second.

## Differences from production

### Cluster and hosting

- **One namespace** (`vetinari`) for everything, stand-ins included, on k3d
  locally or a shared k3s dev cluster, which only has to provide an ingress
  controller and the CloudNativePG operator (`platform/cluster-scoped.md`).
  The playground's own Traefik routes every host behind the cluster's
  ingress; production has its own ingress, DNS and certificates.
- **k3d on a workstation**, one node (the server; no agents). k3s runs embedded etcd with
  `--etcd-arg=unsafe-no-fsync=true` and 60 s leader-election leases, because
  the Docker disk on the reference workstation (an HDD under WSL2) stalls long
  enough to cost leader leases. Production keeps fsync and default leases.
- **mkcert wildcard** for `*.playground.localhost` instead of a managed
  certificate; the CA is trusted on the host and mounted into pods.
- **CoreDNS rewrite** sends `*.playground.localhost` to Traefik inside the
  cluster, so pods and browsers use the same URLs (and Keycloak's issuer
  matches). Note for debugging: `curl` inside a pod ignores DNS for any
  `*.localhost` name and connects to loopback; use Python, `wget` or
  `curl --resolve <name>:443:<traefik ClusterIP>` instead.
- Hosts that don't resolve `*.localhost` subdomains (WSL, some Linux setups)
  need `task hosts INSTALL=1` for CLI tools; browsers resolve them natively.

### Secrets and identity

- **OpenBao is one server with its data on a volume** (no TLS inside the
  cluster), unsealed at every start by its static seal, whose key is a
  generated Secret (`openbao-unseal`) next to it: anyone who can read Secrets
  in the namespace can read OpenBao's data. Its root token and recovery key
  are kept in the Secret `openbao-root` for the setup steps and
  `playgroundctl` (DEMO ONLY: production has no standing root token, and an
  unseal key outside the cluster, such as a KMS). The configuration is
  re-applied by each chart's setup steps at every install and upgrade; they
  converge.
- **Source logins are fixed, read-only and kept in OpenBao KV**
  (`kv/playground/sources/<name>`, from `add-source`), not made per person by
  OpenBao's database engine: the sources are other teams' databases, where
  the playground can't create users. Production would use per-person or
  short-lived logins where a source allows it.
- **Keycloak** runs `start-dev` with its own one-instance CNPG database. Its
  bootstrap admin password is a generated Kubernetes Secret. The realm JSON is
  imported only when the realm does not exist; to re-import, delete the
  `keycloak-db` cluster.
- **Confidential client secrets** are generated by Keycloak and copied to
  OpenBao KV (`kv/playground/clients/<client>`) by a setup step
  (`keycloak-config`), rather than issued by a provisioning pipeline.
- **One external group per auth mount.** OpenBao 2.7.1 keeps a single alias
  per external group (a second `group-alias` write replaces the first), so
  `playground-users-oidc` and `playground-users-jwt` are external groups that
  are both members of the internal `playground-users` group, which carries the
  policies.
- **`demo-check`** is a public client with direct access grants, so
  `task check` can get tokens without a browser. Production would not enable
  password grants.

### Storage

- **SeaweedFS** is one all-in-one `weed server` Deployment (master, volume,
  filer and S3 in one process) instead of the Helm chart with separate
  components. `weed shell s3.configure` only ever adds actions and keys to an
  identity, so `playgroundctl` deletes and re-creates an identity whenever it
  differs from the wanted state.
- **Service S3 keys** are kept at `kv/playground/services/s3/<service>`, out of
  reach of the per-user policy template (`kv/playground/s3/<user>`).
- **The sandbox** is a single CNPG instance, with CNPG's own TLS. From a
  workstation it is reached through `task sandbox` (a `kubectl port-forward`),
  not through the ingress: the shared cluster's ingress only carries HTTP.

### Onboarding

- **`playgroundctl` drives each system's admin CLI through `kubectl exec`**
  (`kcadm` in Keycloak, `psql` as the superuser over the pod's socket, `bao`,
  `weed shell`). It needs only the demo kubeconfig, which keeps it working
  without host DNS. Production would call each system's API with its own
  narrowly scoped admin credentials.
- Users onboarded by `playgroundctl` get the password `demo` (demo-only).

### The LLM path

- **MLflow's gateway** (the one built into `mlflow server`, MLflow 3.18)
  stands in for the shared LLM proxy. It runs as its own `mlflow server` in
  the `mlflow-gateway` pod, with its own small database (PVC), not the
  tracking server's: endpoints and the provider key live there, the key
  encrypted with `MLFLOW_CRYPTO_KEK_PASSPHRASE` (a generated Secret). The
  setup step `gateway-config` sets the endpoints through MLflow's store API
  inside the pod (`charts/vetinari-llm/files/config/gateway-configure.py`),
  reading the key from the mounted Secret there, so the key never passes
  through the step.
  `MLFLOW_GATEWAY_ALLOWED_PROVIDERS=openai,anthropic`: the gateway refuses any
  other provider, so it never uses its LiteLLM fallback.
- **Claude instead of Ollama on a GPU host.** Three endpoints, all
  `claude-haiku-5-5`, the first two through Anthropic's native API:
  - `chat-default`: `llm_chat()` in notebooks, pipelines and widgets, and
    `llm_client()`, on the gateway's OpenAI-compatible route `/gateway/mlflow/v1`;
  - `claude-haiku-5-5`: marimo's AI features, on the gateway's Anthropic
    passthrough `/gateway/anthropic`, which forwards marimo's requests as sent
    and adds the key. Notebook pods set the Anthropic SDK's standard
    `ANTHROPIC_BASE_URL` to it, so marimo's Anthropic provider needs no key.
    The endpoint is named after the model because pydantic-ai, which marimo
    uses, picks a model's abilities by its name: on Anthropic's API it gets
    structured answers that match their schema, so generated cells come back
    as cells. (The gateway's own chat route rewrites tool schemas into a flat
    model, dropping `$defs`, and Anthropic's OpenAI-compatible API let Claude
    return long cell lists as strings: both made "Generate with AI" fail.)
    It serves marimo's cell features ("Generate with AI", "Edit with AI").
  - `chat-marimo`: marimo's chat panel, on the gateway's OpenAI passthrough
    `/gateway/openai/v1`, through Anthropic's OpenAI-compatible API. The chat
    rebuilds its system prompt every turn (it carries the notebook's current
    code) and replays earlier turns; on the native API the replayed thinking
    blocks fail Anthropic's check that they belong to the same conversation
    (a 400 naming `thinking.block_binding`). The OpenAI format carries no
    thinking blocks, so nothing is checked. marimo has no setting to send the
    check's `drop_block` option instead.
- **No request or token limits.** The legacy gateway had 20 calls a minute
  and a 512-token cap per endpoint; the newer gateway limits spending with
  budget policies instead (none set here). marimo uses `max_tokens` 32768
  (its own default for Anthropic): it turns Claude's thinking on, and thinking
  plus several generated cells need the room.
- **marimo's AI features** (chat, generate or edit a cell): the notebook's
  start hook writes the settings into each person's `marimo.toml` (`[ai]`:
  Anthropic through the gateway as the only provider, provider settings
  locked, the chat in agent mode, and `ai.rules`, a short guide to the
  playground appended to every request: helpers, storage, maps (basemap and
  vector tiles load in the viewer's browser), apps, and what this person
  may use, generated at start: sources, each store's top-level folders, the
  tile servers' sources) and keeps the rest of their settings. Autocomplete stays off: it
  would send a request on nearly every pause in typing. Agent mode lets the
  chat edit, add and delete cells and run them, with the person's own rights
  (marimo's default, manual, only suggests new cells); the mode can be
  switched per conversation in the chat panel. marimo sends the
  cell's code and the notebook's other code (and can send variable names and
  small data samples) to Claude, like `llm_chat`.
  `[datasources] auto_discover_columns = true` makes marimo load column
  names for database connections (off by default for Postgres), so the
  data sources panel and the AI's `get_database_tables` tool show them; the
  guide tells the AI to look columns up with a bare table name before
  writing SQL. PostGIS and pgvector columns get their real types:
  importing `playground_helpers` imports GeoAlchemy2 and pgvector, which
  register them with SQLAlchemy (and hides only the warning for
  `regnamespace`, a Postgres system type no package covers).
- **Stub mode** (no `ANTHROPIC_API_KEY`, or `LLM_STUB=1`): `chat-default`
  and `chat-marimo` point at a tiny OpenAI-compatible stub with fixed
  answers; marimo's cell features (generate, edit) have no endpoint then
  (the stub doesn't speak Anthropic's API). The mode is read
  when Tilt (or `task dev:deploy`) starts, so switching needs a restart.
- **The key's path:** `platform/llm/llm-key.sh` (run by Tilt, or by
  `task dev:deploy`) writes the key from the workstation's environment into
  `kv/playground/anthropic` (stdin only); it is never a Helm value. A namespaced
  SecretStore logs in to OpenBao as the gateway's service account (role and
  policy `mlflow-gateway`; the cluster-wide store is denied this path) and
  syncs a Secret that only the gateway pod mounts, as a file.
- **No embeddings.** The in-cluster embedding model and `llm_embed()` were
  dropped (unused); the newer gateway could only have reached that model
  server through its LiteLLM fallback.
- **Egress:** k3s NetworkPolicies have no FQDN rules, so the gateway may reach
  any public address on 443 rather than only `api.anthropic.com`. The stub
  has no egress at all.
- **No per-user keys or budgets yet.** The gateway has one key, shared by
  every caller, and nobody authenticates to it inside the cluster. So:
  - *Attribution:* Anthropic's usage console sees one key. The gateway
    tracks usage per endpoint in its own database; who spent what is only
    knowable from the callers' own MLflow runs (`rugby_sentiment` logs
    prompt, model and token counts) or from gateway access logs by pod IP.
  - *In production:* turn on the gateway's authentication so callers are
    identified, set per-user and per-endpoint budget policies (it supports
    both), and send per-caller usage to the cost dashboards.
- **Thinking off by default in `llm_chat`.** The demo's Claude model thinks
  by default and thinking counts toward `max_tokens`, so the helper sends
  `thinking: {type: disabled}` unless the caller asks for it. It never sends
  `temperature`: current Claude models reject non-default sampling
  parameters.

### The workspace (JupyterHub, CloudBeaver, oauth2-proxy)

- **The home page is static** (nginx behind oauth2-proxy, the name and the
  admin section filled in from oauth2-proxy's headers). It doesn't check
  whether the tools are up; production would likely use a portal (Backstage,
  or the identity provider's app launcher).
- **Bucket panels replace JupyterLab's contents manager** with jupyter-fs's
  MetaManager (the home folder is still the standard one underneath). The
  notebook, git panel, real-time collaboration and MCP checks pass with it.
  Uploads were tested with small files; uploads of hundreds of MB through
  the browser are untested. A person with many files would rather use an
  S3 client with the keys from OpenBao.

- **The Keycloak token reaches the notebook as an environment variable**
  (`KC_ACCESS_TOKEN`, via the hub's `auth_state_hook`), so it is visible in
  the pod spec to anyone who can read pods in the namespace. The `postStart` hook
  exchanges it for an OpenBao token in `~/.bao-token` (12 hours; restart the
  server to get a new one). Production would keep the Keycloak token out of
  the pod spec, for example by doing the exchange in the hub or projecting it
  as a short-lived Secret.
- **The hub uses Tornado's pure-Python HTTP client** for Keycloak: JupyterHub
  defaults to libcurl, which sends every `*.localhost` name to 127.0.0.1
  without asking DNS. Real DNS names don't need this.
- **Helpers are live-mounted**: `sdk/helpers` (a k3d volume) is first on
  `PYTHONPATH` in user pods, so an edit needs only a kernel restart. This
  replaces `pip install -e`, which would have to download a build backend,
  and pods have no internet. The image also has the released copy installed.
- **No internet from notebooks**, so everything is in the image: DuckDB's
  `httpfs`, `spatial` and `postgres` extensions are preinstalled (and copied
  into `~/.duckdb` at start), and the marimo JupyterLab extension runs marimo
  from the image's environment instead of its default uv sandbox, which
  downloads packages. Installing new packages from a notebook doesn't work;
  production would offer an internal package mirror.
- **A lean JupyterHub**: no user scheduler, placeholder pods or image
  pre-puller; SQLite on a small PVC for the hub database (kept across
  `helm uninstall`, so the hub never loses track of running servers).
- **oauth2-proxy is a Traefik `forwardAuth` middleware**, one instance for
  CloudBeaver, MLflow (and, later, Dagster and the apps). Each host gets its
  own login cookie (a shared cookie domain on `*.localhost` isn't reliable in
  browsers); Keycloak's session makes the second login instant. The `/oauth2/`
  callbacks are routed by one route in our Traefik's file. oauth2-proxy always asks for a
  `groups` scope when it filters on groups, so the realm gets an empty
  `groups` client scope (the claim itself comes from each client's mapper).
- **CloudBeaver Community signs people in from oauth2-proxy's headers**
  (reverse-proxy authentication: user from `X-Auth-Request-Preferred-Username`,
  teams from the Keycloak groups, so `playground-admins` are CloudBeaver
  admins). A local `cbadmin` exists for break-glass use, its generated
  password in OpenBao.
- **Each person types their sandbox login into CloudBeaver once per
  session** (`bao read db-sandbox/static-creds/<you>`). CloudBeaver Community
  keeps only the user name when it "saves" credentials on a shared
  connection, after which reconnecting fails, so saving is turned off.
  Signing in again re-applies a person's teams, which also drops their open
  connections in other CloudBeaver tabs. Production would use CloudBeaver
  Enterprise's secret storage, or a Postgres login backed by Keycloak.
- **The shared connection list is platform-managed**: an init container
  writes it into CloudBeaver's workspace on every start; people can't add
  their own connections.

### Network policies

- **The namespace denies ingress by default**; our Traefik may reach any pod in it,
  CNPG's operator its instances, and each internal path is listed (the
  sandbox, SeaweedFS, Keycloak's database). The JupyterHub chart adds its own
  policies for the hub, proxy and user servers.
- **No internet from the namespace**: k3s NetworkPolicies have no FQDN rules, so
  "cluster-internal only" is written as egress to the private address ranges
  (which include the nodes and so the API server; `egress.privateCIDRs` in
  `vetinari-base` if a cluster's nodes have other addresses). Notebooks get a
  narrower list: the sandbox, SeaweedFS, MLflow and its gateway, OpenBao,
  the sources, Gitea, Traefik (for Keycloak and the other URLs) and DNS.
  The marimo app server and the widget server have their own lists too; the
  widget server's adds the sources and the egress proxy, and outside
  databases' per-source policies include it.

### Widgets

- **One identity reads every source.** The widget server's `widgets` role
  reads all sources and stores read-only, plus curated (not `team`, not
  personal schemas or buckets). That's wider than apps, which read only
  curated: it lets a widget show live source data without a pipeline first.
  It is acceptable here because widgets reach `main` only through reviewed
  pull requests; production would scope it per widget (or per consuming
  app), and keep curated-only as the default.
- **Embed keys only protect in browsers.** A key is public (it is in the
  page) and is bound to origins, which browsers enforce through CORS. A
  script outside a browser can send any Origin header, so whatever a widget
  shows is effectively public to anyone who can reach the widget host. In
  production a consuming app would exchange its user's token server-side
  (as ../frontend already does for map tiles with `/map/tile-token`), the
  widget server would authorise per user and tenant (row-level), and pages
  would pin `embed.js` with Subresource Integrity under a CSP.
- **Outlet photos are public links.** `outlet-photos` shows the survey's
  photo URLs, and the viewer's browser loads them straight from blob
  storage, which serves them to anyone with the URL (no token). The widget
  adds no exposure the URLs don't already have, but it does hand them to
  every page with an embed key. Production would serve them through
  short-lived signed URLs (SAS) minted per viewer.
- **Previews run unmerged code** as the widget identity, for signed-in
  playground users only. That is no more than those users can read in a
  notebook, but production would run previews in a separate deployment.
- **Isolation is per process, not per pod**: widget code runs in a small pool
  of worker processes that are killed and replaced on a timeout; all widgets
  share one pod's memory (limit 1.5 GiB).
- **Results are cached in memory** per widget and parameters for the widget's
  `cache` seconds (motion for six hours), so a page can show data that old;
  one replica, so a restart empties the cache.
- **Dev OpenBao forgets**: embed keys are mirrored in the ConfigMap
  `vetinari/widget-embeds` and restored by `playgroundctl sync-embeds` at
  bring-up. The embed demo's key is fixed (demo-only).
- **Vector tiles come straight from Martin to the browser** on plain embeds,
  without authentication, so they show wherever a browser can reach the tile
  server (here: the office network). Tenant embeds go through the widget
  server's tile gateway instead, which forces the tenant's country and
  provinces; but Martin itself (raw table sources such as
  `customer_locations` included) stays reachable to anyone on the network,
  so the gateway only protects once direct access to Martin is closed.

### Tenants and entitlements (proof of concept)

- **Entitlements are a daily snapshot** of M360 SIT (subscriptions, location
  types, detail fields) and the tenant files, made by the `entitlements`
  pipeline; a subscription that ends or changes takes effect after the next
  run (and within a minute after it in the widget server). Tokens bound the
  rest: app tokens live 10 minutes; issued ones until revoked or expired.
- **M360's defaults are a guess**: a subscription without its own detail-field
  list gets the fields M360 marks default and viewable (2 today: outlet name
  and type). If M360 shows all viewable fields instead, that rule changes in
  one place (`entitlements.py`). 9 M360 fields have no warehouse column
  (photo thumbnails, top suppliers, street view) and aren't governed.
- **Tenant data is isolated by Postgres.** Data curated for a tenant lives in
  its own schema (`tenant_<id>`), readable only by that tenant's role and by
  people; the widget server's login holds every tenant role without
  inheriting it and switches to the tenant's role for that tenant's renders.
  A query, however it is written, can't read another tenant's tables
  ("permission denied"). What it doesn't stop is SQL written to switch role
  on purpose (`set_config('role', ...)` inside a query): the login may hold
  every tenant role. Closing that takes a login per tenant holding only its
  own role, in the isolated runner below.
- **Widget code is trusted.** Scope is enforced at the inputs (checked before
  a widget runs), in `query()` (fields masked, tenant data bound), at the tile
  gateway and on the output (emitted ids re-checked); a widget that queried
  outside its declared inputs, or renamed a masked column in SQL, could still
  show more than the tenant's scope. Pull-request review and the checks catch
  mistakes, not malice; production would run tenant renders in an isolated
  runner with per-tenant credentials, and give the widget server its own
  warehouse role without the M360 schemas.
- **Location types can't be forced on tiles**: Martin takes one
  `outlet_type` per request, so a tenant limited to some types still sees
  the others on its map (and the heatmap's cells below zoom 13 count every
  type in its area). Country and provinces are forced.
- **The demo backend** (`host.py` in the embed-demo pod) signs in as any
  demo tenant you pick; a real backend takes the tenant from its user's
  session. The tenant embed's server secret is in the Secret
  `vetinari/embed-demo-host`; signing key, secret hashes and issued tokens are in
  OpenBao and mirrored in the Secret `vetinari/widget-tenancy`.
- **Maps** take tiles from Mapbox with the team's public token, now also from
  pages on other origins; production would use a token restricted to the
  consuming apps' URLs.

### Pipelines (Dagster)

- **Dagster's database** is the sandbox cluster's `dagster` database (no
  Postgres of the chart's own). Its password is OpenBao's static credential
  for the `dagster` role, copied into a Kubernetes Secret by a setup step
  (`dagster-db-secret`), which restarts Dagster when it changes. Production
  would sync it with External Secrets and a reloader.
- **The pipelines image is built in the cluster on every merge**: Gitea
  Actions runs the projects repository's workflow
  (`.gitea/workflows/pipelines-image.yaml`) on the platform's runner, which
  builds the image with rootless BuildKit, pushes it as `:main` and restarts
  Dagster's code server (pulled `Always`); the webserver reloads the code
  location. The build script and its settings are the platform's
  (`charts/vetinari-pipelines`); the runner may only restart that one
  Deployment. Anyone who can merge can change the workflow and so run
  commands on the runner, with those rights. There are no tests or image
  scans before deploy; production builds, tests and deploys the image in its
  own CI.
- **No per-source run limit**: nothing stops two runs from loading the same
  source at once. Dagster's tag concurrency limits (or its newer
  concurrency pools) would protect a source that can't take parallel loads.
- **Dagster's webserver and daemon use the official
  `dagster/dagster-celery-k8s` image**; only the code server and runs use
  the project image. Telemetry is off (no internet from the namespace).

### Apps (marimo)

- **git-sync from Gitea**: a sidecar pulls `main` of `playground/projects`
  every 10 seconds into the pod, and `marimo run --watch` picks up new and
  changed apps (open sessions reload). Production does the same against the
  production git host. Running sessions keep the old version of an app until
  they reload.
- **One identity for every app and viewer**: the server runs as service
  account `marimo-apps`, which OpenBao's `apps` role turns into the read-only
  sandbox login `apps_reader` (`curated` and `team`, through role `app_view`),
  S3 keys for the `curated` and `team` buckets, and the registered sources'
  and stores' read-only logins. Anyone allowed through oauth2-proxy
  (`playground-users`) sees the same data; per-app access or row-level rules
  would need per-app service accounts or forwarding the viewer's identity.
- **Every app runs in the same pod**, so one heavy app slows the others, and
  each open browser tab is a kernel (memory limit 1 GiB for the pod).
- **marimo's own token is off** (`--no-token`); oauth2-proxy is the gate.
  In run mode marimo hides exception details from viewers and logs them
  with an error id.
- **App maps use a Mapbox basemap** (Plotly `scatter_map` with
  Mapbox's raster tiles, from `playground_helpers.basemap()`). The token is
  the team's public `pk.*` browser token: Tilt's `mapbox-token` step (or
  `task dev:mapbox-token`) takes it
  from `$MAPBOX_TOKEN` or from the file `$MAPBOX_TOKEN_FILE` names (set it in
  `.envrc.local`, which is gitignored) and puts it in OpenBao (`kv/playground/public/mapbox`, readable by every
  identity). Like any browser token it is visible in the page, and tile loads
  count against the team's Mapbox account. Without a token, `basemap()` falls
  back to CARTO's free tiles. The viewer's browser loads the tiles; the app
  server has no internet. With no internet in the browser the map area stays
  empty (marimo's Plotly view gives up when the map can't load), while the
  rest of the app works.
- **No PDF download for app viewers**: marimo only allows PDF export to people
  who can edit a notebook (its export endpoint requires edit rights), and
  apps are served read-only. Viewers can use the browser's Print → Save as
  PDF. In the editor (JupyterLab), Download → PDF works: Playwright and
  Chromium are in the image, and marimo is patched not to try downloading
  Chromium again on each export (`sdk/images/notebook/patch-marimo.sh`).
- **Egress is narrower than other pods'**: the sandbox, SeaweedFS, OpenBao,
  MLflow and its gateway, Gitea (git-sync), DNS, the egress proxy (for
  registered stores) and each registered source's address. Not other UIs,
  not the internet.

### The projects repository (Gitea)

- **Gitea stands in for the production git host** (`git.playground.localhost`,
  one rootless pod, SQLite, about 70 MiB). The three-repo split is otherwise
  kept: `platform/` and `sdk/` stay in this repository; `projects/` here is
  only the seed for `playground/projects`, pushed once at bring-up
  (`platform/gitea/seed.sh`). After that, Gitea is where pipelines, apps and
  widgets change. `task ctl -- projects-sync` keeps the two in step by owner:
  the platform's guidance (`CLAUDE.md`, `README.md`, `.gitignore`, the skills
  in `.claude/`) goes from here to Gitea as a bot pull request (`--push`);
  everything else comes from Gitea's `main` into `projects/` here (`--pull`).
  Without it, editing the platform's guidance here has no effect.
- **Sign-in through Keycloak**, linked by user name to the account
  `playgroundctl onboard` creates; `playground-admins` are Gitea admins and
  owners of the `playground` organisation. No SSH, HTTPS only. No Actions
  runner, so no CI checks on pull requests.
- **Rules on `main`**: changes only through a pull request, but no approval
  is required, so a presenter can merge their own pull request without
  switching users. Production would require at least one reviewer (and stop
  admins skipping it): `PROTECTION` in `playgroundctl`. Only
  the platform bot (`playground-bot`) pushes to `main` directly: for the seed
  and for `task check`'s own test apps, which add commits to the history.
- **Git credentials**: each person's Gitea token is in OpenBao
  (`kv/playground/git/<user>`, readable only by them). In notebooks a git
  credential helper reads it on each push or pull, so it is never stored in
  the home volume. git-sync and `pipelines-ci` use the bot's read-only token.
  Notebooks reach Gitea at its in-cluster address (git rewrites the
  `git.playground.localhost` URLs), because libcurl, which git uses, sends
  every `*.localhost` name to 127.0.0.1.
- **Templates** (`sdk/templates`, copier) are baked into the notebook image
  at `/opt/playground/templates`. Production would version them in the SDK
  repository so `copier update` can bring projects up to date.

### Outside sources and stores

- **One fixed read-only login per outside database**, kept in OpenBao KV
  (`kv/playground/sources/<name>`) and handed to people and pipelines; apps
  can't read it. Everyone shares that login, so the database's own audit log
  can't tell people apart. Production should prefer an account that can
  create users, so OpenBao issues a short-lived login per person and run,
  as it does for the demo's own sources.
- **Network rules by address**: k3s NetworkPolicies have no host-name rules,
  so `add-source` resolves the host from inside the cluster and allows those
  addresses and that port for notebooks, pipeline runs and CloudBeaver. If a
  managed database changes address, `task ctl -- sync-outside` updates the
  rule.
- **Buckets through an egress proxy** (Squid, about 10 MiB)
  with a host-name allow-list, because cloud storage addresses are too many
  and change too often for address rules. DuckDB has one proxy setting for
  all S3 traffic, so on a connection that has an outside store set up, the
  platform's own SeaweedFS traffic goes through the proxy too (the proxy
  allows it). The proxy's access log is at `/tmp/access.log` in its pod:
  Squid can't reopen the container's output by path in this runtime.
- **The logins live only in OpenBao**; the registry of what was added
  (ConfigMap `vetinari/outside-sources`, no secrets) and the network rules
  are re-applied from it, and `task ctl -- sources --check` says which logins
  OpenBao doesn't have (to add again, should it lose its data).
- **The checks' throwaway source and bucket** (`check/fixture.py`: a
  database with its own read-only login in the sandbox Postgres, registered
  with `add-source` and removed again; a test bucket in SeaweedFS) prove
  everything except the path to the internet; the demo itself uses real
  sources. MySQL sources (`add-source --kind mysql`) are covered by unit
  tests only: no MySQL server is reachable from the checks.

### Agents over MCP

- **Both MCP endpoints run inside each person's notebook server**, behind
  JupyterHub's login: Jupyter's (`jupyter-mcp-server`, which also brings
  JupyterLab real-time collaboration with it) and marimo's (code mode: list
  the open notebooks, run code in their kernels; it only sees notebooks open
  in the browser). marimo's endpoint ignores `--base-url` in 0.25.2, so the
  image patches its mount to work behind JupyterLab's proxy.
- **The agent acts as the person**: same OpenBao identity, same sources,
  schema and bucket, same Gitea account for pull requests. That is the point,
  and also the risk: a token for these endpoints can run code as you.
  `task mcp` makes a token that only reaches your own server, valid for 7
  days, stored in Claude Code's config (`~/.claude.json`). Production would
  use short-lived tokens issued through the identity provider, and log the
  agent's calls.
- **Workstation setup is manual**: Node (Claude Code) doesn't resolve
  `*.playground.localhost` on every system (`task hosts INSTALL=1`) and needs
  `NODE_EXTRA_CA_CERTS` for the demo's CA. Real DNS and certificates remove
  both.

### Stand-in services

- **MLflow** uses SQLite on a PVC; artifacts go to the SeaweedFS bucket
  `mlflow-artifacts` (served through the tracking server, so clients need no
  S3 keys). It is seeded with one example experiment
  (`examples/churn-baseline`, three runs). Its UI is behind oauth2-proxy (so
  it needs `vetinari-workspace` up). Its
  GenAI job workers are disabled (`MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false`)
  to keep its memory small.
- **The gateway's endpoints, usage and traces aren't in the main MLflow UI**:
  the gateway is its own `mlflow server`, with its own database. Its UI is at
  <https://gateway.playground.localhost>, for `playground-admins` only
  (oauth2-proxy's sign-in, then its group check: everyone else gets 403),
  because the traces hold everyone's prompts and answers. Admins can also
  change endpoints there; the setup step `gateway-config` sets them back at
  the chart's next install or upgrade. `llm_endpoints()` lists the endpoint names.

## Out of scope for the demo

- Production Traefik and certificates, and real DNS.
- OpenBao high availability and proper unsealing (a static key in a Secret here).
- Backups and snapshots.
- GPU training.
- Multiple replicas: everything runs one replica.
- Ollama and LiteLLM (replaced by MLflow's gateway here).
- Per-user LLM keys (see "No per-user virtual keys" above).
- GitHub Actions and release automation: there is no CI on pull requests,
  and no versioning of the SDK or the templates.
- Kubernetes auth from an OpenBao outside the cluster.
