"""A tenant's own files: staff upload them, a tenant's renders read them (docs/tenant-storage-plan.md).

They are the folder tenants/tenant_<id>/ of the `tenants` bucket (its name is the tenant's schema name,
entitlements.tenant_name). Inside a tenant render:

    from playground_helpers.widgets import query, tenant_file, tenant_files

    tenant_files()                    # what this tenant has: [{"name": "fleet.csv", "size": 1234, "modified": ...}]
    query("duckdb", f"select * from '{tenant_file('fleet.csv')}'")         # s3://tenants/tenant_<id>/fleet.csv
    query("duckdb", f'''select f.*, v.visits from '{tenant_file("fleet.csv")}' f
                        join 's3://curated/visits.parquet' v using (location_id)''')   # joined with our data

Tenants have different files: a widget that needs some says so, @widget(tenant=True,
tenant_files=["fleet.csv"]), and a tenant without them isn't offered it (its renders answer like an
ungranted widget). tenant_file() of a file the tenant doesn't have raises the same.

Storage keeps tenants apart, not this code: on the widget server a tenant render reads with that tenant's own
S3 login (made by playgroundctl sync-tenants, its keys in OpenBao), which reaches only its folder; every other
render has no tenant files at all. In a notebook (run(..., tenant=...)) the person's own login reads them
(staff may read every tenant's), and query() refuses paths outside the tenant's folder, as the server would.
Staff upload with the bucket panel "tenants" in JupyterLab, or to playground_helpers.tenant_path(tenant, name).
"""

from __future__ import annotations

import logging

from .. import _bao
from ..credentials import TENANTS_BUCKET
from ._errors import WidgetError
from ._scope import NotForTenants
from ._scope import scope as current_scope

BUCKET = TENANTS_BUCKET
SECRET = "tenant_files"            # the DuckDB secret of the current tenant render
log = logging.getLogger(__name__)


def folder_url(name: str) -> str:
    return f"s3://{BUCKET}/{name}/"


def _notebook() -> bool:
    try:
        return _bao.mode() == "notebook"
    except _bao.PlaygroundError:
        return False


def _keys(name: str) -> dict:
    """The S3 keys that read the tenant's folder: the tenant's own login on the widget server, the person's
    (staff) in a notebook."""
    from .. import credentials

    if _notebook():
        return credentials._s3_keys()

    def fetch():
        data = _bao.read(f"kv/data/playground/tenants/{name}/s3")["data"]["data"]
        return {"key": data["access_key_id"], "secret": data["secret_access_key"]}, 3600.0

    return credentials._cached(f"s3:tenant:{name}", fetch)


def _walk(fs, prefix: str, depth: int = 0):
    """(path, info) of the files under prefix (ending in /). Folder by folder with ls(): the tenant's login may
    list only inside its folder, and s3fs's find(detail=True) also asks about the folder itself (refused)."""
    if depth > 8:
        return
    for info in fs.ls(prefix, detail=True, refresh=True):
        path = info["name"]
        if path.rstrip("/") == prefix.rstrip("/") or path.endswith("/"):
            continue                                     # the folder itself (its marker)
        if info.get("type") == "directory":
            yield from _walk(fs, path.rstrip("/") + "/", depth + 1)
        else:
            yield path, info


def list_files(name: str) -> tuple[tuple[str, int, str], ...]:
    """(name relative to the folder, size, modified ISO time) of every file in the tenant's folder; () when the
    folder or its login isn't there yet (sync-tenants makes them within minutes of a tenant appearing)."""
    import s3fs

    from .. import _config

    try:
        keys = _keys(name)
        fs = s3fs.S3FileSystem(key=keys["key"], secret=keys["secret"], skip_instance_cache=True,
                               client_kwargs={"endpoint_url": f"http://{_config.s3_endpoint()}",
                                              "region_name": _config.s3_region()},
                               config_kwargs={"s3": {"addressing_style": "path"}})
        root = f"{BUCKET}/{name}/"
        found = dict(_walk(fs, root))
    except Exception as e:  # noqa: BLE001  (no login or folder yet, or storage down: no files, not a failed render)
        log.warning("tenant files of %s: %s", name, e)
        return ()
    out = []
    for path, info in found.items():
        rel = path.removeprefix(root)
        modified = info.get("LastModified")
        out.append((rel, int(info.get("size") or 0), modified.isoformat() if hasattr(modified, "isoformat") else ""))
    return tuple(sorted(out))


def _scope_with_folder():
    s = current_scope()
    if s is None:
        raise WidgetError("tenant files belong to the tenant a render is for, so they're only there in a tenant "
                          "render (in a notebook: run(..., tenant='<tenant id>'))")
    if not s.data_schema:
        raise NotForTenants(f"tenant {s.tenant} has no files of its own yet")
    return s


def tenant_files() -> list[dict]:
    """The files of the tenant this render is for: [{"name", "size", "modified"}], names relative to its folder
    ("fleet.csv", "exports/2026-12.parquet")."""
    s = _scope_with_folder()
    return [{"name": n, "size": size, "modified": modified} for n, size, modified in s.files]


def tenant_file(name: str) -> str:
    """The s3:// path of one of the tenant's files, for query("duckdb", ...). Raises (like an ungranted widget)
    when this tenant doesn't have it: other tenants may, and their renders read theirs."""
    s = _scope_with_folder()
    check_name(name)
    if name not in {n for n, _, _ in s.files}:
        raise NotForTenants(f"tenant {s.tenant} has no file {name!r}")
    return folder_url(s.data_schema) + name


def check_name(name: str) -> str:
    if (not isinstance(name, str) or not name or name.startswith("/") or name.endswith("/")
            or any(part in ("", ".", "..") for part in name.split("/"))):
        raise WidgetError(f"tenant file {name!r}: a name in the tenant's folder (fleet.csv, exports/x.parquet)")
    return name


# --- DuckDB: the tenant's login for its own folder ---------------------------------------------------------

_current: str | None = None      # whose secret the shared DuckDB connection holds


def use(con, scope) -> None:
    """Give the (shared, per process) DuckDB connection the current tenant's login for its folder only, or
    none outside a tenant render. In a notebook the person's login already reads the bucket (see paths())."""
    global _current
    want = scope.data_schema if scope is not None and scope.data_schema and not _notebook() else None
    if want == _current:
        return
    if want is None:
        con.execute(f"DROP SECRET IF EXISTS {SECRET}")
    else:
        from .. import _config
        from ..credentials import _sql_str

        keys = _keys(want)
        con.execute(
            f"CREATE OR REPLACE SECRET {SECRET} (TYPE s3, KEY_ID {_sql_str(keys['key'])}, "
            f"SECRET {_sql_str(keys['secret'])}, ENDPOINT {_sql_str(_config.s3_endpoint())}, "
            f"REGION {_sql_str(_config.s3_region())}, URL_STYLE 'path', USE_SSL false, "
            f"SCOPE {_sql_str(folder_url(want))})")
    _current = want


def outside(urls: set[str], scope) -> list[str]:
    """The tenants-bucket paths among `urls` that this render may not read (a notebook's check: the server's
    logins refuse them anyway)."""
    mine = folder_url(scope.data_schema) if scope is not None and scope.data_schema else None
    return sorted(u for u in urls if u.startswith(f"s3://{BUCKET}/") and not (mine and u.startswith(mine)))
