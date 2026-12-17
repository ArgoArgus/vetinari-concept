#!/bin/bash
# postStart hook of a JupyterHub user pod (see charts/vetinari-workspace/values.yaml), run at every server start.
# Never fails: a failing postStart hook would kill the server.
log=~/.playground-start.log
exec >>"$log" 2>&1
echo "--- $(date -Is) server start"

# DuckDB extensions shipped in the image (no internet in the pod).
mkdir -p ~/.duckdb ~/examples
cp -r --update=none /opt/duckdb/extensions ~/.duckdb/ || true

# The example notebooks: new ones are added and updated ones replace a copy
# that is still exactly a version an image shipped (listed in
# /opt/playground/examples-shipped.sha256 and in ~/.playground-examples.sha256,
# which this hook keeps). A person's edits are never lost: an edited copy of
# an older version is kept as <name>.yours next to the new one, and an edited
# copy of the current version is left alone.
shipped=~/.playground-examples.sha256
(
  cd /opt/playground/examples &&
  find . -type f -print0 | while IFS= read -r -d '' f; do
    dst=~/examples/"$f"
    new=$(sha256sum "$f" | cut -d' ' -f1)
    if [ -e "$dst" ]; then
      cur=$(sha256sum "$dst" | cut -d' ' -f1)
      [ "$cur" = "$new" ] && continue
      # This version was installed before, so the difference is the person's edit: leave it.
      grep -qxF "$new  $f" "$shipped" 2>/dev/null && continue
      if ! cat /opt/playground/examples-shipped.sha256 "$shipped" 2>/dev/null | grep -qxF "$cur  $f"; then
        cp -p "$dst" "$dst.yours"
        echo "examples: kept your edited $f as $f.yours"
      fi
    fi
    mkdir -p "$(dirname "$dst")"
    cp "$f" "$dst"
    echo "examples: $f installed"
  done
  find . -type f -exec sha256sum {} + | cat - "$shipped" 2>/dev/null | sort -u > "$shipped.new" && mv "$shipped.new" "$shipped"
) || true

# ~/reference: what the notebooks import, to read (the installed playground_helpers is outside the home folder,
# where JupyterLab and marimo can't browse). A link to the installed copy (read-only), and what it is.
# Both are made again at every start: the link follows the image, and the README is ours to rewrite.
(
  mkdir -p ~/reference &&
  pkg=$(/opt/conda/bin/python -c "import os, playground_helpers; print(os.path.dirname(playground_helpers.__file__))") &&
  ln -sfn "$pkg" ~/reference/playground_helpers &&
  cat > ~/reference/README.md <<'MD'
# Reference

`playground_helpers/` is the package every notebook, app, pipeline and widget imports
(`from playground_helpers import ...`), exactly as installed in this server: read it here, it can't
be edited (its source is the platform's repository, `sdk/helpers`; an update comes with a new image).

Where to start:

- `__init__.py`: what the package offers at the top level (sources, stores, the sandbox, `check`,
  `deliver`, `describe`).
- `credentials.py`: how logins come from OpenBao; `_bao.py`: which identity is asking.
- `widgets/`: building widgets. `_widget.py` (`@widget`, discovery), `_blocks.py` (Kpi, Chart,
  Table, Map, ...), `_run.py` (`run()`), `_save.py` (`save_widget()`), `_scope.py` (tenants).

In code: `help(playground_helpers)`, `help(run)`, or `run?` in a Jupyter cell. The widget gallery's
docs (https://widgets.<domain>/docs) describe the blocks and parameters with examples.
MD
) || echo "reference: not made"

# marimo's AI features through the playground's model gateway, in the person's marimo.toml; the
# gateway adds the key, so the keys here are placeholders. Provider settings are locked in marimo's
# settings (pods can't reach other providers, and the gateway holds the key).
# - "Generate with AI" / "Edit with AI" (edit_model): marimo's Anthropic provider, which the
#   Anthropic SDK points at the gateway's Anthropic passthrough (ANTHROPIC_BASE_URL, set by
#   JupyterHub). Model claude-haiku-5-5 (the gateway's endpoint of that name): on Anthropic's API
#   pydantic-ai, which marimo uses, gets structured answers that match their schema (cells).
# - The chat panel (chat_model): the gateway's OpenAI passthrough, endpoint chat-marimo (the same
#   model through Anthropic's OpenAI-compatible API). The chat rebuilds its system prompt each turn
#   and replays earlier turns; replayed thinking blocks would fail Anthropic's same-conversation
#   check on the native API, and the OpenAI format carries none.
# max_tokens 32768, marimo's own default for Anthropic: marimo turns Claude's thinking on, and thinking
# plus several generated cells don't fit in less. Autocomplete stays off: it would
# send a request on nearly every pause in typing. The chat starts in agent mode: it can edit, add and
# delete cells and run them (with the person's own rights), rather than only suggesting new cells;
# people can switch modes in the chat panel. The person's other marimo settings are kept.
/opt/conda/bin/python3 - <<'PY' || echo "marimo AI settings: not written"
import os, pathlib, tomlkit
p = pathlib.Path.home() / ".config" / "marimo" / "marimo.toml"
p.parent.mkdir(parents=True, exist_ok=True)
doc = tomlkit.parse(p.read_text()) if p.exists() else tomlkit.document()
ai = doc.setdefault("ai", tomlkit.table())
model = "anthropic/claude-haiku-5-5"            # cells: generate and edit
chat = "playground/chat-marimo"                  # the chat panel
gateway = os.environ.get("MLFLOW_GATEWAY_URI", "http://mlflow-gateway.vetinari.svc:5000").rstrip("/")
ai["enabled"] = True
ai["allow_provider_config"] = False
ai["max_tokens"] = 32768
ai["mode"] = "agent"
ai["anthropic"] = {"api_key": "unused-the-gateway-holds-the-key"}
ai["custom_providers"] = {"playground": {"base_url": f"{gateway}/gateway/openai/v1",
                                         "api_key": "unused-the-gateway-holds-the-key"}}
models = ai.setdefault("models", tomlkit.table())
models["chat_model"] = chat
models["edit_model"] = model
models.pop("autocomplete_model", None)
models["custom_models"] = [chat]
models["displayed_models"] = [chat, model]
# Column names in the data sources panel and the AI's get_database_tables tool. marimo loads only table
# names for Postgres by default, so the AI guessed columns; with columns it still loads in about a second.
doc.setdefault("datasources", tomlkit.table())["auto_discover_columns"] = True
p.write_text(tomlkit.dumps(doc))
print(f"marimo AI settings: chat {chat}, cells {model}, through the gateway")
PY

# Exchange the person's Keycloak access token (put in KC_ACCESS_TOKEN by the
# hub's auth_state_hook) for an OpenBao token. The JWT goes on stdin, not argv.
# Tried for up to 45 s: a new pod's network rules can take a few seconds to
# apply (OpenBao refuses the first connections), and OpenBao itself may still
# be starting after the cluster restarted.
umask 077
bao_login() {
  [ -n "${KC_ACCESS_TOKEN:-}" ] || return 1
  local deadline=$((SECONDS + 45)) try=1
  while :; do
    if printf '%s' "$KC_ACCESS_TOKEN" | bao write -field=token auth/jwt-playground/login role=notebook jwt=- \
         > ~/.bao-token.new 2> ~/.bao-login.err && [ -s ~/.bao-token.new ]; then
      rm -f ~/.bao-login.err
      return 0
    fi
    # A refused token won't be accepted on a second try: only network trouble is worth waiting out.
    grep -qiE "connection refused|i/o timeout|no such host|connection reset|503|502" ~/.bao-login.err || break
    [ $SECONDS -lt $deadline ] || break
    echo "OpenBao not reachable yet (try $try): $(head -c 160 ~/.bao-login.err | tr '\n' ' ')"
    try=$((try + 1))
    sleep 3
  done
  cat ~/.bao-login.err; rm -f ~/.bao-login.err
  return 1
}
if bao_login; then
  mv ~/.bao-token.new ~/.bao-token
  # The bao CLI's own token file, so `bao read ...` in a terminal just works.
  ln -sf .bao-token ~/.vault-token
  echo "OpenBao login ok"
else
  # No stale token from an earlier session: the helpers then say what to do.
  rm -f ~/.bao-token.new ~/.bao-token ~/.vault-token
  echo "OpenBao login FAILED (restart the server from the hub's control panel)"
fi

# marimo's data sources and storage panels show the connections a notebook defines (SQLAlchemy
# engines, fsspec filesystems). A personal marimo snippet, "Playground: my data", defines one for
# each thing this person may use: the sandbox, every registered source and store, and their
# buckets. It is listed in marimo's Snippets panel ([snippets] custom_paths in marimo.toml) and
# rewritten at every start, so sources registered since appear after a restart.
# The same step writes marimo's ai.rules, appended to every AI request: how data is reached here
# (helpers, no passwords, no internet or installs), what this person may read and write, and the
# installed libraries, so the AI writes code that works in the playground.
/opt/conda/bin/python3 - <<'PY' || echo "marimo data snippet: not written"
import keyword, pathlib, re, tomlkit
from playground_helpers import identity, list_sources, list_stores, s3_filesystem, store_path, tile_servers

def names(fn):
    try:
        return fn()
    except Exception as e:  # no OpenBao token yet: the snippet still has the sandbox and buckets
        print(f"marimo data snippet: {fn.__name__}: {e}")
        return []

taken = {"sa", "fsspec", "sandbox", "buckets", "s3_filesystem", "sandbox_url", "source_creds"}
def var(name):
    v = re.sub(r"\W", "_", name).lower()
    if not v.isidentifier() or keyword.iskeyword(v) or v in taken:
        v = f"src_{v}"
    taken.add(v)
    return v

user = identity().name
domain = __import__("os").environ.get("PLAYGROUND_DOMAIN", "playground.localhost")
sources, stores = names(list_sources), names(list_stores)

def store_folders(name):  # a store's top-level folders, for the AI guide (what's in it, not just its name)
    try:
        root = store_path(name, "").rstrip("/")
        found = [x.rstrip("/").rsplit("/", 1)[-1] for x in s3_filesystem(store=name).ls(root)]
        found = sorted(f for f in found if f and not f.startswith(("_", ".")))
        return f"{name} ({', '.join(found[:20])}{', ...' if len(found) > 20 else ''})" if found else name
    except Exception as e:
        print(f"marimo data snippet: listing store {name}: {e}")
        return name

def tiles():  # registered vector tile servers and their sources, for the AI guide
    try:
        return "; ".join(f"{n}: {', '.join(sorted(t.get('sources', {})))}" for n, t in tile_servers().items())
    except Exception as e:
        print(f"marimo data snippet: tile servers: {e}")
        return ""
lines = [
    "    import fsspec",
    "    import sqlalchemy as sa",
    "    from playground_helpers import s3_filesystem, sandbox_url, source_creds",
    "",
    "    sandbox = sa.create_engine(sandbox_url(sqlalchemy=True))  # your schema, team and curated",
    "    # The data sources panel lists the schemas you may use (Postgres shows every schema's name,",
    "    # also the platform's own, whose columns you can't read)",
    "    _all_schemas = sandbox.dialect.get_schema_names",
    "    sandbox.dialect.get_schema_names = lambda conn, **kw: [s for s in _all_schemas(conn, **kw) if conn.execute(",
    "        sa.text(\"select has_schema_privilege(:s, 'USAGE')\"), {\"s\": s}).scalar()]",
]
lines += [f"    {var(n)} = sa.create_engine(source_creds({n!r}).url)  # source {n}, read-only" for n in sources]
lines += [f"    buckets = fsspec.filesystem(\"playground\")  # user-{user}, team and curated (apps: team, curated)"]
lines += [f"    {var(n)} = s3_filesystem(store={n!r})  # store {n}, read-only" for n in stores]
snippet = f'''import marimo

app = marimo.App()


@app.cell
def _(mo):
    mo.md(
        r"""
        # Playground: my data

        Connections to everything you may use in the playground, for marimo's data sources and
        storage panels (and SQL cells: pick the engine). Logins come from OpenBao when the cell
        runs; nothing is typed or stored in the notebook. A published app connects to the same
        sources and stores, and to the sandbox's curated and team (never your own schema or bucket).
        """
    )
    return


@app.cell
def _():
{chr(10).join(lines)}
    return


@app.cell
def _():
    import marimo as mo
    return (mo,)


if __name__ == "__main__":
    app.run()
'''
home = pathlib.Path.home()
folder = home / ".config" / "marimo" / "snippets"
folder.mkdir(parents=True, exist_ok=True)
(folder / "playground-data.py").write_text(snippet)
p = home / ".config" / "marimo" / "marimo.toml"
doc = tomlkit.parse(p.read_text()) if p.exists() else tomlkit.document()
rules = f"""This notebook runs in the Data Playground, as {user}. The notebook server has no internet, but the viewer's
browser loads map tiles, so maps work (see Maps).
- Never write passwords or keys: playground_helpers reads every login from OpenBao.
  Sources (read-only): source_creds(name).url (SQLAlchemy, pandas), .dsn (psycopg, DuckDB ATTACH; Postgres only).
  Registered when this server started: sources {", ".join(sources) or "none"}; stores {", ".join(stores) or "none"}.
  Sources and stores can be added at any time: list_sources() and list_stores() give the current lists, so check
  them before saying one isn't available.
- Sandbox Postgres: sandbox_url() for psycopg, sandbox_url(sqlalchemy=True) for SQLAlchemy. Write to schema {user}
  (yours), or to team (shared) through sandbox_url(shared="team"); read curated (published by pipelines; read-only).
- Object storage (S3 buckets): user-{user} is the person's own ("my store", "my bucket", "my storage", "my files"
  mean this one), team is shared, curated is read-only. Save data there, never to a local path: the notebook
  server's disk isn't where the playground keeps data.
  Write: df.to_parquet("playground://user-{user}/<name>.parquet"), df.to_csv("playground://user-{user}/<name>.csv",
  index=False), or DuckDB: con = s3_setup(duckdb.connect()); con.execute("COPY t TO 's3://user-{user}/<name>.parquet'").
  Read: pd.read_parquet("playground://user-{user}/<name>.parquet"), pd.read_csv("playground://team/<key>"), or DuckDB
  SELECT * FROM 's3://<bucket>/<key>'. List: fsspec.filesystem("playground").ls("user-{user}").
  The playground:// filesystem and s3_setup() bring the person's keys: never pass keys or storage_options.
  When code uses the buckets, define them once as a variable, buckets = fsspec.filesystem("playground") (import
  fsspec), unless the notebook already has it: marimo's storage panel shows a filesystem only when a cell defines
  one as a variable, never from paths.
- Outside stores (other teams' buckets, read-only), named in list_stores(): s3_setup(con, store=name) and
  store_path(name, "<glob>"). These are not the person's own storage. Top-level folders when this server started:
  {"; ".join(store_folders(n) for n in stores) or "none"}. Folders are usually Parquet, partitioned as key=value;
  list one first with s3_filesystem(store=name).ls(store_path(name, "<folder>")). Read with DuckDB:
  con = s3_setup(duckdb.connect(), store=name); con.sql(f"SELECT * FROM read_parquet('{{store_path(name,
  '<folder>/**/*.parquet')}}', hive_partitioning=true)").
- Maps: plotly px.scatter_map(df, lat=..., lon=..., map_style="white-bg"), then
  fig.update_layout(map_layers=[basemap().plotly_layer()]) (basemap() from playground_helpers: Mapbox, or CARTO), shown
  with mo.ui.plotly(fig). Vector tiles go on top: vector_tiles(server, source, **filters).plotly_layer(type="circle",
  color="#0a6fae") in map_layers after the basemap; tile_servers() gives each source's layers and fields (filters use
  the fields, e.g. region="north"). Tile servers: {tiles() or "none registered"}.
- Apps: notebooks are interactive with mo.ui elements (dropdown, slider, table, plotly); cells rerun when an element
  changes. To publish one as an app, it goes in apps/ in ~/projects (the projects repository; served at
  https://apps.{domain} after a merge).
- Publishing rules (apps run as the app server, not as {user}): an app reads the registered sources and stores
  (read-only, live) and the curated and team schemas and buckets, and writes nothing; never {user}'s own schema or
  bucket (it fails for viewers). Data that needs shaping first goes through a pipeline asset
  (pipelines/pipelines/assets/) that writes curated; after its pull request is merged, materialise it once in
  Dagster. Start from a template: copier copy /opt/playground/templates/<pipeline-asset,
  marimo-app or widget> ~/projects. Widgets (widgets/) read sources, stores and curated. Everything reaches main
  through a branch and a pull request in Gitea. Before publishing, test it as the platform will run it:
  check("~/projects/<apps|widgets|pipelines/pipelines/assets>/<name>.py") (from playground_helpers) shows "ok" or
  the first error, its line and a hint. Assets write their own tables to target_schema() (curated in Dagster,
  {user}'s own schema in a notebook, where check() materialises them).
- LLMs: llm_chat(...) from playground_helpers (the model gateway).
- No pip installs or downloads. Installed: pandas, polars, numpy, pyarrow, duckdb (httpfs, spatial, postgres and
  excel extensions: LOAD them; read_xlsx for Excel), sqlalchemy, psycopg, pymysql, geopandas, shapely, altair, plotly, matplotlib, seaborn,
  scikit-learn, scipy, statsmodels, dlt, dagster, mlflow, s3fs, openpyxl. Suggest only these.
- If the notebook defines the "Playground: my data" connections (sandbox, buckets, one per source and store),
  use them, e.g. mo.sql(..., engine=sandbox).
- Before writing SQL against a table, look up its columns with the get_database_tables tool. Search with a bare
  table or schema name (query "stations" or "curated"), never connection.table ("transit.stations" matches
  nothing). Never guess column names."""
ai = doc.setdefault("ai", tomlkit.table())
ai["rules"] = tomlkit.string(rules, multiline=True)
snippets = doc.setdefault("snippets", tomlkit.table())
paths = [x for x in snippets.get("custom_paths", []) if x != str(folder)]
snippets["custom_paths"] = [*paths, str(folder)]
p.write_text(tomlkit.dumps(doc))
print(f"marimo data snippet: {len(lines) - 4} connections; ai.rules: {len(rules)} characters")
PY

# Git: the projects repository in Gitea, cloned into ~/projects once. URLs
# copied from Gitea's pages (https://git.<domain>/...) are rewritten to its
# in-cluster address: libcurl, which git uses, sends every *.localhost name to
# 127.0.0.1. The token comes from OpenBao on each use.
domain="${PLAYGROUND_DOMAIN:-playground.localhost}"
gitea=http://gitea.vetinari.svc:3000/
git config --global user.name "$JUPYTERHUB_USER"
git config --global user.email "$JUPYTERHUB_USER@$domain"
git config --global init.defaultBranch main
git config --global pull.rebase false
git config --global url."$gitea".insteadOf "https://git.$domain/"
git config --global credential."$gitea".helper playground
if [ -s ~/.bao-token ] && [ ! -d ~/projects/.git ]; then
  if timeout 60 git clone -q "https://git.$domain/playground/projects.git" ~/projects; then
    echo "cloned playground/projects into ~/projects"
  else
    echo "clone of playground/projects FAILED"
  fi
fi
exit 0
