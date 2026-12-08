"""Datasets drawn as tiles: registration, every point at every zoom, filters, and what Tiles() accepts."""

import duckdb
import pytest

from playground_helpers.widgets import Map, Tiles, WidgetError, dataset, render, widget
from playground_helpers.widgets import _datasets as D

ROWS = 4000
TYPES = ["Bar", "Shop", "Kiosk", "Pharmacy"]


# --- a minimal Mapbox vector tile reader: enough to count features and read their ids and properties ---

def _varint(b, i):
    out = shift = 0
    while True:
        c = b[i]; i += 1
        out |= (c & 0x7F) << shift; shift += 7
        if c < 0x80:
            return out, i


def _fields(b):
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            v, i = _varint(b, i)
        elif wire == 2:
            n, i = _varint(b, i); v = b[i:i + n]; i += n
        elif wire == 1:
            v = b[i:i + 8]; i += 8
        elif wire == 5:
            v = b[i:i + 4]; i += 4
        else:
            raise ValueError(wire)
        yield num, v


def _value(b):
    for num, v in _fields(b):
        if num == 1:
            return v.decode()
        if num in (4, 5, 6):
            return v
        if num == 3:
            import struct
            return struct.unpack("<d", v)[0]
        if num == 7:
            return bool(v)


def features(tile: bytes) -> list[dict]:
    """[{"id": feature id, **properties}] of every feature in every layer."""
    out = []
    for num, layer in _fields(tile):
        if num != 3:
            continue
        keys, values, feats = [], [], []
        for n, v in _fields(layer):
            if n == 3:
                keys.append(v.decode())
            elif n == 4:
                values.append(_value(v))
            elif n == 2:
                feats.append(v)
        for f in feats:
            props, fid, tags = {}, None, []
            for n, v in _fields(f):
                if n == 1:
                    fid = v
                elif n == 2:
                    j = 0
                    while j < len(v):
                        t, j = _varint(v, j); tags.append(t)
            for k, val in zip(tags[::2], tags[1::2]):
                props[keys[k]] = values[val]
            out.append({"id": fid, **props})
    return out


@pytest.fixture(scope="module")
def parquet(tmp_path_factory):
    con = duckdb.connect()
    try:
        con.execute("LOAD spatial")
    except duckdb.Error:
        try:
            con.execute("INSTALL spatial"); con.execute("LOAD spatial")
        except duckdb.Error:
            pytest.skip("DuckDB's spatial extension isn't available here")
    path = tmp_path_factory.mktemp("ds") / "poi.parquet"
    # ROWS outlets around Dar es Salaam (39.28, -6.82), a deterministic spread of about 0.4 degrees, two exactly on
    # one spot, one at the very edge of a z12 tile; plus one row without a location.
    con.execute(f"""
        COPY (
          SELECT 'TZ' || lpad(i::VARCHAR, 6, '0') AS poi_id,
                 ['{"','".join(TYPES)}'][1 + i % 4] AS outlet_type,
                 ['Retail', 'On-trade'][1 + i % 2] AS channel,
                 -6.82 + ((i * 7919) % 1000) / 2500.0 - 0.2 AS lat,
                 39.28 + ((i * 104729) % 1000) / 2500.0 - 0.2 AS lon,
                 (i % 50)::DOUBLE AS location_spread_m
          FROM range({ROWS - 1}) t(i)
          UNION ALL SELECT 'TZ999999', 'Bar', 'Retail', NULL, NULL, 0
        ) TO '{path}' (FORMAT parquet)""")
    return str(path)


@pytest.fixture
def ds():
    return dataset("test_poi", "test/poi.parquet", id="poi_id", lat="lat", lon="lon",
                   properties=["outlet_type", "channel", "location_spread_m"], filters=["outlet_type", "channel"],
                   low_zoom=10)


@pytest.fixture
def tiler(ds, parquet):
    return D.Tiler(ds, "v1", source=parquet)


def tiles_covering(z, lons=(39.28 - 0.25, 39.28 + 0.25), lats=(-6.82 - 0.25, -6.82 + 0.25)):
    x0, y0 = D.tile_of(lons[0], lats[1], z)
    x1, y1 = D.tile_of(lons[1], lats[0], z)
    return [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def test_registration_refuses_paths_columns_and_loose_filters():
    for bad in ("../secret.parquet", "/abs/x.parquet", "x.csv", "a b.parquet"):
        with pytest.raises(WidgetError, match="path"):
            dataset("bad_one", bad, id="id", lat="lat", lon="lon")
    with pytest.raises(WidgetError, match="column"):
        dataset("bad_two", "x.parquet", id="id; drop table x", lat="lat", lon="lon")
    with pytest.raises(WidgetError, match="filters must be"):
        dataset("bad_three", "x.parquet", id="id", lat="lat", lon="lon", properties=["a"], filters=["b"])
    with pytest.raises(WidgetError, match="tenant_scope"):
        dataset("bad_four", "x.parquet", id="id", lat="lat", lon="lon", tenant_scope={"planet": "x"})


def test_rows_without_a_location_are_counted_not_drawn(tiler):
    assert tiler.rows == ROWS - 1 and tiler.unplaced == 1


@pytest.mark.parametrize("z", [5, 12])
def test_every_point_is_in_the_tiles_at_low_and_high_zoom(tiler, z):
    seen_fids, seen_ids = set(), set()
    for zxy in tiles_covering(z):
        for f in features(tiler.tile(*zxy, fields=["outlet_type"], color="outlet_type")):
            seen_fids.add(f["id"])
            assert "outlet_type" in f            # the colour property at every zoom
            if z >= tiler.ds.low_zoom:
                seen_ids.add(f["poi_id"])        # the id from low_zoom on
            else:
                assert "poi_id" not in f          # below it: feature id and colour only
    assert len(seen_fids) == tiler.rows       # nothing dropped, sampled or clustered
    if z >= tiler.ds.low_zoom:
        assert len(seen_ids) == tiler.rows


def test_tile_edges_are_buffered(tiler):
    z = 12
    per_tile = [{f["id"] for f in features(tiler.tile(*zxy))} for zxy in tiles_covering(z)]
    assert sum(map(len, per_tile)) > len(set().union(*per_tile))      # points near an edge are in both tiles


def test_filters_match_sql_counts(tiler, parquet):
    for value in TYPES[:2]:
        want = duckdb.sql(f"SELECT count(*) FROM '{parquet}' WHERE outlet_type = ? AND lat IS NOT NULL",
                          params=[value]).fetchone()[0]
        got = {f["id"] for zxy in tiles_covering(12) for f in features(tiler.tile(*zxy, {"outlet_type": [value]}))}
        assert len(got) == want == tiler.count({"outlet_type": [value]})
    both = tiler.count({"outlet_type": TYPES[:2], "channel": ["Retail"]})
    assert both == duckdb.sql(f"SELECT count(*) FROM '{parquet}' WHERE outlet_type IN ('Bar', 'Shop') "
                              "AND channel = 'Retail' AND lat IS NOT NULL").fetchone()[0]


def test_unknown_filters_and_properties_are_refused(tiler):
    with pytest.raises(WidgetError, match="can't be filtered"):
        tiler.tile(12, 2495, 2124, {"location_spread_m": ["1"]})
    with pytest.raises(WidgetError, match="no property"):
        tiler.tile(12, 2495, 2124, fields=["secret_column"])
    with pytest.raises(WidgetError, match="no tile"):
        tiler.tile(5, 99, 0)


def test_a_point_by_feature_id_respects_the_filters(tiler):
    fid = next(f["id"] for zxy in tiles_covering(5) for f in features(tiler.tile(*zxy)))
    row = tiler.feature(fid)
    assert set(row) == {"poi_id", "outlet_type", "channel", "location_spread_m"}
    other = next(t for t in TYPES if t != row["outlet_type"])
    assert tiler.feature(fid, {"outlet_type": [other]}) is None       # outside the map's filter: not fetched


def test_tiles_validate_against_the_dataset_and_name_the_widget(ds):
    @widget(title="POI", name="poi-map", category="Outlets", params={}, emits=["poi_id"])
    def poi_map():
        return Map(overlays=[Tiles("curated", "test_poi", filters={"outlet_type": ["Bar", "Shop"]}, color="outlet_type",
                                   colors={"Bar": "#c00"}, label="outlet_type", popup=["channel"],
                                   emit={"poi_id": "poi_id"})])

    o = render(poi_map.__widget__, {})["blocks"][0]["overlays"][0]
    url = o["tiles"][0]
    assert url.split("?")[0].endswith("/api/v1/tiles/curated/test_poi/{z}/{x}/{y}")
    assert "outlet_type=Bar&outlet_type=Shop" in url and "c=outlet_type" in url and url.endswith("&w=poi-map")
    assert "f=outlet_type%2Cchannel%2Cpoi_id" in url
    assert o["server"] == "curated" and o["id_field"] == "poi_id" and o["low_zoom"] == 10
    for bad, match in ((dict(popup=["secret"]), "no property"), (dict(filters={"location_spread_m": 1}), "can't be filtered"),
                       (dict(kind="heatmap"), "draws points")):
        with pytest.raises(WidgetError, match=match):
            Tiles("curated", "test_poi", **bad).to_json()
    with pytest.raises(WidgetError, match="no dataset 'nope'"):
        Tiles("curated", "nope").to_json()
