"""playgroundctl files-sync: the people of the files page (SFTPGo, files.playground.localhost).

SFTPGo keeps no state: it runs with its in-memory data provider and loads its
users from a file at start. This command writes that file from OpenBao, the
source of truth for who is onboarded and their storage keys, into the Secret
data/sftpgo-users, and restarts SFTPGo when it changed.

Each person gets four folders, each reached with their own SeaweedFS keys
(kv/playground/s3/<user>), so SeaweedFS keeps deciding what they may do:

    /user-<user>   their own bucket          read and write
    /team          the shared bucket         read and write
    /curated       what pipelines publish    read-only (SeaweedFS refuses writes too)
    /tenants       a folder per tenant       read and write: staff upload tenants' own files there
                   (tenant_<id>/, made by sync-tenants; docs/tenant-storage-plan.md)

They sign in through Keycloak; share links, password and key changes and
two-factor setup are off (there are no SFTPGo passwords).

    playgroundctl files-sync        (Tilt runs it after onboarding; onboard runs it too)
"""

from __future__ import annotations

import argparse
import hashlib
import json

from . import backends as b

NAMESPACE, SECRET, DEPLOY = "vetinari", "sftpgo-users", "sftpgo"
S3_ENDPOINT = "http://seaweedfs-s3.vetinari.svc:8333"
DUMP_VERSION = 17               # SFTPGo 2.7's data dump format (platform/versions.yaml pins the image)
WEB_CLIENT_OFF = ["shares-disabled", "password-change-disabled", "publickey-change-disabled", "mfa-disabled"]
# SFTPGo sends everyone to its first-run admin setup while it has no admin, even with the admin UI off. So it
# gets one that can't sign in: disabled, the admin UI and REST API are off, and its password is the bcrypt
# hash of a random value nobody kept.
PLACEHOLDER_ADMIN = {"username": "nobody", "status": 0, "permissions": ["*"],
                     "description": "placeholder (playgroundctl files-sync): the admin UI is off",
                     "password": "$2b$12$XJTWsefZ8/O2rpoU9IC47.zlZT0Ea9.1jtodrTVZNHEBzTK9XY.BG"}


def say(msg: str) -> None:
    print(msg, flush=True)


def people() -> list[str]:
    """Everyone onboarded: each has storage keys at kv/playground/s3/<user>."""
    p = b.bao("kv", "list", "-mount=kv", "-format=json", "playground/s3", check=False)
    if p.returncode != 0:
        return []
    return sorted(k for k in json.loads(p.stdout or "[]") if not k.endswith("/"))


def _folder(name: str, bucket: str, keys: dict, description: str) -> dict:
    return {"name": name, "description": description, "filesystem": {"provider": 1, "s3config": {
        "bucket": bucket, "region": "us-east-1", "endpoint": S3_ENDPOINT, "force_path_style": True,
        "access_key": keys["access_key_id"], "access_secret": {"status": "Plain", "payload": keys["secret_access_key"]},
        # Large files go up as multipart uploads: 16 MB parts, 4 at a time.
        "upload_part_size": 16, "upload_concurrency": 4}}}


def dump(users: dict[str, dict]) -> dict:
    """SFTPGo's data file: {user: their S3 keys} -> users and folders."""
    out_users, folders = [], []
    for user, keys in sorted(users.items()):
        mine = [(f"{user}-own", f"user-{user}", f"/user-{user}", "your own bucket"),
                (f"{user}-team", "team", "/team", "the shared team bucket"),
                (f"{user}-curated", "curated", "/curated", "what pipelines publish (read-only)"),
                (f"{user}-tenants", "tenants", "/tenants", "a folder per tenant: their own files")]
        folders += [_folder(name, bucket, keys, desc) for name, bucket, _, desc in mine]
        out_users.append({
            "username": user, "status": 1, "description": "set up by playgroundctl files-sync",
            "home_dir": f"/srv/sftpgo/home/{user}", "filesystem": {"provider": 0},
            "permissions": {"/": ["list"], f"/user-{user}": ["*"], "/team": ["*"], "/curated": ["list", "download"],
                            "/tenants": ["*"]},
            "virtual_folders": [{"name": name, "virtual_path": path} for name, _, path, _ in mine],
            "filters": {"web_client": WEB_CLIENT_OFF},
        })
    return {"users": out_users, "folders": folders, "admins": [PLACEHOLDER_ADMIN], "version": DUMP_VERSION}


def sync() -> str:
    users = {}
    for user in people():
        keys = b.kv_get(f"playground/s3/{user}")
        if keys and keys.get("access_key_id"):
            users[user] = keys
    text = json.dumps(dump(users), sort_keys=True)
    digest = hashlib.sha256(text.encode()).hexdigest()[:16]
    current = b.run(["kubectl", "-n", NAMESPACE, "get", "secret", SECRET, "-o",
                     "jsonpath={.metadata.annotations.playground/digest}"], check=False)
    names = ", ".join(users) or "nobody"
    if current.returncode == 0 and current.stdout.strip() == digest:
        return f"{len(users)} people ({names}), unchanged"
    secret = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
              "metadata": {"name": SECRET, "namespace": NAMESPACE,
                           "labels": {"app.kubernetes.io/managed-by": "playgroundctl"},
                           "annotations": {"playground/digest": digest}},
              "stringData": {"users.json": text}}
    b.run(["kubectl", "apply", "-f", "-"], stdin=json.dumps(secret))
    if b.run(["kubectl", "-n", NAMESPACE, "get", "deploy", DEPLOY], check=False).returncode == 0:
        # A restart rather than SIGHUP: the mounted Secret takes up to a minute to change in a running pod.
        b.run(["kubectl", "-n", NAMESPACE, "patch", "deploy", DEPLOY, "-p", json.dumps(
            {"spec": {"template": {"metadata": {"annotations": {"playground/users-digest": digest}}}}})])
        b.run(["kubectl", "-n", NAMESPACE, "rollout", "status", f"deploy/{DEPLOY}", "--timeout=180s"])
        return f"{len(users)} people ({names}), updated; SFTPGo restarted"
    return f"{len(users)} people ({names}), written (SFTPGo isn't deployed yet)"


def cmd_files_sync(_: argparse.Namespace) -> None:
    say(f"files page: {sync()}")


def add_parsers(sub) -> None:
    sp = sub.add_parser("files-sync", help="write the files page's (SFTPGo) people from OpenBao and restart it if they changed")
    sp.set_defaults(fn=cmd_files_sync)
