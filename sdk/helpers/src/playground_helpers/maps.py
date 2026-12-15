"""Basemap tiles for maps in notebooks and apps.

The viewer's browser loads the tiles, not the pod (pods have no internet), so
a map needs nothing from the cluster but the tile address:

    fig = px.scatter_map(df, lat="lat", lon="lon", map_style="white-bg")
    fig.update_layout(map_layers=[basemap().plotly_layer()])

Mapbox when the platform has a Mapbox public token (kv/playground/public/mapbox,
put there at bring-up), CARTO's free tiles otherwise.

Vector tiles from registered tile servers (`playgroundctl add-tiles`, e.g. a
Martin or pg_tileserv server) go on top, also fetched by the browser:

    t = vector_tiles("tiles", "stations", region="north")
    fig.update_layout(map_layers=[basemap().plotly_layer(), t.plotly_layer(color="#007BC2")])
"""

from __future__ import annotations

from dataclasses import dataclass

from . import _bao, _config
from .credentials import _cached

MAPBOX_KV = "kv/data/playground/public/mapbox"
BASEMAP_TTL = 300.0

_CARTO = {"light": "light_all", "dark": "dark_all"}
_CARTO_ATTRIBUTION = "© OpenStreetMap contributors © CARTO"
_MAPBOX_ATTRIBUTION = "© Mapbox © OpenStreetMap contributors"


@dataclass(frozen=True)
class Basemap:
    provider: str          # mapbox | carto
    tiles: list[str]       # XYZ raster tile URLs, 256 px tiles at 2x
    attribution: str

    def plotly_layer(self, **overrides) -> dict:
        """A plotly `map_layers` entry: the tiles under the traces."""
        return {"below": "traces", "sourcetype": "raster", "source": self.tiles,
                "sourceattribution": self.attribution, **overrides}


def _mapbox() -> dict | None:
    def fetch():
        try:
            data = _bao.read(MAPBOX_KV)["data"]["data"]
        except _bao.PlaygroundError:
            data = None     # no token registered, or an older policy: use CARTO
        return data, BASEMAP_TTL
    return _cached("basemap:mapbox", fetch)


def basemap(style: str = "light", *, provider: str | None = None) -> Basemap:
    """Raster basemap tiles. `style` is light or dark; `provider` forces
    mapbox or carto (default: Mapbox if the platform has a token)."""
    if style not in _CARTO:
        raise ValueError("style must be 'light' or 'dark'")
    mapbox = _mapbox() if provider in (None, "mapbox") else None
    if mapbox and mapbox.get("token"):
        style_path = mapbox.get(f"style_{style}") or f"mapbox/{style}-v11"
        url = (f"https://api.mapbox.com/styles/v1/{style_path}/tiles/256/{{z}}/{{x}}/{{y}}@2x"
               f"?access_token={mapbox['token']}")
        return Basemap("mapbox", [url], _MAPBOX_ATTRIBUTION)
    if provider == "mapbox":
        raise _bao.PlaygroundError("The platform has no Mapbox token (kv/playground/public/mapbox).")
    return Basemap("carto", [f"https://{s}.basemaps.cartocdn.com/{_CARTO[style]}/{{z}}/{{x}}/{{y}}@2x.png"
                             for s in "abcd"], _CARTO_ATTRIBUTION)


# --- vector tiles from registered tile servers --------------------------------------

TILES_KV = "kv/data/playground/public/tiles"


@dataclass(frozen=True)
class VectorTiles:
    server: str
    source: str
    url: str               # XYZ template, filters included
    layer: str             # the source layer to draw
    fields: tuple = ()
    private: bool = False  # an in-cluster server (add-tiles --upstream): its tiles come only through the widget server

    def plotly_layer(self, type: str = "circle", color: str = "#007BC2", **overrides) -> dict:
        """A plotly `map_layers` entry drawing this source (circle, line or fill)."""
        layer = {"sourcetype": "vector", "source": [self.url], "sourcelayer": self.layer, "type": type,
                 "color": color, "below": "traces"}
        if type == "circle":
            layer["circle"] = {"radius": 3}
        layer.update(overrides)
        return layer


def tile_servers() -> dict:
    """Registered tile servers: {name: {"url", "sources": {source: {"layers", "fields", ...}}}}."""
    def fetch():
        try:
            data = _bao.read(TILES_KV)["data"]["data"].get("servers", {})
        except _bao.PlaygroundError:
            data = {}
        return data, BASEMAP_TTL
    return _cached("tiles:servers", fetch)


def vector_tiles(server: str, source: str, *, layer: str | None = None, **filters) -> VectorTiles:
    """The tile URL of `source` on a registered tile server, with query
    filters as the tile server takes them (e.g. region="north"). Raises PlaygroundError for an
    unknown server or source."""
    from urllib.parse import quote, urlencode

    servers = tile_servers()
    if server not in servers:
        raise _bao.PlaygroundError(f"Unknown tile server {server!r}; registered: {', '.join(servers) or 'none'} "
                                   "(playgroundctl add-tiles)")
    info = servers[server]
    src = info["sources"].get(source)
    if src is None:
        raise _bao.PlaygroundError(f"Tile server {server!r} has no source {source!r}; it has "
                                   f"{', '.join(sorted(info['sources']))}")
    layers = src.get("layers") or []
    layer = layer or (layers[0] if layers else source)
    if layers and layer not in layers:
        raise _bao.PlaygroundError(f"{server}/{source} has layers {', '.join(layers)}, not {layer!r}")
    query = urlencode({k: v for k, v in filters.items() if v not in (None, "")}, quote_via=quote)
    private = bool(info.get("private"))
    # A private server has no address outside the cluster: browsers get its tiles from the widget server, which
    # checks who asks (an embed key and, for a tenant, its grants; or a signed-in gallery session).
    base = f"{widgets_url()}/api/v1/tiles/{server}" if private else info["url"]
    url = f"{base}/{source}/{{z}}/{{x}}/{{y}}" + (f"?{query}" if query else "")
    return VectorTiles(server, source, url, layer, tuple(src.get("fields") or ()), private)


def widgets_url() -> str:
    """The widget server's public address."""
    import os

    return os.environ.get("PLAYGROUND_WIDGETS_URL", f"https://widgets.{_config.domain()}").rstrip("/")
