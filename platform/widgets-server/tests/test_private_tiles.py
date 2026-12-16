"""Private tile servers (add-tiles --upstream): no address outside the cluster, so every map's tiles come
through the widget server. Unscoped embeds only for widgets their key may show (?w=), tenants with their grants
forced and only for widgets they're granted, staff through the gallery, and the in-cluster address fetched."""

import asyncio

import pytest
from starlette.testclient import TestClient

from playground_helpers import widgets as w
from starlette.responses import Response

from playground_widgets_server import app as A
from playground_widgets_server.api import tiles as T
from playground_widgets_server import tilegate

SERVERS = {"inside": {"url": "", "upstream": "http://inside.vetinari.svc:3000", "private": True,
                      "sources": {"spots": {"layers": ["spots"]}}},
           "outside": {"url": "https://tiles.example", "sources": {"sites": {"layers": ["sites"]}}}}
HARBOR = w.Scope(tenant="demo:h", grants={"region": ("north",), "widget": ("spots-map",)})


class Embed:
    name = "e"


@pytest.fixture
def client(monkeypatch):
    seen = {}

    async def gate(request, widget=None, **kw):
        seen["gate_widget"] = widget
        return Embed(), "https://page.example"

    async def tenant(request, embed):
        return seen.get("scope")

    async def tile_response(p, params, scope, origin, rev):
        seen.update(server=p["server"], params=params, scope=scope)
        return Response(b"tile", media_type="application/x-protobuf")

    async def revision(ref):
        return None

    import playground_helpers
    monkeypatch.setattr(playground_helpers, "tile_servers", lambda: SERVERS)
    monkeypatch.setattr(T, "_public_gate", gate)
    monkeypatch.setattr(T, "_tenant", tenant)
    monkeypatch.setattr(T, "_tile_response", tile_response)
    monkeypatch.setattr(T, "_revision", revision)
    c = TestClient(A.app, raise_server_exceptions=False)
    c.seen = seen
    return c


def test_an_unscoped_embed_gets_a_private_server_s_tiles_for_a_widget_its_key_may_show(client):
    r = client.get("/api/v1/tiles/inside/spots/1/2/3?region=north&w=spots-map&key=k")
    assert r.status_code == 200 and r.content == b"tile"
    assert client.seen["gate_widget"] == "spots-map"                      # the key must allow that widget
    assert client.seen["params"] == {"region": "north"} and client.seen["scope"] is None


def test_a_private_server_s_tiles_must_name_their_widget(client):
    r = client.get("/api/v1/tiles/inside/spots/1/2/3?key=k")
    assert r.status_code == 400 and r.json()["code"] == "param_invalid"


def test_a_tenant_gets_them_only_for_a_granted_widget_with_its_scope(client):
    client.seen["scope"] = HARBOR
    r = client.get("/api/v1/tiles/inside/spots/1/2/3?w=spots-map&key=k")
    assert r.status_code == 200 and client.seen["scope"] is HARBOR       # the gateway forces its grants
    r = client.get("/api/v1/tiles/inside/spots/1/2/3?w=other-widget&key=k")
    assert r.status_code == 403 and r.json()["code"] == "widget_not_granted"


def test_a_public_server_still_serves_only_tenants_here(client):
    r = client.get("/api/v1/tiles/outside/sites/1/2/3?key=k")
    assert r.status_code == 404


def test_the_gallery_rewrites_private_tiles_to_its_route():
    base = "https://widgets.example.test"
    layout = {"blocks": [{"type": "map", "overlays": [
        {"tiles": [base + "/api/v1/tiles/inside/spots/{z}/{x}/{y}?region=north&w=spots-map"]}]}]}
    out = tilegate.for_gallery(layout, base, None)
    assert out["blocks"][0]["overlays"][0]["tiles"] == [
        base + "/gallery-api/v1/tiles/inside/spots/{z}/{x}/{y}?region=north&w=spots-map"]


def test_the_gateway_fetches_a_private_server_at_its_in_cluster_address(monkeypatch):
    asked = {}

    class Client:
        async def get(self, url, headers=None, extensions=None):
            asked["url"] = url

            class R:
                status_code, content, headers = 200, b"t", {"content-type": "application/x-protobuf"}
            return R()

    monkeypatch.setattr(tilegate, "client", lambda: Client())
    asyncio.run(tilegate.fetch(SERVERS["inside"], "spots", 1, 2, 3, {"region": "north"}))
    assert asked["url"] == "http://inside.vetinari.svc:3000/spots/1/2/3?region=north"
