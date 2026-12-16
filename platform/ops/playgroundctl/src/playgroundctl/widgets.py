"""Widgets: embed keys for the web apps that show them, and publishing the
example widgets to the projects repository.

    playgroundctl add-embed <name> --origin URL [--origin URL ...] (--widget NAME ... | --all-widgets)
                                   [--dashboard NAME ... | --all-dashboards]
                                   [--description TEXT] [--key KEY] [--if-missing]
                                   (--tenant [--tenants ID ...] [--secret-to NAMESPACE/SECRET] | --unscoped)
    playgroundctl embeds                      the keys, their origins and widgets
    playgroundctl remove-embed <name>
    playgroundctl sync-embeds                 restore OpenBao from the mirror (should it lose its data)
    playgroundctl publish-projects [--update] <path>...  put files of projects/ on main (--update: also replace
        the ones that differ: this repository is the source, the projects repository a copy of it)
        [--from DIR] [--update]                (a set laid out like projects/, e.g. the demo's; --update
                                               also replaces files of the set that differ on main)
    playgroundctl unpublish-projects --from DIR <path>...  remove that set's files from main

An embed key is a public identifier that goes into the consuming page
(`embed.js?key=...`). The widget server answers it only from the key's
origins and only for its widgets. Keys live in OpenBao KV
(playground/widgets/embeds/<name>, which the widget server reads) and in the
ConfigMap vetinari/widget-embeds, from which sync-embeds restores them.

Every embed says what it is: --tenant (customers' pages) or --unscoped
(internal tools only: every widget it may show answers for any id). There is no default, so tenant data is never shown unscoped by
omission.

--tenant makes it a tenant embed: every call then needs a tenant token and is
scoped to that tenant (see tenancy.py). The app's backend gets tokens with the
embed's server secret, made here: --secret-to writes it (with the key) into a
Kubernetes Secret for that backend; it is never printed. --tenants limits which
tenants the app may get tokens for (an id, or every id with a prefix: "billing:*").
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import backends as b

KV = "playground/widgets/embeds"
MIRROR = ("vetinari", "widget-embeds")
NAME = re.compile(r"^[a-z][a-z0-9-]{1,40}$")
KEY = re.compile(r"^pgw_[A-Za-z0-9]{24}$")
REPO = "/repos/playground/projects"


def say(msg: str) -> None:
    print(msg, flush=True)


def origin(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.path not in ("", "/") or parts.query:
        raise b.CommandError(f"--origin must be scheme://host[:port], like https://app.example.com (got {url!r})")
    return f"{parts.scheme}://{parts.netloc}".lower()


# --- the mirror ---------------------------------------------------------------------------

def mirror() -> dict:
    p = b.run(["kubectl", "-n", MIRROR[0], "get", "configmap", MIRROR[1], "-o", "jsonpath={.data.embeds}"],
              check=False)
    if p.returncode != 0 or not p.stdout.strip():
        return {}
    return json.loads(p.stdout)


def save_mirror(embeds: dict) -> None:
    cm = {"apiVersion": "v1", "kind": "ConfigMap",
          "metadata": {"name": MIRROR[1], "namespace": MIRROR[0],
                       "labels": {"app.kubernetes.io/managed-by": "playgroundctl"}},
          "data": {"embeds": json.dumps(embeds, indent=2, sort_keys=True)}}
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(cm))


def snippet(entry: dict) -> str:
    widget = entry["widgets"][0] if entry["widgets"] != ["*"] else "<widget-name>"
    return (f'<script type="module" src="https://widgets.{b.DOMAIN}/embed.js?key={entry["key"]}"></script>\n'
            f'<pg-widget name="{widget}" ...params as attributes...></pg-widget>')


# --- commands -------------------------------------------------------------------------------

def _k8s_secret(ref: str) -> dict:
    ns, name = ref.split("/", 1)
    p = b.run(["kubectl", "-n", ns, "get", "secret", name, "-o", "json"], check=False)
    if p.returncode != 0:
        return {}
    return {k: base64.b64decode(v).decode() for k, v in json.loads(p.stdout).get("data", {}).items()}


def _write_secret(ref: str, key: str, secret: str) -> None:
    ns, name = ref.split("/", 1)
    obj = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
           "metadata": {"name": name, "namespace": ns, "labels": {"app.kubernetes.io/managed-by": "playgroundctl"}},
           "stringData": {"embed-key": key, "embed-secret": secret}}
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(obj))


def _ensure_secret(name: str, key: str, ref: str | None, rotate: bool = False) -> None:
    """A tenant embed's server secret: kept while it exists (the app's backend is using it), made anew
    only for a new embed, when the backend's Secret (--secret-to) is gone, or with --rotate-secret."""
    from . import tenancy

    have = _k8s_secret(ref) if ref else {}
    if not rotate:
        if have.get("embed-secret") and have.get("embed-key") == key and tenancy.secret_matches(name, have["embed-secret"]):
            return
        if not ref and tenancy.load()["secrets"].get(name):
            say("  server secret: kept (the app's backend keeps using it; --rotate-secret makes a new one)")
            return
    secret = "pgs_" + b.random_key(40)
    tenancy.set_secret(name, secret)
    if ref:
        _write_secret(ref, key, secret)
        say(f"  server secret: new, written to Secret {ref} (embed-key, embed-secret)")
    else:
        say("  server secret: new; give it to the app's backend now, it isn't shown again:\n    " + secret)


def merged_entry(old: dict | None, a: argparse.Namespace, key: str, now: str) -> tuple[dict, list[str]]:
    """The embed's new entry and what changed. A new embed takes exactly what is given. An existing one
    changes only what is named: --origin/--widget add, --remove-origin/--remove-widget take away,
    --replace sets origins and widgets to exactly what is given (and may change --tenant/--unscoped)."""
    kinds = {"tenant": a.tenant, "unscoped": a.unscoped}
    if a.tenant and a.unscoped:
        raise b.CommandError("--tenant or --unscoped, not both")
    old_kind = None if old is None else ("tenant" if old.get("tenant") else "unscoped")
    kind = next((k for k, v in kinds.items() if v), old_kind)
    if kind is None:
        raise b.CommandError("say what the embed is for: --tenant (customers' pages, scoped to each tenant) or "
                             "--unscoped (internal tools: every widget answers for any id)")
    if old is not None and kind != old_kind and not a.replace:
        raise b.CommandError(f"embed {a.name} is {'an' if old_kind == 'unscoped' else 'a'} {old_kind} embed; "
                             f"making it {kind} needs --replace")
    given_origins = {origin(o) for o in a.origin}
    if old is None or a.replace:
        if a.remove_origin or a.remove_widget or a.remove_dashboard:
            raise b.CommandError("--remove-origin, --remove-widget and --remove-dashboard change an existing embed "
                                 "(without --replace)")
        if not given_origins:
            raise b.CommandError("give at least one --origin")
        if bool(a.widget) == bool(a.all_widgets):
            raise b.CommandError("give --widget NAME (one or more) or --all-widgets")
        origins, widgets = given_origins, {"*"} if a.all_widgets else set(a.widget)
        dashboards = {"*"} if a.all_dashboards else set(a.dashboard)
    else:
        origins = (set(old["origins"]) | given_origins) - {origin(o) for o in a.remove_origin}
        widgets = set(old["widgets"])
        if a.all_widgets:
            widgets = {"*"}
        elif "*" in widgets and a.remove_widget:
            raise b.CommandError(f"embed {a.name} shows every widget; to narrow it: --replace with --widget NAME ...")
        elif "*" not in widgets:
            widgets = (widgets | set(a.widget)) - set(a.remove_widget)
        dashboards = set(old.get("dashboards") or ())
        if a.all_dashboards:
            dashboards = {"*"}
        elif "*" in dashboards and a.remove_dashboard:
            raise b.CommandError(f"embed {a.name} shows every dashboard; to narrow it: --replace with --dashboard NAME ...")
        elif "*" not in dashboards:
            dashboards = (dashboards | set(a.dashboard)) - set(a.remove_dashboard)
        if not origins:
            raise b.CommandError("that leaves no origins; remove-embed revokes the key")
        if not widgets:
            raise b.CommandError("that leaves no widgets; remove-embed revokes the key")
    entry = {"key": key, "origins": sorted(origins), "widgets": sorted(widgets), "dashboards": sorted(dashboards),
             "description": a.description or (old or {}).get("description", ""),
             "created": (old or {}).get("created") or now}
    if kind == "tenant":
        entry.update({"tenant": True, "tenants": sorted(set(a.tenants)) or (old or {}).get("tenants") or ["*"]})
    else:
        entry["unscoped"] = True
    changes = []
    if old is not None:
        for field in ("origins", "widgets", "dashboards", "tenants"):
            before, after = set(old.get(field) or ()), set(entry.get(field) or ())
            changes += [f"+ {field[:-1]} {x}" for x in sorted(after - before)]
            changes += [f"- {field[:-1]} {x}" for x in sorted(before - after)]
        if kind != old_kind:
            changes.append(f"  {old_kind} embed -> {kind} embed")
    return entry, changes


def cmd_add_embed(a: argparse.Namespace) -> None:
    if not NAME.match(a.name):
        raise b.CommandError("embed names: lowercase letters, digits and dashes, starting with a letter")
    reg = mirror()
    old = reg.get(a.name)
    if a.secret_to and "/" not in a.secret_to:
        raise b.CommandError("--secret-to takes NAMESPACE/SECRET")
    if (a.secret_to or a.rotate_secret) and not (a.tenant or (old or {}).get("tenant")):
        raise b.CommandError("--secret-to and --rotate-secret go with tenant embeds (--tenant)")
    if a.if_missing and old and b.kv_get(f"{KV}/{a.name}"):
        say(f"embed {a.name}: present (key {old['key'][:8]}…, {', '.join(old['origins'])})")
        if a.tenant:
            _ensure_secret(a.name, old["key"], a.secret_to)
        return
    key = a.key or (old or {}).get("key") or "pgw_" + b.random_key(24)
    if not KEY.match(key):
        raise b.CommandError("--key must be pgw_ followed by 24 letters or digits")
    entry, changes = merged_entry(old, a, key, time.strftime("%Y-%m-%d %H:%M"))
    b.kv_put(f"{KV}/{a.name}", entry)
    reg[a.name] = entry
    save_mirror(reg)
    say(f"embed {a.name}: {'updated' if old else 'saved'} (origins {', '.join(entry['origins'])}; "
        f"widgets {', '.join(entry['widgets'])}; dashboards {', '.join(entry['dashboards']) or 'none'}"
        + (f"; tenant embed for {', '.join(entry['tenants'])}" if entry.get("tenant") else "") + ")")
    for c in changes:
        say("  " + c)
    if old and not changes:
        say("  no change")
    if entry.get("tenant"):
        _ensure_secret(a.name, key, a.secret_to, rotate=a.rotate_secret)
    say("  in the page:\n    " + snippet(entry).replace("\n", "\n    "))


def cmd_remove_embed(a: argparse.Namespace) -> None:
    from . import tenancy

    reg = mirror()
    if reg.get(a.name, {}).get("tenant"):
        tenancy.set_secret(a.name, None)
    if b.kv_get(f"{KV}/{a.name}") is not None:
        b.kv_delete(f"{KV}/{a.name}")
        say(f"kv/{KV}/{a.name}: deleted (the widget server stops accepting it within 15 s)")
    if reg.pop(a.name, None) is not None:
        save_mirror(reg)
        say(f"embed {a.name}: removed from the mirror")


def cmd_embeds(_: argparse.Namespace) -> None:
    reg = mirror()
    if not reg:
        say("no embed keys (add one: playgroundctl add-embed <name> --origin URL --all-widgets --tenant|--unscoped)")
    for name, e in sorted(reg.items()):
        missing = "" if b.kv_get(f"{KV}/{name}") else "   (missing in OpenBao: run sync-embeds)"
        tenant = (f"  tenant embed ({', '.join(e.get('tenants') or ['*'])})" if e.get("tenant")
                  else "  UNSCOPED (internal: any id)")
        say(f"{name}: {e['key']}  origins {', '.join(e['origins'])}  widgets {', '.join(e['widgets'])}{tenant}{missing}")


def cmd_sync_embeds(_: argparse.Namespace) -> None:
    reg = mirror()
    for name, e in sorted(reg.items()):
        if b.kv_get(f"{KV}/{name}") != e:
            b.kv_put(f"{KV}/{name}", e)
            say(f"embed {name}: restored to OpenBao")
    say(f"embed keys: {len(reg)} in the mirror, OpenBao in sync")


# --- publish files of projects/ to main --------------------------------------------------------

_BOT_CURL = r'''IFS= read -r T
body=$(cat)
if [ -n "$body" ]; then
  printf '%s' "$body" | curl -sS -H "Authorization: token $T" -X "$1" -H 'Content-Type: application/json' \
    --data-binary @- -w '\n%{http_code}' "http://localhost:3000/api/v1$2"
else
  curl -sS -H "Authorization: token $T" -X "$1" -w '\n%{http_code}' "http://localhost:3000/api/v1$2"
fi'''


def bot_api(token: str, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
    stdin = token + "\n" + (json.dumps(body) if body is not None else "")
    proc = b.run([*b.GITEA, "sh", "-c", _BOT_CURL, "sh", method, path], stdin=stdin)
    text, _, code = proc.stdout.rpartition("\n")
    try:
        return int(code or 0), json.loads(text) if text.strip() else None
    except ValueError:
        return int(code or 0), None


SKIP = {"__pycache__", ".venv", ".pytest_cache", ".ipynb_checkpoints", ".git"}


def tracked_files(paths: list[str]) -> list[Path]:
    """The files git would track under projects/<path> (as on disk), as paths
    starting with projects/. In the ops image (PLAYGROUND_SEED_ROOT, no git
    checkout), every file of its seed copy instead (taken from git's files at build)."""
    seed_root = os.environ.get("PLAYGROUND_SEED_ROOT")
    if seed_root:
        os.chdir(seed_root)
        return files_under(Path("projects"), paths, relative=False)
    out = b.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
                 *[f"projects/{p}" for p in paths]]).stdout
    return [Path(f) for f in out.split("\0") if f and Path(f).is_file()]


def files_under(root: Path, paths: list[str], relative: bool = True) -> list[Path]:
    """Every file under root/<path> (a file or a folder), skipping caches."""
    out = []
    for p in paths:
        top = root / p
        found = [top] if top.is_file() else sorted(top.rglob("*"))
        out += [f for f in found if f.is_file() and not (SKIP & set(f.parts)) and f.suffix != ".pyc"]
    return out


def project_files(a: argparse.Namespace) -> list[tuple[str, Path]]:
    """(path in the repository, file here) for the paths asked for: from projects/ (the team's seed), or
    with --from from a folder laid out the same way."""
    if getattr(a, "src", None):
        root = Path(a.src)
        if not root.is_dir():
            raise b.CommandError(f"--from {root}: no such folder")
        return [(f.relative_to(root).as_posix(), f) for f in files_under(root, a.paths)]
    return [(f.relative_to("projects").as_posix(), f) for f in tracked_files(a.paths)]


def _bot_token() -> str:
    creds = b.kv_get("playground/services/git")
    if not creds or not b.gitea_deployed():
        raise b.CommandError("Gitea or the bot's token isn't ready yet")
    token = creds["token"]
    status, _ = bot_api(token, "GET", f"{REPO}/branches/main")
    if status != 200:
        raise b.CommandError("playground/projects has no main yet (gitea-seed runs first)")
    return token


def _on_main(token: str, rel: str) -> dict | None:
    """The file on main (its contents entry: sha and base64 content), or None."""
    status, body = bot_api(token, "GET", f"{REPO}/contents/{rel}?ref=main")
    return body if status == 200 and isinstance(body, dict) else None


def _commit(token: str, ops: list[dict], message: str) -> tuple[int, object]:
    return bot_api(token, "POST", f"{REPO}/contents",
                   {"files": ops, "branch": "main", "message": message,
                    "author": {"name": "playground-bot", "email": f"bot@{b.DOMAIN}"}})


def _summary(verb: str, rels: list[str]) -> str:
    return f"{verb} " + ", ".join(rels[:4]) + (f" and {len(rels) - 4} more" if len(rels) > 4 else "")


def cmd_publish_projects(a: argparse.Namespace) -> None:
    # Called from other commands too (bootstrap-ci) with only paths: the options default off.
    a.src, a.update = getattr(a, "src", None), getattr(a, "update", False)
    files = project_files(a)
    where = a.src or "projects"
    if not files:
        say(f"nothing under {where}/{f', {where}/'.join(a.paths)}")
        return
    token = _bot_token()

    def changes():
        ops = []
        for rel, f in files:
            have = _on_main(token, rel)
            data = f.read_bytes()
            if have is None:
                ops.append({"operation": "create", "path": rel, "content": base64.b64encode(data).decode()})
            elif a.update and base64.b64decode(have.get("content") or "") != data:
                ops.append({"operation": "update", "path": rel, "sha": have["sha"],
                            "content": base64.b64encode(data).decode()})
        return ops

    # Someone else (another run, a person's merge) may change the same files
    # between our check and our commit: Gitea then refuses the whole commit
    # (422 "already exists", 409/422 for a stale sha), so look again and commit only what's still needed.
    for attempt in range(3):
        ops = changes()
        if not ops:
            say(f"projects: all {len(files)} file(s) already on main")
            return
        added = [o["path"] for o in ops if o["operation"] == "create"]
        updated = [o["path"] for o in ops if o["operation"] == "update"]
        message = "; ".join(m for m in (_summary("Add", added) if added else "",
                                        _summary("Update", updated) if updated else "") if m)
        status, body = _commit(token, ops, message)
        if status == 201:
            break
        if status not in (409, 422) or attempt == 2:
            raise b.CommandError(f"commit to main: HTTP {status} {str(body)[:300]}")
    say(f"projects: {message} on main ({body['commit']['sha'][:8]})")


def remove_from_main(rels: list[str]) -> list[str]:
    """Delete these paths from main (those that are there; nothing else). Returns the ones removed."""
    token = _bot_token()
    for attempt in range(3):
        ops = [{"operation": "delete", "path": rel, "sha": have["sha"]} for rel in rels if (have := _on_main(token, rel))]
        if not ops:
            return []
        status, body = _commit(token, ops, _summary("Remove", [o["path"] for o in ops]))
        if status == 201:
            say(f"projects: removed {len(ops)} file(s) from main ({body['commit']['sha'][:8]}): "
                + ", ".join(o["path"] for o in ops))
            return [o["path"] for o in ops]
        if status not in (409, 422) or attempt == 2:
            raise b.CommandError(f"commit to main: HTTP {status} {str(body)[:300]}")
    return []


def cmd_unpublish_projects(a: argparse.Namespace) -> None:
    """Remove a set's files (--from DIR) from main: only the paths the set has, never anything else."""
    files = project_files(a)
    if not files:
        say(f"nothing under {a.src}/{f', {a.src}/'.join(a.paths)}")
        return
    if not remove_from_main([rel for rel, _ in files]):
        say(f"projects: none of the {len(files)} file(s) is on main")

def add_parsers(sub) -> None:
    sp = sub.add_parser("add-embed", help="let a web app (its origins) show widgets: an embed key; run again to "
                        "change it (--origin/--widget add, --remove-origin/--remove-widget remove, --replace sets)")
    sp.add_argument("name")
    sp.add_argument("--origin", action="append", default=[], help="scheme://host[:port] of the page; repeatable")
    sp.add_argument("--widget", action="append", default=[], help="a widget it may show; repeatable")
    sp.add_argument("--remove-origin", action="append", default=[], help="an existing embed: stop allowing this origin")
    sp.add_argument("--remove-widget", action="append", default=[], help="an existing embed: stop allowing this widget")
    sp.add_argument("--replace", action="store_true",
                    help="an existing embed: set origins and widgets to exactly what is given (and allow "
                         "switching --tenant/--unscoped)")
    sp.add_argument("--rotate-secret", action="store_true",
                    help="a tenant embed: make a new server secret (the app's backend must get it)")
    sp.add_argument("--all-widgets", action="store_true", help="every widget, including future ones")
    sp.add_argument("--dashboard", action="append", default=[],
                    help="a dashboard it may show (tenant embeds: tenant dashboards only); repeatable")
    sp.add_argument("--remove-dashboard", action="append", default=[], help="an existing embed: stop showing it")
    sp.add_argument("--all-dashboards", action="store_true", help="every dashboard of its kind, including future ones")
    sp.add_argument("--description", default="")
    sp.add_argument("--key", help="DEMO-ONLY: a fixed key (pgw_ + 24 letters/digits) instead of a generated one")
    sp.add_argument("--if-missing", action="store_true", help="do nothing if the embed already exists")
    sp.add_argument("--tenant", action="store_true", help="every call needs a tenant token and is scoped to it")
    sp.add_argument("--tenants", action="append", default=[],
                    help="tenants the app may get tokens for (id, or provider:*); repeatable; default all; "
                         "on an existing embed, replaces its list")
    sp.add_argument("--secret-to", help="NAMESPACE/SECRET: write the key and server secret there for the backend")
    sp.add_argument("--unscoped", action="store_true",
                    help="an internal tool's embed: widgets answer for any id (no tenant); never for customers' pages")
    sp.set_defaults(fn=cmd_add_embed)
    sp = sub.add_parser("remove-embed", help="revoke an embed key")
    sp.add_argument("name")
    sp.set_defaults(fn=cmd_remove_embed)
    sub.add_parser("embeds", help="list embed keys").set_defaults(fn=cmd_embeds)
    sub.add_parser("sync-embeds", help="restore embed keys to OpenBao from the mirror").set_defaults(fn=cmd_sync_embeds)
    sp = sub.add_parser("publish-projects", help="add files of projects/<path> that main doesn't have yet "
                        "(--update: and replace the ones that differ)")
    sp.add_argument("paths", nargs="+")
    sp.add_argument("--from", dest="src", metavar="DIR",
                    help="a set laid out like projects/ (e.g. the demo's), instead of projects/")
    sp.add_argument("--update", action="store_true",
                    help="also replace the files that differ on main (this repository is the source of truth)")
    sp.set_defaults(fn=cmd_publish_projects)
    sp = sub.add_parser("unpublish-projects", help="remove a set's files (--from DIR) from main")
    sp.add_argument("paths", nargs="+")
    sp.add_argument("--from", dest="src", metavar="DIR", required=True)
    sp.set_defaults(fn=cmd_unpublish_projects)

