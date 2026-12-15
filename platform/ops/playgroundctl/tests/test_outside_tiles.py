"""The egress proxy's allow-list includes the registered tile servers' hosts."""

from playgroundctl import outside


def test_tile_hosts_are_the_servers_host_names():
    servers = {"internal": {"url": "https://tiles.int.example.com"},
               "other": {"url": "https://maps.example.org:8443/tiles"},
               "broken": {"url": ""}}
    assert outside.tile_hosts(servers) == {"tiles.int.example.com", "maps.example.org"}


def test_the_allow_list_has_stores_and_tile_servers(monkeypatch):
    applied = {}

    class Done:
        returncode, stdout = 0, ""

    def run(cmd, stdin=None, check=True):
        if cmd[:2] == ["kubectl", "apply"]:
            import json
            applied.update(json.loads(stdin)["data"])
        return Done()

    monkeypatch.setattr(outside.b, "run", run)
    reg = {"stores": {"partner": {"hosts": ["data-s3.example.com", "bucket.data-s3.example.com"]}}}
    assert outside.apply_allowlist(reg, {"internal": {"url": "https://tiles.int.example.com"}})
    assert applied["domains"].splitlines() == sorted({*outside.ALWAYS_ALLOWED, "data-s3.example.com",
                                                      "bucket.data-s3.example.com", "tiles.int.example.com"})


def test_a_private_server_has_no_public_address_and_takes_only_an_in_cluster_upstream():
    import pytest
    from playgroundctl import backends as b
    from playgroundctl import outside, tiles

    entry = tiles.private_server("demo-tiles", "http://martin-demo.vetinari.svc:3000/", "")
    assert entry["private"] and entry["url"] == "" and entry["upstream"] == "http://martin-demo.vetinari.svc:3000"
    assert outside.tile_hosts({"demo-tiles": entry}) == set()          # nothing for the egress proxy to allow
    for bad in ("https://tiles.example.com", "http://10.0.0.5:3000", "http://martin.svc:3000?x=1", "ftp://m.svc"):
        with pytest.raises(b.CommandError):
            tiles.private_server("x", bad, "")
