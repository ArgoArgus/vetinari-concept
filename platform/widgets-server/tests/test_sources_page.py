"""The gallery's Sources page: what is connected, the widgets whose code reads each, and what widgets name
that isn't connected."""

from playground_widgets_server.api.widgets import sources_page

AVAIL = {"sources": ["demo"], "stores": ["demo"], "tiles": ["demo-tiles"], "connections": {
    "sources": [{"name": "demo", "kind": "postgres", "where": "demo-db-rw.vetinari.svc:5432/demo", "description": "d"}],
    "stores": [{"name": "demo", "kind": "s3", "where": "http://seaweedfs-s3.vetinari.svc:8333/demo", "description": "d"}],
    "tiles": [{"name": "demo-tiles", "kind": "vector tiles", "where": "http://martin", "description": "", "private": True,
               "sources": ["demo_locations"]}]}}
WIDGETS = {
    "card": {"uses": {"sources": ["demo"], "stores": [], "tiles": [], "optional": []}, "requires": []},
    "map": {"uses": {"sources": ["demo"], "stores": [], "tiles": ["demo-tiles"], "optional": ["weather"]}, "requires": []},
    "lake": {"uses": {"sources": [], "stores": ["lake"], "tiles": [], "optional": []}, "requires": ["crm"]},
    "plain": {"uses": {"sources": [], "stores": [], "tiles": [], "optional": []}},
}


def test_each_connection_lists_the_widgets_reading_it_and_the_rest_are_missing():
    p = sources_page(WIDGETS, AVAIL)
    assert [(c["name"], c["kind"], c["widgets"]) for c in p["sources"]] == [("demo", "postgres", ["card", "map"])]
    assert p["stores"][0]["widgets"] == [] and p["tiles"][0]["widgets"] == ["map"]
    assert "password" not in str(p) and "secret" not in str(p)
    assert p["missing"] == [{"kind": "sources", "name": "crm", "widgets": ["lake"]},
                            {"kind": "sources", "name": "weather", "widgets": ["map"]},
                            {"kind": "stores", "name": "lake", "widgets": ["lake"]}]
