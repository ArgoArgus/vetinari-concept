"""playgroundctl: onboard, offboard and inspect Vetinari users (the code's names are still playground's).

    playgroundctl onboard <user>    idempotent
    playgroundctl offboard <user>   removes everything onboard created
    playgroundctl status [<user>]
    playgroundctl bootstrap         platform identities and buckets (run by Tilt)
    playgroundctl bootstrap-git     Gitea: admin, Keycloak sign-in, bot, org, repo (run by Tilt)
    playgroundctl add-source|add-store|sources|remove-source|remove-store|sync-outside
                                    outside databases and buckets (see outside.py)
    playgroundctl add-embed|embeds|remove-embed|sync-embeds|publish-projects
                                    widget embed keys and example widgets (see widgets.py)
    playgroundctl add-tiles|tiles|remove-tiles|sync-tiles
                                    vector tile servers for maps (see tiles.py)
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
import time

from . import backends as b
from . import (
    dashboards,
    demo,
    files,
    outside,
    projects,
    tenancy,
    tenant_storage,
    tiles,
    widgets,
)

DEMO_PASSWORD = "demo"  # DEMO-ONLY: every onboarded demo user gets this password.
STATIC_ROTATION = "2160h"  # 90 days
SHARED_BUCKETS = ("team", "curated", "mlflow-artifacts", "tenants")

# Names that would collide with platform roles, schemas or KV paths.
ORG_TITLE = "Vetinari"   # the Gitea organisation playground/ as people see it

RESERVED = {
    "admin", "apps", "apps_reader", "curated", "dagster", "demo", "mlflow", "openbao_admin",
    "pipelines", "postgres", "public", "sandbox_owner", "services", "streaming_replica",
    "team", "team_reader", "team_writer", "widgets", "widgets_reader", "curated_reader",
}
USERNAME = re.compile(r"^[a-z][a-z0-9]{1,30}$")

# Service identities: name -> (KV path, bucket grants).
SERVICES = {
    "pipelines": {"curated": ("Read", "Write", "List"), "team": ("Read", "List")},
    "apps": {"curated": ("Read", "List"), "team": ("Read", "List")},
    "widgets": {"curated": ("Read", "List")},
    "mlflow": {"mlflow-artifacts": ("Read", "Write", "List")},
}
SERVICE_DB_ROLES = ("pipelines", "apps_reader", "widgets_reader", "dashboards_writer", "dagster")
# Services that take their S3 keys as environment variables (from an ExternalSecret), so a running pod keeps
# old keys after OpenBao issues new ones: name -> (namespace, ExternalSecret = Secret, Deployment).
# (Everything else reads its keys from OpenBao when it needs them.)
ENV_KEY_CONSUMERS = {"mlflow": ("vetinari", "mlflow-s3", "mlflow")}


def say(msg: str) -> None:
    print(msg, flush=True)


def user_grants(user: str) -> dict[str, tuple[str, ...]]:
    return {
        f"user-{user}": ("Read", "Write", "List"),
        "team": ("Read", "Write", "List"),
        "curated": ("Read", "List"),
        # every tenant's files, to upload them (docs/tenant-storage-plan.md); tenants' own logins read only theirs
        "tenants": ("Read", "Write", "List"),
    }


def s3_keys(kv_path: str) -> dict:
    """The keys stored at kv_path, generated and stored if missing."""
    keys = b.kv_get(kv_path)
    if not keys:
        keys = {"access_key_id": b.random_key(20, "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"),
                "secret_access_key": b.random_key(40)}
        b.kv_put(kv_path, keys)
    return keys


def static_role(name: str) -> None:
    b.bao_write(f"db-sandbox/static-roles/{name}",
                {"db_name": "sandbox", "username": name, "rotation_period": STATIC_ROTATION})


# --- bootstrap -----------------------------------------------------------------

def wait_for_synced_admin(access_key: str, timeout: int = 180) -> dict:
    """The admin identity comes from OpenBao KV through External Secrets: wait
    until the synced Secret carries the current KV value, then use that."""
    b.run(["kubectl", "-n", "vetinari", "annotate", "externalsecret", "seaweedfs-admin",
           f"force-sync={int(time.time())}", "--overwrite"])
    deadline = time.time() + timeout
    while time.time() < deadline:
        proc = b.run(["kubectl", "-n", "vetinari", "get", "secret", "seaweedfs-admin", "-o", "json"], check=False)
        if proc.returncode == 0:
            data = {k: base64.b64decode(v).decode() for k, v in json.loads(proc.stdout)["data"].items()}
            if data.get("access_key_id") == access_key:
                return data
        time.sleep(3)
    raise b.CommandError("seaweedfs-admin Secret did not sync from OpenBao in time")


def cmd_bootstrap(_: argparse.Namespace) -> None:
    admin = s3_keys("playground/services/s3/admin")
    synced = wait_for_synced_admin(admin["access_key_id"])
    r = b.ensure_s3_identity(b.S3Identity("admin", synced["access_key_id"], synced["secret_access_key"],
                                          {"*": ("Admin",)}))
    say(f"s3 identity admin: {r}")
    for bucket in SHARED_BUCKETS:
        say(f"bucket {bucket}: {'created' if b.ensure_bucket(bucket) else 'present'}")
    for name, grants in SERVICES.items():
        keys = s3_keys(f"playground/services/s3/{name}")
        r = b.ensure_s3_identity(b.S3Identity(name, keys["access_key_id"], keys["secret_access_key"], grants))
        say(f"s3 identity {name}: {r}")
    for role in SERVICE_DB_ROLES:
        static_role(role)
        say(f"static role db-sandbox/{role}: ok")
    for name, (ns, secret, deploy) in ENV_KEY_CONSUMERS.items():
        say(f"{deploy} keys: {refresh_env_keys(ns, secret, deploy, s3_keys(f'playground/services/s3/{name}'))}")


def refresh_env_keys(ns: str, secret: str, deploy: str, keys: dict, timeout: int = 120) -> str:
    """Restart `deploy` if the access key its pod runs with isn't the current one (after its Secret has synced
    from OpenBao). Compares the values without printing them."""
    if b.run(["kubectl", "-n", ns, "get", "deploy", deploy], check=False).returncode != 0:
        return "not deployed"
    b.run(["kubectl", "-n", ns, "annotate", "externalsecret", secret, f"force-sync={int(time.time())}", "--overwrite"],
          check=False)
    deadline = time.time() + timeout
    while time.time() < deadline:
        p = b.run(["kubectl", "-n", ns, "get", "secret", secret, "-o", "jsonpath={.data.access_key_id}"], check=False)
        if p.returncode == 0 and base64.b64decode(p.stdout or "").decode() == keys["access_key_id"]:
            break
        time.sleep(3)
    else:
        return f"Secret {secret} didn't sync from OpenBao in time (left as it is)"
    running = b.run(["kubectl", "-n", ns, "exec", f"deploy/{deploy}", "--", "printenv", "AWS_ACCESS_KEY_ID"],
                    check=False)
    if running.returncode == 0 and running.stdout.strip() == keys["access_key_id"]:
        return "current"
    b.run(["kubectl", "-n", ns, "rollout", "restart", f"deploy/{deploy}"])
    b.run(["kubectl", "-n", ns, "rollout", "status", f"deploy/{deploy}", "--timeout=300s"])
    return "were out of date: restarted"


# --- Gitea: the projects repository ------------------------------------------------

ORG, REPO = "playground", "projects"
BOT = "playground-bot"           # the platform's automation: seeds the repo, runs checks
TEAM = "data-scientists"         # everyone onboarded: write, through pull requests
KEYCLOAK = f"https://auth.{b.DOMAIN}/realms/playground/.well-known/openid-configuration"
REPO_UNITS = ["repo.code", "repo.pulls", "repo.issues", "repo.releases", "repo.wiki", "repo.actions"]
# main takes changes only through a pull request; only the bot may push to it
# directly. For the demo, no approval is required: whoever opens a pull
# request can merge it (production would require a review: set
# required_approvals to 1 and block_admin_merge_override to True).
PROTECTION = {
    "enable_push": True, "enable_push_whitelist": True, "push_whitelist_usernames": [BOT],
    "required_approvals": 0, "enable_approvals_whitelist": False, "dismiss_stale_approvals": False,
    "block_on_rejected_reviews": True, "block_admin_merge_override": False,
}


def gitea_password() -> str:
    data = b.kv_get("playground/services/gitea")
    if not data:
        raise b.CommandError("kv/playground/services/gitea missing (vetinari-workspace's gitea-secrets step)")
    return data["admin_password"]


def gitea_ready() -> bool:
    """Whether bootstrap-git has run: Gitea is up, its local admin can sign in
    and the org exists. A Ready pod isn't enough; on a fresh cluster Gitea can
    be up before Tilt's gitea-config creates the admin."""
    if not b.gitea_deployed():
        return False
    data = b.kv_get("playground/services/gitea")
    if not data:
        return False
    return b.gitea_api("GET", f"/orgs/{ORG}", password=data["admin_password"], ok=())[0] == 200


def gitea_user(user: str, pw: str) -> bool:
    return b.gitea_api("GET", f"/users/{user}", password=pw, ok=(200, 404))[0] == 200


def ensure_gitea_user(user: str, email: str, pw: str) -> str:
    if gitea_user(user, pw):
        return "present"
    # A random password nobody knows: people sign in through Keycloak, which
    # Gitea links to this account by user name.
    b.gitea_api("POST", "/admin/users", {"username": user, "email": email, "login_name": user, "source_id": 0,
                                         "password": b.random_key(32) + "Aa1", "must_change_password": False,
                                         "visibility": "private"}, password=pw)
    return "created"


def ensure_token(kv_path: str, user: str, scopes: str) -> str:
    """A token for `user` stored at kv_path, re-issued if missing or dead."""
    current = b.kv_get(kv_path)
    if current and b.gitea_token_works(current["token"], user):
        return "present"
    token = b.gitea_token(user, f"{kv_path.rsplit('/', 1)[-1]}-{int(time.time())}", scopes)
    b.kv_put(kv_path, {"username": user, "token": token})
    return "issued"


def team_id(name: str, pw: str) -> int:
    _, teams = b.gitea_api("GET", f"/orgs/{ORG}/teams", password=pw)
    for t in teams:
        if t["name"] == name:
            return t["id"]
    raise b.CommandError(f"Gitea team {ORG}/{name} not found (run bootstrap-git)")


def cmd_bootstrap_git(_: argparse.Namespace) -> None:
    pw = gitea_password()
    # The local admin, used only by this tool (password from KV, via stdin).
    admins = b.gitea_cli("admin", "user", "list", "--admin").stdout.split()
    verb = "change-password" if b.GITEA_ADMIN in admins else "create"
    extra = "" if verb == "change-password" else f"--admin --email admin@{b.DOMAIN}"
    b.run([*b.GITEA, "sh", "-c", f'IFS= read -r P; gitea admin user {verb} --username {b.GITEA_ADMIN} '
           f'{extra} --password "$P" --must-change-password=false >/dev/null'], stdin=pw + "\n")
    say(f"gitea admin {b.GITEA_ADMIN}: {'present' if verb == 'change-password' else 'created'}")

    # Sign-in through Keycloak; playground-admins become Gitea admins.
    client = b.kv_get("playground/clients/gitea")
    if not client:
        raise b.CommandError("kv/playground/clients/gitea missing (run keycloak-config)")
    sources = b.gitea_cli("admin", "auth", "list").stdout.splitlines()
    existing = next((line.split()[0] for line in sources[1:] if line.split()[1:2] == ["keycloak"]), None)
    args = ["--name", "keycloak", "--provider", "openidConnect", "--key", "gitea",
            "--auto-discover-url", KEYCLOAK, "--scopes", "openid", "--scopes", "profile", "--scopes", "email",
            "--group-claim-name", "groups", "--admin-group", "playground-admins", "--skip-local-2fa"]
    cmd = ["update-oauth", "--id", existing] if existing else ["add-oauth"]
    b.run([*b.GITEA, "sh", "-c", 'IFS= read -r S; exec gitea admin auth "$@" --secret "$S"', "sh", *cmd, *args],
          stdin=client["client_secret"] + "\n")
    say(f"gitea sign-in through Keycloak: {'updated' if existing else 'created'}")

    say(f"gitea user {BOT}: {ensure_gitea_user(BOT, f'bot@{b.DOMAIN}', pw)}")
    say(f"kv/playground/services/git ({BOT}, write): "
        f"{ensure_token('playground/services/git', BOT, 'write:repository,read:user')}")
    say(f"kv/playground/services/git-sync ({BOT}, read-only): "
        f"{ensure_token('playground/services/git-sync', BOT, 'read:repository')}")

    if b.gitea_api("GET", f"/orgs/{ORG}", password=pw, ok=(200, 404))[0] == 404:
        b.gitea_api("POST", "/orgs", {"username": ORG, "full_name": ORG_TITLE, "visibility": "private"},
                    password=pw)
        say(f"gitea org {ORG}: created")
    else:   # the name people see, kept current on an existing org
        b.gitea_api("PATCH", f"/orgs/{ORG}", {"full_name": ORG_TITLE}, password=pw)
    _, teams = b.gitea_api("GET", f"/orgs/{ORG}/teams", password=pw)
    for name, desc in ((TEAM, "Everyone onboarded: changes through pull requests"),
                       ("automation", "The platform's bot")):
        if name not in {t["name"] for t in teams}:
            b.gitea_api("POST", f"/orgs/{ORG}/teams", {"name": name, "description": desc, "permission": "write",
                                                        "units": REPO_UNITS, "includes_all_repositories": True},
                        password=pw)
            say(f"gitea team {ORG}/{name}: created")
    b.gitea_api("PUT", f"/teams/{team_id('automation', pw)}/members/{BOT}", password=pw)

    if b.gitea_api("GET", f"/repos/{ORG}/{REPO}", password=pw, ok=(200, 404))[0] == 404:
        b.gitea_api("POST", f"/orgs/{ORG}/repos", {"name": REPO, "private": True, "default_branch": "main",
                                                    "description": "Pipelines and apps (data-playground-projects)"},
                    password=pw)
        say(f"gitea repo {ORG}/{REPO}: created (empty; the gitea-seed step fills it)")
    _, rules = b.gitea_api("GET", f"/repos/{ORG}/{REPO}/branch_protections", password=pw)
    if any(r["rule_name"] == "main" for r in rules):
        b.gitea_api("PATCH", f"/repos/{ORG}/{REPO}/branch_protections/main", PROTECTION, password=pw)
    else:
        b.gitea_api("POST", f"/repos/{ORG}/{REPO}/branch_protections", {"rule_name": "main", **PROTECTION},
                    password=pw)
    say("gitea branch protection on main: changes through pull requests (no approval needed); "
        "only the bot pushes directly")


def onboard_git(user: str) -> None:
    pw = gitea_password()
    say(f"gitea user {user}: {ensure_gitea_user(user, f'{user}@{b.DOMAIN}', pw)}")
    b.gitea_api("PUT", f"/teams/{team_id(TEAM, pw)}/members/{user}", password=pw)
    admin = any(g["name"] == "playground-admins"
                for g in b.kc_json("get", f"users/{kc_user(user)['id']}/groups", "-r", "playground"))
    if admin:
        b.gitea_api("PUT", f"/teams/{team_id('Owners', pw)}/members/{user}", password=pw)
    say(f"gitea {ORG} membership: {TEAM}{' and Owners' if admin else ''}")
    r = ensure_token(f"playground/git/{user}", user, "write:repository,read:user")
    say(f"git token for {user}: {r} (kv/playground/git/{user})")


# --- onboard ---------------------------------------------------------------------

def kc_user(user: str) -> dict | None:
    found = b.kc_json("get", "users", "-r", "playground", "-q", f"username={user}", "-q", "exact=true")
    return found[0] if found else None


def kc_group_id(name: str) -> str:
    groups = b.kc_json("get", "groups", "-r", "playground", "-q", f"search={name}", "-q", "exact=true")
    for g in groups or []:
        if g["name"] == name:
            return g["id"]
    raise b.CommandError(f"Keycloak group {name} not found")


def onboard_keycloak(user: str) -> str:
    existing = kc_user(user)
    created = existing is None
    if created:
        b.kcadm("create", "users", "-r", "playground", "-s", f"username={user}", "-s", "enabled=true",
                "-s", f"email={user}@{b.DOMAIN}", "-s", "emailVerified=true",
                "-s", f"firstName={user.capitalize()}", "-s", "lastName=Demo")
        b.kcadm("set-password", "-r", "playground", "--username", user, "--new-password", DEMO_PASSWORD)
        existing = kc_user(user)
    gid = kc_group_id("playground-users")
    b.kcadm("update", f"users/{existing['id']}/groups/{gid}", "-r", "playground", "-n",
            "-s", "realm=playground", "-s", f"userId={existing['id']}", "-s", f"groupId={gid}")
    # The realm's default roles include offline_access, which JupyterHub asks
    # for so its Keycloak refresh token outlives the browser session (and an
    # MCP token keeps working for its 7 days). Users from the realm import
    # don't get the default roles; adding them again is a no-op.
    b.kcadm("add-roles", "-r", "playground", "--uid", existing["id"], "--rolename", "default-roles-playground")
    return "created" if created else "present"


def onboard_sql(user: str) -> None:
    # The name is validated against USERNAME, so it is a plain identifier.
    b.psql(f"""
SELECT 'CREATE ROLE {user} LOGIN CONNECTION LIMIT 10'
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{user}') \\gexec
ALTER ROLE {user} LOGIN CONNECTION LIMIT 10;
CREATE SCHEMA IF NOT EXISTS {user} AUTHORIZATION {user};
GRANT team_writer TO {user};
GRANT {user} TO openbao_admin WITH ADMIN OPTION, INHERIT FALSE, SET FALSE;
ALTER ROLE {user} SET search_path = {user}, team, curated, public;
""")


def cmd_onboard(args: argparse.Namespace) -> None:
    user = validate(args.user)
    say(f"keycloak user {user}: {onboard_keycloak(user)} (in playground-users)")
    onboard_sql(user)
    say(f"sandbox role and schema {user}: ok (CONNECTION LIMIT 10, member of team_writer)")
    static_role(user)
    say(f"static role db-sandbox/{user}: ok (rotation {STATIC_ROTATION})")
    say(f"bucket user-{user}: {'created' if b.ensure_bucket(f'user-{user}') else 'present'}")
    keys = s3_keys(f"playground/s3/{user}")
    r = b.ensure_s3_identity(b.S3Identity(user, keys["access_key_id"], keys["secret_access_key"],
                                          user_grants(user)))
    say(f"s3 identity {user}: {r} (keys in kv/playground/s3/{user})")
    if gitea_ready():
        onboard_git(user)
    else:
        say("gitea: not set up yet (Tilt's gitea-config onboards the git side)")
    say(f"files page: {files.sync()}")


# --- offboard ------------------------------------------------------------------

def openbao_entities(user: str) -> set[str]:
    ids = set()
    for mount in ("oidc-playground", "jwt-playground"):
        acc = b.auth_accessor(mount)
        if not acc:
            continue
        proc = b.bao("write", "-format=json", "identity/lookup/entity", "-",
                     stdin=json.dumps({"alias_name": user, "alias_mount_accessor": acc}), check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            ids.add(json.loads(proc.stdout)["data"]["id"])
    return ids


def cmd_offboard(args: argparse.Namespace) -> None:
    user = validate(args.user)
    if gitea_ready():
        pw = gitea_password()
        if gitea_user(user, pw):
            b.gitea_api("DELETE", f"/admin/users/{user}?purge=true", password=pw)
            say(f"gitea user {user}: deleted")
    if b.kv_get(f"playground/git/{user}") is not None:
        b.kv_delete(f"playground/git/{user}")
        say(f"kv/playground/git/{user}: deleted")
    say(f"s3 identity {user}: {'deleted' if b.delete_s3_identity(user) else 'absent'}")
    say(f"bucket user-{user}: {'deleted' if b.delete_bucket(f'user-{user}') else 'absent'}")
    if b.kv_get(f"playground/s3/{user}") is not None:
        b.kv_delete(f"playground/s3/{user}")
        say(f"kv/playground/s3/{user}: deleted")
    if b.bao_read(f"db-sandbox/static-roles/{user}") is not None:
        b.bao_delete(f"db-sandbox/static-roles/{user}")
        say(f"static role db-sandbox/{user}: deleted")
    for eid in openbao_entities(user):
        b.bao_delete(f"identity/entity/id/{eid}")
        say(f"openbao entity {eid}: deleted")
    if b.psql(f"SELECT 1 FROM pg_roles WHERE rolname = '{user}'") == "1":
        # Tables a person made in `team` belong to team_writer (they SET ROLE
        # first); anything else they own goes with them.
        b.psql(f"DROP SCHEMA IF EXISTS {user} CASCADE; REASSIGN OWNED BY {user} TO team_writer; "
               f"DROP OWNED BY {user};")
        b.psql(f"DROP OWNED BY {user};", database="dagster")
        b.psql(f"DROP ROLE {user};")
        say(f"sandbox role and schema {user}: dropped")
    existing = kc_user(user)
    if existing:
        b.kcadm("delete", f"users/{existing['id']}", "-r", "playground")
        say(f"keycloak user {user}: deleted")
    say(f"files page: {files.sync()}")
    say(f"{user} offboarded")


# --- status ---------------------------------------------------------------------

def user_status(user: str) -> dict[str, bool]:
    return {
        "keycloak": kc_user(user) is not None,
        "sandbox role": b.psql(f"SELECT 1 FROM pg_roles WHERE rolname = '{user}'") == "1",
        "sandbox schema": b.psql(f"SELECT 1 FROM pg_namespace WHERE nspname = '{user}'") == "1",
        "static role": b.bao_read(f"db-sandbox/static-roles/{user}") is not None,
        "bucket": f"user-{user}" in b.buckets(),
        "s3 identity": user in b.s3_identities(),
        "s3 keys in kv": b.kv_get(f"playground/s3/{user}") is not None,
        **({"git account": gitea_user(user, gitea_password()),
            "git token in kv": b.kv_get(f"playground/git/{user}") is not None} if gitea_ready() else {}),
    }


def cmd_status(args: argparse.Namespace) -> None:
    if args.user:
        users = [validate(args.user)]
    else:
        users = sorted(u["username"] for u in b.kc_json("get", "users", "-r", "playground", "--fields", "username"))
    for user in users:
        st = user_status(user)
        mark = "complete" if all(st.values()) else ("absent" if not any(st.values()) else "partial")
        say(f"{user}: {mark}  " + "  ".join(f"{k}={'yes' if v else 'no'}" for k, v in st.items()))


# --- main ---------------------------------------------------------------------------

def validate(user: str) -> str:
    if not USERNAME.match(user) or user in RESERVED:
        raise SystemExit(f"invalid user name {user!r}: lowercase letters and digits, "
                         f"2-31 chars, not one of {sorted(RESERVED)}")
    return user


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="playgroundctl", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, takes_user in (("onboard", cmd_onboard, "required"), ("offboard", cmd_offboard, "required"),
                                 ("status", cmd_status, "optional"), ("bootstrap", cmd_bootstrap, None),
                                 ("bootstrap-git", cmd_bootstrap_git, None)):
        sp = sub.add_parser(name)
        if takes_user == "required":
            sp.add_argument("user")
        elif takes_user == "optional":
            sp.add_argument("user", nargs="?")
        sp.set_defaults(fn=fn)
    outside.add_parsers(sub)
    files.add_parsers(sub)
    widgets.add_parsers(sub)
    dashboards.add_parsers(sub)
    projects.add_parsers(sub)
    tenancy.add_parsers(sub)
    tenant_storage.add_parsers(sub)
    tiles.add_parsers(sub)
    demo.add_parsers(sub)
    from . import ci   # imports this module (ORG, REPO, gitea_password)
    ci.add_parsers(sub)
    args = p.parse_args(argv)
    try:
        args.fn(args)
    except (b.CommandError, subprocess.SubprocessError) as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
