"""The tile gateway: only sources with a tile_scope, only their parameters, the tenant's grants forced
whatever the page asks, and checked parameters only with granted values."""

import pytest

from playground_helpers import widgets as w
from playground_widgets_server.tilegate import Refused, scoped_query

RULE = w.tile_scope("tiles", "sites", params=["zoom_hint"], force={"region": "region"}, check={"kind": "site_kind"})
ONE = w.Scope(tenant="t", grants={"region": ("north",), "site_kind": ("depot",)})
TWO = w.Scope(tenant="t2", grants={"region": ("north", "south"), "site_kind": ("*",)})
ALL = w.Scope(tenant="t3", grants={"region": ("*",)})
NONE = w.Scope(tenant="t4", grants={"site_kind": ("depot",)})


def status(fn) -> int:
    with pytest.raises(Refused) as e:
        fn()
    return e.value.status


def test_a_source_without_a_tile_scope_is_not_served_to_tenants():
    assert status(lambda: scoped_query(None, {}, ONE)) == 404


def test_the_tenants_only_value_is_forced():
    assert scoped_query(RULE, {"region": "south"}, ONE) == {"region": "north"}
    assert scoped_query(RULE, {}, ONE) == {"region": "north"}


def test_with_several_values_the_page_picks_one_of_them():
    assert scoped_query(RULE, {"region": "south"}, TWO) == {"region": "south"}
    assert status(lambda: scoped_query(RULE, {}, TWO)) == 403
    assert status(lambda: scoped_query(RULE, {"region": "east"}, TWO)) == 403


def test_star_leaves_the_page_free_and_no_grant_refuses():
    assert scoped_query(RULE, {"region": "east"}, ALL) == {"region": "east"}
    assert scoped_query(RULE, {}, ALL) == {}
    assert status(lambda: scoped_query(RULE, {"region": "north"}, NONE)) == 403


def test_checked_parameters_and_unknown_ones():
    assert scoped_query(RULE, {"kind": "depot", "zoom_hint": "3"}, ONE) == {"kind": "depot", "region": "north",
                                                                           "zoom_hint": "3"}
    assert status(lambda: scoped_query(RULE, {"kind": "shop"}, ONE)) == 403
    assert scoped_query(RULE, {"kind": "shop", "region": "north"}, TWO)["kind"] == "shop"      # "*"
    assert status(lambda: scoped_query(RULE, {"sql": "x"}, ONE)) == 400


def test_a_gallery_preview_takes_its_tiles_from_the_gallery_route():
    from playground_widgets_server.tilegate import for_preview

    base = "https://widgets.example.test"
    layout = {"blocks": [{"type": "map", "overlays": [
        {"tiles": [f"{base}/api/v1/tiles/tiles/sites/{{z}}/{{x}}/{{y}}?kind=depot"]},
        {"tiles": [f"{base}/api/v1/tiles/tiles/areas/{{z}}/{{x}}/{{y}}"]},
        {"tiles": ["https://tiles.example/sites/{z}/{x}/{y}"]}]}]}
    out = for_preview(layout, base + "/", "acme", "jaco/branch")
    assert [o["tiles"][0] for o in out["blocks"][0]["overlays"]] == [
        f"{base}/gallery-api/v1/tiles/tiles/sites/{{z}}/{{x}}/{{y}}?kind=depot&_tenant=acme&_ref=jaco%2Fbranch",
        f"{base}/gallery-api/v1/tiles/tiles/areas/{{z}}/{{x}}/{{y}}?_tenant=acme&_ref=jaco%2Fbranch",
        "https://tiles.example/sites/{z}/{x}/{y}"]          # not the gateway: left alone
    assert layout["blocks"][0]["overlays"][0]["tiles"][0].startswith(f"{base}/api/v1/tiles/")   # cached copy untouched
