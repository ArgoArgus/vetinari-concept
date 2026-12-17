"""Tenants proof: the entitlements contract, tokens and scoped widgets.

The platform ships no tenants and the projects repository no tenant-safe
widgets, so the check brings its own and removes them afterwards:

- two tenants in the contract tables (entitlements.tenants, grants,
  governed_columns), written as the sandbox superuser: A is granted region
  north, the governed column `contact` and its own dataset `accounts` (a
  table in its schema, made with entitlements.ensure_tenant); B region south;
- fixture widgets on main (the platform bot): a scope kind resolving station
  ids to regions, a tenant-safe card, a list that emits every station, a
  widget on the tenant's own data, and an internal widget;
- a tenant embed key, its server secret in a Kubernetes Secret.

1. The contract: the tables exist (made by the bootstrap); playgroundctl and
   the gallery list the fixture tenants and their grants.
2. Tokens: an app backend mints one with the embed's server secret; a tenant
   embed refuses calls without one, with a forged one, and with an issued one
   once it is revoked.
3. Cross-tenant matrix, through the public API as a customer's page would:
   an in-scope station renders, another region's is "not found" exactly like
   a made-up id, the name search keeps to the tenant's grants, governed
   columns the tenant isn't granted come back empty, a render that would pass
   on another tenant's id is dropped, tenant data is the tenant's own, and
   internal widgets are refused.
3b. Tenant data is kept apart by Postgres roles.
3c. Tenant files are kept apart by storage: sync-tenants gives each tenant a
    folder in the tenants bucket and a login that reads only that folder;
    staff upload to any tenant's folder, the tenant's login can't read,
    list or write anything else, and the widget server's own login can't
    read tenants' files at all.
4. The tile gateway refuses tile sources without a tile_scope.

Run: uv run --project platform/check python -m check.m11
"""

from __future__ import annotations

import base64
import json
import subprocess
import time
import uuid

from . import fixture, gitea, kube, web
from .report import Report

R = Report()
RUN = uuid.uuid4().hex[:6]
ORIGIN = "https://tenant-host.check.example"
EMBED = f"check-tenants-{RUN}"
SECRET = f"vetinari/{EMBED}"
CTL = ["uv", "run", "--quiet", "--project", "platform/ops/playgroundctl", "playgroundctl"]
A, B = f"check-a-{RUN}", f"check-b-{RUN}"
GOVERNED: list[str] = []   # the governed columns the fixtures added (teardown removes these, never others)
CARD, LISTER, ACCOUNTS, INTERNAL = (f"check-t-card-{RUN}", f"check-t-list-{RUN}", f"check-t-accounts-{RUN}",
                                    f"check-internal-{RUN}")
NORTH, SOUTH = "n1", "s1"
FIXTURE_PATH = f"widgets/check_tenants_{RUN}.py"
FIXTURE = f'''"""Check fixtures (check.m11): made and removed by the check."""
from playground_helpers.widgets import Kpi, List, Param, Table, query, scope, scope_kind, widget

REGION = {{"n1": "north", "n2": "north", "s1": "south"}}
NAMES = {{"n1": "North One", "n2": "North Two", "s1": "South One"}}
station = scope_kind("check_station_{RUN}", params=["station_id"],
                     resolve=lambda ids: {{i: {{"region": REGION[i]}} for i in ids if i in REGION}})


def stations(q, limit):
    return [(k, v) for k, v in NAMES.items() if q.lower() in v.lower()][:limit]


@widget(title="Check tenant card", name="{CARD}", tenant=True, cache=0,
        params={{"station_id": Param(str, example="n1", lookup=stations, scope="check_station_{RUN}")}})
def card(station_id):
    s = scope()
    contact = query("curated", "select %(id)s as station_id, 'Ms Contact' as contact, '555' as phone", id=station_id)
    return [Kpi({{"who": s.tenant if s else "internal", "name": NAMES[station_id]}}, value=["who", "name"]),
            Table(contact)]


@widget(title="Check tenant list", name="{LISTER}", tenant=True, emits=["station_id"], params={{}}, cache=0)
def lister():
    return List([{{"id": k, "name": v}} for k, v in NAMES.items()], label="name", emit={{"station_id": "id"}})


@widget(title="Check tenant accounts", name="{ACCOUNTS}", tenant=True, params={{}}, cache=0)
def accounts():
    n = query("tenant", "select count(*)::int as n from accounts where tenant_id = %(tenant_id)s", dataset="accounts")
    return Kpi(n, value="n", label="accounts")


@widget(title="Check internal", name="{INTERNAL}", params={{}}, cache=0)
def internal():
    return Kpi(1, label="internal")
'''


def ctl(*args: str) -> str:
    p = subprocess.run([*CTL, *args], capture_output=True, text=True, cwd=web.ROOT, env=kube.ENV, timeout=300)
    if p.returncode != 0:
        raise RuntimeError(f"playgroundctl {args[0]}: {(p.stderr or p.stdout).strip()[-300:]}")
    return p.stdout


def sql(statements: str) -> subprocess.CompletedProcess:
    return fixture.psql(statements, db="sandbox", check=False)


def schema_of(tenant: str) -> str:
    return sql(f"SELECT entitlements.tenant_name('{tenant}');\n").stdout.strip()


def embed_secret() -> tuple[str, str]:
    raw = kube.kubectl("-n", "vetinari", "get", "secret", EMBED, "-o", "json").stdout
    data = json.loads(raw)["data"]
    return (base64.b64decode(data["embed-key"]).decode(), base64.b64decode(data["embed-secret"]).decode())


KEY = ""
BACKEND_SECRET = ""


def mint(tenant: str):
    return web.session().post(web.url("widgets", "/api/v1/tenant-token"), json={"tenant": tenant}, timeout=30,
                              headers={"X-Embed-Key": KEY, "Authorization": f"Bearer {BACKEND_SECRET}"})


def token(tenant: str) -> str:
    r = mint(tenant)
    r.raise_for_status()
    return r.json()["token"]


def api(path: str, tok: str | None, **params):
    headers = {"Origin": ORIGIN, **({"Authorization": f"Bearer {tok}"} if tok else {})}
    return web.session().get(web.url("widgets", f"/api/v1{path}"), params={"key": KEY, **params},
                             headers=headers, timeout=120)


def listed(name: str) -> bool:
    r = web.session().get(web.url("widgets", "/api/v1/widgets"), params={"key": KEY},
                          headers={"Origin": ORIGIN, "Authorization": f"Bearer {token(A)}"}, timeout=60)
    return r.ok and name in [w["name"] for w in r.json()["widgets"]]


def wait_for(fn, timeout: int = 90, every: float = 3.0):
    deadline = time.time() + timeout
    while True:
        try:
            value = fn()
        except Exception:  # noqa: BLE001 - not there yet
            value = None
        if value or time.time() > deadline:
            return value
        time.sleep(every)


# --- fixtures -------------------------------------------------------------------------------

def setup(bot) -> bool:
    global KEY, BACKEND_SECRET
    R.section("0. Fixtures: two tenants, tenant-safe widgets, a tenant embed")
    swept = remove_tenants("provider = 'check'")          # left behind by a run that was killed
    if swept:
        R.ok(f"removed check tenants an earlier run left behind: {', '.join(swept)}")
    made = sql(f"""INSERT INTO entitlements.tenants (tenant_id, name, provider, external_id, version)
  VALUES ('{A}', 'Check A', 'check', '{RUN}-a', '1'), ('{B}', 'Check B', 'check', '{RUN}-b', '1');
INSERT INTO entitlements.grants (tenant_id, dimension, value)
  VALUES ('{A}', 'region', 'north'), ('{A}', 'column', 'contact'), ('{A}', 'dataset', 'accounts'),
         ('{B}', 'region', 'south');
SELECT entitlements.ensure_tenant('{A}');
SET ROLE pipelines;
CREATE TABLE {schema_of(A)}.accounts AS SELECT '{A}'::text AS tenant_id, i AS account FROM generate_series(1, 3) i;
RESET ROLE;
""")
    if not R.true("the contract tables take two fixture tenants (as the sandbox superuser)", made.returncode == 0,
                  (made.stderr or made.stdout).strip()[-200:]):
        return False
    # Only what wasn't governed already is ours to remove again: a team's own governed `contact` stays.
    added = sql("INSERT INTO entitlements.governed_columns (column_name) VALUES ('contact'), ('phone') "
                "ON CONFLICT DO NOTHING RETURNING column_name;\n")
    GOVERNED[:] = [c for c in added.stdout.split() if c in ("contact", "phone")]
    ctl("sync-tenants")     # their folders of files and logins (the CronJob would, within minutes)
    bot.put(FIXTURE_PATH, FIXTURE, f"m11: add fixtures {RUN}")
    ctl("add-embed", EMBED, "--origin", ORIGIN, "--all-widgets", "--tenant", "--tenants", A, "--tenants", B,
        "--secret-to", SECRET, "--description", "check.m11 (removed by the check)")
    KEY, BACKEND_SECRET = embed_secret()
    return R.true("fixture widgets on main and a tenant embed", wait_for(lambda: listed(CARD), 90), EMBED)


def teardown(bot) -> None:
    for step in (lambda: ctl("remove-embed", EMBED),
                 lambda: kube.kubectl("-n", "vetinari", "delete", "secret", EMBED, "--ignore-not-found", check=False),
                 lambda: bot.delete(FIXTURE_PATH, f"m11: remove fixtures {RUN}")):
        try:
            step()
        except Exception as e:  # noqa: BLE001 - clean up the rest anyway
            R.bad(f"cleanup: {e}"[:200])
    ours = ", ".join(f"'{c}'" for c in GOVERNED) or "NULL"
    sql(f"DELETE FROM entitlements.governed_columns WHERE column_name IN ({ours});\n")
    try:
        remove_tenants(f"tenant_id IN ('{A}', '{B}')")
    except Exception as e:  # noqa: BLE001
        R.bad(f"cleanup: {e}"[:200])


def remove_tenants(where: str) -> list[str]:
    """Delete the check's tenants matching `where` with everything sync-tenants made for them: schema and role,
    then (sync-tenants again) their S3 logins and keys, and their folders of files."""
    rows = sql(f"SELECT tenant_id || '|' || entitlements.tenant_name(tenant_id) FROM entitlements.tenants "
               f"WHERE provider = 'check' AND {where};\n").stdout.split()
    pairs = [r.split("|") for r in rows if "|" in r]
    if not pairs:
        return []
    ids = ", ".join(f"'{t}'" for t, _ in pairs)
    drops = "".join(f"DROP SCHEMA IF EXISTS {n} CASCADE;\nDROP ROLE IF EXISTS {n};\n" for _, n in pairs)
    sql(f"DELETE FROM entitlements.tenants WHERE tenant_id IN ({ids});\n{drops}")
    ctl("sync-tenants")     # deletes the logins of tenants that are gone
    kube.kubectl("-n", "vetinari", "exec", "-i", "deploy/seaweedfs", "--", "weed", "shell", check=False,
                 input="".join(f"fs.rm -r /buckets/tenants/{n}\n" for _, n in pairs))
    return [t for t, _ in pairs]


# --- checks ---------------------------------------------------------------------------------

def step1_contract() -> None:
    R.section("1. The entitlements contract")
    cols = sql("""SELECT table_name || '(' || string_agg(column_name, ',' ORDER BY ordinal_position) || ')'
FROM information_schema.columns WHERE table_schema = 'entitlements' GROUP BY table_name ORDER BY 1;
""").stdout.split()
    R.true("the bootstrap made the tables", any(c.startswith("grants(tenant_id,dimension,value") for c in cols)
           and any(c.startswith("tenants(tenant_id,name,provider") for c in cols)
           and any(c.startswith("governed_columns(column_name") for c in cols), " ".join(cols)[:200])
    out = ctl("tenants")
    R.true("playgroundctl tenants lists them", A in out and B in out, out[:200])
    grants = ctl("tenants", A)
    R.true("... with their grants", all(x in grants for x in ("region", "north", "dataset", "accounts")), grants[:300])
    s = web.session()
    web.open_protected(s, "widgets", "jaco", "demo")   # demo-only password
    g = s.get(web.url("widgets", "/gallery-api/v1/tenants"), timeout=60).json()
    mine = {t["tenant"]: t for t in g.get("tenants", [])}
    R.expect("the gallery's Tenants page: A's grants per dimension",
             {"column": 1, "dataset": 1, "region": 1}, (mine.get(A) or {}).get("grants"))
    r = web.session().get(web.url("widgets", "/api/v1/tenants"), timeout=30,
                          headers={"X-Embed-Key": KEY, "Authorization": f"Bearer {BACKEND_SECRET}"})
    R.true("an app backend lists the tenants its embed may use", r.ok and {A, B} <= {t["tenant"] for t in r.json()},
           r.text[:200])


def step2_tokens() -> None:
    R.section("2. Tokens: none, forged, minted, issued and revoked")
    tok = token(A)
    R.true("the app backend mints a token for A (embed key and server secret)", tok.count(".") == 1)
    r = web.session().post(web.url("widgets", "/api/v1/tenant-token"), json={"tenant": A}, timeout=30,
                           headers={"X-Embed-Key": KEY, "Authorization": "Bearer pgs_wrong"})
    R.expect("... not with a wrong secret", (401, "bad_secret"), (r.status_code, r.json().get("code")))
    R.expect("... nor for a tenant that doesn't exist", 403, mint(f"nobody-{RUN}").status_code)
    r = api("/widgets", None)
    R.true("no token: 401 token_required", r.status_code == 401 and r.json()["code"] == "token_required", r.text[:150])
    r = api("/widgets", tok[:-2] + ("A" if tok[-2] != "A" else "B") + tok[-1])
    R.true("a forged token: 401 bad_token", r.status_code == 401 and r.json()["code"] == "bad_token", r.text[:150])
    names = [w["name"] for w in api("/widgets", tok).json().get("widgets", [])]
    R.true("with it: only tenant-safe widgets are listed", CARD in names and INTERNAL not in names, ", ".join(names))
    issued = ctl("tenant-token", A, "--embed", EMBED, "--days", "1", "--note", "check", "--quiet").strip()
    R.true("an issued token works", api("/widgets", issued).status_code == 200)
    claims = json.loads(base64.urlsafe_b64decode(issued.split(".")[0] + "=" * (-len(issued.split(".")[0]) % 4)))
    ctl("revoke-token", claims["jti"])
    R.true("revoked, it is refused within 30 s", wait_for(lambda: api("/widgets", issued).status_code == 401, 30, 2))


def step3_matrix() -> None:
    R.section("3. Cross-tenant: each tenant sees only its own")
    a, b = token(A), token(B)
    r = api(f"/widgets/{CARD}/render", a, station_id=NORTH)
    R.true("A: a station in the north renders", r.status_code == 200, r.text[:150])
    body = r.json() if r.ok else {}
    kpi = [i["value"] for blk in body.get("blocks", []) if blk["type"] == "kpi" for i in blk.get("items", [])]
    R.expect("... as A", [A, "North One"], kpi)
    table = next((blk for blk in body.get("blocks", []) if blk["type"] == "table"), None)
    row = dict(zip([c["key"] for c in table["columns"]], table["rows"][0])) if table and table.get("rows") else {}
    R.expect("governed columns: contact granted, phone empty", ("Ms Contact", None), (row.get("contact"), row.get("phone")))
    outside = api(f"/widgets/{CARD}/render", a, station_id=SOUTH)
    made_up = api(f"/widgets/{CARD}/render", a, station_id=f"x{RUN}")
    R.true("A: a station in the south is 404, worded like a made-up id",
           outside.status_code == made_up.status_code == 404
           and outside.json()["message"] == made_up.json()["message"], f"{outside.text[:120]} | {made_up.text[:120]}")
    r = api(f"/widgets/{CARD}/lookup/station_id", a, q="", limit=10)
    R.expect("A's name search lists the north only", ["n1", "n2"], sorted(x["value"] for x in r.json()) if r.ok else r.text[:120])
    r = api(f"/widgets/{CARD}/render", b, station_id=SOUTH)
    R.true("B: the south renders, as B", r.ok and B in json.dumps(r.json()), r.text[:150])
    R.expect("B: the north is not found", 404, api(f"/widgets/{CARD}/render", b, station_id=NORTH).status_code)
    r = api(f"/widgets/{LISTER}/render", a)
    R.expect("a render that would pass on another region's id is dropped", (500, "scope_violation"),
             (r.status_code, r.json().get("code")))
    r = api(f"/widgets/{ACCOUNTS}/render", a)
    R.expect("A's own data (its schema, as its role)", 3,
             ([i["value"] for blk in r.json().get("blocks", []) for i in blk.get("items", [])] or [None])[0]
             if r.ok else r.text[:120])
    r = api(f"/widgets/{ACCOUNTS}/render", b)
    R.expect("B has no such dataset: 403", (403, "widget_not_granted"), (r.status_code, r.json().get("code")))
    r = api(f"/widgets/{INTERNAL}/render", a)
    R.expect("an internal widget: 403", 403, r.status_code)


def _sql_as(role: str, statement: str) -> tuple[bool, str]:
    """Run a statement in the sandbox as `role` (via the superuser socket): (worked, output or error)."""
    p = sql(f"SET ROLE {role};\n{statement}\n")
    return p.returncode == 0, (p.stdout or p.stderr).strip()


def step3b_isolation() -> None:
    R.section("3b. Tenant data: kept apart by Postgres")
    schema = schema_of(A)
    ok, out = _sql_as("widgets_reader", f"SELECT count(*) FROM {schema}.accounts;")
    R.true("the widget server's login alone can't read a tenant's schema", not ok and "permission denied" in out, out[:120])
    ok, out = _sql_as("widgets_reader", f"SET ROLE {schema}; SELECT count(*) FROM {schema}.accounts;")
    R.true("as the tenant's role it can", ok and out.splitlines()[-1].isdigit(), out[:120])
    ok, out = _sql_as("apps_reader", f"SELECT count(*) FROM {schema}.accounts;")
    R.true("apps can't read it", not ok and "permission denied" in out, out[:120])
    ok, out = _sql_as("apps_reader", "SELECT count(*) FROM entitlements.tenants;")
    R.true("apps can't read the entitlements", not ok and "permission denied" in out, out[:120])
    ok, out = _sql_as("team_writer", f"INSERT INTO entitlements.grants VALUES ('{A}', 'region', 'south');")
    R.true("people can't grant themselves or a tenant anything (pipelines own the contract)",
           not ok and "permission denied" in out, out[:120])


def _keys(path: str) -> tuple[str, str]:
    d = json.loads(kube.bao_root("kv", "get", "-mount=kv", "-format=json", path).stdout)["data"]["data"]
    return d["access_key_id"], d["secret_access_key"]


def _s3(keys: tuple[str, str], method: str, path: str, body: str | None = None) -> int:
    """An S3 request through the ingress, signed with `keys`; the HTTP status."""
    args = ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--cacert", str(web.CA),
            *web.curl_resolve(f"s3.{web.DOMAIN}"), "--aws-sigv4", "aws:amz:us-east-1:s3",
            "--user", f"{keys[0]}:{keys[1]}", "-X", method, web.url("s3", path)]
    if body is not None:
        args[1:1] = ["--data-binary", body]
    return int(subprocess.run(args, capture_output=True, text=True, timeout=60, check=False).stdout or 0)


def step3c_files() -> None:
    R.section("3c. Tenant files: kept apart by storage")
    a, b_ = schema_of(A), schema_of(B)
    staff = _keys("playground/s3/jaco")
    R.expect("staff upload a file to tenant A's folder", 200, _s3(staff, "PUT", f"/tenants/{a}/check.csv", "n\n1\n"))
    R.expect("... and to tenant B's", 200, _s3(staff, "PUT", f"/tenants/{b_}/check.csv", "n\n2\n"))
    ka = _keys(f"playground/tenants/{a}/s3")
    R.expect("A's login reads A's file", 200, _s3(ka, "GET", f"/tenants/{a}/check.csv"))
    R.expect("A's login lists A's folder", 200, _s3(ka, "GET", f"/tenants?list-type=2&prefix={a}/"))
    R.expect("A's login can't read B's file", 403, _s3(ka, "GET", f"/tenants/{b_}/check.csv"))
    R.expect("A's login can't list B's folder", 403, _s3(ka, "GET", f"/tenants?list-type=2&prefix={b_}/"))
    R.expect("A's login can't list the bucket (other tenants' folder names)", 403,
             _s3(ka, "GET", "/tenants?list-type=2"))
    R.expect("A's login can't write, even to its own folder", 403, _s3(ka, "PUT", f"/tenants/{a}/x.csv", "x"))
    R.expect("the widget server's own login can't read tenants' files", 403,
             _s3(_keys("playground/services/s3/widgets"), "GET", f"/tenants/{a}/check.csv"))


def step4_tiles() -> None:
    R.section("4. The tile gateway")
    r = api(f"/tiles/check-none-{RUN}/sites/0/0/0", token(A))
    R.expect("a tile source without a tile_scope: 404", 404, r.status_code)


def run_all() -> None:
    bot = gitea.bot()
    try:
        if R.run("fixtures", lambda: setup(bot)):
            R.run("contract", step1_contract)
            R.run("tokens", step2_tokens)
            R.run("matrix", step3_matrix)
            R.run("isolation", step3b_isolation)
            R.run("files", step3c_files)
            R.run("tiles", step4_tiles)
    finally:
        teardown(bot)


def main() -> int:
    run_all()
    print()
    print("TENANTS: all checks passed" if R.failed == 0 else f"TENANTS: {R.failed} checks FAILED")
    return 1 if R.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
