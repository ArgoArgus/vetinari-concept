"""The demo set's fake data: deterministic, inside Centurion, plausible, and shaped for the demo."""

import datetime as dt
import importlib.util
import pathlib

import numpy as np
import pandas as pd
import pytest

_spec = importlib.util.spec_from_file_location(
    "demo_seed", pathlib.Path(__file__).parents[1] / "files" / "seed" / "demo_seed.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

END = dt.date(2026, 12, 14)


@pytest.fixture(scope="module")
def locs():
    return S.make_locations(7, 300)


@pytest.fixture(scope="module")
def feats(locs):
    return S.make_features(7, locs, END)


def test_the_same_seed_gives_the_same_data(locs):
    again = S.make_locations(7, 300)
    pd.testing.assert_frame_equal(locs, again)
    assert not S.make_locations(8, 300).location_id.equals(locs.location_id)


def test_locations_are_in_centurion_with_every_region_and_type(locs):
    assert S.in_bbox(locs.lat, locs.lon).all()
    assert locs.location_id.is_unique and locs.name.is_unique
    assert set(locs.region) == set(S.REGIONS)
    assert set(locs.location_type) == set(S.TYPES)
    shops = (locs.location_type == "shop").mean()
    assert 0.35 < shops < 0.55


def test_regions_follow_the_compass_from_the_centre():
    lat, lon = S.CENTRE
    assert S.region_of([lat], [lon])[0] == "central"
    assert S.region_of([lat + 0.08], [lon])[0] == "north"
    assert S.region_of([lat - 0.08], [lon])[0] == "south"
    assert S.region_of([lat], [lon + 0.08])[0] == "east"
    assert S.region_of([lat], [lon - 0.08])[0] == "west"


def test_features_are_plausible_and_contacts_made_up(locs, feats):
    assert len(feats) == len(locs)
    by_type = feats.join(locs.set_index("location_id"), on="location_id").groupby("location_type").size_sqm.median()
    assert by_type["kiosk"] < by_type["shop"] < by_type["depot"]
    assert feats.owner_contact.str.endswith("@example.com").all()
    assert (feats.staff_count >= 1).all()
    assert feats.survey_date.max() <= END


def test_indices_are_monthly_between_0_and_10(locs, feats):
    idx = S.make_indices(7, locs, feats, 12, END)
    assert len(idx) == len(locs) * 12 * 2
    assert idx.value.between(0, 10).all()
    assert set(idx.metric) == {"sophistication_index", "size_index"}
    assert {d.day for d in idx.period_start} == {1} and max(idx.period_start) == END.replace(day=1)
    soph = idx[idx.metric == "sophistication_index"].join(locs.set_index("location_id"), on="location_id")
    assert soph.groupby("location_type").value.mean()["kiosk"] < soph.groupby("location_type").value.mean()["station"]


def test_movement_is_pings_near_locations_on_that_day(locs):
    devices = S.make_devices(7, locs, 200)
    weekday, saturday = dt.date(2026, 12, 9), dt.date(2026, 12, 12)
    day = S.movement_day(7, locs, devices, weekday, END)
    assert list(day.columns) == ["device_id", "ts", "lat", "lon", "accuracy_m"]
    assert str(day.ts.dt.tz) == "UTC" and len(day) > 500
    local = day.ts.dt.tz_convert("Africa/Johannesburg").dt.date
    assert (local == weekday).mean() > 0.97                  # a few late visits run past midnight
    nearest = np.array([S.km(a, o, locs.lat.to_numpy(), locs.lon.to_numpy()).min() for a, o in zip(day.lat, day.lon)])
    assert (nearest < 0.1).mean() > 0.6                       # mostly at a location (pings on the way are farther)
    assert S.movement_day(7, locs, devices, weekday, END).equals(day)
    sat = S.movement_day(7, locs, devices, saturday, END)
    assert len(sat) != len(day)


def test_one_or_two_pictures_per_location_as_svg_at_a_public_url(locs):
    rows, svgs = S.make_images(7, locs, "https://s3.example.test/demo-images/")
    per = rows.groupby("location_id").size()
    assert set(per.index) == set(locs.location_id) and set(per) <= {1, 2} and (per == 2).mean() > 0.4
    assert (rows[rows.position == 1].kind == "storefront").all()
    assert rows.url.str.startswith("https://s3.example.test/demo-images/pictures/").all()
    assert len(svgs) == len(rows)
    import xml.etree.ElementTree as ET
    for path, svg in list(svgs.items())[:40]:
        root = ET.fromstring(svg)                               # well-formed, names escaped
        assert root.tag.endswith("svg") and path.endswith(".svg")
    name = locs.name.iat[0]
    assert name in svgs[rows.url.iat[0].split("/demo-images/")[1]]
    again_rows, again = S.make_images(7, locs, "https://s3.example.test/demo-images/")
    assert again == svgs
    one, _ = S.make_images(7, locs, "https://x/demo-images", per_location=1)
    assert (one.groupby("location_id").size() == 1).all()


def test_movement_density_counts_pings_and_devices_per_cell_with_its_region(locs):
    devices = S.make_devices(7, locs, 200)
    day = dt.date(2026, 12, 9)
    pings = S.movement_day(7, locs, devices, day, END)
    d = S.density_day(pings, day)
    assert d.pings.sum() == len(pings) and (d.devices <= d.pings).all() and (d.devices >= 1).all()
    assert d[["lat", "lon"]].duplicated().sum() == 0 and (d.day == day).all()
    assert set(d.region) <= set(S.REGIONS) and S.in_bbox(d.lat, d.lon).mean() > 0.95
    assert list(d.columns) == ["day", "lat", "lon", "region", "pings", "devices"]
    assert S.density_day(pings.iloc[0:0], day).empty


def test_ward_seeds_tile_centurion_with_names_and_regions():
    w = S.make_ward_seeds(7)
    assert len(w) == 24 and w.ward_id.is_unique and list(w.name[:2]) == ["Ward 1", "Ward 2"]
    assert S.in_bbox(w.lat, w.lon).all() and set(w.region) <= set(S.REGIONS) and len(set(w.region)) >= 4
    assert list(w.fid) == list(range(1, 25))
    assert w.equals(S.make_ward_seeds(7))
    assert "not the City of Tshwane" in S.WARDS_SQL


@pytest.fixture(scope="module")
def products(locs, feats):
    return S.product_tables(7, locs, feats, S.sales_months(END, 24), END)


def test_products_are_deterministic_complete_months_and_known_lines(locs, feats, products):
    cats, lp, sales, aff = products
    again = S.product_tables(7, locs, feats, S.sales_months(END, 24), END)
    pd.testing.assert_frame_equal(sales, again[2])
    months = S.sales_months(END, 24)
    assert len(months) == 24 and months[-1] == dt.date(2026, 11, 1)        # December isn't over yet
    assert set(lp.subcategory) <= set(cats.subcategory) and len(cats) == 30
    assert lp.groupby("location_id").subcategory.nunique().min() >= 1
    assert (sales.revenue >= 0).all() and sales.oos_days.between(0, 20).all()


def test_each_type_sells_its_own_range(locs, products):
    _, lp, _, _ = products
    kinds = lp.merge(locs[["location_id", "location_type"]], on="location_id")
    by = kinds.groupby("location_type").category.agg(set)
    assert "fuel" not in by["shop"] and "fuel" not in by["kiosk"] and "fuel" in by["station"]
    assert "hardware" in by["depot"] and "hardware" not in by["station"]
    assert "services" in by["kiosk"]


def test_sales_follow_the_seasons_and_the_opening_date(locs, products):
    _, _, sales, _ = products
    s = sales.assign(m=pd.to_datetime(sales.month).dt.month)
    month = lambda sub, m: s[(s.subcategory == sub) & (s.m == m)].revenue.sum()
    assert month("ice_cream", 1) > 1.5 * month("ice_cream", 7)            # a Southern-hemisphere summer
    assert month("paraffin_gas", 7) > 1.5 * month("paraffin_gas", 1)      # and winter
    new = locs[locs.opened_days_ago < 10_000]
    for loc in new.itertuples():
        opened = END - dt.timedelta(days=int(loc.opened_days_ago))
        first = sales[sales.location_id == loc.location_id].month.min()
        assert pd.isna(first) or first >= opened.replace(day=1)


def test_affinities_pair_lines_sold_in_that_segment(products):
    _, _, sales, aff = products
    assert (aff.subcategory_a < aff.subcategory_b).all() and (aff.lift > 0.9).all() and (aff.lift > 2).any()
    top = aff.sort_values("lift", ascending=False).iloc[0]
    assert {top.subcategory_a, top.subcategory_b} & {"chips", "soft_drinks", "cement", "bread", "dairy", "timber"}


def test_each_demo_tenant_gets_its_own_file_the_same_every_run(locs):
    import io
    depots = locs[locs.location_type.isin(["depot", "station"])][["location_id", "name", "location_type"]]
    fleet = pd.read_csv(io.StringIO(S.tenant_file("fleet", 7, depots)))
    assert list(fleet.columns) == ["location_id", "depot_code", "vehicles", "drivers"]
    assert len(fleet) == len(depots) and (fleet.drivers >= fleet.vehicles).all()
    assert S.tenant_file("fleet", 7, depots) == S.tenant_file("fleet", 7, depots)
    shops = locs[locs.location_type.isin(["shop", "kiosk"])][["location_id", "name", "location_type"]]
    targets = pd.read_csv(io.StringIO(S.tenant_file("targets", 7, shops)))
    assert list(targets.columns) == ["location_id", "store_code", "weekly_visit_target"]
    assert targets.weekly_visit_target.between(45, 95).all()
    # each into its own tenant's folder (entitlements.tenant_name of the demo tenants)
    assert {p.split("/")[0] for p in S.TENANT_FILES} == {"tenant_demo_summit_logistics", "tenant_demo_harbor_foods"}
