"""Dashboards: publish layouts, and say who may open them (docs/dashboards-plan.md).

    playgroundctl dashboards                              every dashboard, its version, audience and rules
    playgroundctl dashboard-publish FILE [--name NAME] [--note TEXT] [--draft] [--by WHO]
                                                          a layout (JSON) as the next version: checked by the
                                                          widget server against the widgets on main first
    playgroundctl dashboard-assign NAME (--tenant ID ... | --provider NAME | --grant DIM=VALUE ...)
                                   [--exactly] [--note TEXT] [--by WHO]
                                                          a rule: which tenants may open a tenant dashboard
    playgroundctl dashboard-unassign NAME --rule ID       remove a rule (kept, with the date)
    playgroundctl dashboard-archive NAME                  stop serving it (kept, with its versions)
    playgroundctl dashboard-editor USER [--remove]        let a person build and publish dashboards in the
                                                          gallery (Keycloak group dashboard-editors)

The gallery's builder takes over publishing and assigning later; this is the
same storage (schema `dashboards` in the sandbox database), written as postgres.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from . import backends as b

NAME = re.compile(r"^[a-z][a-z0-9-]{1,62}$")
GRANT = re.compile(r"^([a-z_][a-z0-9_]*)=(.+)$")
CHECK = """
import json, sys, urllib.request, urllib.error
req = urllib.request.Request("http://127.0.0.1:8080/gallery-api/v1/dashboards/check", data=sys.stdin.buffer.read(),
                             method="POST", headers={"Content-Type": "application/json",
                                                     "X-Auth-Request-User": "playgroundctl"})
try:
    print(urllib.request.urlopen(req, timeout=60).read().decode())
except urllib.error.HTTPError as e:
    print(e.read().decode())
"""


def say(msg: str) -> None:
    print(msg, flush=True)


def check(layout: dict) -> dict:
    """The widget server's verdict on a layout (against the widgets on main): {ok, problems, revision}."""
    p = b.run(["kubectl", "-n", "vetinari", "exec", "-i", "deploy/widgets", "-c", "widgets", "--",
               "python", "-c", CHECK], stdin=json.dumps(layout))
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise b.CommandError(f"the widget server's check didn't answer: {p.stdout[:300]}") from None
    if "problems" not in out:
        raise b.CommandError(f"the widget server's check failed: {out.get('message', out)}")
    return out


def show_problems(problems: list[dict]) -> None:
    for x in problems:
        say(f"  {x['level']:7} {x['where'] or '(the dashboard)'}: {x['message']}")


def publish_sql(name: str, layout: dict, status: str, note: str, by: str) -> str:
    """One transaction: the dashboard (made, or its title updated) and its next version, unless the layout is
    the same as the latest version's with the same status. Prints 'new:N' or 'same:N'."""
    lit, L = b.sql_literal, b.sql_literal(json.dumps(layout, sort_keys=True))
    same = f"layout = {L}::jsonb AND status = {lit(status)}"
    return f"""
BEGIN;
INSERT INTO dashboards.dashboards (name, title, created_by) VALUES ({lit(name)}, {lit(layout['title'])}, {lit(by)})
  ON CONFLICT (name) DO UPDATE SET title = EXCLUDED.title, archived_at = NULL;
WITH last AS (SELECT version, layout, status FROM dashboards.versions WHERE dashboard = {lit(name)}
              ORDER BY version DESC LIMIT 1),
     ins AS (INSERT INTO dashboards.versions (dashboard, version, status, layout, note, created_by)
             SELECT {lit(name)}, coalesce((SELECT version FROM last), 0) + 1, {lit(status)}, {L}::jsonb,
                    {lit(note) if note else 'NULL'}, {lit(by)}
             WHERE NOT EXISTS (SELECT 1 FROM last WHERE {same}) RETURNING version)
SELECT 'new:' || version FROM ins UNION ALL SELECT 'same:' || version FROM last WHERE {same};
COMMIT;
"""


def cmd_publish(a: argparse.Namespace) -> None:
    path = Path(a.file)
    try:
        layout = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        raise b.CommandError(f"{path}: {e}") from None
    name = a.name or path.stem
    if not NAME.match(name):
        raise b.CommandError("dashboard names: lowercase letters, digits and dashes, starting with a letter")
    verdict = check(layout)
    show_problems(verdict["problems"])
    if not verdict["ok"] and not a.draft:
        raise b.CommandError(f"dashboard {name}: not published (fix the errors above, or save it with --draft)")
    status = "draft" if a.draft else "published"
    out = b.psql(publish_sql(name, layout, status, a.note, a.by)).splitlines()
    kind, version = (out[-1] if out else "?:?").split(":", 1)
    if kind == "same":
        say(f"dashboard {name}: unchanged (version {version}, {status})")
    else:
        say(f"dashboard {name}: version {version} {status} ({layout.get('audience')}; checked against main "
            f"{verdict.get('revision', '?')})")


def rule_from(a: argparse.Namespace) -> dict:
    rule: dict = {}
    if a.tenant:
        rule["tenants"] = sorted(set(a.tenant))
    if a.provider:
        rule["provider"] = a.provider
    grants = []
    for g in a.grant:
        m = GRANT.match(g)
        if not m:
            raise b.CommandError(f"--grant takes DIMENSION=VALUE, e.g. location_type=shop (got {g!r})")
        grants.append({"dimension": m[1], "value": m[2], **({"exactly": True} if a.exactly else {})})
    if grants:
        rule["grants"] = grants
    if not rule:
        raise b.CommandError("give --tenant ID, --provider NAME and/or --grant DIMENSION=VALUE")
    if a.exactly and not grants:
        raise b.CommandError("--exactly goes with --grant")
    return rule


def cmd_assign(a: argparse.Namespace) -> None:
    rule = rule_from(a)
    lit = b.sql_literal
    audience = b.psql(f"""SELECT v.layout->>'audience' FROM dashboards.dashboards d
                          JOIN dashboards.versions v ON v.dashboard = d.name
                          WHERE d.name = {lit(a.name)} AND d.archived_at IS NULL ORDER BY v.version DESC LIMIT 1""")
    if not audience:
        raise b.CommandError(f"no dashboard {a.name} (dashboard-publish it first)")
    if audience != "tenant":
        raise b.CommandError(f"{a.name} is an internal dashboard: it is shown through internal embeds that list "
                             "it, never to tenants, so it takes no rules")
    R = lit(json.dumps(rule, sort_keys=True))
    out = b.psql(f"""
        WITH have AS (SELECT id FROM dashboards.assignments WHERE dashboard = {lit(a.name)} AND removed_at IS NULL
                      AND rule = {R}::jsonb),
             ins AS (INSERT INTO dashboards.assignments (dashboard, rule, note, created_by)
                     SELECT {lit(a.name)}, {R}::jsonb, {lit(a.note) if a.note else 'NULL'}, {lit(a.by)}
                     WHERE NOT EXISTS (SELECT 1 FROM have) RETURNING id)
        SELECT 'new:' || id FROM ins UNION ALL SELECT 'have:' || id FROM have""")
    kind, rid = out.split(":", 1)
    say(f"dashboard {a.name}: rule {rid} {'added' if kind == 'new' else 'already there'}: {describe(rule)}")
    matched = b.psql(_matching_sql(rule))
    say(f"  matches now: {matched or 'no active tenant'}")


def describe(rule: dict) -> str:
    parts = []
    if rule.get("tenants"):
        parts.append("tenant " + " or ".join(rule["tenants"]))
    if rule.get("provider"):
        parts.append(f"provider {rule['provider']}")
    for g in rule.get("grants") or []:
        parts.append(f"{g['dimension']} has {g['value']}" + (" (exactly)" if g.get("exactly") else ""))
    return " and ".join(parts)


def _matching_sql(rule: dict) -> str:
    """The active tenants a rule matches now (the widget server applies the same rule per token)."""
    lit = b.sql_literal
    where = ["t.active", "(t.starts IS NULL OR t.starts <= now())", "(t.ends IS NULL OR t.ends > now())"]
    if rule.get("tenants"):
        where.append(f"t.tenant_id IN ({', '.join(lit(x) for x in rule['tenants'])})")
    if rule.get("provider"):
        where.append(f"t.provider = {lit(rule['provider'])}")
    for g in rule.get("grants") or []:
        values = f"({lit(g['value'])})" if g.get("exactly") else f"({lit(g['value'])}, '*')"
        where.append(f"EXISTS (SELECT 1 FROM entitlements.grants g WHERE g.tenant_id = t.tenant_id AND "
                     f"g.dimension = {lit(g['dimension'])} AND g.value IN {values})")
    return f"SELECT string_agg(t.tenant_id, ', ' ORDER BY t.tenant_id) FROM entitlements.tenants t WHERE {' AND '.join(where)}"


def cmd_unassign(a: argparse.Namespace) -> None:
    lit = b.sql_literal
    out = b.psql(f"""UPDATE dashboards.assignments SET removed_at = now(), removed_by = {lit(a.by)}
                     WHERE id = {int(a.rule)} AND dashboard = {lit(a.name)} AND removed_at IS NULL RETURNING id""")
    say(f"dashboard {a.name}: rule {a.rule} " + ("removed" if out else "isn't one of its current rules"))


def cmd_archive(a: argparse.Namespace) -> None:
    out = b.psql(f"""UPDATE dashboards.dashboards SET archived_at = now() WHERE name = {b.sql_literal(a.name)}
                     AND archived_at IS NULL RETURNING name""")
    say(f"dashboard {a.name}: " + ("archived (no longer served; its versions are kept)" if out
                                   else "no such dashboard, or already archived"))


def cmd_list(_: argparse.Namespace) -> None:
    out = b.psql("""
        SELECT d.name, coalesce(p.layout->>'audience', l.layout->>'audience', '?'), coalesce(p.version::text, '-'),
               l.version || ' ' || l.status,
               coalesce((SELECT string_agg(a.id || ': ' || a.rule::text, '; ' ORDER BY a.id)
                         FROM dashboards.assignments a WHERE a.dashboard = d.name AND a.removed_at IS NULL), '')
        FROM dashboards.dashboards d
        LEFT JOIN LATERAL (SELECT * FROM dashboards.versions v WHERE v.dashboard = d.name AND v.status = 'published'
                           ORDER BY version DESC LIMIT 1) p ON true
        LEFT JOIN LATERAL (SELECT * FROM dashboards.versions v WHERE v.dashboard = d.name
                           ORDER BY version DESC LIMIT 1) l ON true
        WHERE d.archived_at IS NULL ORDER BY d.name""")
    if not out:
        say("no dashboards (publish one: playgroundctl dashboard-publish FILE.json)")
        return
    for line in out.splitlines():
        name, audience, pub, latest, rules = line.split("|", 4)
        say(f"{name:28} {audience:8} published {pub:4} latest {latest}")
        for r in filter(None, rules.split("; ")):
            rid, rule = r.split(": ", 1)
            say(f"    rule {rid}: {describe(json.loads(rule))}")


EDITORS = "dashboard-editors"


def cmd_editor(a: argparse.Namespace) -> None:
    from .cli import kc_group_id, kc_user

    user = kc_user(a.user)
    if user is None:
        raise b.CommandError(f"no Keycloak user {a.user} (playgroundctl onboard {a.user} first)")
    gid = kc_group_id(EDITORS)
    if a.remove:
        b.kcadm("delete", f"users/{user['id']}/groups/{gid}", "-r", "playground")
        say(f"{a.user}: no longer a dashboard editor (from their next sign-in)")
    else:
        b.kcadm("update", f"users/{user['id']}/groups/{gid}", "-r", "playground", "-n",
                "-s", "realm=playground", "-s", f"userId={user['id']}", "-s", f"groupId={gid}")
        say(f"{a.user}: a dashboard editor (builds and publishes in the gallery, from their next sign-in)")


def add_parsers(sub) -> None:
    sp = sub.add_parser("dashboard-editor", help="let a person build and publish dashboards (or --remove)")
    sp.add_argument("user")
    sp.add_argument("--remove", action="store_true")
    sp.set_defaults(fn=cmd_editor)
    sub.add_parser("dashboards", help="list dashboards, their versions and rules").set_defaults(fn=cmd_list)
    sp = sub.add_parser("dashboard-publish", help="publish a dashboard layout (JSON) as its next version")
    sp.add_argument("file")
    sp.add_argument("--name", help="the dashboard's name (default: the file's name without .json)")
    sp.add_argument("--note", default="", help="what changed")
    sp.add_argument("--draft", action="store_true", help="save it as a draft (not served), even with errors")
    sp.add_argument("--by", default="playgroundctl", help="who is publishing (recorded)")
    sp.set_defaults(fn=cmd_publish)
    sp = sub.add_parser("dashboard-assign", help="a rule for which tenants may open a tenant dashboard")
    sp.add_argument("name")
    sp.add_argument("--tenant", action="append", default=[], help="a tenant id; repeatable (any of them)")
    sp.add_argument("--provider", help="every tenant from this provider")
    sp.add_argument("--grant", action="append", default=[], metavar="DIM=VALUE",
                    help="tenants granted this value (or all of the dimension); repeatable (all must hold)")
    sp.add_argument("--exactly", action="store_true", help="--grant: only tenants granted the value by name")
    sp.add_argument("--note", default="")
    sp.add_argument("--by", default="playgroundctl")
    sp.set_defaults(fn=cmd_assign)
    sp = sub.add_parser("dashboard-unassign", help="remove one of a dashboard's rules")
    sp.add_argument("name")
    sp.add_argument("--rule", required=True, help="the rule's id (playgroundctl dashboards shows them)")
    sp.add_argument("--by", default="playgroundctl")
    sp.set_defaults(fn=cmd_unassign)
    sp = sub.add_parser("dashboard-archive", help="stop serving a dashboard (its versions are kept)")
    sp.add_argument("name")
    sp.set_defaults(fn=cmd_archive)
