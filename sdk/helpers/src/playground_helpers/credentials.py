"""Database and object-storage credentials, read from OpenBao on demand."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from urllib.parse import quote

from . import _bao, _config


@dataclass(frozen=True)
class Credentials:
    """A login. `url` is a SQLAlchemy URL (works with pandas, dlt, jupysql);
    for Postgres sources `dsn` is the libpq form (psycopg, DuckDB's ATTACH).
    `kind` is "postgres" or "mysql"; for MySQL, `ssl` is what pymysql.connect(ssl=...)
    takes (None: no TLS)."""

    host: str
    port: int
    database: str
    username: str
    password: str = field(repr=False)
    url: str = field(repr=False)
    expires_at: float = 0.0
    dsn: str | None = field(default=None, repr=False)
    kind: str = "postgres"
    ssl: dict | None = field(default=None, repr=False)

    def __getitem__(self, key: str):          # creds["url"] as well as creds.url
        return getattr(self, key)

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("host", "port", "database", "username", "password", "url", "dsn", "kind")}


_lock = threading.Lock()
_cache: dict[str, tuple[object, float]] = {}

# Refresh a cached login when less than this fraction of its lifetime is left.
REFRESH_FRACTION = 0.1
MIN_REMAINING = 300.0


def _cached(key: str, fetch):
    """fetch() -> (value, lifetime_seconds). Re-fetch near expiry."""
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit is not None and hit[1] > now:
            return hit[0]
    value, lifetime = fetch()
    margin = max(lifetime * REFRESH_FRACTION, min(MIN_REMAINING, lifetime / 2))
    with _lock:
        _cache[key] = (value, now + lifetime - margin)
    return value


def clear_cache() -> None:
    with _lock:
        _cache.clear()
    _bao.reset()


def _url(driver: str, user: str, password: str, host: str, port: int, db: str, query: str = "") -> str:
    url = f"{driver}://{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}/{db}"
    return f"{url}?{query}" if query else url


# Sources and stores registered with `playgroundctl add-source` / `add-store`:
# real systems outside the platform, with a fixed read-only login kept in
# OpenBao KV. People, pipelines and the widget server may read them; apps may not.
SOURCE_REGISTRY = "playground/sources"
STORE_REGISTRY = "playground/stores"
REGISTRY_TTL = 300.0   # re-read registered entries every 5 minutes


def _registered(folder: str, name: str) -> dict:
    def fetch():
        return _bao.read(f"kv/data/{folder}/{name}")["data"]["data"], REGISTRY_TTL

    return _cached(f"{folder}:{_bao.identity().name}:{name}", fetch)


def _not_for_apps(what: str) -> None:
    """Inside run_as_app(): what the app server would be refused, refused with its message."""
    if _bao.as_app():
        raise _bao.PlaygroundError(
            f"{what}: apps can't do this. Apps read sources, stores, curated and team, and write nothing; "
            "nobody's own schema or bucket. (run_as_app: this is what the app server would answer.)")


def list_sources() -> list[str]:
    """Every source `source_creds` knows: the ones registered with
    `playgroundctl add-source`."""
    return sorted(_bao.list_keys(f"kv/metadata/{SOURCE_REGISTRY}"))


def list_stores() -> list[str]:
    """Outside object stores registered with `playgroundctl add-store`, for
    `s3_setup(con, store=...)`. (The platform's own SeaweedFS is the default.)"""
    return sorted(_bao.list_keys(f"kv/metadata/{STORE_REGISTRY}"))


# Where TLS verification looks for CAs (the images' system bundle).
SYSTEM_CAS = "/etc/ssl/certs/ca-certificates.crt"
KINDS = ("postgres", "mysql")


def connections() -> dict[str, list[dict]]:
    """What is connected, without a secret: every registered source and store, and every tile server, with its
    kind, where it is and its description (the gallery's Sources page; describe() shows what is in them).

        {"sources": [{"name", "kind", "where", "description"}], "stores": [...], "tiles": [{"name", "where",
         "private", "sources": [...]}]}"""
    from .maps import tile_servers

    out: dict[str, list[dict]] = {"sources": [], "stores": [], "tiles": []}
    for name in list_sources():
        try:
            e = _registered(SOURCE_REGISTRY, name)
        except _bao.PlaygroundError as err:
            out["sources"].append({"name": name, "kind": "?", "where": "", "description": f"can't be read: {err}"})
            continue
        where = f"{e.get('host', '')}:{e.get('port', '')}/{e.get('database', '')}".strip(":/")
        out["sources"].append({"name": name, "kind": e.get("kind", "postgres"), "where": where,
                               "description": e.get("description", "")})
    for name in list_stores():
        try:
            e = _registered(STORE_REGISTRY, name)
        except _bao.PlaygroundError as err:
            out["stores"].append({"name": name, "kind": "?", "where": "", "description": f"can't be read: {err}"})
            continue
        where = "/".join(x for x in (e.get("endpoint", "").rstrip("/"), e.get("bucket", ""),
                                     e.get("prefix", "").strip("/")) if x)
        out["stores"].append({"name": name, "kind": e.get("kind", "s3"), "where": where,
                              "description": e.get("description", ""), "anonymous": bool(e.get("anonymous"))})
    for name, t in sorted(tile_servers().items()):
        out["tiles"].append({"name": name, "kind": "vector tiles", "where": t.get("upstream") or t.get("url", ""),
                             "description": t.get("description", ""), "private": bool(t.get("private")),
                             "sources": sorted(t.get("sources") or {})})
    return out


def _postgres(entry: dict, user: str, password: str) -> Credentials:
    host, port, db = entry["host"], int(entry.get("port") or 5432), entry["database"]
    # sslmode from the registration: require (encrypted) by default;
    # verify-full checks the server against the system CAs.
    query = f"sslmode={entry.get('sslmode', 'require')}"
    if entry.get("sslmode") in ("verify-ca", "verify-full"):
        query += "&sslrootcert=system"
    return Credentials(host, port, db, user, password, _url("postgresql+psycopg", user, password, host, port, db, query),
                       0.0, _url("postgresql", user, password, host, port, db, query))


def _mysql(entry: dict, user: str, password: str) -> Credentials:
    host, port, db = entry["host"], int(entry.get("port") or 3306), entry["database"]
    # The same sslmode words as Postgres: disable, require (encrypted, the default),
    # verify-ca / verify-full (checked against the system CAs; verify-full also the host name).
    mode = entry.get("sslmode", "require")
    if mode == "disable":
        ssl, query = None, ""
    elif mode in ("verify-ca", "verify-full"):
        check = mode == "verify-full"
        ssl = {"ca": SYSTEM_CAS, "check_hostname": check}
        query = f"ssl_ca={SYSTEM_CAS}&ssl_check_hostname={str(check).lower()}"
    else:
        ssl, query = {"check_hostname": False}, "ssl_check_hostname=false"
    return Credentials(host, port, db, user, password, _url("mysql+pymysql", user, password, host, port, db, query),
                       0.0, None, "mysql", ssl)


def _registered_source(name: str) -> Credentials:
    try:
        entry = _registered(SOURCE_REGISTRY, name)
    except _bao.PlaygroundError as e:
        if "nothing at" in str(e):
            known = ", ".join(list_sources()) or "none (register one with playgroundctl add-source)"
            raise _bao.PlaygroundError(f"Unknown source {name!r}; known sources: {known}") from None
        raise
    kind = entry.get("kind", "postgres")
    if kind not in KINDS:
        raise _bao.PlaygroundError(f"Source {name!r} is a {kind!r} source, which the helpers don't support")
    return (_mysql if kind == "mysql" else _postgres)(entry, entry["username"], entry["password"])


def source_creds(name: str) -> Credentials:
    """A read-only login on a source registered with `playgroundctl add-source`
    (Postgres or MySQL): the source's fixed read-only login, read from OpenBao
    for you, so no password is ever typed or stored in a notebook.

    `list_sources()` lists them. Example:

        creds = source_creds("transit")
        pd.read_sql("SELECT * FROM public.stations LIMIT 10", creds.url)
    """
    return _registered_source(name)


def _sandbox_login() -> tuple[str, str]:
    ident = _bao.identity()

    def fetch():
        data = _bao.read(f"db-sandbox/static-creds/{ident.sandbox_role}")["data"]
        # Static roles report the seconds until the next rotation.
        return (data["username"], data["password"]), float(data.get("ttl") or 3600)

    return _cached(f"sandbox:{ident.name}", fetch)


def sandbox_url(shared: str | None = None, *, sqlalchemy: bool = False) -> str:
    """A libpq connection URI for the caller's own sandbox role.

    - `shared="team"` adds `options=-c role=team_writer`, so new tables land
      in the shared `team` schema owned by the team, not by you.
    - `sqlalchemy=True` returns the same URI as `postgresql+psycopg://` for
      SQLAlchemy, pandas and jupysql.

    psycopg, psql, DuckDB's postgres extension and dlt all take the plain form.
    """
    if shared not in (None, "team"):
        raise _bao.PlaygroundError("shared must be None or 'team'")
    if shared and _bao.as_app():
        _not_for_apps("writing the team schema")
    user, password = _sandbox_login()
    params = ["sslmode=require"]
    if shared == "team":
        params.append("options=" + quote("-c role=team_writer", safe=""))
    elif _bao.as_app():
        # As the app server reads it: app_view holds exactly what apps_reader does (charts/vetinari-identity/files/config/sandbox-bootstrap.sql).
        params.append("options=" + quote("-c role=app_view -c search_path=curated,team,public", safe=""))
    driver = "postgresql+psycopg" if sqlalchemy else "postgresql"
    return _url(driver, user, password, _config.sandbox_host(), _config.sandbox_port(),
                _config.sandbox_db(), "&".join(params))


def _s3_keys() -> dict:
    ident = _bao.identity()

    def fetch():
        data = _bao.read(f"kv/data/{ident.s3_kv_path}")["data"]["data"]
        return {"key": data["access_key_id"], "secret": data["secret_access_key"]}, 3600.0

    return _cached(f"s3:{ident.name}", fetch)


def _sql_str(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _store(name: str) -> dict:
    try:
        return _registered(STORE_REGISTRY, name)
    except _bao.PlaygroundError as e:
        if "nothing at" in str(e):
            raise _bao.PlaygroundError(
                f"Unknown store {name!r}; registered stores: {', '.join(list_stores()) or 'none'}") from None
        raise


def _endpoint(entry: dict) -> tuple[str, bool]:
    """(host[:port], use_ssl) from a registered store's endpoint URL."""
    url = entry.get("endpoint") or f"https://s3.{entry.get('region', 'us-east-1')}.amazonaws.com"
    return url.split("://", 1)[-1].rstrip("/"), not url.startswith("http://")


TENANTS_BUCKET = "tenants"


def tenant_name(tenant_id: str) -> str:
    """A tenant's schema, database role, S3 login and folder name: entitlements.tenant_name() in Python."""
    import re

    return ("tenant_" + re.sub(r"[^A-Za-z0-9]+", "_", tenant_id).lower())[:63]


def tenant_path(tenant: str, *parts: str) -> str:
    """Where a tenant's files are, for staff to upload them (every person may write every tenant's folder):

        df.to_parquet(tenant_path("demo:summit-logistics", "fleet.parquet"))
        # playground://tenants/tenant_demo_summit_logistics/fleet.parquet

    In JupyterLab, the bucket panel "tenants" shows the same folders. Widgets read them with tenant_file()
    in that tenant's renders (playground_helpers.widgets; docs/tenant-storage-plan.md)."""
    rest = "/".join(p.strip("/") for p in parts if p)
    return f"playground://{TENANTS_BUCKET}/{tenant_name(tenant)}/{rest}"


def store_path(store: str, *parts: str) -> str:
    """s3://<bucket>/<prefix>/<parts...> for a registered store."""
    entry = _store(store)
    prefix = entry.get("prefix", "").strip("/")
    return "/".join(["s3:/", entry["bucket"], *([prefix] if prefix else []), *(p.strip("/") for p in parts)])


def _store_setup(con, store: str):
    entry = _store(store)
    host, ssl = _endpoint(entry)
    con.execute("LOAD httpfs")
    if _config.egress_proxy():
        # DuckDB has one proxy setting for every S3 endpoint; the proxy also
        # lets the platform's own SeaweedFS through.
        con.execute(f"SET http_proxy={_sql_str(_config.egress_proxy().split('://', 1)[-1])}")
    parts = [f"TYPE s3, SCOPE {_sql_str('s3://' + entry['bucket'])}", f"ENDPOINT {_sql_str(host)}",
             f"REGION {_sql_str(entry.get('region', 'us-east-1'))}",
             f"URL_STYLE {_sql_str(entry.get('url_style', 'vhost'))}", f"USE_SSL {'true' if ssl else 'false'}"]
    if not entry.get("anonymous"):
        parts += [f"KEY_ID {_sql_str(entry['access_key_id'])}", f"SECRET {_sql_str(entry['secret_access_key'])}"]
    secret = "store_" + "".join(c if c.isalnum() else "_" for c in store)
    con.execute(f"CREATE OR REPLACE SECRET {secret} ({', '.join(parts)})")
    return con


def s3_setup(con, name: str = "playground_s3", *, store: str | None = None):
    """Register S3 credentials as a DuckDB secret on `con` and return it.

    Without `store`: the caller's own keys for the platform's SeaweedFS. After
    this, `con.sql("SELECT * FROM 's3://team/x.parquet'")` and
    `COPY ... TO 's3://user-<you>/x.parquet'` work.

    With `store="<name>"` (see `list_stores()`): a registered outside bucket,
    scoped to that bucket, so it can sit next to SeaweedFS on one connection:

        s3_setup(con); s3_setup(con, store="partner")
        con.sql(f"SELECT * FROM '{store_path('partner', '*.parquet')}'")

    httpfs is preinstalled in the images (pods have no internet to download it).
    """
    if store is not None:
        return _store_setup(con, store)
    keys = _s3_keys()
    # Inside run_as_app(): the keys only for the buckets apps can read; any other gets none, as on the app server.
    scope = (", SCOPE [" + ", ".join(_sql_str(f"s3://{b}") for b in _bao.APP_BUCKETS) + "]") if _bao.as_app() else ""
    con.execute("LOAD httpfs")
    con.execute(
        f"CREATE OR REPLACE SECRET {name} ("
        f" TYPE s3, KEY_ID {_sql_str(keys['key'])}, SECRET {_sql_str(keys['secret'])},"
        f" ENDPOINT {_sql_str(_config.s3_endpoint())}, REGION {_sql_str(_config.s3_region())},"
        f" URL_STYLE 'path', USE_SSL false{scope})")
    return con


def s3_storage_options(store: str | None = None) -> dict:
    """The caller's S3 keys as fsspec/s3fs storage options, for pandas,
    polars and geopandas.read_parquet:

        pd.read_parquet("s3://team/x.parquet", storage_options=s3_storage_options())

    (geopandas' to_parquet hands the path to pyarrow instead: use
    `filesystem=s3_filesystem()` there.)
    """
    if store is not None:
        entry = _store(store)
        host, ssl = _endpoint(entry)
        config: dict = {"s3": {"addressing_style": "virtual" if entry.get("url_style", "vhost") == "vhost" else "path"}}
        if _config.egress_proxy():
            config["proxies"] = {"http": _config.egress_proxy(), "https": _config.egress_proxy()}
        creds = ({"anon": True} if entry.get("anonymous") else
                 {"key": entry["access_key_id"], "secret": entry["secret_access_key"]})
        return {**creds,
                "client_kwargs": {"endpoint_url": f"{'https' if ssl else 'http'}://{host}",
                                  "region_name": entry.get("region", "us-east-1")},
                "config_kwargs": config}
    keys = _s3_keys()
    return {
        "key": keys["key"],
        "secret": keys["secret"],
        "client_kwargs": {"endpoint_url": f"http://{_config.s3_endpoint()}",
                          "region_name": _config.s3_region()},
        "config_kwargs": {"s3": {"addressing_style": "path"}},
    }


def s3_filesystem(store: str | None = None):
    """An s3fs filesystem with the caller's keys, for libraries that take a
    filesystem rather than storage options (pyarrow, geopandas.to_parquet):

        gdf.to_parquet("s3://user-jaco/stations.parquet", filesystem=s3_filesystem())
    """
    if store is None and _bao.as_app():
        from .fs import AppBucketsS3FileSystem

        return AppBucketsS3FileSystem(**s3_storage_options())
    import s3fs

    return s3fs.S3FileSystem(**s3_storage_options(store))
