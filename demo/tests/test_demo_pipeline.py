"""The demo pipeline's SQL: pings to locations, visits, local days, zeros, and the survey indices copied."""

import datetime as dt
import importlib.util
import pathlib

import duckdb
import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = load("demo_location_measurement", ROOT / "projects/pipelines/pipelines/assets/demo_location_measurement.py")
S = load("demo_seed", ROOT / "charts/vetinari-demo/files/seed/demo_seed.py")

L1, L2, L3 = ("00000000-0000-0000-0000-00000000000" + c for c in "123")
LAT, LON = -25.86, 28.19
M = 1 / 111_320          # a metre, in degrees of latitude


def run(pings: pd.DataFrame, locations: pd.DataFrame, survey: pd.DataFrame) -> pd.DataFrame:
    con = duckdb.connect()
    con.register("pings_df", pings)
    con.execute("CREATE TABLE pings AS SELECT device_id, ts::TIMESTAMPTZ AS ts, lat, lon FROM pings_df")
    con.register("locations", locations)
    con.register("survey", survey)
    out = con.sql(P.measurement_sql("pings", "locations", "survey")).df()
    out["location_id"] = out.location_id.astype(str)
    return out


def ping(device, when_utc, lat, lon):
    return {"device_id": device, "ts": pd.Timestamp(when_utc, tz="UTC"), "lat": lat, "lon": lon}


@pytest.fixture
def small():
    locations = pd.DataFrame({"location_id": [L1, L2, L3], "lat": [LAT, LAT + 0.01, LAT - 0.01],
                              "lon": [LON, LON, LON], "opened_on": [None, None, dt.date(2026, 12, 11)]})
    pings = pd.DataFrame([
        # device a at L1: three pings 5 min apart (one visit), then again an hour later (a second visit)
        ping("a", "2026-12-10 08:00", LAT, LON), ping("a", "2026-12-10 08:05", LAT + 10 * M, LON),
        ping("a", "2026-12-10 08:10", LAT, LON), ping("a", "2026-12-10 09:10", LAT, LON),
        # device b: 40 m from L1 (counts), and 200 m from L2 (doesn't)
        ping("b", "2026-12-10 12:00", LAT + 40 * M, LON), ping("b", "2026-12-10 13:00", LAT + 0.01 + 200 * M, LON),
        # device c at L2 at 23:30 UTC: 01:30 the next day in Johannesburg
        ping("c", "2026-12-10 23:30", LAT + 0.01, LON),
    ])
    survey = pd.DataFrame({"location_id": [L1], "period_start": [dt.date(2026, 12, 1)],
                           "metric": ["size_index"], "value": [4.2], "origin": ["survey"]})
    return run(pings, locations, survey)


def value(df, loc, day, metric):
    r = df[(df.location_id == loc) & (df.period_start == pd.Timestamp(day)) & (df.metric == metric)]
    return None if r.empty else r.value.iat[0]


def test_pings_become_visits_on_local_days(small):
    assert value(small, L1, "2026-12-10", "visits") == 3            # a twice (gap of an hour), b once
    assert value(small, L1, "2026-12-10", "unique_visitors") == 2
    assert value(small, L1, "2026-12-10", "avg_dwell_minutes") == pytest.approx((10 + 1 + 1) / 3, abs=0.1)
    assert value(small, L2, "2026-12-11", "visits") == 1            # 23:30 UTC is the next day locally
    assert value(small, L2, "2026-12-10", "visits") == 0            # b's ping 200 m away doesn't count


def test_days_without_visits_are_zero_from_the_day_a_location_opened(small):
    assert value(small, L1, "2026-12-11", "visits") == 0
    assert value(small, L3, "2026-12-10", "visits") is None         # not open yet
    assert value(small, L3, "2026-12-11", "visits") == 0
    assert value(small, L1, "2026-12-11", "avg_dwell_minutes") is None


def test_survey_indices_are_copied_monthly(small):
    s = small[small.origin == "survey"]
    assert len(s) == 1 and s.period.iat[0] == "month" and s.value.iat[0] == 4.2
    assert set(small[small.origin == "movement"].metric) == {"visits", "unique_visitors", "avg_dwell_minutes"}


def test_on_the_generated_data_most_locations_get_visits():
    end = dt.date(2026, 12, 14)
    locs = S.make_locations(11, 120)
    devices = S.make_devices(11, locs, 600)
    pings = pd.concat([S.movement_day(11, locs, devices, end - dt.timedelta(days=k), end) for k in range(3)])
    table = locs.assign(opened_on=[end - dt.timedelta(days=int(d)) if d < 10_000 else None for d in locs.opened_days_ago])
    feats = S.make_features(11, locs, end)
    out = run(pings, table[["location_id", "lat", "lon", "opened_on"]], S.make_indices(11, locs, feats, 2, end))
    visits = out[out.metric == "visits"].groupby("location_id").value.sum()
    assert (visits > 0).mean() > 0.8
    per_day = out[out.metric == "visits"].groupby("period_start").value.sum()
    assert len(per_day) == 3 and (per_day > 50).all()
    assert len(out[out.origin == "survey"]) == len(locs) * 2 * 2


T = load("demo_tenants", ROOT / "projects/pipelines/pipelines/assets/demo_tenants.py")


def test_the_demo_tenants_have_different_scopes_and_only_demo_ids():
    assert all(t.startswith("demo:") for t in T.TENANTS)
    harbor, summit = T.TENANTS["demo:harbor-foods"]["grants"], T.TENANTS["demo:summit-logistics"]["grants"]
    assert set(harbor["region"]) == {"north", "central"} and set(harbor["location_type"]) == {"shop", "kiosk"}
    assert summit["region"] == ["*"] and set(summit["location_type"]) == {"depot", "station"}
    assert "owner_contact" in summit["column"] and "column" not in harbor
    assert set(summit["dataset"]) == {"visits_export"}
    widgets = {"demo-location-map", "demo-location-card", "demo-visits-trend", "demo-region-summary",
               "demo-movement-heatmap", "demo-area-summary", "demo-visit-targets"}
    assert set(harbor["widget"]) < widgets and "widget" not in summit     # no widget grants: every tenant-safe one


def test_the_tenants_asset_never_deletes_tenants_and_versions_its_definitions():
    src = (ROOT / "projects/pipelines/pipelines/assets/demo_tenants.py").read_text()
    assert "DELETE FROM entitlements.tenants" not in src and "TRUNCATE" not in src.upper()
    assert "DELETE FROM entitlements.governed_columns" not in src
    assert "t.provider = %(p)s" in src                                  # grants replaced for demo tenants only
    assert len(T.VERSION) == 12
    spec = T.demo_tenants.specs_by_key[next(iter(T.demo_tenants.specs_by_key))]
    assert spec.code_version == T.VERSION
