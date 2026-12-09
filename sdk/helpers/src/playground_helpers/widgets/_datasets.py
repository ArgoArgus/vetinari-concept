"""Datasets: every row of a curated parquet file drawn as map dots, through vector tiles the widget server makes.

A dataset is registered once, in widgets/datasets.py of the projects repository (reviewed like any change):

    from playground_helpers.widgets import dataset

    dataset("stations", "stations/stations.parquet",                      # under s3://curated/
            id="station_id", lat="lat", lon="lon",
            properties=["name", "kind", "region"],
            filters=["kind", "region"])

and a widget draws it with Map(overlays=[Tiles("curated", "stations", ...)]). Tiles never take a path,
a column or SQL from the request: only the registered dataset's name, its declared filters (values bound as
parameters) and its declared properties.

No point is dropped, sampled or clustered at any zoom. Below `low_zoom` a tile carries each point's numeric
feature id and the colour property only (a click fetches the rest of that one point); from `low_zoom` on, the id
column and the properties the map asked for too. Tile edges are buffered (64 of 4096 units), so a point near
an edge is in both tiles.

The rows are loaded once into an in-memory DuckDB table, sorted by position, and reloaded when the parquet's
ETag changes (checked at most every CHECK_SECONDS); tiles are cut from it with arithmetic in Web Mercator, so
a tile of half a million points takes well under a second.
"""

from __future__ import annotations

import math
import re
import threading
import time
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field

from ._errors import WidgetError

NAME = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
COLUMN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
PATH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./=-]{0,300}\.parquet$")
EXTENT, BUFFER, LAYER = 4096, 64, "points"
MAX_ZOOM = 22
MAX_VALUES = 50                   # values per filter in one tile request
CHECK_SECONDS = 30.0              # how often to look for a new version of the parquet
MERCATOR = 20037508.342789244
# The platform's own grant dimensions, which a dataset's tenant_scope can't use (they aren't about rows).
RESERVED_DIMENSIONS = ("widget", "dataset", "column")


@dataclass(frozen=True)
class Dataset:
    name: str
    path: str                                  # under the curated bucket
    id: str
    lat: str
    lon: str
    properties: tuple[str, ...] = ()
    filters: tuple[str, ...] = ()
    low_zoom: int = 10
    tenant_scope: tuple[tuple[str, str], ...] = ()     # ((dimension, column), ...); empty: not for tenants
    description: str = ""
    module: str = field(default="", compare=False)

    @property
    def url(self) -> str:
        return f"s3://curated/{self.path}"

    @property
    def fields(self) -> tuple[str, ...]:
        """What a tile may carry: the id column and the declared properties."""
        return (self.id, *self.properties)

    def describe(self) -> dict:
        d = asdict(self)
        d["properties"], d["filters"] = list(self.properties), list(self.filters)
        d["tenant_scope"] = dict(self.tenant_scope)
        return d

    @classmethod
    def from_json(cls, d: dict) -> "Dataset":
        return cls(d["name"], d["path"], d["id"], d["lat"], d["lon"], tuple(d.get("properties") or ()),
                   tuple(d.get("filters") or ()), int(d.get("low_zoom", 10)),
                   tuple(sorted((d.get("tenant_scope") or {}).items())), d.get("description", ""), d.get("module", ""))


REGISTRY: dict[str, Dataset] = {}             # what this process has registered (a notebook; tests)
DECLARED: list = []                            # declared while discover() imports one module
_current: ContextVar[dict | None] = ContextVar("playground_datasets", default=None)


def dataset(name: str, path: str, *, id: str, lat: str, lon: str, properties=(), filters=(), low_zoom: int = 10,
            tenant_scope: dict | None = None, description: str = "") -> Dataset:
    """Register a curated parquet file for Tiles("curated", name); see the module docstring.

    - path: the file under s3://curated/ (written by a pipeline asset).
    - id, lat, lon: the columns with each row's unique id and position (WGS84 degrees).
    - properties: the other columns a map may colour by, label, show in a popup or emit.
    - filters: the columns a map may filter on (a subset of id and properties).
    - low_zoom: from this zoom on, tiles carry the id and the asked-for properties; below it only the colour.
    - tenant_scope: {dimension: column} to let tenant embeds show it: each tenant gets only the rows whose
      column holds one of its granted values of that dimension (all rows for "*"; none, refused, without a
      grant). The column must hold the values as they are granted. Without it, tenant embeds are refused."""
    if not NAME.match(name or ""):
        raise WidgetError(f"dataset name {name!r}: lowercase letters, digits and underscores")
    if not PATH.match(path or "") or ".." in path or path.startswith("/"):
        raise WidgetError(f"dataset {name}: path {path!r} must be a .parquet file under s3://curated/, "
                          "relative (e.g. 'stations/stations.parquet')")
    cols = [id, lat, lon, *properties, *filters, *(tenant_scope or {}).values()]
    bad = [c for c in cols if not COLUMN.match(str(c))]
    if bad:
        raise WidgetError(f"dataset {name}: not column names: {', '.join(map(str, bad))}")
    if id in properties or lat in properties or lon in properties:
        raise WidgetError(f"dataset {name}: properties are the other columns (not {id}, {lat} or {lon})")
    loose = sorted(set(filters) - {id, *properties})
    if loose:
        raise WidgetError(f"dataset {name}: filters must be the id or properties: {', '.join(loose)}")
    dims = sorted(set(tenant_scope or {}) & set(RESERVED_DIMENSIONS))
    if dims:
        raise WidgetError(f"dataset {name}: tenant_scope can't use {', '.join(dims)} (the platform's own dimensions)")
    bad_dims = [d for d in (tenant_scope or {}) if not COLUMN.match(str(d))]
    if bad_dims:
        raise WidgetError(f"dataset {name}: not dimension names: {', '.join(map(str, bad_dims))}")
    if not 0 <= int(low_zoom) <= MAX_ZOOM:
        raise WidgetError(f"dataset {name}: low_zoom must be 0..{MAX_ZOOM}")
    ds = Dataset(name, path, id, lat, lon, tuple(properties), tuple(filters), int(low_zoom),
                 tuple(sorted((tenant_scope or {}).items())), description)
    REGISTRY[name] = ds
    DECLARED.append(ds)
    return ds


def datasets_in(mod, file: str = "", declared=()) -> list[Dataset]:
    found = []
    for obj in [*vars(mod).values(), *declared]:
        if isinstance(obj, Dataset) and obj not in found:
            found.append(Dataset(**{**asdict(obj), "module": file}) if file else obj)
    return found


def use(datasets: dict | None):
    """Make a revision's datasets the ones Tiles sees (the widget server sets this per render)."""
    return _current.set(datasets)


def reset(token) -> None:
    _current.reset(token)


def find(name: str) -> Dataset | None:
    return (_current.get() or {}).get(name) or REGISTRY.get(name)


# --- tiles ------------------------------------------------------------------------------------------------------

def tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float]:
    """(west, north, size) of a tile in Web Mercator metres."""
    size = 2 * MERCATOR / 2 ** z
    return -MERCATOR + x * size, MERCATOR - y * size, size


def tile_of(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2 ** z
    return (int((lon + 180) / 360 * n),
            int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n))


def q(col: str) -> str:
    return '"' + col.replace('"', '""') + '"'


class Tiler:
    """One version of a dataset in an in-memory DuckDB table, cut into tiles on demand (thread-safe)."""

    def __init__(self, ds: Dataset, version: str, source: str | None = None):
        import duckdb

        self.ds, self.version = ds, version
        self.con = duckdb.connect()
        self.con.execute("LOAD spatial")
        if source is None:                       # the curated bucket, with this process's own credentials
            from .. import s3_setup

            s3_setup(self.con)
            source = ds.url
        extra = [c for _, c in ds.tenant_scope if c not in ds.fields]
        props = "".join(f", {q(c)}" for c in (*ds.properties, *extra))
        lat, lon = q(ds.lat), q(ds.lon)
        # The feature id (__fid) is the row's place in id order: small numbers keep low-zoom tiles small. Rows are
        # stored by position so a tile's rows sit together.
        self.con.execute(f"""
            CREATE TABLE d AS
            SELECT row_number() OVER (ORDER BY {q(ds.id)}) AS __fid, {q(ds.id)}{props},
                   {lon} * {MERCATOR} / 180 AS __mx,
                   ln(tan((90 + {lat}) * pi() / 360)) * 6378137 AS __my
            FROM read_parquet(?)
            WHERE {lat} BETWEEN -85.05 AND 85.05 AND {lon} BETWEEN -180 AND 180
            ORDER BY __my, __mx""", [source])
        self.rows = self.con.execute("SELECT count(*) FROM d").fetchone()[0]
        self.unplaced = self.con.execute(f"SELECT count(*) FROM read_parquet(?) WHERE NOT ({lat} BETWEEN -85.05 AND 85.05 "
                                         f"AND {lon} BETWEEN -180 AND 180) OR {lat} IS NULL OR {lon} IS NULL",
                                         [source]).fetchone()[0]

    def _where(self, filters: dict[str, list]) -> tuple[str, list]:
        sql, args = [], []
        allowed = set(self.ds.filters) | {c for _, c in self.ds.tenant_scope}    # scope columns: forced by the server
        for col, values in sorted(filters.items()):
            if col not in allowed:
                raise WidgetError(f"dataset {self.ds.name} can't be filtered on {col!r}")
            values = list(values)[:MAX_VALUES]
            if not values:
                continue
            sql.append(f"CAST({q(col)} AS VARCHAR) IN ({', '.join('?' * len(values))})")
            args += [str(v) for v in values]
        return (" AND " + " AND ".join(sql)) if sql else "", args

    def tile(self, z: int, x: int, y: int, filters: dict[str, list] | None = None, fields=(), color: str | None = None
             ) -> bytes:
        """One Mapbox vector tile (uncompressed; b"" when it has no points). `fields`: the properties asked for
        (from low_zoom on); `color`: the property sent at every zoom."""
        if not (0 <= z <= MAX_ZOOM and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
            raise WidgetError(f"no tile {z}/{x}/{y}")
        keep = [c for c in dict.fromkeys(([color] if color else []) + (list(fields) if z >= self.ds.low_zoom else []))]
        if z >= self.ds.low_zoom and self.ds.id not in keep:
            keep.insert(0, self.ds.id)
        bad = [c for c in keep if c not in self.ds.fields]
        if bad:
            raise WidgetError(f"dataset {self.ds.name} has no property {', '.join(bad)}")
        west, north, size = tile_bounds(z, x, y)
        buf, k = size * BUFFER / EXTENT, EXTENT / size
        where, args = self._where(filters or {})
        props = "".join(f", {q(c)}: {q(c)}" for c in keep)
        row = self.con.cursor().execute(f"""
            SELECT ST_AsMVT({{'geom': ST_Point(round((__mx - ?) * ?), round((? - __my) * ?)), '__fid': __fid{props}}},
                            '{LAYER}', {EXTENT}, 'geom', '__fid')
            FROM d
            WHERE __mx BETWEEN ? AND ? AND __my BETWEEN ? AND ?{where}""",
            [west, k, north, k, west - buf, west + size + buf, north - size - buf, north + buf, *args]).fetchone()
        return bytes(row[0]) if row and row[0] else b""

    def feature(self, fid: int, filters: dict[str, list] | None = None) -> dict | None:
        """The id and every declared property of one point (a click at low zoom), if it passes `filters` (the
        map's own, and a tenant's scope): nothing outside what the map shows can be fetched by its number."""
        cols = ", ".join(q(c) for c in self.ds.fields)
        where, args = self._where(filters or {})
        cur = self.con.cursor().execute(f"SELECT {cols} FROM d WHERE __fid = ?{where}", [int(fid), *args])
        row = cur.fetchone()
        return None if row is None else {c: (v if v is None or isinstance(v, (int, float, str, bool)) else str(v))
                                         for c, v in zip(self.ds.fields, row)}

    def count(self, filters: dict[str, list] | None = None) -> int:
        where, args = self._where(filters or {})
        return self.con.cursor().execute(f"SELECT count(*) FROM d WHERE true{where}", args).fetchone()[0]


_tilers: dict[str, tuple[Tiler, float]] = {}
_lock = threading.Lock()
_loading: dict[str, threading.Lock] = {}


def _version(ds: Dataset) -> str:
    """The parquet's ETag (changes when the file is replaced)."""
    from .. import s3_filesystem

    try:
        info = s3_filesystem().info(ds.url.removeprefix("s3://"))
    except FileNotFoundError:
        raise WidgetError(f"dataset {ds.name}: {ds.url} doesn't exist (has its pipeline asset been materialised?)") from None
    return str(info.get("ETag") or info.get("etag") or info.get("LastModified") or info.get("size")).strip('"')


def tiler(ds: Dataset) -> Tiler:
    """The current version's Tiler, loading it the first time and when the parquet changes."""
    key = f"{ds.name}|{ds.path}|{ds.id}|{ds.lat}|{ds.lon}|{','.join(ds.properties)}"
    with _lock:
        cached = _tilers.get(key)
        guard = _loading.setdefault(key, threading.Lock())
    if cached and time.monotonic() - cached[1] < CHECK_SECONDS:
        return cached[0]
    with guard:                                  # one load at a time per dataset; others wait for it
        with _lock:
            cached = _tilers.get(key)
        if cached and time.monotonic() - cached[1] < CHECK_SECONDS:
            return cached[0]
        version = _version(ds)
        t = cached[0] if cached and cached[0].version == version else Tiler(ds, version)
        with _lock:
            _tilers[key] = (t, time.monotonic())
            while len(_tilers) > 8:
                _tilers.pop(next(iter(_tilers)))
        return t
