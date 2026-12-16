"""How widgets connect: names emitted and taken, ids that can be fed, one name one meaning."""

from playground_helpers.widgets._connect import connection_problems


def p(name, type="string", **kw):
    return {"name": name, "type": type, "choices": kw.get("choices"), "has_lookup": kw.get("lookup", False),
            "scope": kw.get("scope"), "required": kw.get("required", False)}


def w(name, params=(), emits=(), kind=None):
    return {"name": name, "module": f"{name}.py", "kind": kind, "emits": list(emits), "params": list(params)}


def msgs(widgets):
    return [x["error"] for x in connection_problems({x["name"]: x for x in widgets})]


def test_a_well_connected_set_is_clean():
    assert msgs([w("map", [p("region", choices=["n"])], emits=["station_id"], kind="picker"),
                 w("card", [p("station_id", lookup=True, scope="station")], kind="detail"),
                 w("trend", [p("station_id", lookup=True, scope="station")], kind="detail")]) == []


def test_an_emitted_name_nobody_takes_says_what_was_meant():
    m = msgs([w("map", emits=["stationid"], kind="picker"), w("card", [p("station_id", lookup=True)], kind="detail")])
    assert any("emits 'stationid', but no widget takes" in x and "did you mean 'station_id'" in x for x in m)


def test_an_id_nothing_can_feed():
    m = msgs([w("card", [p("order_id")], kind="detail")])
    assert any("takes 'order_id', but no widget emits it and it has no lookup" in x for x in m)
    assert msgs([w("card", [p("order_id", lookup=True)], kind="detail")]) == []          # a lookup feeds it
    assert msgs([w("list", emits=["order_id"], kind="picker"), w("card", [p("order_id")], kind="detail")]) == []


def test_kinds_say_what_they_do():
    m = msgs([w("picker", kind="picker"), w("detail", [p("region")], kind="detail")])
    assert any("is a picker but emits nothing" in x for x in m)
    assert any("is a detail widget but takes no id" in x for x in m)


def test_one_name_one_meaning():
    m = msgs([w("a", [p("station_id", "uuid", lookup=True, scope="station")], kind="detail"),
              w("b", [p("station_id", "string", lookup=True)], kind="detail")])
    assert any("'station_id' has a different type" in x for x in m)
    assert any("'station_id' has a different scope kind" in x for x in m)
