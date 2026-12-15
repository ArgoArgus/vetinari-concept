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


# --- writing it (the seed job) ---------------------------------------------------------------

SCHEMA_SQL = """
DROP TABLE IF EXISTS wards, ward_seeds, movement_density, location_images, location_measurement, location_features,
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
        print(f"demo data: done ({rows:,} pings in s3://{bucket}/movement/day=*/)", flush=True)


if __name__ == "__main__":
    main()
