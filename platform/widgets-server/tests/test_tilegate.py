"""The tile gateway: only Martin's function sources, only their parameters, the tenant's country (and
provinces) forced whatever the page asks, and only the tenant's location types."""

import pytest

from playground_helpers import widgets as w
from playground_widgets_server.tilegate import Refused, scoped_query

ZA = w.Scope(tenant="t", countries=("ZA",), country_names={"ZA": "South Africa"}, admin_1=("Gauteng",),
             location_types=("bar",), location_type_names=("Bar",), fields=("*",))
TWO = w.Scope(tenant="t2", countries=("ZA", "KE"), country_names={"ZA": "South Africa", "KE": "Kenya"},
              location_types=("*",), fields=("*",))


def test_the_tenants_country_and_province_are_forced():
    assert scoped_query("locations_tile", {"admin_0": "Kenya", "admin_1": "Nairobi"}, ZA) == {
        "admin_0": "South Africa", "admin_1": "Gauteng"}
    assert scoped_query("boundaries_africa_tile", {"country": "Kenya"}, ZA) == {"country": "South Africa"}


def test_with_several_countries_the_page_picks_one_of_them():
    assert scoped_query("locations_tile", {"admin_0": "Kenya"}, TWO)["admin_0"] == "Kenya"
    with pytest.raises(Refused) as e:
        scoped_query("locations_tile", {"admin_0": "Nigeria"}, TWO)
    assert (e.value.status, e.value.code) == (403, "out_of_scope")


def test_raw_tables_unknown_parameters_and_other_types_are_refused():
    for source, params, status in [("customer_locations", {}, 404), ("locations", {}, 404),
                                   ("locations_tile", {"evil": "1"}, 400),
                                   ("locations_tile", {"outlet_type": "Spaza or Tuck Shop"}, 403)]:
        with pytest.raises(Refused) as e:
            scoped_query(source, params, ZA)
        assert e.value.status == status
    assert scoped_query("locations_tile", {"outlet_type": "Bar"}, ZA)["outlet_type"] == "Bar"


def test_a_gallery_preview_takes_its_tiles_from_the_gallery_route():
    from playground_widgets_server.tilegate import for_preview

    base = "https://widgets.playground.localhost"
    layout = {"blocks": [{"type": "map", "overlays": [
        {"tiles": [f"{base}/api/v1/tiles/martin/locations_tile/{{z}}/{{x}}/{{y}}?admin_1=Gauteng"]},
        {"tiles": [f"{base}/api/v1/tiles/martin/boundaries_africa_tile/{{z}}/{{x}}/{{y}}"]},
        {"tiles": ["https://tiles.example/locations_tile/{z}/{x}/{y}"]}]}]}
    out = for_preview(layout, base + "/", "playground:demo-brewing")
    assert [o["tiles"][0] for o in out["blocks"][0]["overlays"]] == [
        f"{base}/gallery-api/v1/tiles/martin/locations_tile/{{z}}/{{x}}/{{y}}?admin_1=Gauteng&_tenant=playground%3Ademo-brewing",
        f"{base}/gallery-api/v1/tiles/martin/boundaries_africa_tile/{{z}}/{{x}}/{{y}}?_tenant=playground%3Ademo-brewing",
        "https://tiles.example/locations_tile/{z}/{x}/{y}"]          # not the gateway: left alone
    assert layout["blocks"][0]["overlays"][0]["tiles"][0].startswith(f"{base}/api/v1/tiles/")   # cached copy untouched
