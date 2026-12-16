"""Dataset tiles on the widget server: only declared filters and properties, values bound; tenants only for
datasets that declare a scope, which is then forced; the gallery rewrites a render's dataset tiles to its route."""

import pytest
from starlette.requests import Request

from playground_helpers import widgets as w
from playground_helpers.widgets._datasets import Dataset
from playground_widgets_server import tilegate
from playground_widgets_server.api.core import ApiError
from playground_widgets_server.api.tiles import _dataset_query

SITES = Dataset("sites", "sites/sites.parquet", "site_id", "lat", "lon", ("kind", "name", "region"),
                ("kind", "name"))
SCOPED = Dataset("sites", "sites/sites.parquet", "site_id", "lat", "lon", ("kind", "name", "region"),
                 ("kind", "name"), tenant_scope=(("region", "region"), ("site_kind", "kind")))
NORTH = w.Scope(tenant="t", grants={"region": ("north",), "site_kind": ("depot",)})
EVERY = w.Scope(tenant="t2", grants={"region": ("*",), "site_kind": ("*",)})
NO_REGION = w.Scope(tenant="t3", grants={"site_kind": ("*",)})


def req(query: str) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": query.encode(), "headers": []})


def refused(fn) -> tuple[int, str]:
    with pytest.raises(ApiError) as e:
        fn()
    return e.value.status, e.value.code


def test_only_declared_filters_and_properties():
    assert _dataset_query(req("kind=depot&kind=shop&f=name&c=kind&w=x&key=k"), SITES, None) == (
        {"kind": ["depot", "shop"]}, ["name"], "kind")
    assert refused(lambda: _dataset_query(req("lat=1"), SITES, None)) == (400, "param_invalid")
    assert refused(lambda: _dataset_query(req("f=secret"), SITES, None)) == (400, "param_invalid")
    assert refused(lambda: _dataset_query(req("c=lat"), SITES, None)) == (400, "param_invalid")


def test_tenants_are_refused_unless_the_dataset_declares_a_scope():
    assert refused(lambda: _dataset_query(req(""), SITES, NORTH)) == (403, "dataset_not_for_tenants")


def test_a_declared_scope_is_forced():
    filters, _, _ = _dataset_query(req(""), SCOPED, NORTH)
    assert filters == {"region": ["north"], "kind": ["depot"]}
    filters, _, _ = _dataset_query(req("kind=depot&kind=shop"), SCOPED, NORTH)
    assert filters["kind"] == ["depot"]                          # shop isn't the tenant's
    assert refused(lambda: _dataset_query(req("kind=shop"), SCOPED, NORTH)) == (403, "out_of_scope")


def test_star_grants_everything_and_no_grant_refuses():
    filters, _, _ = _dataset_query(req("kind=shop"), SCOPED, EVERY)
    assert filters == {"kind": ["shop"]}
    assert refused(lambda: _dataset_query(req(""), SCOPED, NO_REGION)) == (403, "out_of_scope")


def test_gallery_renders_take_dataset_tiles_from_the_gallery_route_for_the_branch():
    base = "https://widgets.example.test"
    layout = {"blocks": [{"type": "map", "overlays": [
        {"tiles": [base + "/api/v1/tiles/curated/sites/{z}/{x}/{y}?c=kind&w=site-map"]},
        {"tiles": ["https://tiles.example/sites/{z}/{x}/{y}"]}]}]}
    out = tilegate.for_gallery(layout, base, "jaco/branch")
    assert out["blocks"][0]["overlays"][0]["tiles"] == [
        base + "/gallery-api/v1/tiles/curated/sites/{z}/{x}/{y}?c=kind&w=site-map&_ref=jaco%2Fbranch"]
    assert out["blocks"][0]["overlays"][1] == layout["blocks"][0]["overlays"][1]
    assert layout["blocks"][0]["overlays"][0]["tiles"][0].startswith(base + "/api/")      # the cached one unchanged
