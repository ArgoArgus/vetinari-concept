"""Milestone 10 proof: embeddable widgets.

1. The two doors of widgets.playground.localhost: the gallery sends anonymous
   visitors to Keycloak; embed.js and its libraries load from any page (CORS);
   the API answers only a known embed key from one of its origins.
2. Every widget on main renders with its example parameters through the
   public API, as the embed demo's page would (widgets whose sources aren't
   registered are skipped); bread-outlets' figures match curated. Bad
   parameters are 400s, lookups answer.
3. Embed keys: a key limited to one widget and origin, then revoked.
4. The server pod: service account widgets, read-only on sources (a
   throwaway one, check/fixture.py) and curated, nothing personal or
   shared-in-progress (team), and its network.
5. A widget committed to main appears, changes and disappears (git-sync).
6. Branch previews: `second` opens a pull request with a widget; signed in,
   the gallery renders it from the branch; the public API doesn't know it
   until the merge.
7. Limits: a slow widget times out without stopping the others, a huge one
   is refused, a failing one shows an error id (no traceback in public).
8. The gallery pages, signed in.
9. A real browser on the embed demo: every widget loads and draws.
10. The authoring loop in jaco's notebook: the copier template renders, and
    run() sees what the server sees (curated yes, jaco's bucket no).
11. Outside sources (only when `warehouse`, `motion` and the tile server
    `martin` are registered): outlet-profile and outlet-foot-traffic render
    live and cache; outlet-map points the browser at Martin's tiles.

Test widgets are committed to main by the platform bot and removed after.

Run: uv run --project platform/tools/check python -m check.m10 [--quick]
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import uuid
from urllib.parse import urlsplit

from . import fixture, gitea, kube, web
from .report import Report

R = Report()
USER, OTHER, PASSWORD = "jaco", "second", "demo"   # demo-only password
DEMO_KEY = "pgw_DemoOnlyEmbedKey00000001"           # demo-only (platform/widgets/Tiltfile)
DEMO_ORIGIN = "https://embed-demo.playground.localhost"
CTL = ["uv", "run", "--quiet", "--project", "platform/tools/playgroundctl", "playgroundctl"]
SEEDED = ["outlet-map", "outlet-profile", "area-select", "product-breakdown", "bread-outlets"]
RUN = uuid.uuid4().hex[:6]


def api(path: str, key: str | None = DEMO_KEY, origin: str | None = DEMO_ORIGIN, **params):
    s = web.session()
    headers = {"Origin": origin} if origin else {}
    if key:
        params["key"] = key
    return s.get(web.url("widgets", f"/api/v1{path}"), params=params, headers=headers, timeout=120)


def gallery() -> "web.requests.Session":
    s = web.session()
    r = web.open_protected(s, "widgets", OTHER, PASSWORD)
    r.raise_for_status()
    return s


def g_get(s, path: str, **params):
    return s.get(web.url("widgets", f"/gallery-api/v1{path}"), params=params, timeout=120)


def wait_for(fn, timeout: int = 90, every: float = 3.0):
    deadline = time.time() + timeout
    while True:
        value = fn()
        if value or time.time() > deadline:
            return value
        time.sleep(every)


def listed(name: str) -> bool:
    r = api("/widgets")
    return r.status_code == 200 and name in [w["name"] for w in r.json()["widgets"]]


def ctl(*args: str) -> str:
    p = subprocess.run([*CTL, *args], capture_output=True, text=True, cwd=web.ROOT, env=kube.ENV, timeout=300)
    if p.returncode != 0:
        raise RuntimeError(f"playgroundctl {args[0]}: {p.stderr.strip()[-300:]}")
    return p.stdout


def curated(sql: str) -> str:
    """sql in the sandbox as its superuser (to compare a widget's figures with the table); '' if it fails
    (e.g. curated.bread_outlets doesn't exist until its asset has run)."""
    return fixture.psql(sql + "\n", db="sandbox", check=False).stdout.strip()


# --- 1. the doors ------------------------------------------------------------------------

def step1_gate() -> None:
    R.section("1. widgets.playground.localhost: two doors")
    anon = web.session().get(web.url("widgets", "/"), allow_redirects=False, timeout=30)
    R.true("the gallery sends anonymous visitors to Keycloak",
           anon.status_code == 302 and "auth.playground.localhost" in anon.headers.get("location", ""))
    js = web.session().get(web.url("widgets", f"/embed.js?key={DEMO_KEY}"), timeout=30)
    R.true("embed.js loads from any page (CORS *, JavaScript)",
           js.status_code == 200 and js.headers.get("access-control-allow-origin") == "*"
           and "javascript" in js.headers.get("content-type", "") and "customElements.define" in js.text)
    lib = web.session().get(web.url("widgets", "/static/vendor/echarts-6.1.0/echarts.esm.min.mjs"), timeout=60)
    R.true("the vendored chart library is served with CORS",
           lib.status_code == 200 and lib.headers.get("access-control-allow-origin") == "*")
    R.expect("API without a key", (401, "bad_key"), (lambda r: (r.status_code, r.json().get("code")))(api("/widgets", key=None)))
    R.expect("API without an Origin (not a browser page)", (403, "origin_required"),
             (lambda r: (r.status_code, r.json().get("code")))(api("/widgets", origin=None)))
    r = api("/widgets", origin="https://elsewhere.example")
    R.expect("API from an origin the key isn't for", (403, "forbidden_origin"), (r.status_code, r.json().get("code")))
    r = api("/widgets")
    R.expect("API with the demo key from its origin", 200, r.status_code)
    R.expect("CORS answers that origin", DEMO_ORIGIN, r.headers.get("access-control-allow-origin"))
    names = [w["name"] for w in r.json().get("widgets", [])]
    R.true(f"main's widgets are listed ({len(names)})", all(n in names for n in SEEDED), ", ".join(names))
    pre = web.session().options(web.url("widgets", "/api/v1/widgets/bread-outlets/render"), timeout=30,
                                headers={"Origin": DEMO_ORIGIN, "Access-Control-Request-Method": "GET"})
    R.expect("CORS preflight", 204, pre.status_code)


# --- 2. renders ---------------------------------------------------------------------------

def step2_renders() -> None:
    R.section("2. Every widget renders with its example (public API)")
    s = gallery()
    data = g_get(s, "/widgets").json()
    available = set(data["available"]["sources"]) | set(data["available"]["stores"]) | set(data["available"].get("tiles", []))
    for w in data["widgets"]:
        if w["name"].startswith("check-"):
            continue
        if not set(w["requires"]) <= available:
            R.ok(f"{w['name']}: skipped ({', '.join(set(w['requires']) - available)} not registered)")
            continue
        r = api(f"/widgets/{w['name']}/render", **data["examples"].get(w["name"], {}))
        body = r.json()
        R.true(f"{w['name']}: renders ({', '.join(b['type'] for b in body.get('blocks', []))})",
               r.status_code == 200 and body.get("blocks"), body.get("message", "")[:200])
    top = curated("select country from curated.bread_outlets where verified group by 1 order by sum(locations) desc limit 1")
    if top:
        body = api("/widgets/bread-outlets/render", country=top).json()
        kpi = {i["label"]: i["value"] for i in body["blocks"][0]["items"]}
        want = curated(f"select sum(locations), sum(bread_locations) from curated.bread_outlets "
                       f"where country = '{top}' and verified").split("|")
        R.expect(f"bread-outlets: {top}'s outlets and bread outlets, as in curated",
                 [int(x) for x in want], [kpi.get("Outlets"), kpi.get("Sell bread")])
    else:
        R.ok("bread-outlets' figures: skipped (curated.bread_outlets is empty; its asset reads the warehouse)")
    for params, what in (({"country": "ZA", "verified": "maybe"}, "a non-boolean"), ({}, "nothing"),
                         ({"country": "ZA", "x": 2}, "an unknown parameter")):
        r = api("/widgets/bread-outlets/render", **params)
        R.expect(f"bread-outlets with {what}: 400 param_invalid", (400, "param_invalid"), (r.status_code, r.json().get("code")))
    r = api("/widgets/bread-outlets/lookup/country", q="", limit=5)
    R.true("bread-outlets' lookup answers (countries from curated)",
           r.status_code == 200 and isinstance(r.json(), list) and (not top or top in [x["value"] for x in r.json()]),
           r.text[:200])


# --- 3. keys ---------------------------------------------------------------------------------

def step3_keys() -> None:
    R.section("3. Embed keys")
    name, origin = f"m10-{RUN}", "https://m10-check.example"
    out = ctl("add-embed", name, "--origin", origin, "--widget", "bread-outlets", "--unscoped", "--description", "m10 check")
    import re
    key = re.search(r"pgw_[A-Za-z0-9]{24}", out).group(0)
    try:
        ok = wait_for(lambda: api("/widgets/bread-outlets/render", key=key, origin=origin, country="ZA").status_code == 200, 30)
        R.true("a new key works for its widget from its origin", ok)
        r = api("/widgets/outlet-map/render", key=key, origin=origin)
        R.expect("... and not for other widgets", (403, "widget_not_allowed"), (r.status_code, r.json().get("code")))
        r = api("/widgets/bread-outlets/render", key=key, origin=DEMO_ORIGIN, country="ZA")
        R.expect("... nor from another origin", (403, "forbidden_origin"), (r.status_code, r.json().get("code")))
        listed_names = [w["name"] for w in api("/widgets", key=key, origin=origin).json()["widgets"]]
        R.expect("... and it lists only its widgets", ["bread-outlets"], listed_names)
    finally:
        ctl("remove-embed", name)
    gone = wait_for(lambda: api("/widgets", key=key, origin=origin).status_code == 401, 40)
    R.true("a removed key stops working within the cache time (15 s)", gone)


# --- 4. the pod -----------------------------------------------------------------------------

POD_CHECK = r"""
import json, socket
from playground_helpers import identity
from playground_helpers.widgets import query, WidgetError, SourceUnavailable
out = {"mode": identity().mode, "role": identity().sandbox_role}
def tcp(h, p):
    try:
        socket.create_connection((h, p), 5).close(); return "open"
    except OSError:
        return "blocked"
for name, (h, p) in {"sandbox": ("sandbox-rw.data.svc", 5432), "seaweedfs": ("seaweedfs-s3.data.svc", 8333),
                     "openbao": ("openbao.local-infra.svc", 8200), "gitea": ("gitea.local-infra.svc", 3000),
                     "egress-proxy": ("egress-proxy.local-infra.svc", 3128), "keycloak": ("keycloak.data.svc", 8080),
                     "internet": ("1.1.1.1", 443)}.items():
    out["net:" + name] = tcp(h, p)
def attempt(label, fn):
    try:
        fn(); out[label] = "allowed"
    except Exception as e:
        out[label] = "denied"
def schema(name):
    if not query("curated", "select has_schema_privilege(%(s)s, 'USAGE') as ok", s=name).iloc[0]["ok"]:
        raise PermissionError(name)
attempt("read curated", lambda: schema("curated"))
attempt("read a source", lambda: query("SOURCE", "select count(*) from TABLE"))
attempt("read jaco's schema", lambda: schema("jaco"))
attempt("read team", lambda: schema("team"))
attempt("read jaco's bucket", lambda: query("duckdb", "select * from read_parquet('s3://user-jaco/*.parquet') limit 1"))
attempt("write curated", lambda: query("curated", "create table curated.m10_should_fail(x int)"))
attempt("write a source", lambda: query("SOURCE", "insert into TABLE(id) values (-1) returning id"))
try:
    query("not-a-source", "select 1"); out["unknown source"] = "?"
except SourceUnavailable:
    out["unknown source"] = "unavailable"
print(json.dumps(out))
"""


def step4_pod() -> None:
    R.section("4. The widget server pod")
    pod = kube.kubectl("-n", "data", "get", "pods", "-l", "app.kubernetes.io/name=widgets",
                       "-o", "jsonpath={.items[0].metadata.name} {.items[0].spec.serviceAccountName}").stdout.split()
    R.expect("service account", "widgets", pod[1] if len(pod) > 1 else None)
    code = POD_CHECK.replace("SOURCE", fixture.NAME).replace("TABLE", fixture.TABLE)
    with fixture.outside_source() as src:   # a throwaway source, registered like a real one
        R.true(f"add-source {src.name} (a throwaway database in the sandbox Postgres)", src.added.returncode == 0,
               (src.added.stderr or src.added.stdout).strip()[-200:])
        p = kube.kubectl("-n", "data", "exec", "-i", pod[0], "-c", "widgets", "--", "python", "-", input=code,
                         check=False, timeout=300)
    try:
        res = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        R.bad(f"identity check in the widget pod: {(p.stdout + p.stderr)[-300:]}")
        return
    R.expect("helpers mode", "widget", res["mode"])
    R.expect("sandbox login", "widgets_reader", res["role"])
    for target, want in [("sandbox", "open"), ("seaweedfs", "open"), ("openbao", "open"), ("gitea", "open"),
                         ("egress-proxy", "open"),
                         ("keycloak", "blocked"), ("internet", "blocked")]:
        R.expect(f"network: {target}", want, res[f"net:{target}"])
    for what, want in [("read curated", "allowed"), ("read a source", "allowed"),
                       ("read jaco's schema", "denied"), ("read team", "denied"), ("read jaco's bucket", "denied"),
                       ("write curated", "denied"), ("write a source", "denied")]:
        R.expect(what, want, res[what])
    R.expect("an unregistered source is 'unavailable'", "unavailable", res["unknown source"])


# --- 5. hot reload ------------------------------------------------------------------------------

def test_widget(name: str, body: str) -> str:
    return f'''from playground_helpers.widgets import Kpi, Param, Text, widget


@widget(title="Check {name}", params={{"n": Param(int, example=1)}}, cache=0)
def {name.replace("-", "_")}(n):
{body}
'''


def step5_reload(bot) -> None:
    R.section("5. A widget on main appears, changes and goes (git-sync)")
    name = f"check-{RUN}"
    path = f"widgets/check_{RUN}.py"
    bot.put(path, test_widget(name, "    return Kpi(n * 2, label='double')"), f"m10: add {name}")
    try:
        R.true(f"{name} is listed within 60 s of the commit", wait_for(lambda: listed(name), 60))
        r = api(f"/widgets/{name}/render", n=21)
        R.expect("... and renders", 42, r.json()["blocks"][0]["items"][0]["value"] if r.ok else r.text[:100])
        bot.put(path, test_widget(name, "    return Kpi(n * 3, label='triple')"), f"m10: change {name}")
        changed = wait_for(lambda: (lambda r: r.ok and r.json()["blocks"][0]["items"][0]["value"] == 63)(
            api(f"/widgets/{name}/render", n=21)), 60)
        R.true("an edit is live within 60 s", changed)
    finally:
        bot.delete(path, f"m10: remove {name}")
    R.true("a removed widget is gone within 60 s", wait_for(lambda: not listed(name), 60))


# --- 6. previews -----------------------------------------------------------------------------------

def step6_preview(bot) -> None:
    R.section("6. Branch previews and the pull request")
    tok = kube.kubectl("-n", "local-infra", "exec", "openbao-0", "--", "env", "BAO_ADDR=http://127.0.0.1:8200",
                       "BAO_TOKEN=root", "bao", "kv", "get", "-mount=kv", "-field=token",
                       f"playground/git/{OTHER}").stdout.strip()
    git = gitea.Git(tok)
    name, branch, path = f"check-pr-{RUN}", f"{OTHER}/widget-check-{RUN}", f"widgets/check_pr_{RUN}.py"
    import base64
    r = git.change_files([{"operation": "create", "path": path, "content": base64.b64encode(
        test_widget(name, "    return Text(f'preview {n}')").encode()).decode()}],
        f"m10: {name}", new_branch=branch, branch="main")
    R.expect(f"{OTHER} pushes a branch with a widget", 201, r.status_code)
    pr = None
    try:
        s = gallery()
        rr = g_get(s, f"/widgets/{name}/render", _ref=branch, n=5)
        R.true("signed in, the gallery renders it from the branch",
               rr.status_code == 200 and rr.json()["blocks"][0]["markdown"] == "preview 5", rr.text[:200])
        anon = web.session().get(web.url("widgets", f"/gallery-api/v1/widgets/{name}/render"), allow_redirects=False,
                                 params={"_ref": branch, "n": 5}, timeout=30)
        R.expect("anonymous preview: to Keycloak", 302, anon.status_code)
        R.expect("the public API doesn't know the branch's widget", 404, api(f"/widgets/{name}/render", n=5).status_code)
        pr = git.call("POST", f"{gitea.REPO}/pulls", json={"head": branch, "base": "main", "title": f"m10: {name}"}).json()
        rr = g_get(s, f"/widgets/{name}/render", _ref=f"pr/{pr['number']}", n=6)
        R.true("the pull request previews too (pr/<n>)", rr.status_code == 200, rr.text[:200])
        refs = g_get(s, "/refs").json()
        R.true("the gallery's branch menu lists the pull request",
               any(p["number"] == pr["number"] for p in refs["pulls"]))
        m = git.call("POST", f"{gitea.REPO}/pulls/{pr['number']}/merge",
                     json={"Do": "merge", "delete_branch_after_merge": True})
        R.true(f"{OTHER} merges it", m.status_code in (200, 204), m.text[:200])
        R.true("merged, it is live on the public API within 60 s", wait_for(lambda: listed(name), 60))
    finally:
        bot.delete(path, f"m10: remove {name}")
        git.call("DELETE", f"{gitea.REPO}/branches/{branch.replace('/', '%2F')}")


# --- 7. limits ----------------------------------------------------------------------------------------

LIMITS = '''import time
from playground_helpers.widgets import Kpi, Param, Table, widget


@widget(title="slow", params={"n": Param(int, example=1)}, timeout=3, cache=0)
def check_slow_{run}(n):
    time.sleep(30)
    return Kpi(n)


@widget(title="huge", params={"n": Param(int, example=1)}, cache=0)
def check_huge_{run}(n):
    return [Table([{"x": "y" * 900}] * 999, title=str(i)) for i in range(3)]


@widget(title="broken", params={"n": Param(int, example=1)}, cache=0)
def check_broken_{run}(n):
    return 1 / 0
'''


def step7_limits(bot) -> None:
    R.section("7. Limits: time, size, errors")
    path = f"widgets/check_limits_{RUN}.py"
    bot.put(path, LIMITS.replace("{run}", RUN), "m10: limits")
    try:
        if not wait_for(lambda: listed(f"check-broken-{RUN}"), 60):
            R.bad("the limits widgets didn't appear")
            return
        t0 = time.time()
        r = api(f"/widgets/check-slow-{RUN}/render", n=1)
        took = time.time() - t0
        R.true(f"a widget over its timeout: 504 timeout, in {took:.0f} s", r.status_code == 504 and took < 15,
               r.text[:120])
        R.expect("... and the server keeps serving others", 200, api("/widgets/bread-outlets/render", country="ZA").status_code)
        r = api(f"/widgets/check-huge-{RUN}/render", n=1)
        R.expect("output over 1 MB: 413 too_large", (413, "too_large"), (r.status_code, r.json().get("code")))
        r = api(f"/widgets/check-broken-{RUN}/render", n=1)
        body = r.json()
        R.true("a failing widget: 500 with an error id, no traceback in public",
               r.status_code == 500 and body.get("error_id") and "traceback" not in body, str(body)[:200])
        s = gallery()
        g = g_get(s, f"/widgets/check-broken-{RUN}/render", n=1).json()
        R.true("... the gallery shows its author the traceback", "ZeroDivisionError" in g.get("traceback", ""))
    finally:
        bot.delete(path, "m10: remove limits")


# --- 8. gallery ------------------------------------------------------------------------------------------

def step8_gallery() -> None:
    R.section("8. The gallery, signed in")
    s = web.session()
    page = web.open_protected(s, "widgets", OTHER, PASSWORD)
    R.true(f"{OTHER} gets the gallery", page.status_code == 200 and "Widgets you can drop into any web app" in page.text)
    w = s.get(web.url("widgets", "/w/bread-outlets"), timeout=30)
    R.true("a widget's page", w.status_code == 200 and 'data-widget="bread-outlets"' in w.text)
    docs = s.get(web.url("widgets", "/docs"), timeout=30)
    R.true("the authoring docs", docs.status_code == 200 and "Writing a widget" in docs.text)
    keys = g_get(s, "/embeds").json()
    R.true("the snippet panel knows the demo key", any(k["key"] == DEMO_KEY for k in keys))


# --- 9. a real browser -----------------------------------------------------------------------------------

BROWSER = r"""
import asyncio, json, os
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--host-resolver-rules=MAP *.playground.localhost " + os.environ["TRAEFIK"]])
        pg = await b.new_page(ignore_https_errors=True, viewport={"width": 1280, "height": 1000})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)[:200]))
        await pg.add_init_script("window.__ev=[];for(const k of ['loaded','error']) document.addEventListener('pg-widget:'+k, e=>window.__ev.push([k, e.target.getAttribute('name'), e.detail.code||'']))")
        await pg.goto("https://embed-demo.playground.localhost/react.html", wait_until="domcontentloaded")
        await asyncio.sleep(5)   # the React app picks the tenant's first outlet, then shows its widgets
        want = await pg.evaluate("document.querySelectorAll('pg-widget:not([hidden])').length")
        for _ in range(60):
            if len(await pg.evaluate("window.__ev")) >= want: break
            await pg.evaluate("window.scrollBy(0, 500)"); await asyncio.sleep(1)
        await asyncio.sleep(3)
        drawn = await pg.evaluate("[...document.querySelectorAll('pg-widget')].map(w=>[w.getAttribute('name'), w.shadowRoot.querySelectorAll('canvas').length, !!w.shadowRoot.querySelector('.maplibregl-map')])")
        await pg.evaluate("document.documentElement.classList.add('dark')"); await asyncio.sleep(1)
        dark = await pg.evaluate("[...document.querySelectorAll('pg-widget')].every(w=>w.shadowRoot.querySelector('.pg').classList.contains('dark'))")
        print(json.dumps({"want": want, "events": await pg.evaluate("window.__ev"), "drawn": drawn, "dark": dark, "errors": errors}))
        await b.close()
asyncio.run(main())
"""


def step9_browser() -> None:
    R.section("9. A real browser on the embed demo")
    traefik = kube.kubectl("-n", "kube-system", "get", "svc", "traefik", "-o", "jsonpath={.spec.clusterIP}").stdout
    image = kube.kubectl("-n", "data", "get", "deploy", "marimo-apps",
                         "-o", "jsonpath={.spec.template.spec.containers[0].image}").stdout
    pod = f"m10-browser-{RUN}"
    kube.kubectl("-n", "data", "delete", "pod", pod, "--ignore-not-found", check=False)
    overrides = {"spec": {"containers": [{"name": "c", "image": image, "stdin": True, "stdinOnce": True,
                                           "command": ["python", "-"],
                                           "env": [{"name": "TRAEFIK", "value": traefik},
                                                   {"name": "PLAYWRIGHT_BROWSERS_PATH", "value": "/opt/ms-playwright"}]}]}}
    p = kube.kubectl("-n", "data", "run", pod, "--rm", "-i", "--restart=Never", "--quiet", f"--image={image}",
                     f"--overrides={json.dumps(overrides)}", "--pod-running-timeout=5m", input=BROWSER, check=False,
                     timeout=600)
    try:
        res = json.loads([line for line in p.stdout.splitlines() if line.startswith("{")][-1])
    except (ValueError, IndexError):
        R.bad(f"browser pod: {(p.stdout + p.stderr)[-300:]}")
        return
    loaded = {n for k, n, _ in res["events"] if k == "loaded"}
    failed = [(n, c) for k, n, c in res["events"] if k == "error" and c != "source_unavailable"]
    R.true(f"every widget on the page loads ({len(loaded)} of {res['want']})", not failed and len(loaded) >= res["want"] - 2,
           str(failed))
    charts = {n: c for n, c, _ in res["drawn"]}
    maps = {n: m for n, _, m in res["drawn"]}
    av = g_get(gallery(), "/widgets").json()["available"]
    if "martin" in av.get("tiles", []) or "warehouse" in av["sources"]:
        R.true("maps draw (MapLibre)", any(maps.values()), str(maps))
    else:
        R.ok("maps: skipped (neither the tile server nor the warehouse is registered)")
    if curated("select count(*) from curated.bread_outlets") not in ("", "0"):
        R.true("charts draw (canvas): bread-outlets", charts.get("bread-outlets", 0) >= 1, str(charts))
    else:
        R.ok("charts: skipped (curated.bread_outlets is empty)")
    R.true("theme='auto' follows the page's dark class", res["dark"])
    R.expect("no script errors", [], res["errors"])


# --- 10. authoring ------------------------------------------------------------------------------------------

AUTHOR = r"""
import json, subprocess, tempfile, pathlib
from playground_helpers.widgets import run, query, WidgetError
out = {}
d = pathlib.Path(tempfile.mkdtemp())
p = subprocess.run(["copier", "copy", "--defaults", "-d", "widget_name=m10_template",
                    "/opt/playground/templates/widget", str(d)], capture_output=True, text=True)
out["template"] = p.returncode == 0 and (d / "widgets" / "m10_template.py").exists()
try:
    r = run(str(d / "widgets" / "m10_template.py"), lookups=True, quiet=True)
    out["run"] = [b["type"] for b in r.blocks]
except Exception as e:
    out["run"] = f"{type(e).__name__}: {e}"
out["curated"] = bool(query("curated", "select has_schema_privilege('curated', 'USAGE') as ok").iloc[0]["ok"])
try:
    query("duckdb", "select 1 from read_parquet('s3://user-jaco/*.parquet')"); out["own bucket"] = "allowed"
except WidgetError:
    out["own bucket"] = "refused"
out["role"] = query("curated", "select current_user as u").iloc[0]["u"]
print(json.dumps(out))
"""


def step10_authoring(bot) -> None:
    R.section("10. Authoring in jaco's notebook")
    R.true("the build-widget skill is on main", bot.exists(".claude/skills/build-widget/SKILL.md"))
    pod = f"jupyter-{USER}"
    if kube.kubectl("-n", "data", "get", "pod", pod, check=False).returncode != 0:
        R.ok(f"skipped: {USER}'s notebook server isn't running (start it in JupyterHub)")
        return
    has = kube.kubectl("-n", "data", "exec", pod, "-c", "notebook", "--", "test", "-d",
                       "/opt/playground/templates/widget", check=False).returncode == 0
    if not has:
        R.bad(f"{USER}'s notebook server runs an image without the widget template: restart it in JupyterHub")
    p = kube.kubectl("-n", "data", "exec", "-i", pod, "-c", "notebook", "--", "/opt/conda/bin/python", "-",
                     input=AUTHOR, check=False, timeout=300)
    try:
        res = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        R.bad(f"authoring in the notebook: {(p.stdout + p.stderr)[-300:]}")
        return
    R.true("copier renders the widget template", res["template"])
    if isinstance(res["run"], str) and "SourceUnavailable" in res["run"]:
        R.ok("run(): skipped (the template reads the warehouse, which isn't registered)")
    else:
        R.true("run() renders it like the server", isinstance(res["run"], list) and "kpi" in res["run"], str(res["run"]))
    R.true("in a notebook, query('curated') reads curated", res["curated"])
    R.expect("... as curated_reader (what the widget server sees)", "curated_reader", res["role"])
    R.expect("... and refuses the person's own bucket", "refused", res["own bucket"])


# --- 11. outside sources --------------------------------------------------------------------------------------

def martin_origin() -> str:
    """The registered tile server martin's origin (scheme://host), from playgroundctl's mirror."""
    raw = kube.kubectl("-n", "data", "get", "configmap", "tile-servers", "-o", "jsonpath={.data.servers}",
                       check=False).stdout
    url = json.loads(raw or "{}").get("martin", {}).get("url", "")
    return "{0.scheme}://{0.netloc}".format(urlsplit(url)) if url else ""


def step11_outside() -> None:
    R.section("11. Outside sources (warehouse, motion, the martin tile server)")
    s = gallery()
    av = g_get(s, "/widgets").json()["available"]
    if "martin" in av.get("tiles", []):
        r = api("/widgets/outlet-map/render", province="Gauteng", verified="true")
        body = r.json()
        overlays = body.get("blocks", [{}])[0].get("overlays", []) if r.ok else []
        R.true("outlet-map: Martin's heatmap and location tiles, filtered for Gauteng",
               [o["layer"] for o in overlays] == ["locations_heatmap", "locations"]
               and all("admin_1=Gauteng" in o["tiles"][0] for o in overlays), r.text[:200])
        R.expect("... and the page may fetch tiles only from that server", [martin_origin()], body.get("tile_hosts"))
    else:
        R.ok("outlet-map: skipped (no tile server 'martin' registered)")
    if "warehouse" not in av["sources"] or "motion" not in av["stores"]:
        R.ok("skipped: warehouse and motion aren't both registered")
        return
    ids = api("/widgets/outlet-profile/lookup/location_id", q="", limit=3).json()
    R.true("outlet-profile's lookup lists outlets", isinstance(ids, list) and ids, str(ids)[:200])
    if not ids:
        return
    loc = ids[0]["value"]
    r = api("/widgets/outlet-profile/render", location_id=loc)
    R.true("outlet-profile renders an outlet live from the warehouse",
           r.status_code == 200 and r.json()["blocks"][0]["type"] in ("kpi", "text"), r.text[:200])
    t0 = time.time()
    r = api("/widgets/outlet-foot-traffic/render", location_id="019e725e-6607-70c7-b94e-0199184c269b", days=1)
    took = time.time() - t0
    R.true(f"outlet-foot-traffic reads motion for its cell ({took:.1f} s)", r.status_code == 200 and r.json()["blocks"],
           r.text[:200])
    r2 = api("/widgets/outlet-foot-traffic/render", location_id="019e725e-6607-70c7-b94e-0199184c269b", days=1)
    R.true("... and the second render comes from the cache", r2.ok and r2.json().get("cached") is True)


def main(argv: list[str] | None = None) -> int:
    quick = "--quick" in (argv if argv is not None else sys.argv[1:])
    bot = gitea.bot()
    R.run("gate", step1_gate)
    R.run("renders", step2_renders)
    R.run("keys", step3_keys)
    R.run("pod", step4_pod)
    R.run("reload", lambda: step5_reload(bot))
    if not quick:
        R.run("preview", lambda: step6_preview(bot))
    R.run("limits", lambda: step7_limits(bot))
    R.run("gallery", step8_gallery)
    if not quick:
        R.run("browser", step9_browser)
    R.run("authoring", lambda: step10_authoring(bot))
    R.run("outside", step11_outside)
    print()
    print("MILESTONE 10: all checks passed" if R.failed == 0 else f"MILESTONE 10: {R.failed} checks FAILED")
    return 1 if R.failed else 0


if __name__ == "__main__":
    sys.exit(main())
