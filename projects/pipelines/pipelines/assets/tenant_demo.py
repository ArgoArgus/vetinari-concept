"""A dataset curated for one tenant: `accounts` in each tenant's own schema
(tenant_<id>, e.g. tenant_playground_demo_brewing), the outlets a tenant with an
`accounts` grant sells to, with its own account details.

The account details are made up (this is a demo of tenant-owned data, not a
real customer's book): a deterministic pick of the tenant's in-scope outlets,
with an account number, a tier, a sales rep and a monthly volume. Each
tenant's rows go into its own schema, which only that tenant's database role
(and staff) can read: entitlements.ensure_tenant() makes the role and schema.
Widgets read it with query("tenant", ...), as the tenant's role.
"""

import hashlib

import dagster as dg
import pandas as pd
import psycopg

from playground_helpers import sandbox_url, source_creds

from ..sandbox import duckdb_with_sandbox
from .entitlements import entitlements, scope_index

ACCOUNTS = 80                     # per tenant
TIERS = ["Gold", "Silver", "Bronze"]
REPS = ["Rep North", "Rep East", "Rep South", "Rep West"]


def _h(*parts) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


@dg.asset(
    group_name="entitlements",
    deps=[entitlements, scope_index],
    kinds={"postgres"},
    description="Made-up accounts for each tenant with an `accounts` dataset grant, in the tenant's own schema "
                "(tenant_<id>.accounts): a deterministic pick of verified outlets in the tenant's scope, with account "
                "number, tier, rep and monthly volume.",
)
def tenant_accounts(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    with psycopg.connect(sandbox_url()) as pg:
        grants = pd.DataFrame(pg.execute("""
            SELECT g.tenant_id, g.dimension, g.value FROM entitlements.grants g
            JOIN entitlements.tenants t USING (tenant_id)
            WHERE t.active AND g.tenant_id IN (SELECT tenant_id FROM entitlements.grants
                                               WHERE dimension = 'dataset' AND value = 'accounts')""").fetchall(),
                              columns=["tenant_id", "dimension", "value"])
    out = []
    with psycopg.connect(source_creds("warehouse").dsn) as conn:
        conn.read_only = True
        for tenant, g in grants.groupby("tenant_id"):
            by = lambda d: [v for v in g.loc[g["dimension"] == d, "value"]]
            where, params = ["v.name = 'Verified'"], {}
            if "*" not in by("country"):
                where.append("split_part(geo.iso3166_2, '-', 1) = ANY(%(countries)s)")
                params["countries"] = by("country")
            if by("admin_1"):
                where.append("geo.admin_1 = ANY(%(admin_1)s)")
                params["admin_1"] = by("admin_1")
            if "*" not in by("location_type"):
                where.append("l.location_segmentation_id::text = ANY(%(types)s)")
                params["types"] = by("location_type")
            cur = conn.execute(f"""
                SELECT l.id::text AS location_id, l.name AS outlet, s.location_type, geo.admin_2 AS area
                FROM warehouse.locations l
                JOIN warehouse.location_geometry geo ON geo.location_id = l.id
                JOIN warehouse.location_segmentation s ON s.id = l.location_segmentation_id
                JOIN warehouse.verification_statuses v ON v.id = l.verification_status_id
                WHERE {' AND '.join(where)}
                ORDER BY md5(l.id::text || %(tenant)s) LIMIT {ACCOUNTS}""", {**params, "tenant": tenant})
            rows = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
            for n, r in enumerate(rows.itertuples(), 1):
                h = _h(tenant, r.location_id)
                out.append({"tenant_id": tenant, "location_id": r.location_id, "account_no": f"ACC-{1000 + n:04d}",
                            "account_name": (r.outlet or "").strip(), "location_type": r.location_type,
                            "area": r.area, "tier": TIERS[h % 3], "rep": REPS[(h >> 3) % 4],
                            "monthly_volume_hl": round(2 + (h % 400) / 10, 1)})
            context.log.info(f"{tenant}: {len(rows)} accounts")

    df = pd.DataFrame(out, columns=["tenant_id", "location_id", "account_no", "account_name", "location_type",
                                    "area", "tier", "rep", "monthly_volume_hl"])
    # Each tenant's own schema (and role), made by the platform; then its table, written there.
    with psycopg.connect(sandbox_url()) as pg:
        schemas = {t: pg.execute("SELECT entitlements.ensure_tenant(%s)", (t,)).fetchone()[0]
                   for t in grants["tenant_id"].unique()}
    con = duckdb_with_sandbox()
    for tenant, schema in schemas.items():
        con.register("accounts_df", df[df["tenant_id"] == tenant])
        con.execute(f'DROP TABLE IF EXISTS sb."{schema}".accounts')
        con.execute(f"""CREATE TABLE sb."{schema}".accounts AS
                        SELECT tenant_id, location_id::UUID AS location_id, account_no, account_name, location_type,
                               area, tier, rep, monthly_volume_hl::DOUBLE AS monthly_volume_hl FROM accounts_df""")
        con.unregister("accounts_df")
    return dg.MaterializeResult(metadata={"accounts": len(df), "tenants": len(schemas),
                                          "schemas": dg.MetadataValue.json(sorted(schemas.values()))})
