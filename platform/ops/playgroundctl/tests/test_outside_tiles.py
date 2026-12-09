"""The egress proxy's allow-list includes the registered tile servers' hosts."""

from playgroundctl import outside


def test_tile_hosts_are_the_servers_host_names():
    servers = {"internal": {"url": "https://tiles.int.example.com"},
               "other": {"url": "https://maps.example.org:8443/martin"},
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
