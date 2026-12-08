"""Basemap tiles: Mapbox with the platform's token, CARTO without."""

import pytest

import playground_helpers as ph

from .conftest import BAO

MAPBOX = f"{BAO}/v1/kv/data/playground/public/mapbox"


def test_mapbox_when_token(notebook, requests_mock):
    requests_mock.get(MAPBOX, json={"data": {"data": {
        "token": "pk.abc.def", "style_light": "mapbox/light-v11", "style_dark": "acme/dark1"}}})
    b = ph.basemap()
    assert b.provider == "mapbox"
    assert b.tiles == ["https://api.mapbox.com/styles/v1/mapbox/light-v11/tiles/256/{z}/{x}/{y}@2x"
                       "?access_token=pk.abc.def"]
    assert "acme/dark1" in ph.basemap("dark").tiles[0]
    layer = b.plotly_layer(opacity=0.9)
    assert layer["sourcetype"] == "raster" and layer["below"] == "traces" and layer["opacity"] == 0.9
    assert "Mapbox" in layer["sourceattribution"]


@pytest.mark.parametrize("status", [403, 404])
def test_carto_without_token(notebook, requests_mock, status):
    requests_mock.get(MAPBOX, status_code=status)
    b = ph.basemap("dark")
    assert b.provider == "carto" and len(b.tiles) == 4
    assert b.tiles[0] == "https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png"
    with pytest.raises(ph.PlaygroundError):
        ph.basemap(provider="mapbox")


def test_forced_carto_skips_openbao(notebook, requests_mock):
    m = requests_mock.get(MAPBOX, json={"data": {"data": {"token": "pk.a.b"}}})
    assert ph.basemap(provider="carto").provider == "carto"
    assert not m.called
    with pytest.raises(ValueError):
        ph.basemap("satellite")
