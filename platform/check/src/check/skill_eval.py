"""task skill-eval: can Claude Code build a widget, app or pipeline from one sentence, knowing nothing?

    task skill-eval                       every case, as user `second`
    task skill-eval CASE=widget           one case (widget, app, pipeline)
    task skill-eval BUDGET=3 CLOSE=1      dollars per case (default 4); close the pull requests afterwards

For each case it does what a data scientist would: a fresh clone of
playground/projects on this workstation (its CLAUDE.md and skills), Claude Code
connected to the user's notebook server through the playground-jupyter MCP
endpoint, and one request such as "Build a widget that shows ... from the
check-outside source". The source is the checks' throwaway database
(check/fixture.py: a table of 50 things), registered for the run and removed
afterwards, so the eval needs no data of the team's. Claude Code runs headless (`claude -p`) with only the MCP tools
and read-only local tools, and may not ask questions.

Then it grades the result itself, from outside the agent: was a pull request
opened, and does check() pass on every app, widget and asset in it, run in the
user's pod on the pull request's branch? Widgets are drawn too (a PNG next to
the report). The report: .build/skill-eval/<time>/report.json and a summary.

Each case spends real Claude usage (capped by BUDGET) and leaves a pull
request by `second` in Gitea for a person to read (CLOSE=1 closes them).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import fixture, identity, kube, web
from .m5 import hub_api
from .mcp_setup import endpoints, ensure_server

USER, PASSWORD = "second", "demo"      # demo-only password: the normal (non-admin) demo user
HEADLESS = ("Work without asking me anything: where something is unclear, make a reasonable choice and say "
            "so in the pull request. Deliver it as a pull request and stop there: don't merge it.")
CASES = {
    "widget": f"Build a new widget that shows one thing from the {fixture.NAME} source, given its id: its name, "
              "how many things have a smaller id, and the five things with the nearest ids as a table.",
    "app": f"Build an app where someone picks a range of ids and sees the things from the {fixture.NAME} source "
           "in it: a chart of how many things' names have each length, and a table of the things.",
    "pipeline": f"Build a pipeline that publishes, from the {fixture.NAME} source, how many things there are per "
                "block of ten ids (1-10, 11-20, ...), as a table in curated.",
}
ALLOWED = ["mcp__playground-jupyter", "Read", "Glob", "Grep"]


def say(msg: str) -> None:
    print(msg, flush=True)


def prepare(run_dir: Path) -> tuple[Path, Path, str]:
    """Sign in as USER, start the server, mint a short MCP token, clone playground/projects, write the MCP
    config. Returns (clone, mcp config file, Gitea token)."""
    s = web.session()
    web.hub_login(s, USER, PASSWORD)
    ensure_server(s, USER)
    r = hub_api(s, "POST", f"/users/{USER}/tokens", json={
        "note": "task skill-eval", "expires_in": 6 * 3600, "scopes": [f"access:servers!user={USER}"]})
    if r.status_code not in (200, 201):
        raise SystemExit(f"JupyterHub token: HTTP {r.status_code} {r.text[:200]}")
    mcp_token = r.json()["token"]
    bao = identity.bao_login(USER, PASSWORD)
    git_token = identity.bao_read(bao, f"kv/data/playground/git/{USER}").json()["data"]["data"]["token"]
    clone = run_dir / "projects"
    env = {**os.environ, "GIT_CONFIG_COUNT": "2",
           "GIT_CONFIG_KEY_0": "http.extraHeader", "GIT_CONFIG_VALUE_0": f"Authorization: token {git_token}",
           "GIT_CONFIG_KEY_1": "http.sslCAInfo", "GIT_CONFIG_VALUE_1": str(web.CA)}
    res = subprocess.run(["git", "clone", "-q", web.url("git", "/playground/projects.git"), str(clone)],
                         env=env, capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit(f"clone failed: {res.stderr.strip()[-300:]}")
    cfg = run_dir / "mcp.json"          # holds the token: deleted when the run ends
    cfg.write_text(json.dumps({"mcpServers": {"playground-jupyter": {
        "type": "http", "url": endpoints(USER)["jupyter"], "headers": {"Authorization": f"token {mcp_token}"}}}}))
    cfg.chmod(0o600)
    return clone, cfg, git_token


def ask_claude(clone: Path, cfg: Path, prompt: str, budget: float, timeout: int) -> dict:
    cmd = ["claude", "-p", f"{prompt}\n\n{HEADLESS}", "--output-format", "json", "--mcp-config", str(cfg),
           "--strict-mcp-config", "--permission-mode", "dontAsk", "--allowedTools", *ALLOWED,
           "--setting-sources", "project,local", "--no-session-persistence", "--max-budget-usd", str(budget)]
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, cwd=clone, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "NODE_EXTRA_CA_CERTS": str(web.CA)})
    except subprocess.TimeoutExpired:
        return {"error": f"no answer within {timeout // 60} min", "seconds": time.monotonic() - t0}
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"error": (p.stderr or p.stdout).strip()[-500:] or f"exit {p.returncode}",
                "seconds": time.monotonic() - t0}
    return {"result": out.get("result", ""), "cost_usd": out.get("total_cost_usd"), "turns": out.get("num_turns"),
            "seconds": round(time.monotonic() - t0), "stopped": out.get("subtype"), "is_error": out.get("is_error")}


def pull_requests_since(token: str, since: datetime) -> list[dict]:
    s = web.session()
    s.headers["Authorization"] = f"token {token}"
    api = web.url("git", "/api/v1/repos/playground/projects")
    prs = s.get(f"{api}/pulls", params={"state": "all", "sort": "newest", "limit": 20}, timeout=60).json()
    mine = [p for p in prs if p["user"]["login"] == USER and
            datetime.fromisoformat(p["created_at"].replace("Z", "+00:00")) >= since]
    for p in mine:
        p["files"] = [f["filename"] for f in s.get(f"{api}/pulls/{p['number']}/files", timeout=60).json()]
    return mine


GRADE = r"""
import json, subprocess, sys
from pathlib import Path
from playground_helpers import check
job = json.loads(sys.stdin.read())
wt = Path(f"/tmp/skill-eval-{job['number']}")
git = lambda *a: subprocess.run(["git", "-C", str(Path("~/projects").expanduser()), *a], capture_output=True, text=True)
git("fetch", "-q", "origin", job["branch"]); git("worktree", "remove", "--force", str(wt))
r = git("worktree", "add", "-q", "--detach", str(wt), "FETCH_HEAD")
out = []
for f in job["files"]:
    if not f.endswith(".py") or f.split("/")[0] not in ("apps", "widgets", "pipelines") or "/sources/" in f:
        continue
    targets = [str(wt / f)]
    try:
        o = check(targets[0])
        if not o.ok and o.kind == "asset" and " assets: " in o.error:
            names = o.error.split(" assets: ", 1)[1].split(", ")
            results = [check(f"{targets[0]}::{n}") for n in names]
        else:
            results = [o]
    except Exception as e:
        out.append({"file": f, "ok": False, "text": f"{type(e).__name__}: {e}"}); continue
    for o in results:
        item = {"file": f, "ok": o.ok, "text": str(o)}
        if o.ok and o.kind == "widget":
            try:
                o.png().save(f"/tmp/skill-eval-{job['number']}.png"); item["png"] = f"/tmp/skill-eval-{job['number']}.png"
            except Exception as e:
                item["png_error"] = str(e)
        out.append(item)
git("worktree", "remove", "--force", str(wt))
print(json.dumps(out))
"""


def grade(pr: dict, run_dir: Path) -> list[dict]:
    """check() every app, widget and asset of the pull request, in the user's pod, on its branch."""
    pod = f"jupyter-{USER}"
    job = json.dumps({"number": pr["number"], "branch": pr["head"]["ref"], "files": pr["files"]})
    p = kube.kubectl("-n", "vetinari", "exec", "-i", pod, "-c", "notebook", "--", "python", "-W", "ignore", "-c", GRADE,
                     input=job, check=False, timeout=900)
    try:
        results = json.loads(p.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return [{"file": "(grading)", "ok": False, "text": (p.stderr or p.stdout)[-400:]}]
    for r in results:
        if r.get("png"):
            local = run_dir / f"pr{pr['number']}.png"
            kube.kubectl("-n", "vetinari", "cp", "-c", "notebook", f"{pod}:{r['png']}", str(local), check=False)
            kube.kubectl("-n", "vetinari", "exec", pod, "-c", "notebook", "--", "rm", "-f", r["png"], check=False)
            r["png"] = str(local)
    return results


def close(token: str, pr: dict) -> None:
    s = web.session()
    s.headers["Authorization"] = f"token {token}"
    api = web.url("git", "/api/v1/repos/playground/projects")
    s.patch(f"{api}/pulls/{pr['number']}", json={"state": "closed"}, timeout=60)
    s.delete(f"{api}/branches/{pr['head']['ref']}", timeout=60)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="task skill-eval", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--case", default=os.environ.get("EVAL_CASE") or "", help="widget, app or pipeline (all if empty)")
    p.add_argument("--budget", type=float, default=float(os.environ.get("EVAL_BUDGET") or 4),
                   help="dollars per case")
    p.add_argument("--timeout", type=int, default=45 * 60, help="seconds per case")
    p.add_argument("--close", action="store_true", default=bool(os.environ.get("EVAL_CLOSE")))
    a = p.parse_args(argv)
    cases = [c for c in CASES if not a.case or c in a.case.split(",")]
    if not cases:
        raise SystemExit(f"no case {a.case!r}: {', '.join(CASES)}")
    run_dir = web.ROOT / ".build" / "skill-eval" / time.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True)
    say(f"skill-eval as {USER}: {', '.join(cases)}; up to ${a.budget:g} each; in {run_dir}")
    clone, cfg, git_token = prepare(run_dir)
    report = []
    with fixture.outside_source():   # the source the cases name, for the run and the grading
        try:
            for case in cases:
                say(f"\n== {case}: {CASES[case]}")
                since = datetime.now(timezone.utc)
                answer = ask_claude(clone, cfg, CASES[case], a.budget, a.timeout)
                say(f"   claude: {answer.get('seconds')} s, {answer.get('turns')} turns, ${answer.get('cost_usd') or 0:.2f}"
                    + (f", {answer['error']}" if answer.get("error") else f", {answer.get('stopped')}"))
                prs = pull_requests_since(git_token, since)
                entry = {"case": case, "request": CASES[case], "claude": answer, "pull_requests": []}
                for pr in prs:
                    checks = grade(pr, run_dir)
                    entry["pull_requests"].append({"number": pr["number"], "url": pr["html_url"],
                                                   "title": pr["title"], "files": pr["files"], "checks": checks})
                    say(f"   PR #{pr['number']} {pr['title']}: {', '.join(pr['files'])}")
                    for c in checks:
                        say(f"     {'ok    ' if c['ok'] else 'FAILED'} {c['file']}" + (f"  picture: {c['png']}" if c.get("png") else ""))
                        if not c["ok"]:
                            say("       " + c["text"].replace("\n", "\n       ")[:600])
                    if a.close:
                        close(git_token, pr)
                checks = [c for pr in entry["pull_requests"] for c in pr["checks"]]
                entry["passed"] = bool(prs) and bool(checks) and all(c["ok"] for c in checks)
                say(f"   {'PASSED' if entry['passed'] else 'FAILED'}" + ("" if prs else ": no pull request was opened"))
                report.append(entry)
                (run_dir / "report.json").write_text(json.dumps(report, indent=2))
        finally:
            cfg.unlink(missing_ok=True)
    passed = sum(e["passed"] for e in report)
    say(f"\n{passed} of {len(report)} passed; ${sum((e['claude'].get('cost_usd') or 0) for e in report):.2f}; "
        f"report: {run_dir / 'report.json'}")
    return 0 if passed == len(report) else 1


if __name__ == "__main__":
    sys.exit(main())
