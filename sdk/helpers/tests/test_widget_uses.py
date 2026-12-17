"""What a widget reads, worked out from its code (_uses.py): the sources, stores and tile servers it names,
also through the repository's own helpers, constants and its parameters' lookups; never the platform's own."""

from playground_helpers import widgets as w

TILES = "lake-tiles"
STORES = ["partner"]


def helper(x):
    return w.query("transit", "select 1 where id = %(x)s", x=x)


def pick(q, limit):
    return w.query("crm", "select id as value, name as label from accounts limit %(n)s", n=limit)


@w.widget(title="t", params={"account_id": w.Param(str, example="1", lookup=pick)})
def many(account_id):
    helper(account_id)
    w.query("curated", "select 1")
    w.query("duckdb", "select * from x", stores=STORES)
    if w.available("weather"):
        w.query("weather", "select 1")
    if w.available("radar"):
        pass
    return w.Map(overlays=[w.Tiles(TILES, "sites"), w.Tiles("curated", "stations")])


@w.widget(title="u", params={})
def none_at_all():
    w.query("curated", "select 1")
    return w.Text("x")


def test_sources_stores_and_tiles_are_found_through_helpers_constants_and_lookups():
    u = many.__widget__.uses()
    assert u == {"sources": ["crm", "transit", "weather"], "stores": ["partner"], "tiles": ["lake-tiles"],
                 "optional": ["radar"]}
    assert many.__widget__.describe()["uses"] == u


def test_the_platforms_own_data_is_not_a_source():
    assert none_at_all.__widget__.uses() == {"sources": [], "stores": [], "tiles": [], "optional": []}
