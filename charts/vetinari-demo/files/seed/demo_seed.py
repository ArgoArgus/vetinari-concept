"""The demo set's fake data (docs/demo-plan.md), made up and DEMO-ONLY.

Centurion, South Africa: locations around a few busy areas, in five regions (north, south, east,
west, central) and four types (shop, kiosk, depot, station); one survey row per location
(location_features, with a made-up contact); monthly sophistication and size indices
(location_measurement, origin 'survey'); one or two placeholder pictures per location (SVG: a
storefront with its name, sometimes a logo; location_images, the files in the public-read bucket
demo-images); and device pings near the locations for the last N days (movement Parquet, one folder
per day), from which the demo pipeline counts visits; and movement_density, pings and devices per ~100 m
cell per day with the cell's region, which Martin draws as a heatmap (demo_movement).

Deterministic: the same seed gives the same places, features and people; the movement window ends
yesterday (Africa/Johannesburg), so a reseed on another day moves the dates, not the shape.

The seed job (charts/vetinari-demo, the pipeline-base image) runs main(): the tables go to the
database demo on demo-db as demo_owner (the Secret demo-db-app), the Parquet files to the bucket demo
with the demo-writer keys (the Secret demo-writer). A table demo_meta records what was made; the
job does nothing when it already holds this version, seed and size.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import math
import os
import uuid

import numpy as np
import pandas as pd

# Centurion: roughly 25.78-25.95 S, 28.08-28.26 E; the centre near the Centurion CBD.
BBOX = {"south": -25.95, "north": -25.78, "west": 28.08, "east": 28.26}
CENTRE = (-25.862, 28.185)
CENTRAL_KM = 3.0
# Busy areas (approximate, unnamed): locations and pings cluster around them.
HUBS = [(-25.860, 28.189), (-25.883, 28.220), (-25.838, 28.205), (-25.854, 28.153), (-25.896, 28.145),
        (-25.871, 28.170), (-25.815, 28.185), (-25.905, 28.195), (-25.845, 28.235), (-25.800, 28.130)]
TYPES = ["shop", "kiosk", "depot", "station"]
TYPE_WEIGHTS = [0.45, 0.25, 0.15, 0.15]
REGIONS = ["north", "south", "east", "west", "central"]
WORDS = ["Jacaranda", "Highveld", "Protea", "Baobab", "Marula", "Acacia", "Kudu", "Impala", "Sunbird", "Karoo",
         "Aloe", "Fynbos", "Eland", "Hadeda", "Mopane", "Umdoni", "Kiepersol", "Sable", "Tambotie", "Kwagga"]
NOUNS = {"shop": ["Superette", "Market", "Store", "Grocer", "Spaza"],
         "kiosk": ["Kiosk", "Corner", "Stall", "Stand"],
         "depot": ["Depot", "Warehouse", "Yard", "Distribution"],
         "station": ["Station", "Fuel Stop", "Service Station", "Garage"]}
SIZE_SQM = {"shop": (80, 900), "kiosk": (6, 40), "depot": (400, 4000), "station": (150, 1200)}
HOURS = {"shop": ["07:00-19:00", "08:00-20:00", "06:00-21:00"], "kiosk": ["06:00-18:00", "07:00-17:00"],
         "depot": ["06:00-16:00", "00:00-24:00"], "station": ["00:00-24:00", "05:00-22:00"]}
# When visits happen, by type (hour of day, local time): a weight per hour 0..23.
DAY_SHAPE = {
    "shop": [0, 0, 0, 0, 0, 0, 1, 3, 4, 4, 5, 6, 7, 6, 5, 5, 6, 7, 6, 4, 2, 1, 0, 0],
    "kiosk": [0, 0, 0, 0, 0, 1, 4, 7, 6, 4, 4, 5, 6, 5, 4, 4, 5, 6, 4, 2, 1, 0, 0, 0],
    "depot": [0, 0, 0, 0, 0, 2, 5, 7, 7, 6, 6, 5, 4, 5, 5, 4, 2, 1, 0, 0, 0, 0, 0, 0],
    "station": [1, 1, 0, 0, 1, 2, 5, 7, 6, 4, 4, 4, 5, 4, 4, 5, 7, 7, 5, 3, 2, 2, 1, 1],
}
SAST = dt.timezone(dt.timedelta(hours=2))      # Africa/Johannesburg has no daylight saving
KM_PER_DEG = 111.32


def km(lat1, lon1, lat2, lon2):
    """Distance in km (equirectangular: fine at city scale)."""
    x = (np.asarray(lon2) - lon1) * math.cos(math.radians(CENTRE[0])) * KM_PER_DEG
    y = (np.asarray(lat2) - lat1) * KM_PER_DEG
    return np.hypot(x, y)


def region_of(lat, lon) -> np.ndarray:
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    dx = (lon - CENTRE[1]) * math.cos(math.radians(CENTRE[0])) * KM_PER_DEG
    dy = (lat - CENTRE[0]) * KM_PER_DEG
    out = np.where(np.abs(dy) >= np.abs(dx), np.where(dy >= 0, "north", "south"), np.where(dx >= 0, "east", "west"))
    return np.where(np.hypot(dx, dy) <= CENTRAL_KM, "central", out)


def in_bbox(lat, lon):
    return (lat >= BBOX["south"]) & (lat <= BBOX["north"]) & (lon >= BBOX["west"]) & (lon <= BBOX["east"])


def points_near_hubs(rng: np.random.Generator, n: int, spread_km: float = 1.8, uniform: float = 0.3):
    """n points: most around the hubs, the rest anywhere in the box; all inside it."""
    lat, lon = np.empty(0), np.empty(0)
    while len(lat) < n:
        m = 2 * n
        hub = np.array(HUBS)[rng.integers(0, len(HUBS), m)]
        s = spread_km / KM_PER_DEG
        a = hub[:, 0] + rng.normal(0, s, m)
        o = hub[:, 1] + rng.normal(0, s / math.cos(math.radians(CENTRE[0])), m)
        flat = rng.random(m) < uniform
        a[flat] = rng.uniform(BBOX["south"], BBOX["north"], flat.sum())
        o[flat] = rng.uniform(BBOX["west"], BBOX["east"], flat.sum())
        keep = in_bbox(a, o)
        lat, lon = np.concatenate([lat, a[keep]]), np.concatenate([lon, o[keep]])
    return lat[:n], lon[:n]


def make_locations(seed: int, n: int) -> pd.DataFrame:
    rng = np.random.default_rng([seed, 1])
    lat, lon = points_near_hubs(rng, n)
    types = rng.choice(TYPES, n, p=TYPE_WEIGHTS)
    names, seen = [], {}
    for t in types:
        base = f"{rng.choice(WORDS)} {rng.choice(NOUNS[t])}"
        seen[base] = seen.get(base, 0) + 1
        names.append(base if seen[base] == 1 else f"{base} {seen[base]}")
    ns = uuid.UUID("6f1d3c8e-2b7a-4c55-9a1e-d3e0c0de0000")
    return pd.DataFrame({
        "location_id": [str(uuid.uuid5(ns, f"{seed}/{i}")) for i in range(n)],
        "name": names,
        "location_type": types,
        "region": region_of(lat, lon),
        "lat": np.round(lat, 6),
        "lon": np.round(lon, 6),
        # A few opened during the movement window: visits start then (the trend charts show it).
        "opened_days_ago": np.where(rng.random(n) < 0.05, rng.integers(10, 80, n), 10_000),
    })


def make_features(seed: int, locs: pd.DataFrame, survey_end: dt.date) -> pd.DataFrame:
    rng = np.random.default_rng([seed, 2])
    n = len(locs)
    lo = np.array([SIZE_SQM[t][0] for t in locs.location_type])
    hi = np.array([SIZE_SQM[t][1] for t in locs.location_type])
    size = np.round(np.exp(rng.uniform(np.log(lo), np.log(hi))))
    return pd.DataFrame({
        "location_id": locs.location_id,
        "size_sqm": size.astype(int),
        "opening_hours": [rng.choice(HOURS[t]) for t in locs.location_type],
        "has_parking": (rng.random(n) < np.where(locs.location_type.isin(["depot", "station"]), 0.9, 0.45)),
        "staff_count": np.maximum(1, np.round(size / rng.uniform(25, 120, n))).astype(int),
        "survey_date": [survey_end - dt.timedelta(days=int(d)) for d in rng.integers(0, 180, n)],
        # Made up, at a reserved example domain: a governed column (tenants see it only with a grant).
        "owner_contact": [f"owner.{i:04d}@example.com" for i in range(n)],
    })


def make_indices(seed: int, locs: pd.DataFrame, features: pd.DataFrame, months: int, end: dt.date) -> pd.DataFrame:
    """Monthly survey indices, 0-10: sophistication (type, region and a slow drift) and size (from the floor area)."""
    rng = np.random.default_rng([seed, 3])
    n = len(locs)
    first = (end.replace(day=1) - pd.DateOffset(months=months - 1)).date()
    periods = [(pd.Timestamp(first) + pd.DateOffset(months=k)).date() for k in range(months)]
    type_base = locs.location_type.map({"shop": 5.5, "kiosk": 3.0, "depot": 4.5, "station": 6.0}).to_numpy()
    region_base = locs.region.map({"central": 1.2, "east": 0.6, "north": 0.3, "west": -0.2, "south": -0.4}).to_numpy()
    soph0 = type_base + region_base + rng.normal(0, 1.0, n)
    drift = rng.normal(0.02, 0.04, n)                             # per month
    size0 = np.clip(np.log10(features.size_sqm.to_numpy()) * 3.0 - 1.5, 0, 10)
    rows = []
    for k, p in enumerate(periods):
        soph = np.clip(soph0 + drift * k + rng.normal(0, 0.25, n), 0, 10)
        size = np.clip(size0 + rng.normal(0, 0.1, n), 0, 10)
        for metric, v in (("sophistication_index", soph), ("size_index", size)):
            rows.append(pd.DataFrame({"location_id": locs.location_id, "period_start": p, "metric": metric,
                                      "value": np.round(v, 2), "origin": "survey"}))
    return pd.concat(rows, ignore_index=True)


def make_devices(seed: int, locs: pd.DataFrame, n: int) -> pd.DataFrame:
    """Devices with a home and 3-6 favourite locations near it."""
    rng = np.random.default_rng([seed, 4])
    lat, lon = points_near_hubs(rng, n, spread_km=2.5, uniform=0.4)
    favs = []
    for a, o in zip(lat, lon):
        d = km(a, o, locs.lat.to_numpy(), locs.lon.to_numpy())
        near = np.argsort(d)[:25]
        w = 1 / (0.5 + d[near])
        favs.append(rng.choice(near, size=rng.integers(3, 7), replace=False, p=w / w.sum()))
    return pd.DataFrame({"device_id": [f"dev-{seed}-{i:05d}" for i in range(n)], "home_lat": lat, "home_lon": lon,
                         "favourites": favs, "activity": rng.uniform(0.35, 0.95, n)})


def movement_day(seed: int, locs: pd.DataFrame, devices: pd.DataFrame, day: dt.date, end: dt.date) -> pd.DataFrame:
    """One day's pings (UTC timestamps): visits to favourite (sometimes other) locations, a ping every few
    minutes while there with GPS noise, a few on the way. Weekends are busier for shops and quieter for depots;
    a gentle upward trend over the window."""
    rng = np.random.default_rng([seed, 5, day.toordinal()])
    weekend = day.weekday() >= 5
    trend = 1 + 0.15 * (1 - (end - day).days / 90)
    ltype = locs.location_type.to_numpy()
    open_from = np.array([end - dt.timedelta(days=int(x)) for x in locs.opened_days_ago])
    shape = {t: np.array(v, float) / sum(v) for t, v in DAY_SHAPE.items()}
    type_day = {"shop": 1.25 if weekend else 1.0, "kiosk": 0.9 if weekend else 1.0,
                "depot": 0.35 if weekend else 1.0, "station": 1.1 if weekend else 1.0}
    cols = {"device_id": [], "ts": [], "lat": [], "lon": [], "accuracy_m": []}
    midnight = dt.datetime.combine(day, dt.time(0), SAST)
    for dev in devices.itertuples():
        if rng.random() > dev.activity * trend * 0.8:
            continue
        for _ in range(rng.integers(1, 4)):
            i = int(rng.choice(dev.favourites)) if rng.random() < 0.85 else int(rng.integers(0, len(locs)))
            if open_from[i] > day or rng.random() > type_day[ltype[i]] / 1.25:
                continue
            hour = rng.choice(24, p=shape[ltype[i]])
            start = midnight + dt.timedelta(hours=int(hour), minutes=float(rng.uniform(0, 60)))
            dwell = float(rng.lognormal(math.log(14 if ltype[i] != "depot" else 35), 0.6))
            t = 0.0
            # A couple of pings on the way in, 300-900 m out.
            for _k in range(rng.integers(0, 3)):
                r, th = rng.uniform(0.3, 0.9), rng.uniform(0, 2 * math.pi)
                cols["device_id"].append(dev.device_id)
                cols["ts"].append(start - dt.timedelta(minutes=float(rng.uniform(3, 12))))
                cols["lat"].append(locs.lat.iat[i] + r * math.sin(th) / KM_PER_DEG)
                cols["lon"].append(locs.lon.iat[i] + r * math.cos(th) / KM_PER_DEG / math.cos(math.radians(CENTRE[0])))
                cols["accuracy_m"].append(float(rng.uniform(15, 60)))
            while t <= dwell:
                acc = float(rng.uniform(5, 35))
                cols["device_id"].append(dev.device_id)
                cols["ts"].append(start + dt.timedelta(minutes=t))
                cols["lat"].append(locs.lat.iat[i] + rng.normal(0, acc * 0.6) / 1000 / KM_PER_DEG)
                cols["lon"].append(locs.lon.iat[i] + rng.normal(0, acc * 0.6) / 1000 / KM_PER_DEG
                                   / math.cos(math.radians(CENTRE[0])))
                cols["accuracy_m"].append(acc)
                t += float(rng.uniform(2, 6))
    out = pd.DataFrame(cols)
    out["ts"] = pd.to_datetime(out["ts"], utc=True)
    return out.sort_values(["device_id", "ts"], ignore_index=True)


# --- wards: made-up boundaries over Centurion (not the City of Tshwane's real wards) ---------

def make_ward_seeds(seed: int, n: int = 24) -> pd.DataFrame:
    """A seed point per ward on a jittered grid over the box (PostGIS cuts the Voronoi cells around them), named
    Ward 1..n from north-west to south-east, each with the compass region of its point."""
    rng = np.random.default_rng([seed, 7])
    cols = 6
    rows = -(-n // cols)
    dlat = (BBOX["north"] - BBOX["south"]) / rows
    dlon = (BBOX["east"] - BBOX["west"]) / cols
    pts = [(BBOX["north"] - (r + 0.5 + rng.uniform(-0.3, 0.3)) * dlat, BBOX["west"] + (c + 0.5 + rng.uniform(-0.3, 0.3)) * dlon)
           for r in range(rows) for c in range(cols)][:n]
    lat = np.round([p[0] for p in pts], 6)
    lon = np.round([p[1] for p in pts], 6)
    return pd.DataFrame({"fid": range(1, n + 1), "ward_id": [f"W{i:02d}" for i in range(1, n + 1)],
                         "name": [f"Ward {i}" for i in range(1, n + 1)], "region": region_of(lat, lon),
                         "lat": lat, "lon": lon})


WARDS_SQL = f"""
CREATE TABLE wards AS
WITH env AS (SELECT ST_MakeEnvelope({BBOX['west']}, {BBOX['south']}, {BBOX['east']}, {BBOX['north']}, 4326) AS g),
cells AS (SELECT (ST_Dump(ST_VoronoiPolygons(ST_Collect(geom), 0, (SELECT g FROM env)))).geom AS g FROM ward_seeds)
SELECT s.fid, s.ward_id, s.name, s.region,
       ST_Multi(ST_Intersection(c.g, (SELECT g FROM env)))::geometry(MultiPolygon, 4326) AS geom
FROM cells c JOIN ward_seeds s ON ST_Contains(c.g, s.geom);
ALTER TABLE wards ADD PRIMARY KEY (ward_id);
CREATE INDEX wards_geom ON wards USING gist (geom);
COMMENT ON TABLE wards IS 'DEMO: made-up wards over Centurion (Voronoi cells; not the City of Tshwane''s real wards)';
"""


# --- pictures: placeholders, one or two per location ----------------------------------------

TYPE_COLOUR = {"shop": "#2f7d5b", "kiosk": "#d97706", "depot": "#475569", "station": "#b91c1c"}
PASTELS = ["#e0f2fe", "#fef3c7", "#ede9fe", "#dcfce7", "#ffe4e6", "#f1f5f9", "#ecfccb", "#fae8ff"]


def _xml(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def storefront_svg(name: str, ltype: str, rng: np.random.Generator) -> str:
    """A flat storefront: the building in a muted colour, an awning striped in the type's colour, the name
    on the sign, windows and a door. 640x400."""
    c = TYPE_COLOUR[ltype]
    sky = rng.choice(["#dbeafe", "#e0f2fe", "#fef9c3", "#fce7f3"])
    wall = rng.choice(["#f5f5f4", "#e7e5e4", "#fde68a", "#e2e8f0", "#fed7aa"])
    bw = int(rng.integers(420, 560)) if ltype != "kiosk" else int(rng.integers(220, 300))
    bh = int(rng.integers(200, 250)) if ltype != "depot" else int(rng.integers(230, 270))
    bx, by = (640 - bw) // 2, 320 - bh
    stripes = "".join(f'<rect x="{bx + k * bw / 10:.1f}" y="{by + 54}" width="{bw / 10:.1f}" height="34" '
                      f'fill="{c if k % 2 == 0 else "#ffffff"}"/>' for k in range(10))
    windows = []
    door_w, door_x = 60, bx + bw // 2 - 30
    for wx in (bx + 24, door_x + door_w + 24):
        ww = max(40, (door_x - 24 - (bx + 24)) if wx == bx + 24 else (bx + bw - 24 - wx))
        windows.append(f'<rect x="{wx}" y="{by + 108}" width="{ww}" height="{bh - 150}" rx="4" fill="#bae6fd" '
                       f'stroke="#64748b" stroke-width="3"/>')
    size = min(34, int(bw * 1.7 / max(len(name), 1)))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 400" width="640" height="400">'
            f'<rect width="640" height="400" fill="{sky}"/>'
            f'<rect y="320" width="640" height="80" fill="#d6d3d1"/><rect y="318" width="640" height="6" fill="#a8a29e"/>'
            f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" fill="{wall}" stroke="#57534e" stroke-width="3"/>'
            f'<rect x="{bx + 16}" y="{by + 10}" width="{bw - 32}" height="40" rx="6" fill="{c}"/>'
            f'<text x="320" y="{by + 30}" font-family="Helvetica, Arial, sans-serif" font-size="{size}" '
            f'font-weight="700" fill="#ffffff" text-anchor="middle" dominant-baseline="middle">{_xml(name)}</text>'
            f'{stripes}{"".join(windows)}'
            f'<rect x="{door_x}" y="{320 - 110}" width="{door_w}" height="110" fill="#44403c"/>'
            f'<circle cx="{door_x + door_w - 12}" cy="{320 - 55}" r="4" fill="#fbbf24"/>'
            f'<text x="16" y="386" font-family="Helvetica, Arial, sans-serif" font-size="14" fill="#57534e">'
            f'DEMO placeholder · {ltype}</text></svg>')


def logo_svg(name: str, ltype: str, rng: np.random.Generator) -> str:
    """An identicon-style logo: a mirrored 5x5 pattern in the type's colour on a pastel, with initials. 400x400."""
    c = TYPE_COLOUR[ltype]
    bits = rng.random((5, 3)) < 0.5
    cells = "".join(f'<rect x="{60 + x * 56}" y="{40 + y * 56}" width="56" height="56" fill="{c}"/>'
                    for y in range(5) for x in range(5) if bits[y, min(x, 4 - x)])
    initials = "".join(w[0] for w in name.split()[:2]).upper()
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400" width="400" height="400">'
            f'<rect width="400" height="400" rx="24" fill="{rng.choice(PASTELS)}"/><g shape-rendering="crispEdges">{cells}</g>'
            f'<text x="200" y="360" font-family="Helvetica, Arial, sans-serif" font-size="40" font-weight="700" '
            f'fill="{c}" text-anchor="middle">{_xml(initials)}</text></svg>')


def make_images(seed: int, locs: pd.DataFrame, base_url: str, per_location: int = 2) -> tuple[pd.DataFrame, dict]:
    """(location_images rows, {path in the bucket: SVG}): a storefront for every location, and a logo for
    about 60% when per_location allows two."""
    rng = np.random.default_rng([seed, 6])
    rows, files = [], {}
    for loc in locs.itertuples():
        pics = [("storefront", "Storefront", storefront_svg)]
        if per_location >= 2 and rng.random() < 0.6:
            pics.append(("logo", "Logo", logo_svg))
        for pos, (kind, caption, draw) in enumerate(pics, start=1):
            path = f"pictures/{loc.location_id}/{pos}-{kind}.svg"
            files[path] = draw(loc.name, loc.location_type, rng)
            rows.append({"location_id": loc.location_id, "position": pos, "kind": kind,
                         "caption": f"{loc.name}: {caption.lower()}", "url": f"{base_url.rstrip('/')}/{path}"})
    return pd.DataFrame(rows), files


# --- products: what each location sells, by category and subcategory, and its monthly sales ----------

PRODUCTS_VERSION = "1"
# category -> (label, colour, {subcategory: (label, unit price in rand, popularity)})
CATEGORIES = {
    "groceries": ("Groceries", "#2f7d5b", {
        "bread": ("Bread & bakery", 18, 1.2), "dairy": ("Dairy & eggs", 32, 1.0), "staples": ("Maize meal & staples", 65, 1.3),
        "produce": ("Fresh produce", 25, 0.8), "tinned": ("Tinned food", 22, 0.7)}),
    "beverages": ("Beverages", "#0284c7", {
        "soft_drinks": ("Soft drinks", 17, 1.4), "water": ("Bottled water", 12, 0.6), "juice": ("Juice", 28, 0.6),
        "energy": ("Energy drinks", 21, 0.5), "hot_drinks": ("Tea & coffee", 45, 0.5)}),
    "snacks": ("Snacks", "#d97706", {
        "chips": ("Chips", 14, 1.0), "sweets": ("Sweets", 6, 0.7), "biscuits": ("Biscuits", 19, 0.6),
        "ice_cream": ("Ice cream", 24, 0.4)}),
    "household": ("Household", "#7c3aed", {
        "cleaning": ("Cleaning", 38, 1.0), "toiletries": ("Toiletries", 30, 1.0), "paraffin_gas": ("Paraffin & gas", 90, 0.7),
        "power": ("Load-shedding kit", 150, 0.5)}),
    "services": ("Airtime & services", "#db2777", {
        "airtime": ("Airtime & data", 29, 1.5), "electricity": ("Prepaid electricity", 200, 1.2),
        "transfers": ("Money transfers", 350, 0.6), "bills": ("Bill payments", 420, 0.4)}),
    "fuel": ("Fuel & motoring", "#b91c1c", {
        "petrol": ("Petrol", 23, 1.6), "diesel": ("Diesel", 21, 1.0), "lubricants": ("Oil & lubricants", 120, 0.25),
        "car_care": ("Car care", 60, 0.15)}),
    "hardware": ("Building & hardware", "#475569", {
        "cement": ("Cement", 95, 1.2), "timber": ("Timber", 180, 1.0), "plumbing": ("Plumbing", 140, 0.7),
        "paint": ("Paint", 320, 0.8)}),
}
SUBCATEGORIES = {sub: cat for cat, (_, _, subs) in CATEGORIES.items() for sub in subs}
# How likely a location of a type is to sell a category's lines (bigger places carry more), with exceptions.
RANGE = {
    "shop": {"groceries": .92, "beverages": .9, "snacks": .9, "household": .8, "services": .65, "fuel": 0, "hardware": .06},
    "kiosk": {"groceries": .3, "beverages": .8, "snacks": .9, "household": .25, "services": .85, "fuel": 0, "hardware": 0},
    "depot": {"groceries": .3, "beverages": .35, "snacks": .25, "household": .5, "services": .2, "fuel": .25, "hardware": .9},
    "station": {"groceries": .4, "beverages": .95, "snacks": .9, "household": .3, "services": .75, "fuel": .97, "hardware": 0},
}
RANGE_EXCEPT = {
    ("shop", "power"): .45, ("shop", "paraffin_gas"): .55, ("shop", "transfers"): .55, ("shop", "bills"): .45,
    ("kiosk", "bread"): .7, ("kiosk", "produce"): .12, ("kiosk", "ice_cream"): .35, ("kiosk", "hot_drinks"): .3,
    ("kiosk", "electricity"): .8, ("kiosk", "transfers"): .35, ("kiosk", "bills"): .2, ("kiosk", "power"): .4,
    ("depot", "staples"): .75, ("depot", "water"): .6, ("depot", "lubricants"): .6, ("depot", "paraffin_gas"): .7,
    ("depot", "petrol"): .05, ("station", "petrol"): 1.0, ("station", "diesel"): .92, ("station", "ice_cream"): .65,
    ("station", "produce"): .08, ("station", "power"): .55, ("station", "staples"): .15, ("station", "tinned"): .2,
}
# A month's takings by type (rand, a typical place) and how they split over the categories.
TURNOVER = {"shop": 180_000, "kiosk": 26_000, "depot": 420_000, "station": 650_000}
CATEGORY_SHARE = {
    "shop": {"groceries": .45, "beverages": .18, "snacks": .1, "household": .15, "services": .1, "fuel": 0, "hardware": .02},
    "kiosk": {"groceries": .15, "beverages": .25, "snacks": .2, "household": .05, "services": .35, "fuel": 0, "hardware": 0},
    "depot": {"groceries": .12, "beverages": .05, "snacks": .03, "household": .1, "services": .02, "fuel": .08, "hardware": .6},
    "station": {"groceries": .06, "beverages": .1, "snacks": .07, "household": .03, "services": .06, "fuel": .68, "hardware": 0},
}
# Growth per month by line (the rest drift a little): rising stars and decliners for the movers lists.
TREND = {"energy": .022, "transfers": .015, "airtime": .006, "paint": .008, "water": .006, "tinned": -.004,
         "bills": -.006, "hot_drinks": .003, "petrol": -.002, "car_care": .01}
PRICE_REGION = {"central": 6, "east": 3, "north": 1, "west": -2, "south": -4}
PRICE_TYPE = {"kiosk": 8, "station": 12, "shop": 0, "depot": -6}
OOS_RATE = {"kiosk": 2.2, "shop": 1.0, "depot": .6, "station": .8}        # stock-out days a month, on average
# Bought together: (line, line, lift); the rest of the pairs in a category are mildly related.
AFFINITY = [("bread", "dairy", 3.0), ("bread", "staples", 1.5), ("soft_drinks", "chips", 3.2), ("chips", "sweets", 2.0),
            ("energy", "petrol", 2.6), ("energy", "chips", 1.6), ("water", "petrol", 1.8), ("airtime", "sweets", 1.4),
            ("airtime", "soft_drinks", 1.6), ("electricity", "paraffin_gas", 2.2), ("power", "paraffin_gas", 2.4),
            ("power", "electricity", 2.0), ("cement", "timber", 3.0), ("cement", "plumbing", 1.8), ("paint", "timber", 1.6),
            ("plumbing", "paint", 1.4), ("staples", "tinned", 2.1), ("produce", "dairy", 1.7), ("hot_drinks", "biscuits", 2.5),
            ("hot_drinks", "dairy", 2.0), ("ice_cream", "soft_drinks", 1.5), ("lubricants", "car_care", 2.4),
            ("diesel", "lubricants", 1.9), ("cleaning", "toiletries", 2.6), ("transfers", "bills", 2.2),
            ("transfers", "airtime", 1.5), ("juice", "biscuits", 1.2), ("petrol", "car_care", 1.3), ("water", "ice_cream", 1.3),
            ("staples", "paraffin_gas", 1.6), ("electricity", "airtime", 1.7)]


def sales_months(end: dt.date, months: int) -> list[dt.date]:
    """The last `months` complete months before `end`'s month (the current one is still running)."""
    last = (end.replace(day=1) - dt.timedelta(days=1)).replace(day=1)
    return [(pd.Timestamp(last) - pd.DateOffset(months=months - 1 - k)).date() for k in range(months)]


def season(sub: str, months: list[dt.date]) -> np.ndarray:
    """A line's seasonal multiplier per month (Southern hemisphere: summer is December to February), with the
    festive December and the lean January after it, load-shedding spells and the building trade's year."""
    m = np.array([d.month for d in months])
    k = np.arange(len(months))
    summer = np.cos(2 * np.pi * (m - 1) / 12)            # +1 in January, -1 in July
    cat = SUBCATEGORIES[sub]
    amp = {"soft_drinks": .3, "water": .45, "ice_cream": .7, "juice": .2, "energy": .12,
           "paraffin_gas": -.6, "hot_drinks": -.3, "electricity": -.25}.get(sub, 0)
    out = 1 + amp * summer
    if cat in ("groceries", "snacks", "beverages", "household"):
        out = out * np.where(m == 12, 1.24, np.where(m == 1, .86, 1))
    if cat == "fuel":
        out = out * np.where(m == 12, 1.16, np.where(m == 4, 1.06, 1))
    if cat == "hardware":
        out = out * (1 + .22 * np.cos(2 * np.pi * (m - 10) / 12)) * np.where(m == 12, .68, 1)
    if sub == "power":                                      # load-shedding spells: these months from the end
        spells = {len(months) - 20: 3.1, len(months) - 19: 2.4, len(months) - 14: 2.0, len(months) - 6: 3.4,
                  len(months) - 5: 2.6}
        out = out * np.array([spells.get(i, 1.0) for i in k])
    return out


def make_products(seed: int, locs: pd.DataFrame, features: pd.DataFrame, months: list[dt.date], end: dt.date):
    """(location_products, product_sales): the lines each location sells (with its price against the market,
    100 = the market's), and their monthly revenue, units and stock-out days."""
    rng = np.random.default_rng([seed, 8])
    n_m = len(months)
    size = np.log(features.set_index("location_id").size_sqm.reindex(locs.location_id).to_numpy(float))
    z = pd.Series(size).groupby(locs.location_type.to_numpy()).transform(lambda s: (s - s.mean()) / (s.std() or 1))
    bigger = np.clip(.8 + .3 * z.to_numpy(), .5, 1.35)
    scale = rng.lognormal(0, .45, len(locs)) * np.clip(1 + .35 * z.to_numpy(), .4, 2)
    rows = []
    for i, loc in enumerate(locs.itertuples()):
        t = loc.location_type
        for cat, (_, _, subs) in CATEGORIES.items():
            for sub in subs:
                p = RANGE_EXCEPT.get((t, sub), RANGE[t][cat])
                if p and rng.random() < min(1.0, p * bigger[i]):
                    rows.append((i, loc.location_id, cat, sub))
    lp = pd.DataFrame(rows, columns=["i", "location_id", "category", "subcategory"])
    n = len(lp)
    t = locs.location_type.to_numpy()[lp.i]
    region = locs.region.to_numpy()[lp.i]
    lp["price_index"] = np.round(100 + np.array([PRICE_REGION[r] for r in region]) + np.array([PRICE_TYPE[x] for x in t])
                                 + rng.normal(0, 4, n), 1)
    # Some lines were added during the window, a few dropped: no sales before or after.
    start = np.where(rng.random(n) < .1, rng.integers(3, n_m - 2, n), 0)
    stop = np.where(rng.random(n) < .04, rng.integers(n_m // 2, n_m - 1, n), n_m)
    # A location that opened lately sells from the month it opened (nothing, if that month isn't complete yet).
    opened_on = [end - dt.timedelta(days=int(d)) for d in locs.opened_days_ago.to_numpy()[lp.i]]
    first = np.array([sum(m < o.replace(day=1) for m in months) for o in opened_on])
    start = np.maximum(start, first)
    lp["added_on"] = [months[s] if 0 < s < n_m else None for s in start]
    lp["dropped_on"] = [months[s] if s < n_m else None for s in stop]

    # Revenue: the place's takings, the category's share split over the lines it carries (by popularity).
    pop = np.array([CATEGORIES[c][2][s][2] for c, s in zip(lp.category, lp.subcategory)])
    share = np.array([CATEGORY_SHARE[x][c] for x, c in zip(t, lp.category)])
    norm = pd.Series(pop).groupby([lp.i.to_numpy(), lp.category.to_numpy()]).transform("sum").to_numpy()
    base = np.array([TURNOVER[x] for x in t]) * scale[lp.i] * share * pop / norm
    base = base * (1 - .6 * (lp.price_index.to_numpy() - 100) / 100)      # dearer sells a little less
    k = np.arange(n_m)
    trend = np.array([TREND.get(s, 0) for s in lp.subcategory]) + rng.normal(.002, .003, n)
    seasonal = np.stack([season(s, months) for s in lp.subcategory]) if n else np.empty((0, n_m))
    rev = base[:, None] * seasonal * (1 + trend[:, None]) ** (k[None, :] - n_m + 1) * rng.lognormal(0, .08, (n, n_m))
    live = (k[None, :] >= start[:, None]) & (k[None, :] < stop[:, None])
    lam = np.array([OOS_RATE[x] for x in t])[:, None] * np.where((lp.subcategory.to_numpy() == "power")[:, None],
                                                                   np.clip(seasonal, 1, None), 1)
    oos = np.minimum(rng.poisson(lam * np.ones((1, n_m))), 20)
    rev = rev * (1 - .8 * oos / 30) * live
    # Prices: the line's unit price, the place's position, inflation (0.45% a month) and a fuel hike 9 months ago.
    unit = np.array([CATEGORIES[c][2][s][1] for c, s in zip(lp.category, lp.subcategory)])[:, None] \
        * (lp.price_index.to_numpy()[:, None] / 100) * 1.0045 ** (k[None, :] - n_m + 1)
    hike = (lp.category.to_numpy() == "fuel")[:, None] & (k[None, :] >= n_m - 9)
    unit = unit * np.where(hike, 1.12, 1)
    rev = rev * np.where(hike, 1.06, 1)                    # dearer fuel: more rand, fewer litres
    sales = pd.DataFrame({
        "location_id": np.repeat(lp.location_id.to_numpy(), n_m),
        "month": np.tile(np.array(months, dtype=object), n),
        "category": np.repeat(lp.category.to_numpy(), n_m),
        "subcategory": np.repeat(lp.subcategory.to_numpy(), n_m),
        "revenue": np.round(rev.ravel(), 0),
        "units": np.round(rev.ravel() / unit.ravel()).astype(int),
        "oos_days": np.where(live, oos, 0).ravel(),
    })
    sales = sales[np.repeat(live.ravel(), 1)].reset_index(drop=True)
    return lp.drop(columns="i"), sales


def make_affinity(seed: int, locs: pd.DataFrame, sales: pd.DataFrame) -> pd.DataFrame:
    """Lines bought together, per region and type: baskets with both in the last three months, and their lift
    (how much more often than chance). Only pairs that both sell in that segment."""
    rng = np.random.default_rng([seed, 9])
    lift = {tuple(sorted((a, b))): x for a, b, x in AFFINITY}
    for cat, (_, _, subs) in CATEGORIES.items():
        names = sorted(subs)
        for a in names:
            for b in names:
                if a < b:
                    lift.setdefault((a, b), 1.15)
    recent = sales[sales.month >= sorted(sales.month.unique())[-3]].merge(
        locs[["location_id", "region", "location_type"]], on="location_id")
    units = recent.groupby(["region", "location_type", "subcategory"]).units.sum()
    rows = []
    for (region, ltype), u in units.groupby(level=[0, 1]):
        u = u.droplevel([0, 1])
        for (a, b), x in lift.items():
            if a in u.index and b in u.index:
                lx = x * rng.uniform(.85, 1.15)
                rows.append({"region": region, "location_type": ltype, "subcategory_a": a, "subcategory_b": b,
                             "baskets": int(lx * math.sqrt(u[a] * u[b]) * .03), "lift": round(lx, 2)})
    return pd.DataFrame(rows)


def product_tables(seed: int, locs: pd.DataFrame, features: pd.DataFrame, months: list[dt.date], end: dt.date):
    """Every product table: (categories, location_products, product_sales, product_affinity)."""
    cats = pd.DataFrame([{"category": c, "category_label": cl, "colour": col, "subcategory": s, "subcategory_label": sl,
                          "unit_price": price} for c, (cl, col, subs) in CATEGORIES.items()
                         for s, (sl, price, _) in subs.items()])
    lp, sales = make_products(seed, locs, features, months, end)
    return cats, lp, sales, make_affinity(seed, locs, sales)


PRODUCTS_SQL = """
DROP TABLE IF EXISTS product_affinity, product_sales, location_products, product_categories CASCADE;
CREATE TABLE product_categories (
  category text NOT NULL, category_label text NOT NULL, colour text NOT NULL, subcategory text PRIMARY KEY,
  subcategory_label text NOT NULL, unit_price numeric NOT NULL);
CREATE TABLE location_products (
  location_id uuid REFERENCES locations, category text NOT NULL, subcategory text REFERENCES product_categories,
  price_index numeric NOT NULL, added_on date, dropped_on date, PRIMARY KEY (location_id, subcategory));
CREATE TABLE product_sales (
  location_id uuid REFERENCES locations, month date NOT NULL, category text NOT NULL, subcategory text NOT NULL,
  revenue numeric NOT NULL, units integer NOT NULL, oos_days integer NOT NULL,
  PRIMARY KEY (location_id, month, subcategory));
CREATE INDEX product_sales_month ON product_sales (month, subcategory);
CREATE TABLE product_affinity (
  region text NOT NULL, location_type text NOT NULL, subcategory_a text NOT NULL, subcategory_b text NOT NULL,
  baskets integer NOT NULL, lift numeric NOT NULL, PRIMARY KEY (region, location_type, subcategory_a, subcategory_b));
COMMENT ON TABLE product_categories IS 'DEMO: made-up product categories and subcategories';
COMMENT ON TABLE location_products IS 'DEMO: the lines each location sells, and its price against the market (100)';
COMMENT ON TABLE product_sales IS 'DEMO: made-up monthly sales per location and subcategory (rand)';
COMMENT ON TABLE product_affinity IS 'DEMO: lines bought together, per region and location type';
"""


# The demo tenants' own files, in their folders of the tenants bucket (docs/tenant-storage-plan.md): what a
# customer's staff contact would send us, uploaded as staff do. Each tenant has a different one.
TENANT_FILES_BUCKET = "tenants"
TENANT_FILES = {
    # Summit Logistics: its fleet per depot and station (every region)
    "tenant_demo_summit_logistics/fleet.csv": ("location_type in ('depot', 'station')", "fleet"),
    # Harbor Foods: a weekly visit target per shop and kiosk (north and central, its regions)
    "tenant_demo_harbor_foods/targets.csv": ("location_type in ('shop', 'kiosk') and region in ('north', 'central')",
                                             "targets"),
}


def tenant_file(kind: str, seed: int, locs: pd.DataFrame) -> str:
    """The CSV text of one tenant file for these locations (location_id, name, location_type), the same every run."""
    rng = np.random.default_rng(seed + (11 if kind == "fleet" else 13))
    out = io.StringIO()
    if kind == "fleet":
        big = (locs.location_type == "depot").to_numpy()
        vehicles = np.where(big, rng.integers(4, 15, len(locs)), rng.integers(1, 6, len(locs)))
        drivers = np.ceil(vehicles * rng.uniform(1.1, 1.6, len(locs))).astype(int)
        pd.DataFrame({"location_id": locs.location_id, "depot_code": [f"SL-{i:03d}" for i in range(1, len(locs) + 1)],
                      "vehicles": vehicles, "drivers": drivers}).to_csv(out, index=False)
    else:
        target = rng.integers(9, 20, len(locs)) * 5                   # 45 to 95 a week: about half are on target
        pd.DataFrame({"location_id": locs.location_id, "store_code": [f"HF{i:04d}" for i in range(1, len(locs) + 1)],
                      "weekly_visit_target": target}).to_csv(out, index=False)
    return out.getvalue()


def seed_tenant_files(conn, s3, cfg: dict) -> None:
    """The demo tenants' files, written every run (small, and the same for the same locations)."""
    for path, (where, kind) in TENANT_FILES.items():
        locs = pd.DataFrame(conn.execute(f"SELECT location_id::text, name, location_type FROM locations "
                                         f"WHERE {where} ORDER BY name, location_id").fetchall(),
                            columns=["location_id", "name", "location_type"])
        with s3.open_output_stream(f"{TENANT_FILES_BUCKET}/{path}", metadata={"Content-Type": "text/csv"}) as out:
            out.write(tenant_file(kind, cfg["seed"], locs).encode())
        print(f"demo data: s3://{TENANT_FILES_BUCKET}/{path} ({len(locs)} rows, the tenant's own file)", flush=True)


def seed_products(conn, cfg: dict, end: dt.date) -> None:
    """The product tables, made when missing or of another version (the movement and the rest stay)."""
    want = json.dumps({"version": PRODUCTS_VERSION, "seed": cfg["seed"], "locations": cfg["locations"],
                       "months": cfg["months"]}, sort_keys=True)
    have = dict(conn.execute("SELECT key, value FROM demo_meta").fetchall())
    if have.get("products") == want and conn.execute("SELECT to_regclass('product_sales')").fetchone()[0]:
        print(f"demo data: products already there (through {have.get('products_through')}); nothing to do", flush=True)
        return
    locs = make_locations(cfg["seed"], cfg["locations"])
    feats = make_features(cfg["seed"], locs, end)
    months = sales_months(end, cfg["months"])
    cats, lp, sales, aff = product_tables(cfg["seed"], locs, feats, months, end)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(PRODUCTS_SQL)
        copy(cur, "product_categories", cats)
        copy(cur, "location_products", lp)
        copy(cur, "product_sales", sales)
        copy(cur, "product_affinity", aff)
        for kv in (("products", want), ("products_through", months[-1].isoformat())):
            cur.execute("INSERT INTO demo_meta VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = excluded.value", kv)
    print(f"demo data: products: {len(cats)} lines in {cats.category.nunique()} categories, {len(lp):,} stocked, "
          f"{len(sales):,} monthly sales rows ({months[0]} to {months[-1]}), {len(aff)} affinities", flush=True)


# --- writing it (the seed job) ---------------------------------------------------------------

SCHEMA_SQL = """
DROP TABLE IF EXISTS product_affinity, product_sales, location_products, product_categories,
  wards, ward_seeds, movement_density, location_images, location_measurement, location_features,
  locations, demo_meta CASCADE;
CREATE TABLE locations (
  location_id uuid PRIMARY KEY, name text NOT NULL, location_type text NOT NULL, region text NOT NULL,
  lat double precision NOT NULL, lon double precision NOT NULL,
  geom geometry(Point, 4326) GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)) STORED,
  opened_on date);
CREATE INDEX locations_geom ON locations USING gist (geom);
CREATE TABLE location_features (
  location_id uuid PRIMARY KEY REFERENCES locations, size_sqm int, opening_hours text, has_parking boolean,
  staff_count int, survey_date date, owner_contact text);
CREATE TABLE location_measurement (
  location_id uuid REFERENCES locations, period_start date, metric text, value double precision, origin text,
  PRIMARY KEY (location_id, period_start, metric));
CREATE TABLE location_images (
  location_id uuid REFERENCES locations, position int, kind text, caption text, url text NOT NULL,
  PRIMARY KEY (location_id, position));
CREATE TABLE movement_density (
  day date NOT NULL, lat double precision NOT NULL, lon double precision NOT NULL, region text NOT NULL,
  pings integer NOT NULL, devices integer NOT NULL,
  geom geometry(Point, 4326) GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)) STORED,
  PRIMARY KEY (day, lat, lon));
CREATE INDEX movement_density_geom ON movement_density USING gist (geom);
CREATE INDEX movement_density_day ON movement_density (day);
COMMENT ON TABLE movement_density IS 'DEMO: pings and devices per ~100 m cell per day (Martin: demo_movement)';
CREATE TABLE ward_seeds (
  fid int, ward_id text PRIMARY KEY, name text, region text, lat double precision, lon double precision,
  geom geometry(Point, 4326) GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)) STORED);
CREATE TABLE demo_meta (key text PRIMARY KEY, value text);
COMMENT ON TABLE location_images IS 'DEMO: placeholder pictures (SVG) in the public-read bucket demo-images';
COMMENT ON TABLE locations IS 'DEMO: made-up locations in Centurion (docs/demo-plan.md)';
COMMENT ON TABLE location_features IS 'DEMO: one made-up survey row per location; owner_contact is governed';
COMMENT ON TABLE location_measurement IS 'DEMO: monthly survey indices (0-10) per location';
"""


DENSITY_CELL = 0.001     # degrees (~110 m north-south, ~100 m east-west here)


def density_day(pings: pd.DataFrame, day: dt.date) -> pd.DataFrame:
    """Pings and distinct devices per grid cell (its centre) for one day, with the cell's region."""
    if pings.empty:
        return pd.DataFrame(columns=["day", "lat", "lon", "region", "pings", "devices"])
    cells = pings.assign(lat=(np.floor(pings.lat / DENSITY_CELL) + 0.5) * DENSITY_CELL,
                         lon=(np.floor(pings.lon / DENSITY_CELL) + 0.5) * DENSITY_CELL)
    out = cells.groupby(["lat", "lon"]).agg(pings=("device_id", "size"), devices=("device_id", "nunique")).reset_index()
    out["lat"], out["lon"] = out.lat.round(4), out.lon.round(4)
    out.insert(0, "day", day)
    out.insert(3, "region", region_of(out.lat, out.lon))
    return out


def copy(cur, table: str, df: pd.DataFrame) -> None:
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, na_rep="\\N")
    buf.seek(0)
    with cur.copy(f"COPY {table} ({', '.join(df.columns)}) FROM STDIN WITH (FORMAT csv, NULL '\\N')") as cp:
        cp.write(buf.read())


def settings() -> dict:
    return {"version": os.environ.get("DEMO_VERSION", "1"), "seed": int(os.environ.get("DEMO_SEED", "2026")),
            "locations": int(os.environ.get("DEMO_LOCATIONS", "500")),
            "devices": int(os.environ.get("DEMO_DEVICES", "3000")), "days": int(os.environ.get("DEMO_DAYS", "90")),
            "months": int(os.environ.get("DEMO_MONTHS", "24")),
            "images": int(os.environ.get("DEMO_IMAGES", "2")),
            "wards": int(os.environ.get("DEMO_WARDS", "24")),
            "image_base": os.environ.get("DEMO_IMAGE_BASE", "")}


def main() -> None:
    import psycopg
    import pyarrow as pa
    from pyarrow import fs, parquet

    cfg = settings()
    want = json.dumps(cfg, sort_keys=True)
    dsn = (f"host={os.environ['PGHOST']} dbname={os.environ['PGDATABASE']} user={os.environ['PGUSER']} "
           f"password={os.environ['PGPASSWORD']} sslmode=require")
    s3 = fs.S3FileSystem(access_key=os.environ["AWS_ACCESS_KEY_ID"], secret_key=os.environ["AWS_SECRET_ACCESS_KEY"],
                         endpoint_override=os.environ["S3_ENDPOINT"].split("://", 1)[1],
                         scheme=os.environ["S3_ENDPOINT"].split("://", 1)[0], allow_bucket_creation=False)
    bucket = os.environ["S3_BUCKET"]
    with psycopg.connect(dsn) as conn:
        have = None
        if conn.execute("SELECT to_regclass('demo_meta')").fetchone()[0]:
            have = dict(conn.execute("SELECT key, value FROM demo_meta").fetchall())
        files = [f for f in s3.get_file_info(fs.FileSelector(f"{bucket}/movement", recursive=True, allow_not_found=True))
                 if f.type == fs.FileType.File]
        if have and have.get("settings") == want and len(files) == cfg["days"]:
            print(f"demo data: already there ({have.get('made')}, movement {have.get('movement_from')} to "
                  f"{have.get('movement_to')}, {len(files)} days); nothing to do", flush=True)
            seed_products(conn, cfg, dt.date.fromisoformat(have["movement_to"]))
            seed_tenant_files(conn, s3, cfg)
            return

        end = (dt.datetime.now(SAST) - dt.timedelta(days=1)).date()
        start = end - dt.timedelta(days=cfg["days"] - 1)
        locs = make_locations(cfg["seed"], cfg["locations"])
        feats = make_features(cfg["seed"], locs, end)
        idx = make_indices(cfg["seed"], locs, feats, cfg["months"], end)
        print(f"demo data: {len(locs)} locations, {len(idx)} index rows; movement {start} to {end}", flush=True)

        table = locs.drop(columns="opened_days_ago").assign(
            opened_on=[(end - dt.timedelta(days=int(d))) if d < 10_000 else None for d in locs.opened_days_ago])
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)
            copy(cur, "locations", table)
            copy(cur, "location_features", feats)
            copy(cur, "location_measurement", idx)
        print("demo data: tables locations, location_features, location_measurement in demo-db", flush=True)
        with conn.transaction(), conn.cursor() as cur:
            copy(cur, "ward_seeds", make_ward_seeds(cfg["seed"], cfg["wards"]))
            cur.execute(WARDS_SQL)
        n_wards = conn.execute("SELECT count(*) FROM wards").fetchone()[0]
        print(f"demo data: {n_wards} made-up wards (Voronoi cells over Centurion)", flush=True)

        images_bucket = os.environ["S3_IMAGES_BUCKET"]
        pics, svgs = make_images(cfg["seed"], locs, cfg["image_base"], cfg["images"])
        s3.delete_dir_contents(f"{images_bucket}/pictures", missing_dir_ok=True)
        for path, svg in svgs.items():
            with s3.open_output_stream(f"{images_bucket}/{path}",
                                       metadata={"Content-Type": "image/svg+xml", "Cache-Control": "max-age=86400"}) as out:
                out.write(svg.encode())
        with conn.transaction(), conn.cursor() as cur:
            copy(cur, "location_images", pics)
        print(f"demo data: {len(svgs)} pictures in s3://{images_bucket}/pictures/ (public read: {cfg['image_base']}/...)",
              flush=True)

        s3.delete_dir_contents(f"{bucket}/movement", missing_dir_ok=True)
        devices = make_devices(cfg["seed"], locs, cfg["devices"])
        rows, density = 0, []
        for k in range(cfg["days"]):
            day = start + dt.timedelta(days=k)
            df = movement_day(cfg["seed"], locs, devices, day, end)
            parquet.write_table(pa.Table.from_pandas(df, preserve_index=False),
                                f"{bucket}/movement/day={day.isoformat()}/pings.parquet", filesystem=s3,
                                compression="zstd")
            rows += len(df)
            density.append(density_day(df, day))
            if k % 15 == 14 or k == cfg["days"] - 1:
                print(f"demo data: movement {k + 1}/{cfg['days']} days, {rows:,} pings", flush=True)

        cells = pd.concat(density, ignore_index=True)
        with conn.transaction(), conn.cursor() as cur:
            copy(cur, "movement_density", cells)
        print(f"demo data: movement_density, {len(cells):,} cell-days for Martin's heatmap", flush=True)

        meta = {"settings": want, "made": dt.datetime.now(SAST).isoformat(timespec="seconds"),
                "movement_from": start.isoformat(), "movement_to": end.isoformat(), "pings": str(rows)}
        with conn.transaction():
            for kv in meta.items():
                conn.execute("INSERT INTO demo_meta VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = "
                             "excluded.value", kv)
        seed_products(conn, cfg, end)
        seed_tenant_files(conn, s3, cfg)
        print(f"demo data: done ({rows:,} pings in s3://{bucket}/movement/day=*/)", flush=True)


if __name__ == "__main__":
    main()
