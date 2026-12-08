"""Tenants proof: entitlements, tokens and scoped widgets.

1. Entitlements: the `entitlements` pipeline has synced M360 SIT subscriptions
   and the tenant files (Demo Brewing), with grants.
2. Tokens: the embed demo's stand-in backend mints a token for a tenant; a
   tenant embed refuses calls without one, with a forged one, and with an
   issued one once it is revoked.
3. Cross-tenant matrix, through the public API as the Tenants page would:
   in-scope outlets render, another country's outlet is "not found" exactly
   like a made-up id, name searches stay in the tenant's area, survey fields
   the tenant may not view are absent, tenant data is the tenant's own,
   internal widgets are refused, and two tenants never share a render.
4. The tile gateway: country forced, Martin's raw tables and unknown
   parameters refused, other location types refused.

Run: uv run --project platform/tools/check python -m check.m11
"""

from __future__ import annotations

import subprocess
import time
import uuid

from . import kube, web
from .report import Report

R = Report()
KEY = "pgw_DemoTenantEmbedKey000001"              # demo-only (platform/widgets/Tiltfile)
ORIGIN = "https://embed-demo.playground.localhost"
CTL = ["uv", "run", "--quiet", "--project", "platform/tools/playgroundctl", "playgroundctl"]
BREWING = "playground:demo-brewing"
RUSTY = "019e725e-6607-70c7-b94e-0199184c269b"    # a Gauteng bar (in Demo Brewing's scope)
LAGOS = "01a16799-8f27-70c1-a8e2-7679e8ab00f4"    # an outlet in Nigeria (outside it)


def ctl(*args: str) -> str:
    p = subprocess.run([*CTL, *args], capture_output=True, text=True, cwd=web.ROOT, env=kube.ENV, timeout=300)
    if p.returncode != 0:
        raise RuntimeError(f"playgroundctl {args[0]}: {(p.stderr or p.stdout).strip()[-300:]}")
    return p.stdout


def token(tenant: str) -> str:
    r = web.session().get(web.url("embed-demo", "/widget-token"), params={"tenant": tenant}, timeout=30)
    r.raise_for_status()
    return r.json()["token"]


def api(path: str, tok: str | None, **params):
    headers = {"Origin": ORIGIN, **({"Authorization": f"Bearer {tok}"} if tok else {})}
    return web.session().get(web.url("widgets", f"/api/v1{path}"), params={"key": KEY, **params},
                             headers=headers, timeout=120)


def items(layout: dict, kind: str) -> list:
    return [i for b in layout.get("blocks", []) if b["type"] == kind for i in b.get("items", [])]


# What the checks below need from outside the cluster. A missing piece is reported once (step 0, or the start of
# step 4) and the checks that depend on it are skipped, instead of each failing on its own.
READY = {"warehouse": True, "martin": True}


def needs(what: str, name: str, cond, detail: str = "") -> None:
    if READY[what]:
        R.true(name, cond() if callable(cond) else cond, detail() if callable(detail) else detail)
    else:
        R.skip(f"{name} (needs {what})")


def step0_preconditions() -> None:
    R.section("0. What these checks need")
    try:
        out = ctl("sources", "--check")
        R.ok(out.strip().splitlines()[-1] if out.strip() else "outside logins present")
    except RuntimeError as e:
        READY["warehouse"] = False
        cmds = [l.strip() for l in str(e).splitlines() if "add-source" in l or "add-store" in l]
        R.bad("OpenBao has lost outside logins (it forgets them when the cluster stops); add them again: "
              + ("; ".join(cmds) or str(e)[-200:]))


def step1_entitlements() -> list[dict]:
    R.section("1. Entitlements: synced from M360 SIT and the tenant files")
    out = ctl("tenants")
    lines = [l for l in out.splitlines() if l.strip()]
    R.true(f"tenants are synced ({len(lines)})", len(lines) > 1 and any(l.startswith(BREWING) for l in lines),
           out[:200])
    R.true("M360 subscriptions are among them", any(l.startswith("m360:") for l in lines))
    grants = ctl("tenants", BREWING)
    R.true("Demo Brewing's grants: ZA, Gauteng, 5 types, accounts",
           all(x in grants for x in ("country", "ZA", "Gauteng", "location_type", "accounts")), grants[:300])
    r = web.session().get(web.url("embed-demo", "/demo-tenants"), timeout=30)
    tenants = r.json() if r.ok else []
    R.true(f"the demo backend lists the demo tenants ({len(tenants)})", len(tenants) >= 2, r.text[:200])
    return tenants


def step2_tokens() -> str:
    R.section("2. Tokens: none, forged, minted, issued and revoked")
    tok = token(BREWING)
    R.true("the demo backend gets a token for Demo Brewing", tok.count(".") == 1)
    r = api("/widgets", None)
    R.true("no token: 401 token_required", r.status_code == 401 and r.json()["code"] == "token_required", r.text[:150])
    r = api("/widgets", tok[:-2] + ("A" if tok[-2] != "A" else "B") + tok[-1])
    R.true("a forged token: 401 bad_token", r.status_code == 401 and r.json()["code"] == "bad_token", r.text[:150])
    r = api("/widgets", tok)
    names = [w["name"] for w in r.json().get("widgets", [])] if r.ok else []
    R.true(f"with it: only tenant-safe, granted widgets are listed ({', '.join(names)})",
           r.ok and names and "bread-outlets" not in names, r.text[:150])
    issued = ctl("tenant-token", BREWING, "--embed", "embed-demo-tenants", "--days", "1", "--note", "check",
                 "--quiet").strip()
    R.true("an issued token works", api("/widgets", issued).status_code == 200)
    claims = __import__("json").loads(__import__("base64").urlsafe_b64decode(
        issued.split(".")[0] + "=" * (-len(issued.split(".")[0]) % 4)))
    ctl("revoke-token", claims["jti"])
    deadline, refused = time.time() + 30, False
    while time.time() < deadline and not refused:
        refused = api("/widgets", issued).status_code == 401
        time.sleep(2)
    R.true("revoked, it is refused within 30 s", refused)
    return tok


def step3_matrix(brewing: str, tenants: list[dict]) -> None:
    R.section("3. Cross-tenant: each tenant sees only its own")
    r = api("/widgets/outlet-profile/render", brewing, location_id=RUSTY)
    needs("warehouse", "Demo Brewing: a Gauteng bar renders", r.status_code == 200, r.text[:150])
    mine = r.json() if r.ok else {}
    outside = api("/widgets/outlet-profile/render", brewing, location_id=LAGOS)
    made_up = api("/widgets/outlet-profile/render", brewing, location_id=str(uuid.uuid4()))
    R.true("an outlet in Nigeria: 404, worded like a made-up id",
           outside.status_code == made_up.status_code == 404
           and outside.json()["message"] == made_up.json()["message"], f"{outside.text[:120]} | {made_up.text[:120]}")
    groups = {b.get("title") for b in mine.get("blocks", []) if b["type"] == "list"}
    needs("warehouse", "survey fields it may not view are absent (no Commercial details)",
           bool(groups) and "Commercial" not in groups, str(groups))
    r = api("/widgets/outlet-profile/lookup/location_id", brewing, q="", limit=10)
    labels = [x["label"] for x in r.json()] if r.ok else []
    needs("warehouse", "its name search lists Gauteng outlets only", labels and all("Gauteng" in l for l in labels), str(labels[:3]))
    r = api("/widgets/account-outlets/render", brewing)
    rows = [b for b in r.json().get("blocks", []) if b["type"] == "table"] if r.ok else []
    R.true("its own accounts (its own schema) render", rows and len(rows[0]["rows"]) > 0, r.text[:150])
    jhb = "019e91a4-3e32-701e-992f-4c8fbc5c25c4"   # City of Johannesburg (district)
    r = api("/widgets/product-breakdown/render", brewing, boundary_id=jhb)
    kpis = items(r.json(), "kpi") if r.ok else []
    needs("warehouse", "Areas: Johannesburg counts only Demo Brewing's outlets", r.ok and kpis and kpis[0]["value"] < 10000,
           str([i["value"] for i in kpis])[:120] or r.text[:150])
    r = api("/widgets/product-breakdown/lookup/boundary_id", brewing, q="Cape Town", limit=5)
    needs("warehouse", "Areas: its boundary search hides boundaries outside Gauteng", r.ok and not r.json(), r.text[:150])
    r = api("/widgets/bread-outlets/render", brewing, country="ZA")
    R.true("an internal widget: 403", r.status_code == 403, r.text[:120])
    other = next((t for t in tenants if t["tenant"] != BREWING and "ZA" not in t["countries"]), None)
    if other:
        tok = token(other["tenant"])
        r = api("/widgets/outlet-profile/render", tok, location_id=RUSTY)
        R.true(f"{other['name']} ({', '.join(other['countries'])}): the Gauteng bar is not found", r.status_code == 404,
               r.text[:120])
        r = api("/widgets/account-outlets/render", tok)
        R.true(f"{other['name']}: no accounts of its own", r.ok and not [b for b in r.json()["blocks"] if b["type"] == "table"],
               r.text[:150])
    za = next((t for t in tenants if t["tenant"] != BREWING and "ZA" in t["countries"]), None)
    if za:
        a = api("/widgets/outlet-indices/render", brewing, location_id=RUSTY)
        b = api("/widgets/outlet-indices/render", token(za["tenant"]), location_id=RUSTY)
        cap = lambda r: [i.get("caption") for i in items(r.json(), "kpi")] if r.ok else r.text[:80]
        needs("warehouse", "two tenants, same outlet: each gets its own render (peers in its own area)",
              lambda: a.ok and (not b.ok or cap(a) != cap(b)), lambda: f"{cap(a)} | {cap(b)}")


def _sql_as(role: str, sql: str) -> tuple[bool, str]:
    """Run sql in the sandbox as `role` (via the superuser socket): (worked, output or error)."""
    pod = kube.kubectl("-n", "data", "get", "pods", "-l", "cnpg.io/cluster=sandbox,cnpg.io/instanceRole=primary",
                       "-o", "jsonpath={.items[0].metadata.name}").stdout.strip()
    p = subprocess.run(["kubectl", "-n", "data", "exec", pod, "-c", "postgres", "--", "psql", "-U", "postgres", "-d",
                        "sandbox", "-qAtX", "-v", "ON_ERROR_STOP=1", "-c", f"SET ROLE {role}", "-c", sql],
                       capture_output=True, text=True, env=kube.ENV, timeout=60)
    return p.returncode == 0, (p.stdout or p.stderr).strip()


def step3b_isolation() -> None:
    R.section("3b. Tenant data: kept apart by Postgres")
    schema = "tenant_playground_demo_brewing"
    ok, out = _sql_as("widgets_reader", f"SELECT count(*) FROM {schema}.accounts")
    R.true("the widget server's login alone can't read a tenant's schema", not ok and "permission denied" in out, out[:120])
    ok, out = _sql_as("widgets_reader", f"SET ROLE {schema}; SELECT count(*) FROM {schema}.accounts")
    R.true("as the tenant's role it can", ok and out.splitlines()[-1].isdigit(), out[:120])
    ok, out = _sql_as("apps_reader", f"SELECT count(*) FROM {schema}.accounts")
    R.true("apps can't read it", not ok and "permission denied" in out, out[:120])
    ok, out = _sql_as("apps_reader", "SELECT count(*) FROM entitlements.tenants")
    R.true("apps can't read the entitlements", not ok and "permission denied" in out, out[:120])


def step4_tiles(brewing: str) -> None:
    R.section("4. The tile gateway")
    r = api("/tiles/martin/locations_heatmap_tile/8/147/146", brewing, verification_status="Verified")
    if r.status_code in (502, 503) and "source_unavailable" in r.text:
        READY["martin"] = False
        R.bad("Martin can't be reached from the cluster (it is on the office network: connect, then run this again)")
    needs("martin", "Gauteng tiles come through", r.status_code == 200 and len(r.content) > 0,
          f"{r.status_code} {len(r.content)} B")
    r = api("/tiles/martin/locations_heatmap_tile/5/19/15", brewing, admin_0="Kenya", verification_status="Verified")
    needs("martin", "a tile over Kenya asking admin_0=Kenya is empty (country forced)", r.status_code == 204 or not r.content,
          f"{r.status_code} {len(r.content)} B")
    r = api("/tiles/martin/customer_locations/0/0/0", brewing)
    R.true("Martin's raw table customer_locations: 404", r.status_code == 404, r.text[:120])
    r = api("/tiles/martin/locations_tile/8/147/146", brewing, evil="1")
    R.true("an unknown parameter: 400", r.status_code == 400, r.text[:120])
    r = api("/tiles/martin/locations_tile/14/9405/9372", brewing, outlet_type="Spaza or Tuck Shop")
    R.true("another location type: 403", r.status_code == 403, r.text[:120])


def run_all() -> None:
    step0_preconditions()
    tenants = step1_entitlements()
    brewing = step2_tokens()
    step3_matrix(brewing, tenants)
    step3b_isolation()
    step4_tiles(brewing)


def main() -> int:
    R.run("tenants", run_all)
    print()
    print("TENANTS: all checks passed" if R.failed == 0 else f"TENANTS: {R.failed} checks FAILED")
    return 1 if R.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
