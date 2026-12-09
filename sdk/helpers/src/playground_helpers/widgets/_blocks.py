"""The built-in blocks a widget returns. The server turns them into JSON and
embed.js draws them in the host page, styled like the host (no author code
runs in the page).

    return [Kpi(outlet, value="name", caption="admin_1"),
            Chart(products, kind="bar", x="product", y="n"),
            Map(outlet, lat="lat", lon="lon")]

Column arguments name columns of the block's data. Every block takes
`title=` and `span=` (1, 2 or "full": how many layout columns it covers).

Composition: Table, List, Chart, Map and Carousel take `emit={param: column}`. When
someone clicks a row, item, bar, map feature or image, the widget's
pg-widget:select event carries those as `params`, and any other widget on
the page with `follow="<css selector of this one>"` takes the ones it
accepts as its own parameters. E.g. List(outlets, label="name",
emit={"location_id": "id"}) lets an outlet-profile widget follow the list.

Number formats (`format=`): "int", "number", "decimal:1", "percent"
(0.25 -> 25%), "percent:1", "currency:ZAR", "date", "datetime".
"""

from __future__ import annotations

import datetime as dt
import decimal
import math
import os
import uuid
from dataclasses import dataclass, field
from typing import Any

from .. import _config
from ._errors import WidgetDataTooLarge, WidgetError
from ._scope import scope as current_scope

TILE_GATEWAY = os.environ.get("PLAYGROUND_WIDGETS_URL", f"https://widgets.{_config.domain()}").rstrip("/") + "/api/v1/tiles"

TABLE_ROWS = 1_000
CHART_POINTS = 5_000
MAP_FEATURES = 5_000
LIST_ITEMS = 200
CAROUSEL_IMAGES = 60
CHART_KINDS = ("bar", "line", "area", "scatter", "pie")


# --- values ---------------------------------------------------------------------

def plain(value: Any) -> Any:
    """A JSON-safe version of one value from pandas, numpy, a driver or shapely."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if isinstance(value, decimal.Decimal):
        return plain(float(value))
    if isinstance(value, dt.datetime):
        return value.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, dt.time):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return None
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [plain(v) for v in value]
    # numpy and pandas scalars, NaT, NA
    try:
        import pandas as pd

        if value is pd.NaT or (pd.api.types.is_scalar(value) and pd.isna(value)):
            return None
        if isinstance(value, pd.Timestamp):
            return value.isoformat()
    except ImportError:
        pass
    if hasattr(value, "item") and callable(value.item):
        try:
            return plain(value.item())
        except (TypeError, ValueError):
            pass
    if hasattr(value, "tolist"):
        return plain(value.tolist())
    if hasattr(value, "__geo_interface__"):
        return plain(value.__geo_interface__)
    return str(value)


def frame(data: Any):
    """A DataFrame from a DataFrame, a list of dicts or tuples, or one dict (one row)."""
    import pandas as pd

    if data is None:
        return pd.DataFrame()
    if isinstance(data, pd.DataFrame):
        return data
    if isinstance(data, pd.Series):
        return data.to_frame().T if data.name is None else data.reset_index()
    if isinstance(data, dict):
        return pd.DataFrame([data])
    return pd.DataFrame(list(data))


def _need(df, *cols):
    missing = [c for c in cols if c is not None and c not in df.columns]
    if missing:
        raise WidgetError(f"column(s) {', '.join(map(repr, missing))} not in the data "
                          f"(columns: {', '.join(map(str, df.columns)) or 'none'})")


def _rows(df, cols) -> list[list]:
    return [[plain(v) for v in row] for row in df[cols].itertuples(index=False, name=None)]


def _cap(df, limit: int, what: str, warnings: list[str]):
    if len(df) > limit:
        warnings.append(f"{what}: showing the first {limit} of {len(df)} rows")
        return df.head(limit)
    return df


def _col_or_text(df, value, row):
    """A column's value in `row` when `value` names a column, else `value` as text."""
    if value is None:
        return None
    if isinstance(value, str) and value in df.columns:
        return plain(row[value]) if row is not None else None
    return value


# --- blocks -----------------------------------------------------------------------

@dataclass
class Block:
    title: str | None = field(default=None, kw_only=True)
    span: int | str = field(default=1, kw_only=True)
    emit: dict | None = field(default=None, kw_only=True)   # {param: column}, see the module docstring

    def to_json(self, warnings: list[str]) -> dict:  # pragma: no cover - abstract
        raise NotImplementedError

    def _base(self, kind: str) -> dict:
        if self.span not in (1, 2, 3, "full"):
            raise WidgetError(f"span must be 1, 2, 3 or 'full', not {self.span!r}")
        for name in (self.emit or {}):
            if not str(name).isidentifier():
                raise WidgetError(f"emit: {name!r} isn't a parameter name")
        return {"type": kind, "title": self.title, "span": self.span, "emit": dict(self.emit) if self.emit else None}

    def _emitted(self, row) -> dict | None:
        """{param: value} for one row, from `emit`."""
        if not self.emit:
            return None
        return {param: plain(row[col]) for param, col in self.emit.items()}


@dataclass
class Kpi(Block):
    """Headline numbers or facts from the first row of `data` (or `data`
    itself when it is a plain value). `value` is a column, or a list of
    columns for a row of figures; `label` and `caption` are columns or text
    (one each, or lists matching `value`)."""

    data: Any = None
    value: str | list[str] | None = None
    label: str | list | None = None
    caption: str | list | None = None
    format: str | list | None = None

    def to_json(self, warnings):
        out = self._base("kpi")
        if self.value is None and not hasattr(self.data, "columns") and not isinstance(self.data, (dict, list)):
            out["items"] = [{"label": self.label, "value": plain(self.data), "caption": self.caption,
                             "format": self.format}]
            return out
        df = frame(self.data)
        values = self.value if isinstance(self.value, list) else [self.value or (df.columns[0] if len(df.columns) else None)]
        _need(df, *values)
        row = df.iloc[0] if len(df) else None

        def nth(x, i):
            return x[i] if isinstance(x, list) else x

        out["items"] = [{
            "label": _col_or_text(df, nth(self.label, i), row) if self.label is not None else str(v).replace("_", " ").capitalize(),
            "value": plain(row[v]) if row is not None else None,
            "caption": _col_or_text(df, nth(self.caption, i), row),
            "format": nth(self.format, i),
        } for i, v in enumerate(values)]
        return out


@dataclass
class Chart(Block):
    """A chart. `x` is the category or time column, `y` one column or a
    list. With `series` (long data: one row per x and series) the server
    pivots it into one line/bar per series value. `option` is a raw ECharts
    option (JSON only) merged over the generated one, for anything else."""

    data: Any = None
    kind: str = "bar"
    x: str | None = None
    y: str | list[str] | None = None
    series: str | None = None
    stack: bool = False
    horizontal: bool = False
    height: int = 240
    format: str | None = None
    option: dict | None = None

    def to_json(self, warnings):
        if self.kind not in CHART_KINDS:
            raise WidgetError(f"Chart kind must be one of {', '.join(CHART_KINDS)}, not {self.kind!r}")
        out = self._base("chart")
        df = frame(self.data)
        ys = self.y if isinstance(self.y, list) else ([self.y] if self.y else [])
        if self.x is None and len(df.columns):
            self.x = df.columns[0]
        if not ys:
            ys = [c for c in df.columns if c not in (self.x, self.series)][:1]
        _need(df, self.x, self.series, *ys)
        for col in (self.emit or {}).values():
            if col not in (self.x, *ys):
                raise WidgetError(f"Chart emit: {col!r} must be the chart's x or y column")
        if self.series:
            df = (df.pivot_table(index=self.x, columns=self.series, values=ys[0], aggfunc="sum", sort=False)
                  .reset_index())
            df.columns = [str(c) for c in df.columns]
            ys = [c for c in df.columns if c != str(self.x)]
            x = str(self.x)
        else:
            x = self.x
        df = _cap(df, CHART_POINTS, f"chart {self.title or ''}".strip(), warnings)
        cols = [x, *ys]
        out.update({"kind": self.kind, "x": x, "y": ys, "stack": self.stack, "horizontal": self.horizontal,
                    "height": int(self.height), "format": self.format,
                    "data": {"columns": cols, "rows": _rows(df, cols)},
                    "option": plain(self.option) if self.option else None})
        return out


@dataclass
class Table(Block):
    """A table. `columns` picks and orders columns (a list) or also renames
    them ({column: label}); `format` maps columns to number formats."""

    data: Any = None
    columns: list[str] | dict[str, str] | None = None
    format: dict[str, str] | None = None
    page_size: int = 10

    def to_json(self, warnings):
        out = self._base("table")
        df = frame(self.data)
        if isinstance(self.columns, dict):
            cols, labels = list(self.columns), self.columns
        else:
            cols, labels = list(self.columns or df.columns), {}
        hidden = [c for c in (self.emit or {}).values() if c not in cols]
        _need(df, *cols, *hidden)
        df = _cap(df, TABLE_ROWS, f"table {self.title or ''}".strip(), warnings)
        fmt = self.format or {}
        out.update({
            "columns": [{"key": c, "label": labels.get(c, str(c).replace("_", " ").capitalize()),
                         "format": fmt.get(c)} for c in cols] + [{"key": c, "hidden": True} for c in hidden],
            "rows": _rows(df, cols + hidden), "page_size": int(self.page_size)})
        return out


TILE_KINDS = ("points", "heatmap", "hexagons", "line", "fill")


@dataclass
class Tiles:
    """Vector tiles from a registered tile server (`playgroundctl add-tiles`),
    drawn by the viewer's browser, as one overlay of a Map. Or, with server
    "curated", every row of a registered curated parquet (dataset(...) in
    widgets/datasets.py) as dots, cut into tiles by the widget server:

        Tiles("curated", "tz_poi_master", filters={"outlet_type": "Bar"}, color="outlet_type",
              colors={...}, label="outlet_type", popup=["channel"], emit={"poi_id": "poi_id"})

        Map(overlays=[Tiles("martin", "locations_heatmap_tile", kind="heatmap", filters={"admin_1": "Gauteng"}),
                      Tiles("martin", "locations_tile", minzoom=14, label="name", popup=["outlet_type"])])

    - kind: points (circles), heatmap, hexagons, line or fill. hexagons draws a heatmap
      source's H3 cells (points with h3_index, like Martin's locations_heatmap_tile) as
      their outlines, coloured by `weight` (e.g. "count") from light to dark relative to
      the busiest cell in view; where the source sends single points instead (Martin from
      zoom 13) they are grouped into finer cells in the browser. A click shows the count.
    - filters: the tile server's query parameters (Martin: admin_1, outlet_category, ...)
    - color: one colour, or a feature property with `colors={value: colour}`
    - weight: for heatmaps, a numeric property (e.g. "count"); log-scaled
    - label / popup: properties shown when a feature is clicked (which also
      fires pg-widget:select with the feature's properties, e.g. its id)
    - drill: a tile query parameter (Martin boundaries: "parent_id"); clicking a
      feature that has children reloads every overlay with drill= set to its
      id and zooms to it, with a breadcrumb back up
    - paint / filter: raw MapLibre paint properties and filter expression
    """

    server: str
    source: str
    kind: str = "points"
    filters: dict | None = None
    layer: str | None = None
    color: str | None = None
    colors: dict | None = None
    weight: str | None = None
    minzoom: float | None = None
    maxzoom: float | None = None
    label: str | None = None
    popup: list[str] | tuple = ()
    opacity: float | None = None
    paint: dict | None = None
    filter: list | None = None
    emit: dict | None = None      # {param: feature property}, e.g. {"location_id": "id"}
    drill: str | None = None      # tile query parameter that takes a clicked feature's id

    def to_json(self) -> dict:
        from .. import _bao
        from ..maps import vector_tiles
        from ._errors import SourceUnavailable

        if self.server == "curated":
            return self._dataset_json()
        if self.kind not in TILE_KINDS:
            raise WidgetError(f"Tiles kind must be one of {', '.join(TILE_KINDS)}, not {self.kind!r}")
        try:
            vt = vector_tiles(self.server, self.source, layer=self.layer, **(self.filters or {}))
        except _bao.PlaygroundError as e:
            if "Unknown tile server" in str(e):
                raise SourceUnavailable(self.server, str(e)) from None
            raise WidgetError(str(e)) from None
        url = vt.url
        if current_scope() is not None:
            # A tenant's map never talks to the tile server: the widget server's tile gateway forces the
            # tenant's country (and provinces) onto every request; see the server's tiles route.
            from urllib.parse import quote, urlencode

            q = urlencode({k: v for k, v in (self.filters or {}).items() if v not in (None, "")}, quote_via=quote)
            url = f"{TILE_GATEWAY}/{self.server}/{self.source}/{{z}}/{{x}}/{{y}}" + (f"?{q}" if q else "")
        return {"kind": self.kind, "tiles": [url], "layer": vt.layer, "server": self.server,
                "fields": list(vt.fields), "filters": {k: v for k, v in (self.filters or {}).items() if v not in (None, "")},
                "source": self.source, "color": self.color, "colors": plain(self.colors) if self.colors else None,
                "weight": self.weight, "minzoom": self.minzoom, "maxzoom": self.maxzoom, "label": self.label,
                "popup": list(self.popup), "opacity": self.opacity, "paint": plain(self.paint) if self.paint else None,
                "filter": plain(self.filter) if self.filter else None, "emit": dict(self.emit) if self.emit else None,
                "drill": self.drill}

    def _dataset_json(self) -> dict:
        """Tiles("curated", <dataset>): a registered curated parquet, cut into tiles by the widget server."""
        from urllib.parse import urlencode

        from ._datasets import find

        ds = find(self.source)
        if ds is None:
            raise WidgetError(f"no dataset {self.source!r}: register it with dataset(...) in widgets/datasets.py "
                              "(the curated parquet's path, id/lat/lon columns, properties and filters)")
        if self.kind != "points":
            raise WidgetError(f"Tiles('curated', ...) draws points; kind {self.kind!r} isn't available for datasets")
        if self.drill or self.weight or self.layer:
            raise WidgetError("Tiles('curated', ...) takes no drill, weight or layer")
        color = self.color if self.color in ds.fields else None
        if self.color and color is None and not self.color.startswith(("#", "rgb")):
            raise WidgetError(f"color {self.color!r}: a colour, or one of {ds.name}'s properties: {', '.join(ds.fields)}")
        asked = [c for c in [self.label, *self.popup, *(self.emit or {}).values()] if c]
        unknown = sorted({c for c in asked if c not in ds.fields})
        if unknown:
            raise WidgetError(f"{ds.name} has no property {', '.join(unknown)} (it has {', '.join(ds.fields)}; "
                              "a column becomes available by adding it to the dataset's properties)")
        filters = {k: v for k, v in (self.filters or {}).items() if v not in (None, "", [], ())}
        bad = sorted(set(filters) - set(ds.filters))
        if bad:
            raise WidgetError(f"{ds.name} can't be filtered on {', '.join(bad)} (its filters: {', '.join(ds.filters) or 'none'})")
        pairs = [(k, str(v)) for k, vs in sorted(filters.items()) for v in (vs if isinstance(vs, (list, tuple, set)) else [vs])]
        fields = list(dict.fromkeys(asked))
        pairs += [("f", ",".join(fields))] if fields else []
        pairs += [("c", color)] if color else []
        url = f"{TILE_GATEWAY}/curated/{ds.name}/{{z}}/{{x}}/{{y}}" + (f"?{urlencode(pairs)}" if pairs else "")
        return {"kind": "points", "tiles": [url], "layer": "points", "server": "curated", "dataset": ds.name,
                "id_field": ds.id, "low_zoom": ds.low_zoom, "fields": list(ds.fields),
                "filters": {k: (list(v) if isinstance(v, (list, tuple, set)) else v) for k, v in filters.items()},
                "source": ds.name, "color": self.color, "colors": plain(self.colors) if self.colors else None,
                "weight": None, "minzoom": self.minzoom, "maxzoom": self.maxzoom, "label": self.label,
                "popup": list(self.popup), "opacity": self.opacity, "paint": plain(self.paint) if self.paint else None,
                "filter": plain(self.filter) if self.filter else None, "emit": dict(self.emit) if self.emit else None,
                "drill": None}


@dataclass
class Map(Block):
    """Points from `lat`/`lon` columns, or shapes from a `geometry` column
    (shapely or GeoJSON). `label` names each feature, `color` colours by a
    column's values, `popup` lists extra columns shown on click. `overlays`
    adds vector tiles from registered tile servers (see Tiles). `layers`
    adds raw MapLibre layers over the sources "points" and "shapes".
    `center=(lon, lat)` and `zoom` set the view when there's no data to fit.
    `fullscreen=False` leaves out the full-screen button (on by default).
    `draw="area"` adds a draw tool: a drawn shape is emitted as that param,
    as "lon lat,lon lat,..." (and every other param the map emits is cleared)."""

    data: Any = None
    lat: str | None = None
    lon: str | None = None
    geometry: str | None = None
    label: str | None = None
    color: str | None = None
    popup: list[str] | tuple = ()
    layers: list[dict] | tuple = ()
    overlays: list | tuple = ()
    center: tuple | list | None = None
    bounds: tuple | list | None = None      # (west, south, east, north): fit the view to it when the data doesn't
    draw: str | None = None
    fullscreen: bool = True        # a button that shows the map on the whole screen (Esc returns)
    height: int = 320
    zoom: float | None = None

    def to_json(self, warnings):
        out = self._base("map")
        df = frame(self.data)
        points, shapes = [], []
        if len(df):
            if self.geometry is None and (self.lat is None or self.lon is None):
                lower = {str(c).lower(): c for c in df.columns}
                self.lat = self.lat or next((lower[c] for c in ("lat", "latitude", "start_latitude") if c in lower), None)
                self.lon = self.lon or next((lower[c] for c in ("lon", "lng", "longitude", "start_longitude")
                                             if c in lower), None)
                if self.lat is None or self.lon is None:
                    self.geometry = "geometry" if "geometry" in df.columns else None
            _need(df, self.lat if self.geometry is None else None, self.lon if self.geometry is None else None,
                  self.geometry, self.label, self.color, *self.popup, *(self.emit or {}).values())
            df = _cap(df, MAP_FEATURES, f"map {self.title or ''}".strip(), warnings)
            for _, row in df.iterrows():
                props = {"label": plain(row[self.label]) if self.label else None,
                         "color": plain(row[self.color]) if self.color else None,
                         "popup": [[str(c), plain(row[c])] for c in self.popup],
                         **({"params": self._emitted(row)} if self.emit else {})}
                if self.geometry is not None:
                    geom = row[self.geometry]
                    if geom is None:
                        continue
                    if isinstance(geom, (bytes, bytearray, memoryview)):
                        import shapely

                        geom = shapely.from_wkb(bytes(geom))
                    gj = plain(geom.__geo_interface__ if hasattr(geom, "__geo_interface__") else geom)
                    (points if gj.get("type") == "Point" else shapes).append(
                        {"type": "Feature", "geometry": gj, "properties": props})
                else:
                    lat, lon = plain(row[self.lat]), plain(row[self.lon])
                    if lat is None or lon is None:
                        continue
                    points.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                                   "properties": props})
        from ..maps import basemap

        out.update({"points": {"type": "FeatureCollection", "features": points},
                    "shapes": {"type": "FeatureCollection", "features": shapes},
                    "layers": plain(list(self.layers)), "height": int(self.height), "zoom": self.zoom,
                    "overlays": [o.to_json() for o in self.overlays],
                    "center": [float(self.center[0]), float(self.center[1])] if self.center else None,
                    "bounds": _bounds(self.bounds),
                    "draw": self.draw,
                    "fullscreen": bool(self.fullscreen),
                    "colored": self.color is not None,
                    "basemap": {s: {"tiles": b.tiles, "attribution": b.attribution, "provider": b.provider}
                                for s in ("light", "dark") for b in [basemap(s)]}})
        return out


def _bounds(b):
    if b is None:
        return None
    try:
        w, s_, e, n = (float(x) for x in b)
    except (TypeError, ValueError):
        raise WidgetError("Map bounds is (west, south, east, north) in degrees") from None
    if not (-180 <= w < e <= 180 and -90 <= s_ < n <= 90):
        raise WidgetError(f"Map bounds {b!r}: west < east and south < north, in degrees")
    return [[w, s_], [e, n]]


@dataclass
class Empty(Block):
    """Nothing to show, and why: `Empty("No outlets in this area")`. A render whose blocks are all Empty (or
    whose data blocks all came back without rows) is marked empty, so a host page can hide the widget
    (`empty="hide"`, `data-state="empty"`, or `empty` in the loaded event) or show the message."""

    message: str = "Nothing to show."
    span: int | str = field(default="full", kw_only=True)

    def to_json(self, warnings):
        out = self._base("empty")
        out["message"] = str(self.message)
        return out


@dataclass
class Text(Block):
    """Text in a small, safe markdown subset: paragraphs, **bold**, *italic*,
    `code`, "- " lists and [links](https://...)."""

    markdown: str = ""
    span: int | str = field(default="full", kw_only=True)

    def to_json(self, warnings):
        out = self._base("text")
        out["markdown"] = str(self.markdown)
        return out


@dataclass
class List(Block):
    """A list of items, one per row: `label` (column), with optional
    `subtitle`, `value` and `badge` columns. Also importable as `Items`."""

    data: Any = None
    label: str | None = None
    subtitle: str | None = None
    value: str | None = None
    badge: str | None = None
    format: str | None = None
    limit: int = 50

    def to_json(self, warnings):
        out = self._base("list")
        df = frame(self.data)
        label = self.label or (df.columns[0] if len(df.columns) else None)
        _need(df, label, self.subtitle, self.value, self.badge, *(self.emit or {}).values())
        df = _cap(df, min(self.limit, LIST_ITEMS), f"list {self.title or ''}".strip(), warnings)
        out["format"] = self.format
        out["items"] = [{"label": plain(r[label]),
                         "subtitle": plain(r[self.subtitle]) if self.subtitle else None,
                         "value": plain(r[self.value]) if self.value else None,
                         "badge": plain(r[self.badge]) if self.badge else None,
                         **({"params": self._emitted(r)} if self.emit else {})} for _, r in df.iterrows()]
        return out


Items = List


@dataclass
class Carousel(Block):
    """Images, one row each, shown one at a time: arrows, thumbnails,
    swiping and the arrow keys move between them. `src` is a column of
    image URLs (https only: other rows are left out, with a warning) and
    `caption` an optional column of text under each. `fit` is "cover"
    (fill the frame, cropping) or "contain" (whole image). The viewer's
    browser loads the images straight from where they are, so the page's
    CSP must allow their hosts in img-src (the layout lists them as
    `image_hosts`). With `emit`, clicking the image selects its row."""

    data: Any = None
    src: str | None = None
    caption: str | None = None
    height: int = 320
    fit: str = "cover"
    span: int | str = field(default="full", kw_only=True)

    def to_json(self, warnings):
        if self.fit not in ("cover", "contain"):
            raise WidgetError(f"Carousel fit must be 'cover' or 'contain', not {self.fit!r}")
        out = self._base("carousel")
        df = frame(self.data)
        src = self.src or (df.columns[0] if len(df.columns) else None)
        _need(df, src, self.caption, *(self.emit or {}).values())
        what = f"carousel {self.title}" if self.title else "carousel"
        ok = df[src].map(lambda v: isinstance(v, str) and v.startswith("https://") and " " not in v) if len(df) else []
        if len(df) and not ok.all():
            warnings.append(f"{what}: left out {int((~ok).sum())} image(s) without an https URL")
            df = df[ok]
        df = _cap(df, CAROUSEL_IMAGES, what, warnings)
        out.update(height=int(self.height), fit=self.fit)
        out["items"] = [{"src": r[src], "caption": plain(r[self.caption]) if self.caption else None,
                         **({"params": self._emitted(r)} if self.emit else {})} for _, r in df.iterrows()]
        return out


@dataclass
class Layout:
    """Blocks in a grid of `columns` columns (default: the widget's)."""

    blocks: list
    columns: int | None = None


def blocks_json(result: Any, columns: int, warnings: list[str]) -> tuple[list[dict], int]:
    """What a widget function returned, as (block JSON list, column count)."""
    if isinstance(result, Layout):
        columns = result.columns or columns
        result = result.blocks
    if result is None:
        result = []
    if isinstance(result, Block):
        result = [result]
    if not isinstance(result, (list, tuple)):
        raise WidgetError(f"a widget returns a block, a list of blocks or Layout(...), not {type(result).__name__}")
    out = []
    for b in result:
        if not isinstance(b, Block):
            raise WidgetError(f"not a block: {type(b).__name__} (use Kpi, Chart, Table, Map, Text, List or Carousel)")
        out.append(b.to_json(warnings))
    return out, columns


__all__ = ["Block", "Carousel", "Chart", "Empty", "Items", "Kpi", "Layout", "List", "Map", "Table", "Text", "Tiles",
           "WidgetDataTooLarge"]
