"""The demo set (docs/demo-plan.md): fake data that never mixes with real data.

    playgroundctl demo-setup          make or repair the demo's places, and register them (idempotent)
    playgroundctl demo-publish        put the demo's pipeline and widgets on main of the projects repository
    playgroundctl demo-remove [--yes] remove all of it again (the chart vetinari-demo goes separately)

Its places, each the demo's alone:
- the database `demo` on its own Postgres server (CNPG cluster demo-db, PostGIS; the chart
  vetinari-demo makes the server), read through the login demo_reader and registered as the source
  `demo`, like any outside database;
- the SeaweedFS bucket `demo`, written by the identity demo-writer (the seed job's keys, in the
  Secret demo-writer) and read by demo-reader, registered as the store `demo`;
- the sandbox schema `demo`, owned by pipelines and readable like curated: the demo pipeline's output;
- the bucket `demo-images`: placeholder pictures, which a browser loads straight from
  https://s3.<domain>/demo-images/... (anyone may read a file there, nobody may list it: SeaweedFS's
  `anonymous` identity gets Read on this bucket alone).

Its logins and keys are made once and kept in OpenBao (kv/playground/demo/credentials), so running
demo-setup again changes nothing that works. All of it is DEMO-ONLY.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import time
from pathlib import Path

from . import backends as b
from . import dashboards, outside, tiles, widgets

NAME = "demo"                       # the source, the store, the bucket and the sandbox schema
IMAGES = "demo-images"              # the public-read bucket of placeholder pictures
ANONYMOUS = "anonymous"             # SeaweedFS's identity for requests without keys
ANON_READ = f"Read:{IMAGES}"
DB_CLUSTER = "demo-db"
DB = "demo"
DB_OWNER = "demo_owner"             # CNPG's initdb owner: the seed job writes as it (Secret demo-db-app)
DB_READER = "demo_reader"
WRITER, READER = "demo-writer", "demo-reader"   # SeaweedFS identities
# The demo tenants' folders of the tenants bucket (entitlements.tenant_name of demo:summit-logistics, demo:harbor-foods):
# the seed writes each one's own file there (fleet.csv, targets.csv); demo-remove deletes them.
TENANT_FOLDERS = ("tenant_demo_summit_logistics", "tenant_demo_harbor_foods")
WRITER_SECRET = "demo-writer"       # the writer's keys, for the seed job
KV = "playground/demo/credentials"
S3_ENDPOINT = "http://seaweedfs-s3.vetinari.svc:8333"
DESCRIPTION = "DEMO: fake data (Centurion, South Africa); see docs/demo-plan.md"


# Martin, the demo's private tile server (charts/vetinari-demo, templates/martin.yaml).
TILES = "demo-tiles"
MARTIN = "martin-demo"
MARTIN_SECRET = "demo-martin"


def martin_secret(creds: dict) -> dict:
    """Martin's login: demo_reader (read-only), as a connection string (stdin to kubectl, never argv)."""
    url = (f"postgresql://{DB_READER}:{creds['reader_password']}@{DB_CLUSTER}-rw.vetinari.svc:5432/{DB}"
           "?sslmode=require")
    return {"apiVersion": "v1", "kind": "Secret",
            "metadata": {"name": MARTIN_SECRET, "namespace": "vetinari",
                         "labels": {"app.kubernetes.io/part-of": "vetinari", "vetinari/demo": "true"}},
            "type": "Opaque", "stringData": {"DATABASE_URL": url}}


def register_tiles(timeout: int = 600) -> None:
    """Martin as the private tile server demo-tiles, once it answers (its catalog is read from inside the widget
    server, the only pod that may reach it)."""
    if b.run(["kubectl", "-n", "vetinari", "get", "deploy", MARTIN], check=False).returncode != 0:
        say(f"demo: no {MARTIN} (demo.martin.enabled is off): no tile server registered")
        return
    b.run(["kubectl", "-n", "vetinari", "rollout", "status", f"deploy/{MARTIN}", f"--timeout={timeout}s"])
    tiles.cmd_add_tiles(argparse.Namespace(name=TILES, url=None, upstream=f"http://{MARTIN}.vetinari.svc:3000",
                                           ip=None, description=DESCRIPTION))


# The demo's embeds (fixed DEMO-ONLY keys, so a demo page's snippet keeps working): one for the team, unscoped;
# one for the demo tenants (a tenant token per call), its server secret in the Secret demo-tenants-embed.
TENANT_WIDGETS = ["demo-location-map", "demo-location-card", "demo-visits-trend", "demo-region-summary",
                  "demo-movement-heatmap", "demo-area-summary",
                  # what the locations sell (widgets/demo_products.py), for Category Pulse
                  "demo-product-pulse", "demo-category-mix", "demo-category-trend", "demo-seasonality",
                  "demo-category-flow", "demo-basket-network", "demo-range-map", "demo-top-movers",
                  "demo-price-position", "demo-category-leaderboard", "demo-category-insights", "demo-location-range",
                  # the market on the map (widgets/demo_market.py), for Market Map
                  "demo-market-map", "demo-market-overview", "demo-market-area", "demo-movement-map",
                  "demo-movement-summary",
                  # on the tenants' own files (tenant_files): Summit's fleet list, Harbor Foods' targets
                  "demo-fleet-coverage", "demo-visit-targets"]
# The demo's dashboards (demo/dashboards/<name>.json) and their rules: Market Explorer for every demo tenant,
# Movement for demo tenants granted kiosks (Harbor Foods, not Summit Logistics); Category Pulse and Market Map for every
# demo tenant; the team's internal one takes none.
DASHBOARDS = {
    "demo-market-explorer": [{"provider": "demo"}],
    "demo-category-pulse": [{"provider": "demo"}],
    "demo-market-map": [{"provider": "demo"}],
    "demo-movement": [{"provider": "demo", "grants": [{"dimension": "location_type", "value": "kiosk"}]}],
    "demo-operations": [],
    # each on one tenant's own file, so for that tenant only (the other has no such file)
    "demo-fleet": [{"tenants": ["demo:summit-logistics"]}],
    "demo-targets": [{"tenants": ["demo:harbor-foods"]}],
}
EMBEDS = {
    "demo-internal": {"key": "pgw_DemoInternal000000000000", "widgets": TENANT_WIDGETS + ["demo-locations-admin"],
                      "tenant": False, "dashboards": ["demo-operations"]},
    "demo-tenants": {"key": "pgw_DemoTenants0000000000000", "widgets": TENANT_WIDGETS, "tenant": True,
                     "secret_to": "vetinari/demo-tenants-embed",
                     "dashboards": ["demo-market-explorer", "demo-market-map", "demo-movement", "demo-category-pulse",
                                    "demo-fleet", "demo-targets"]},
}


def embed_args(name: str) -> argparse.Namespace:
    e = EMBEDS[name]
    return argparse.Namespace(
        name=name, origin=[f"https://demo.{b.DOMAIN}"], widget=list(e["widgets"]), remove_origin=[], remove_widget=[],
        replace=True, rotate_secret=False, all_widgets=False, key=e["key"], if_missing=False,
        dashboard=list(e["dashboards"]), remove_dashboard=[], all_dashboards=False,
        description="DEMO: the demo set's embed (docs/demo-plan.md)", tenant=e["tenant"],
        tenants=["demo:*"] if e["tenant"] else [], secret_to=e.get("secret_to"), unscoped=not e["tenant"])


# The demo's files in projects/ (the copy of the projects repository; demo-remove takes exactly these off main).
DEMO_FILES = ["widgets/demo", "pipelines/pipelines/assets/demo_tenants.py",
              "pipelines/pipelines/assets/demo_location_measurement.py"]
# Where the demo's widgets were before widgets/demo/ (one file per group): taken off main by demo-publish and
# demo-remove, so a cluster seeded before the move doesn't have every widget twice.
RETIRED_FILES = ["widgets/demo_locations.py", "widgets/demo_admin.py", "widgets/demo_products.py",
                 "widgets/demo_market.py", "widgets/scopes_demo.py"]


def files_root() -> Path:
    """projects/: in the ops image (PLAYGROUND_SEED_ROOT/projects), or of this checkout."""
    seed = os.environ.get("PLAYGROUND_SEED_ROOT")
    return Path(seed) / "projects" if seed else Path("projects")


def dashboards_root() -> Path:
    seed = os.environ.get("PLAYGROUND_SEED_ROOT")
    return Path(seed) / "demo" / "dashboards" if seed else Path("demo") / "dashboards"


def publish_dashboards(add_only: bool = False) -> None:
    """The demo's dashboards and their rules. demo/dashboards is their source: a file that changed becomes a new
    published version, over any edits made in the builder (an unchanged one is left as it is). add_only: only
    dashboards that don't exist yet."""
    root = dashboards_root()
    have = set(b.psql("SELECT name FROM dashboards.dashboards").split()) if add_only else set()
    for name, rules in DASHBOARDS.items():
        if name in have:
            say(f"dashboard {name}: there already (the builder owns it; publish from a checkout to replace it)")
            continue
        dashboards.cmd_publish(argparse.Namespace(file=str(root / f"{name}.json"), name=name, note="the demo set",
                                                  draft=False, by="demo"))
        for rule in rules:
            dashboards.cmd_assign(argparse.Namespace(
                name=name, tenant=rule.get("tenants", []), provider=rule.get("provider"),
                grant=[f"{g['dimension']}={g['value']}" for g in rule.get("grants", [])], exactly=False,
                note="the demo set", by="demo"))


def publish_args(root: Path, update: bool = True) -> argparse.Namespace:
    return argparse.Namespace(paths=list(DEMO_FILES), src=str(root), update=update)


def say(msg: str) -> None:
    print(msg, flush=True)


# --- credentials: made once, kept in OpenBao ----------------------------------------------------

def credentials() -> dict:
    creds = b.kv_get(KV) or {}
    changed = False
    if not creds.get("reader_password"):
        creds["reader_password"] = b.random_key(32)
        changed = True
    for ident in (WRITER, READER):
        if not (creds.get(ident) or {}).get("access_key"):
            creds[ident] = {"access_key": "DEMO" + b.random_key(16).upper(), "secret_key": b.random_key(40)}
            changed = True
    if changed:
        b.kv_put(KV, creds)
    return creds


# --- the demo database ----------------------------------------------------------------------

def wait_for_db(timeout: int = 900) -> str:
    """The demo-db primary, once it is Ready (the first start pulls the PostGIS image)."""
    deadline = time.time() + timeout
    while True:
        try:
            pod = b.sandbox_pod(DB_CLUSTER)
            if b.run(["kubectl", "-n", "vetinari", "wait", "--for=condition=Ready", f"pod/{pod}",
                      "--timeout=10s"], check=False).returncode == 0:
                return pod
        except b.CommandError:
            pass
        if time.time() > deadline:
            raise b.CommandError(f"{DB_CLUSTER} isn't ready after {timeout} s (is the chart vetinari-demo installed?)")
        time.sleep(10)


def db_sql(reader_password: str) -> str:
    """PostGIS, and the read-only login: CONNECT and SELECT, nothing else (add-source checks)."""
    pw = b.sql_literal(reader_password)
    return f"""
CREATE EXTENSION IF NOT EXISTS postgis;
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{DB_READER}') THEN
    CREATE ROLE {DB_READER} LOGIN;
  END IF;
END $$;
ALTER ROLE {DB_READER} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE CONNECTION LIMIT 20 PASSWORD {pw};
ALTER ROLE {DB_READER} SET default_transaction_read_only = on;
REVOKE ALL ON DATABASE {DB} FROM PUBLIC;
GRANT CONNECT ON DATABASE {DB} TO {DB_OWNER}, {DB_READER};
GRANT USAGE ON SCHEMA public TO {DB_READER};
GRANT SELECT ON ALL TABLES IN SCHEMA public TO {DB_READER};
ALTER DEFAULT PRIVILEGES FOR ROLE {DB_OWNER} IN SCHEMA public GRANT SELECT ON TABLES TO {DB_READER};
{MARTIN_SQL}"""


TENANTS_REMOVE_SQL = """
DO $$ DECLARE t record; BEGIN
  FOR t IN SELECT tenant_id, entitlements.tenant_name(tenant_id) AS n FROM entitlements.tenants
           WHERE provider = 'demo' AND tenant_id LIKE 'demo:%' LOOP
    EXECUTE format('DROP SCHEMA IF EXISTS %I CASCADE', t.n);
    EXECUTE format('DROP ROLE IF EXISTS %I', t.n);
  END LOOP;
END $$;
WITH d AS (DELETE FROM entitlements.tenants WHERE provider = 'demo' AND tenant_id LIKE 'demo:%' RETURNING tenant_id)
SELECT string_agg(tenant_id, ', ' ORDER BY tenant_id) FROM d;
"""


# Martin's two tile sources (function sources: Martin passes the tile's z/x/y and the query string as JSON).
# Each applies its filters in the database, so whatever reaches Martin, a region (and a location type) given is a
# region kept to: the widget server's tile gateway forces a tenant's grants onto exactly these parameters
# (tile_scope in widgets/scopes_demo.py). plpgsql, so they can exist before the seed makes the tables they read.
MARTIN_SQL = r"""
CREATE OR REPLACE FUNCTION public.demo_locations(z integer, x integer, y integer, query_params json)
RETURNS bytea LANGUAGE plpgsql STABLE PARALLEL SAFE AS $f$
DECLARE r text := nullif(query_params->>'region', ''); t text := nullif(query_params->>'location_type', '');
        mvt bytea;
BEGIN
  SELECT ST_AsMVT(q, 'demo_locations', 4096, 'geom') INTO mvt FROM (
    SELECT ST_AsMVTGeom(ST_Transform(l.geom, 3857), ST_TileEnvelope(z, x, y), 4096, 64, true) AS geom,
           l.location_id::text AS location_id, l.name, l.location_type, l.region
    FROM public.locations l
    WHERE l.geom && ST_Transform(ST_TileEnvelope(z, x, y, margin => 64.0 / 4096), 4326)
      AND (r IS NULL OR l.region = r) AND (t IS NULL OR l.location_type = t)) q;
  RETURN mvt;
END $f$;
COMMENT ON FUNCTION public.demo_locations(integer, integer, integer, json) IS
  '{"description": "DEMO: the demo locations (region and location_type filter them)", "vector_layers": [{"id": "demo_locations", "fields": {"location_id": "String", "name": "String", "location_type": "String", "region": "String"}}]}';

CREATE OR REPLACE FUNCTION public.demo_movement(z integer, x integer, y integer, query_params json)
RETURNS bytea LANGUAGE plpgsql STABLE PARALLEL SAFE AS $f$
DECLARE r text := nullif(query_params->>'region', '');
        d integer := CASE WHEN query_params->>'days' ~ '^[0-9]{1,3}$'
                          THEN least(greatest((query_params->>'days')::integer, 1), 90) ELSE 7 END;
        mvt bytea;
BEGIN
  SELECT ST_AsMVT(q, 'demo_movement', 4096, 'geom') INTO mvt FROM (
    SELECT ST_AsMVTGeom(ST_Transform(m.geom, 3857), ST_TileEnvelope(z, x, y), 4096, 64, true) AS geom,
           sum(m.pings)::integer AS pings, sum(m.devices)::integer AS devices
    FROM public.movement_density m
    WHERE m.geom && ST_Transform(ST_TileEnvelope(z, x, y, margin => 64.0 / 4096), 4326)
      AND m.day > (SELECT max(day) FROM public.movement_density) - d
      AND (r IS NULL OR m.region = r)
    GROUP BY m.geom) q;
  RETURN mvt;
END $f$;
COMMENT ON FUNCTION public.demo_movement(integer, integer, integer, json) IS
  '{"description": "DEMO: movement density, pings per ~100 m cell over the last days (region and days filter it)", "vector_layers": [{"id": "demo_movement", "fields": {"pings": "Number", "devices": "Number"}}]}';

CREATE OR REPLACE FUNCTION public.demo_wards(z integer, x integer, y integer, query_params json)
RETURNS bytea LANGUAGE plpgsql STABLE PARALLEL SAFE AS $f$
DECLARE r text := nullif(query_params->>'region', ''); mvt bytea;
BEGIN
  SELECT ST_AsMVT(q, 'demo_wards', 4096, 'geom', 'fid') INTO mvt FROM (
    SELECT ST_AsMVTGeom(ST_Transform(w.geom, 3857), ST_TileEnvelope(z, x, y), 4096, 64, true) AS geom,
           w.fid, w.ward_id, w.name, w.region
    FROM public.wards w
    WHERE w.geom && ST_Transform(ST_TileEnvelope(z, x, y, margin => 64.0 / 4096), 4326)
      AND (r IS NULL OR w.region = r)) q;
  RETURN mvt;
END $f$;
COMMENT ON FUNCTION public.demo_wards(integer, integer, integer, json) IS
  '{"description": "DEMO: made-up wards over Centurion (region filters them)", "vector_layers": [{"id": "demo_wards", "fields": {"ward_id": "String", "name": "String", "region": "String"}}]}';

ALTER FUNCTION public.demo_locations(integer, integer, integer, json) OWNER TO demo_owner;
ALTER FUNCTION public.demo_wards(integer, integer, integer, json) OWNER TO demo_owner;
ALTER FUNCTION public.demo_movement(integer, integer, integer, json) OWNER TO demo_owner;
REVOKE ALL ON FUNCTION public.demo_locations(integer, integer, integer, json),
                       public.demo_movement(integer, integer, integer, json),
                       public.demo_wards(integer, integer, integer, json) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.demo_locations(integer, integer, integer, json),
                          public.demo_movement(integer, integer, integer, json),
                          public.demo_wards(integer, integer, integer, json) TO demo_reader;
"""


SANDBOX_SQL = f"""
CREATE SCHEMA IF NOT EXISTS {NAME} AUTHORIZATION pipelines;
COMMENT ON SCHEMA {NAME} IS '{DESCRIPTION}';
GRANT USAGE ON SCHEMA {NAME} TO PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE pipelines IN SCHEMA {NAME} GRANT SELECT ON TABLES TO PUBLIC;
"""


# --- the bucket ------------------------------------------------------------------------------

def identities(creds: dict) -> list[b.S3Identity]:
    return [b.S3Identity(WRITER, creds[WRITER]["access_key"], creds[WRITER]["secret_key"],
                         {NAME: ("Read", "Write", "List"), IMAGES: ("Read", "Write", "List"),
                          # the demo tenants' own files (the seed uploads them as staff would)
                          **{f"tenants/{t}/*": ("Write",) for t in TENANT_FOLDERS}}),
            b.S3Identity(READER, creds[READER]["access_key"], creds[READER]["secret_key"],
                         {NAME: ("Read", "List")})]


def writer_secret(creds: dict) -> dict:
    """The Secret the seed job writes the bucket with (keys on stdin to kubectl, never argv)."""
    return {"apiVersion": "v1", "kind": "Secret",
            "metadata": {"name": WRITER_SECRET, "namespace": "vetinari",
                         "labels": {"app.kubernetes.io/part-of": "vetinari", "vetinari/demo": "true"}},
            "type": "Opaque",
            "stringData": {"AWS_ACCESS_KEY_ID": creds[WRITER]["access_key"],
                           "AWS_SECRET_ACCESS_KEY": creds[WRITER]["secret_key"],
                           "S3_ENDPOINT": S3_ENDPOINT, "S3_BUCKET": NAME, "S3_IMAGES_BUCKET": IMAGES}}


def anonymous_actions() -> list[str]:
    return list((b.s3_identities().get(ANONYMOUS) or {}).get("actions") or [])


def ensure_anonymous_read() -> str:
    """Anyone may read the pictures (a GET of a known path), nothing else: s3.configure adds the action to
    whatever `anonymous` already has."""
    if ANON_READ in anonymous_actions():
        return "unchanged"
    b.weed(f"s3.configure -user {ANONYMOUS} -actions {ANON_READ} -apply")
    return "added"


def drop_anonymous_read() -> str:
    """Take the demo's action off `anonymous`, keeping any other it has."""
    actions = anonymous_actions()
    if ANON_READ not in actions:
        return "not there"
    b.weed(f"s3.configure -user {ANONYMOUS} -delete -apply")
    rest = [a for a in actions if a != ANON_READ]
    if rest:
        b.weed(f"s3.configure -user {ANONYMOUS} -actions {','.join(rest)} -apply")
    return "removed"


# --- registering the source and the store ---------------------------------------------------

def _with_stdin(value: str, fn, a: argparse.Namespace) -> None:
    """Run an outside.cmd_* that reads its secret from stdin (--secret-stdin), handing it the value."""
    saved = sys.stdin
    sys.stdin = io.StringIO(value + "\n")
    try:
        fn(a)
    finally:
        sys.stdin = saved


def source_args() -> argparse.Namespace:
    return argparse.Namespace(name=NAME, kind="postgres", host=f"{DB_CLUSTER}-rw.vetinari.svc", port=5432,
                              database=DB, user=DB_READER, sslmode="require", description=DESCRIPTION,
                              secret_stdin=True, keep_on_failure=False)


def store_args(creds: dict) -> argparse.Namespace:
    return argparse.Namespace(name=NAME, bucket=NAME, endpoint=S3_ENDPOINT, region="us-east-1", prefix="",
                              url_style="path", access_key_id=creds[READER]["access_key"], anonymous=False,
                              description=DESCRIPTION, secret_stdin=True)


def source_registered(creds: dict) -> bool:
    have = b.kv_get(f"playground/sources/{NAME}") or {}
    want = source_args()
    return (have.get("host") == want.host and have.get("username") == DB_READER
            and have.get("password") == creds["reader_password"] and have.get("database") == DB)


def store_registered(creds: dict) -> bool:
    have = b.kv_get(f"playground/stores/{NAME}") or {}
    return (have.get("endpoint") == S3_ENDPOINT and have.get("bucket") == NAME
            and have.get("access_key_id") == creds[READER]["access_key"]
            and have.get("secret_access_key") == creds[READER]["secret_key"])


# --- commands --------------------------------------------------------------------------------

def cmd_demo_setup(_: argparse.Namespace) -> None:
    creds = credentials()
    say(f"demo: credentials in kv/{KV}")

    pod = wait_for_db()
    b.psql(db_sql(creds["reader_password"]), database=DB, cluster=DB_CLUSTER)
    postgis = b.psql("SELECT extversion FROM pg_extension WHERE extname = 'postgis'", database=DB, cluster=DB_CLUSTER)
    say(f"demo: database {DB} on {pod} (PostGIS {postgis}), read-only login {DB_READER}")

    b.psql(SANDBOX_SQL)
    say(f"demo: sandbox schema {NAME} (owned by pipelines, readable like curated)")

    for bucket in (NAME, IMAGES):
        say(f"demo: bucket {bucket}: {'created' if b.ensure_bucket(bucket) else 'there'}")
    for ident in identities(creds):
        say(f"demo: SeaweedFS identity {ident.name} ({', '.join(ident.actions())}): {b.ensure_s3_identity(ident)}")
    say(f"demo: anyone may read files in {IMAGES} (not list it): {ensure_anonymous_read()}")
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(writer_secret(creds)))
    say(f"demo: Secret {WRITER_SECRET} (the seed job's keys for the bucket)")
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(martin_secret(creds)))
    say(f"demo: Secret {MARTIN_SECRET} (Martin's read-only login)")

    if source_registered(creds):
        say(f"demo: source {NAME} registered")
    else:
        _with_stdin(creds["reader_password"], outside.cmd_add_source, source_args())
    if store_registered(creds):
        say(f"demo: store {NAME} registered")
    else:
        _with_stdin(creds[READER]["secret_key"], outside.cmd_add_store, store_args(creds))
    say("demo: set up (its data comes from the seed job; docs/demo-plan.md)")


# Dagster's automation sensor: it evaluates assets' automation conditions (the demo asset's "when missing, and
# nightly") and exists once a deployed asset has one, but starts STOPPED.
SENSOR = {"repositoryLocationName": "pipelines", "repositoryName": "__repository__",
          "sensorName": "default_automation_condition_sensor"}
_GQL = r"""
import json, sys, urllib.request
body = sys.stdin.read().encode()
req = urllib.request.Request("http://localhost:80/graphql", data=body, headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=30).read().decode())
"""
START_SENSOR = """mutation($s: SensorSelector!) { startSensor(sensorSelector: $s) {
  __typename ... on Sensor { sensorState { status } } ... on PythonError { message } } }"""
SENSOR_STATE = """query($s: SensorSelector!) { sensorOrError(sensorSelector: $s) {
  __typename ... on Sensor { sensorState { status } } } }"""


def dagster_gql(query: str, **variables) -> dict:
    """GraphQL on Dagster's webserver, from inside its pod (it takes connections from Traefik only)."""
    out = b.run(["kubectl", "-n", "vetinari", "exec", "-i", "deploy/vetinari-pipelines-dagster-webserver", "-c",
                 "dagster", "--", "python", "-c", _GQL], stdin=json.dumps({"query": query, "variables": variables}))
    return json.loads(out.stdout)["data"]


def start_automation(timeout: int = 720) -> str:
    """Start the automation sensor, waiting for it to exist (CI is building the image with the demo asset)."""
    deadline = time.time() + timeout
    while True:
        state = dagster_gql(SENSOR_STATE, s=SENSOR)["sensorOrError"]
        if state["__typename"] == "Sensor":
            if state["sensorState"]["status"] == "RUNNING":
                return "running"
            res = dagster_gql(START_SENSOR, s=SENSOR)["startSensor"]
            if res["__typename"] != "Sensor":
                raise b.CommandError(f"starting {SENSOR['sensorName']}: {res}")
            return "started"
        if time.time() > deadline:
            return "not there yet"
        time.sleep(20)


def wait_for_widgets(root: Path, timeout: int = 180) -> None:
    """The widget server syncs main every few seconds; the dashboards are checked against, and the embeds name,
    its demo widgets: wait until its copy of widgets/demo is this one's (and the retired files are gone)."""
    want = {f.relative_to(root / "widgets").as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in widgets.files_under(root, ["widgets/demo"])}
    deadline = time.time() + timeout
    while time.time() < deadline:
        have = synced_widgets()
        if have is not None and all(have.get(k) == v for k, v in want.items()) \
                and not any(Path(r).relative_to("widgets").as_posix() in have for r in RETIRED_FILES):
            return
        time.sleep(5)
    say(f"demo: the widget server hasn't synced widgets/demo ({len(want)} files) yet; carrying on")


def synced_widgets() -> dict[str, str] | None:
    """The widget server's copy of main's widgets/: {path in widgets/: sha256} (None if it can't be read)."""
    proc = b.run(["kubectl", "-n", "vetinari", "exec", "deploy/widgets", "-c", "widgets", "--", "sh", "-c",
                  "cd /git/repo/current/widgets && find . -type f \\( -name '*.py' -o -name '*.md' \\) "
                  "-not -path '*/__pycache__/*' -exec sha256sum {} +"], check=False)
    if proc.returncode != 0:
        return None
    out = {}
    for line in proc.stdout.splitlines():
        digest, _, path = line.partition("  ")
        out[path.removeprefix("./")] = digest
    return out


def cmd_demo_publish(a: argparse.Namespace) -> None:
    """After the seed: the pipeline (and the widgets) onto main. CI builds the pipelines image; once Dagster has
    the demo asset, its automation sensor (started here) materialises it, because it's missing."""
    root = files_root()
    if not root.is_dir():
        raise b.CommandError(f"no {root} here (run from the repository's root, or in the ops image)")
    register_tiles()        # first: the widgets name the tile server
    # This repository is the source: files that differ on main are replaced (the ops image is built from the
    # checkout before any chart upgrades, so the hook's copy is the current one). --add-only: only what main lacks.
    widgets.cmd_publish_projects(publish_args(root, update=not getattr(a, "add_only", False)))
    widgets.remove_from_main(RETIRED_FILES)
    wait_for_widgets(root)
    publish_dashboards(add_only=getattr(a, "add_only", False))    # before the embeds that list them
    for name in EMBEDS:
        widgets.cmd_add_embed(embed_args(name))
    state = start_automation()
    if state == "not there yet":
        say(f"demo: Dagster has no {SENSOR['sensorName']} yet (CI still building?): run playgroundctl demo-publish "
            "again later, or start it in Dagster (Automation)")
    else:
        say(f"demo: Dagster's {SENSOR['sensorName']}: {state} (it materialises demo_location_measurement)")


def cmd_demo_remove(a: argparse.Namespace) -> None:
    say("demo-remove deletes: the tile server demo-tiles (Martin goes with the chart), the embeds demo-internal and "
        "demo-tenants, the demo's dashboards (archived), the demo tenants (provider 'demo') with "
        "their schemas and files, the demo's files on main of the projects repository, "
        "the source and store `demo` (and their NetworkPolicy), the sandbox schema "
        f"`{NAME}` with its tables, the buckets `{NAME}` and `{IMAGES}` with their files (and anonymous read "
        f"of {IMAGES}), the identities {WRITER} and {READER}, "
        f"the Secret {WRITER_SECRET} and kv/{KV}. The database server demo-db goes with the chart vetinari-demo.")
    if not a.yes:
        if not sys.stdin.isatty():
            raise b.CommandError("not a terminal: confirm with --yes")
        if input("Remove them? [y/N] ").strip().lower() != "y":
            say("nothing removed")
            return
    for name in DASHBOARDS:
        dashboards.cmd_archive(argparse.Namespace(name=name))
    for name, e in EMBEDS.items():
        if name in widgets.mirror():
            widgets.cmd_remove_embed(argparse.Namespace(name=name))
        if e.get("secret_to"):
            ns, secret = e["secret_to"].split("/")
            b.run(["kubectl", "-n", ns, "delete", "secret", secret, "--ignore-not-found"])
    # The demo tenants (provider 'demo' only; a team's tenants are never touched), their schemas and roles.
    # The governed column owner_contact stays: un-governing it could expose a team's own column of that name.
    gone = b.psql(TENANTS_REMOVE_SQL)
    say(f"demo: tenants removed: {gone or 'none'}")
    # Their files (their S3 logins go with the next sync-tenants: they aren't tenants any more).
    b.weed(*(f"fs.rm -r /buckets/tenants/{t}" for t in TENANT_FOLDERS))
    say(f"demo: the demo tenants' files removed (tenants/{', tenants/'.join(TENANT_FOLDERS)})")
    root = files_root()
    if root.is_dir():
        widgets.cmd_unpublish_projects(publish_args(root))
        widgets.remove_from_main(RETIRED_FILES)
    else:
        say(f"demo: no {root} here: run demo-remove from the repository's root to remove the demo's files")
    if TILES in tiles.mirror():
        tiles.cmd_remove_tiles(argparse.Namespace(name=TILES))
    b.run(["kubectl", "-n", "vetinari", "delete", "secret", MARTIN_SECRET, "--ignore-not-found"])
    for kind in ("source", "store"):
        outside.cmd_remove(argparse.Namespace(name=NAME), kind)
    b.psql(f"DROP SCHEMA IF EXISTS {NAME} CASCADE;")
    say(f"demo: sandbox schema {NAME} dropped")
    for name in (WRITER, READER):
        say(f"demo: identity {name}: {'deleted' if b.delete_s3_identity(name) else 'not there'}")
    say(f"demo: anonymous read of {IMAGES}: {drop_anonymous_read()}")
    for bucket in (NAME, IMAGES):
        say(f"demo: bucket {bucket}: {'deleted' if b.delete_bucket(bucket) else 'not there'}")
    b.run(["kubectl", "-n", "vetinari", "delete", "secret", WRITER_SECRET, "--ignore-not-found"])
    if b.kv_get(KV) is not None:
        b.kv_delete(KV)
    say(f"demo: kv/{KV} deleted; now remove the chart (helm uninstall vetinari-demo, or task demo:remove)")


def add_parsers(sub) -> None:
    sub.add_parser("demo-setup", help="make or repair the demo set's database login, bucket, sandbox schema, "
                   "source and store (idempotent)").set_defaults(fn=cmd_demo_setup)
    sp = sub.add_parser("demo-publish", help="put the demo's pipeline and widgets on main of the projects repository "
                        "(replacing older versions of them), register Martin and the embeds")
    sp.add_argument("--add-only", action="store_true",
                    help="only add files and dashboards that aren't there yet (by default, ones that differ are replaced)")
    sp.set_defaults(fn=cmd_demo_publish)
    sp = sub.add_parser("demo-remove", help="remove what demo-setup and demo-publish made (asks first)")
    sp.add_argument("--yes", action="store_true", help="don't ask")
    sp.set_defaults(fn=cmd_demo_remove)
