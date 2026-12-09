"""Dataset tiles on the widget server: only declared filters and properties, values bound; tenants only for
datasets that declare a scope, which is then forced; the gallery rewrites a render's dataset tiles to its route."""

import pytest
from starlette.requests import Request

from playground_helpers import widgets as w
from playground_helpers.widgets._datasets import Dataset
from playground_widgets_server import tilegate
from playground_widgets_server.app import ApiError, _dataset_query

POI = Dataset("tz_poi", "tz/poi.parquet", "poi_id", "lat", "lon", ("outlet_type", "channel", "country"),
              ("outlet_type", "channel"))
SCOPED = Dataset("tz_poi", "tz/poi.parquet", "poi_id", "lat", "lon", ("outlet_type", "channel", "country"),
                 ("outlet_type", "channel"), tenant_scope=(("countries", "country"), ("location_types", "outlet_type")))
TZ = w.Scope(tenant="t", countries=("TZ",), country_names={"TZ": "Tanzania"}, location_types=("bar",),
             location_type_names=("Bar",), fields=("*",))


def req(query: str) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": query.encode(), "headers": []})


def refused(fn) -> tuple[int, str]:
    with pytest.raises(ApiError) as e:
        fn()
    return e.value.status, e.value.code


def test_only_declared_filters_and_properties():
    assert _dataset_query(req("outlet_type=Bar&outlet_type=Shop&f=channel&c=outlet_type&w=x&key=k"), POI, None) == (
        {"outlet_type": ["Bar", "Shop"]}, ["channel"], "outlet_type")
    assert refused(lambda: _dataset_query(req("lat=1"), POI, None)) == (400, "param_invalid")
    assert refused(lambda: _dataset_query(req("f=secret"), POI, None)) == (400, "param_invalid")
    assert refused(lambda: _dataset_query(req("c=lat"), POI, None)) == (400, "param_invalid")


def test_tenants_are_refused_unless_the_dataset_declares_a_scope():
    assert refused(lambda: _dataset_query(req(""), POI, TZ)) == (403, "dataset_not_for_tenants")


def test_a_declared_scope_is_forced():
    filters, _, _ = _dataset_query(req(""), SCOPED, TZ)
    assert filters == {"country": ["TZ"], "outlet_type": ["Bar"]}
    filters, _, _ = _dataset_query(req("outlet_type=Bar&outlet_type=Shop"), SCOPED, TZ)
    assert filters["outlet_type"] == ["Bar"]                     # Shop isn't the tenant's
    assert refused(lambda: _dataset_query(req("outlet_type=Shop"), SCOPED, TZ)) == (403, "out_of_scope")


def test_gallery_renders_take_dataset_tiles_from_the_gallery_route_for_the_branch():
    base = "https://widgets.playground.localhost"
    layout = {"blocks": [{"type": "map", "overlays": [
        {"tiles": [base + "/api/v1/tiles/curated/tz_poi/{z}/{x}/{y}?c=outlet_type&w=poi-map"]},
        {"tiles": ["https://tiles.example/locations_tile/{z}/{x}/{y}"]}]}]}
    out = tilegate.datasets_for_gallery(layout, base, "jaco/branch")
    assert out["blocks"][0]["overlays"][0]["tiles"] == [
        base + "/gallery-api/v1/tiles/curated/tz_poi/{z}/{x}/{y}?c=outlet_type&w=poi-map&_ref=jaco%2Fbranch"]
    assert out["blocks"][0]["overlays"][1] == layout["blocks"][0]["overlays"][1]
    assert layout["blocks"][0]["overlays"][0]["tiles"][0].startswith(base + "/api/")      # the cached one unchanged
