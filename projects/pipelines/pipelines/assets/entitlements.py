"""Entitlements: which tenant may see what, merged from every provider into the
sandbox schema `entitlements`, where the widget server reads it to scope what
a tenant's pages show.

A tenant is anyone we show data to: an M360 subscription, or a customer we
define ourselves (a file in pipelines/tenants/, reviewed by pull request like
any other change). Each has grants, one row per (dimension, value):

    country        ISO code (ZA)            which countries' locations
    admin_1        province name            narrows country (optional)
    location_type  location type id or *    which kinds of outlet
    field          column name or *         which location_features columns
    dataset        table name               datasets curated for the tenant (in its own schema)
    widget         widget name              which widgets (none: any tenant-safe widget)

A dimension without grants allows nothing, except admin_1 and widget, which
only narrow. "*" allows everything in that dimension.

Providers:
- m360: subscriptions of the M360 environment below (read through the
  warehouse source, where it is linked as a foreign schema). Country, location
  types and detail fields map onto the grants; a subscription without its own
  field list gets M360's default viewable fields.
- playground: pipelines/tenants/*.yaml.
"""

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

import dagster as dg
import pandas as pd
import psycopg
import yaml

from playground_helpers import sandbox_url, source_creds

from ..sandbox import duckdb_with_sandbox

M360 = "m360_azure_sit"                      # the M360 environment this playground follows
TENANTS = Path(__file__).resolve().parent.parent / "tenants"
DIMENSIONS = {"country", "admin_1", "location_type", "field", "dataset", "widget"}


def _snake(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name or "").lower()


def _read(conn, sql: str, *params) -> pd.DataFrame:
    cur = conn.execute(sql, params or None)
    return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])


def _m360(conn, feature_cols: set[str], type_ids: set[str]):
    """M360 subscriptions as tenants and grants; also the governed field catalogue."""
    subs = _read(conn, f'''
        SELECT s."Id"::text AS external_id, s."Name" AS name, c."Code" AS country, s."IsActive" AS active,
               s."StartDate" AS starts, s."EndDate" AS ends
        FROM {M360}."Subscriptions" s LEFT JOIN {M360}."Countries" c ON c."Id" = s."CountryId"''')
    types = _read(conn, f'''SELECT "SubscriptionId"::text AS external_id, "LocationTypeId"::text AS value
                            FROM {M360}."SubscriptionLocationTypes"''')
    fmap = _read(conn, f'''SELECT "Id"::text AS id, "LocationFeatureFieldName" AS field, "Name" AS label,
                                  "IsDefault" AS is_default, "IsViewable" AS viewable
                           FROM {M360}."AvailableDetailFieldMaps"''')
    sub_fields = _read(conn, f'''SELECT "SubscriptionId"::text AS external_id, "AvailableDetailFieldMapId"::text AS id,
                                        "IsViewable" AS viewable
                                 FROM {M360}."SubscriptionLocationDetailFields"''')
    fmap["column_name"] = fmap["field"].map(_snake)
    matched = fmap[fmap["column_name"].isin(feature_cols)]
    unmatched = sorted(fmap.loc[~fmap["column_name"].isin(feature_cols), "field"].dropna())
    defaults = set(matched.loc[matched["is_default"] & matched["viewable"], "column_name"])
    col_of = dict(zip(matched["id"], matched["column_name"]))

    tenants, grants = [], []
    for s in subs.itertuples():
        tid = f"m360:{s.external_id}"
        tenants.append({"tenant_id": tid, "provider": "m360", "external_id": s.external_id, "name": s.name,
                        "active": bool(s.active), "starts": s.starts, "ends": s.ends})
        if s.country:
            grants.append((tid, "country", s.country))
        for v in types.loc[types["external_id"] == s.external_id, "value"]:
            if v in type_ids:
                grants.append((tid, "location_type", v))
        own = sub_fields[sub_fields["external_id"] == s.external_id]
        viewable = ({col_of[i] for i, ok in zip(own["id"], own["viewable"]) if ok and i in col_of}
                    if len(own) else defaults)
        grants += [(tid, "field", c) for c in sorted(viewable)]
    catalogue = matched[["column_name", "label"]].drop_duplicates("column_name").assign(provider="m360")
    return tenants, grants, catalogue, unmatched


def _playground(type_by_name: dict[str, str]):
    """Tenant files in pipelines/tenants/*.yaml."""
    tenants, grants, problems = [], [], []
    for path in sorted(TENANTS.glob("*.yaml")):
        d = yaml.safe_load(path.read_text()) or {}
        key = d.get("id") or path.stem
        tid = f"playground:{key}"
        tenants.append({"tenant_id": tid, "provider": "playground", "external_id": key, "name": d.get("name", key),
                        "active": bool(d.get("active", True)), "starts": d.get("starts"), "ends": d.get("ends"),
                        "demo": bool(d.get("demo", False))})
        for dim, values in (d.get("grants") or {}).items():
            if dim not in DIMENSIONS:
                problems.append(f"{path.name}: unknown dimension {dim!r}")
                continue
            for v in values if isinstance(values, list) else [values]:
                v = str(v)
                if dim == "location_type" and v != "*" and v not in type_by_name.values():
                    if v.lower() not in type_by_name:
                        problems.append(f"{path.name}: unknown location type {v!r}")
                        continue
                    v = type_by_name[v.lower()]
                grants.append((tid, dim, v))
    return tenants, grants, problems


def _pick_demo(tenants: pd.DataFrame, grants: pd.DataFrame) -> set[str]:
    """Three current M360 subscriptions that show the model off, preferring ones with their own field lists: South
    Africa with the most fields and types, South Africa with the fewest types, and the best-covered elsewhere."""
    now = pd.Timestamp.now(tz="UTC")
    starts = pd.to_datetime(tenants["starts"], utc=True, errors="coerce")
    ends = pd.to_datetime(tenants["ends"], utc=True, errors="coerce")
    current = tenants["active"] & (starts.isna() | (starts <= now)) & (ends.isna() | (ends > now))
    m = tenants[(tenants["provider"] == "m360") & current].copy()
    g = grants[grants["tenant_id"].isin(m["tenant_id"])]
    m["country"] = m["tenant_id"].map(g[g["dimension"] == "country"].set_index("tenant_id")["value"])
    m["types"] = m["tenant_id"].map(g[g["dimension"] == "location_type"].groupby("tenant_id").size()).fillna(0)
    m["fields"] = m["tenant_id"].map(g[g["dimension"] == "field"].groupby("tenant_id").size()).fillna(0)
    m = m[m["types"] > 0].sort_values(["fields", "types", "tenant_id"], ascending=[False, False, True])
    za = m[m["country"] == "ZA"]
    picks = []
    if len(za):
        picks.append(za.iloc[0]["tenant_id"])
        rest = za[za["tenant_id"] != picks[0]]
        rest = rest[rest["fields"] > 2] if (rest["fields"] > 2).any() else rest
        if len(rest):
            picks.append(rest.sort_values(["types", "tenant_id"]).iloc[0]["tenant_id"])
    other = m[~m["country"].isin(["ZA", "DEM"]) & m["country"].notna()]
    if len(other):
        picks.append(other.iloc[0]["tenant_id"])
    return set(picks)


@dg.asset(
    group_name="entitlements",
    kinds={"postgres"},
    description="Tenants and their grants (entitlements.tenants, entitlements.grants) from M360 subscriptions and "
                "the tenant files in pipelines/tenants/, plus the catalogues they refer to (countries, location "
                "types, governed fields).",
)
def entitlements(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    with psycopg.connect(source_creds("warehouse").dsn) as conn:
        conn.read_only = True
        feature_cols = set(_read(conn, """SELECT column_name FROM information_schema.columns
                                          WHERE table_schema = 'warehouse' AND table_name = 'location_features'""")
                           ["column_name"])
        ltypes = _read(conn, """SELECT id::text AS location_type_id, location_type AS name,
                                       location_consumption_type AS consumption
                                FROM warehouse.location_segmentation""")
        countries = _read(conn, """
            SELECT split_part(iso3166_2, '-', 1) AS code, admin_0 AS name, count(*) AS locations
            FROM warehouse.location_geometry WHERE iso3166_2 IS NOT NULL AND admin_0 IS NOT NULL GROUP BY 1, 2""")
        m_tenants, m_grants, catalogue, unmatched = _m360(conn, feature_cols, set(ltypes["location_type_id"]))
    p_tenants, p_grants, problems = _playground({n.lower(): i for i, n in zip(ltypes["location_type_id"], ltypes["name"])})
    for p in problems:
        context.log.warning(p)

    tenants = pd.DataFrame(m_tenants + p_tenants)
    tenants["demo"] = tenants["demo"].fillna(False).astype(bool) if "demo" in tenants else False
    grants = pd.DataFrame(m_grants + p_grants, columns=["tenant_id", "dimension", "value"]).drop_duplicates()
    tenants.loc[tenants["tenant_id"].isin(_pick_demo(tenants, grants)), "demo"] = True
    for col in ("starts", "ends"):
        tenants[col] = pd.to_datetime(tenants[col], utc=True, errors="coerce")

    def version(t):   # changes whenever the tenant's validity or grants change
        g = grants[grants["tenant_id"] == t.tenant_id].sort_values(["dimension", "value"]).values.tolist()
        raw = json.dumps([t.active, str(t.starts), str(t.ends), g], default=str)
        return hashlib.sha1(raw.encode()).hexdigest()[:12]
    tenants["version"] = [version(t) for t in tenants.itertuples()]
    tenants["synced_at"] = dt.datetime.now(dt.timezone.utc)

    # Countries: the code, and the admin_0 names the warehouse (and Martin) use for it; the commonest first.
    countries = countries.sort_values(["code", "locations"], ascending=[True, False])
    country_cat = countries.groupby("code").agg(name=("name", "first"), names=("name", list),
                                                locations=("locations", "sum")).reset_index()
    country_cat["names"] = country_cat["names"].map(json.dumps)

    con = duckdb_with_sandbox()
    for name, df in {"tenants": tenants, "grants": grants, "countries": country_cat,
                     "location_types": ltypes, "fields": catalogue}.items():
        con.register(f"{name}_df", df)
        con.execute(f"DROP TABLE IF EXISTS sb.entitlements.{name}")
        con.execute(f"CREATE TABLE sb.entitlements.{name} AS SELECT * FROM {name}_df")
    with psycopg.connect(sandbox_url()) as pg:
        pg.execute("CREATE INDEX IF NOT EXISTS grants_tenant ON entitlements.grants (tenant_id, dimension)")

    by_provider = tenants.groupby("provider").size().to_dict()
    context.log.info(f"tenants: {by_provider}; demo: {sorted(tenants.loc[tenants['demo'], 'tenant_id'])}")
    if unmatched:
        context.log.warning(f"M360 fields with no warehouse.location_features column: {', '.join(unmatched)}")
    return dg.MaterializeResult(metadata={
        "tenants": len(tenants), **{f"{k} tenants": int(v) for k, v in by_provider.items()},
        "active": int(tenants["active"].sum()), "grants": len(grants),
        "demo tenants": dg.MetadataValue.json(sorted(tenants.loc[tenants["demo"], "tenant_id"])),
        "governed fields": len(catalogue), "unmatched M360 fields": dg.MetadataValue.json(unmatched),
        "tenant file problems": dg.MetadataValue.json(problems),
    })


@dg.asset(
    group_name="entitlements",
    kinds={"postgres"},
    description="The keys tenant checks need, so the widget server never asks the warehouse whether a location is in "
                "scope: every location's country, type and province (entitlements.scope_locations), the provinces "
                "per country (entitlements.scope_areas), and every boundary's country and province "
                "(entitlements.scope_boundaries).",
)
def scope_index(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    with psycopg.connect(source_creds("warehouse").dsn) as conn:
        conn.read_only = True
        rows = _read(conn, """
            SELECT l.id::text AS location_id, nullif(split_part(g.iso3166_2, '-', 1), '') AS country_code,
                   l.location_segmentation_id::text AS location_type_id, g.admin_1, g.admin_2
            FROM warehouse.locations l
            LEFT JOIN warehouse.location_geometry g ON g.location_id = l.id""")
        # Each boundary's province: walk up parent_id to admin level 1. Countries by the names the
        # warehouse uses for them (location_geometry.admin_0), mapped to ISO codes.
        bounds = _read(conn, """
            WITH RECURSIVE up AS (
                SELECT id AS boundary_id, id, parent_id, admin_level, name, country FROM warehouse.boundaries_africa
                UNION ALL
                SELECT up.boundary_id, b.id, b.parent_id, b.admin_level, b.name, up.country
                FROM up JOIN warehouse.boundaries_africa b ON b.id = up.parent_id WHERE up.admin_level > 1)
            SELECT boundary_id::text, max(country) AS country,
                   max(admin_level) FILTER (WHERE id = boundary_id) AS admin_level,
                   max(name) FILTER (WHERE admin_level = 1) AS province
            FROM up GROUP BY boundary_id""")
        codes = dict(conn.execute("""SELECT DISTINCT ON (admin_0) admin_0, split_part(iso3166_2, '-', 1)
                                     FROM warehouse.location_geometry WHERE admin_0 IS NOT NULL AND iso3166_2 IS NOT NULL
                                     ORDER BY admin_0""").fetchall())
    bounds["country_code"] = bounds["country"].map(codes)
    con = duckdb_with_sandbox()
    con.register("rows_df", rows)
    con.execute("DROP TABLE IF EXISTS sb.entitlements.scope_locations")
    con.execute("""CREATE TABLE sb.entitlements.scope_locations AS
                   SELECT location_id::UUID AS location_id, country_code, location_type_id::UUID AS location_type_id,
                          admin_1, admin_2 FROM rows_df""")
    con.execute("DROP TABLE IF EXISTS sb.entitlements.scope_areas")
    con.execute("""CREATE TABLE sb.entitlements.scope_areas AS
                   SELECT country_code, admin_1, count(*)::BIGINT AS locations FROM rows_df
                   WHERE country_code IS NOT NULL AND admin_1 IS NOT NULL GROUP BY ALL""")
    con.register("bounds_df", bounds)
    con.execute("DROP TABLE IF EXISTS sb.entitlements.scope_boundaries")
    con.execute("""CREATE TABLE sb.entitlements.scope_boundaries AS
                   SELECT boundary_id::UUID AS boundary_id, country_code, admin_level::INTEGER AS admin_level, province
                   FROM bounds_df""")
    with psycopg.connect(sandbox_url()) as pg:
        pg.execute("ALTER TABLE entitlements.scope_locations ADD PRIMARY KEY (location_id)")
        pg.execute("ALTER TABLE entitlements.scope_boundaries ADD PRIMARY KEY (boundary_id)")
    located = int(rows["country_code"].notna().sum())
    context.log.info(f"{len(rows):,} locations, {located:,} with a country")
    return dg.MaterializeResult(metadata={"locations": len(rows), "with country": located,
                                          "countries": int(rows["country_code"].nunique()), "boundaries": len(bounds),
                                          "boundaries without a country code": int(bounds["country_code"].isna().sum())})
