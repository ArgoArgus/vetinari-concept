"""DEMO: the demo set's two tenants and their grants (docs/demo-plan.md).

Two made-up customers with different scopes, to show tenant-safe widgets keep to each one's grants:

- demo:harbor-foods: the north and central regions, shops and kiosks; the map, card, trend and movement
  heatmap widgets, and the one on its own targets file (targets.csv); no owner contacts.
- demo:summit-logistics: every region, depots and stations; every tenant-safe widget; the governed
  column owner_contact; and its own dataset visits_export (weekly visits of its locations, in its schema
  tenant_demo_summit_logistics, read with query("tenant", ..., dataset="visits_export")).

Each also has its own file in its folder of the tenants bucket, written by the demo seed (Summit's fleet.csv,
Harbor Foods' targets.csv), read by the widgets that need it (tenant_files=[...]).

As the platform's tenants guidance says (widgets/README.md): tenants are never deleted, only made
inactive, and only provider 'demo' rows change. It runs again when TENANTS changes (the code version);
removed with the demo set (playgroundctl demo-remove).
"""

import hashlib
import json

import dagster as dg

PROVIDER = "demo"
GOVERNED = ["owner_contact"]
TENANTS = {
    "demo:harbor-foods": {
        "name": "Harbor Foods (demo)",
        "grants": {"region": ["north", "central"], "location_type": ["shop", "kiosk"],
                   "widget": ["demo-location-map", "demo-location-card", "demo-visits-trend",
                              "demo-movement-heatmap", "demo-area-summary", "demo-visit-targets"]},
    },
    "demo:summit-logistics": {
        "name": "Summit Logistics (demo)",
        "grants": {"region": ["*"], "location_type": ["depot", "station"], "column": ["owner_contact"],
                   "dataset": ["visits_export"]},
    },
}
VERSION = hashlib.sha256(json.dumps([TENANTS, GOVERNED], sort_keys=True).encode()).hexdigest()[:12]


def grant_rows() -> list[tuple[str, str, str]]:
    return [(t, dim, v) for t, spec in TENANTS.items() for dim, values in spec["grants"].items() for v in values]


@dg.asset(
    group_name="demo",
    kinds={"postgres"},
    tags={"demo": "true"},
    deps=["demo_location_measurement"],
    code_version=VERSION,
    automation_condition=(dg.AutomationCondition.missing() & ~dg.AutomationCondition.in_progress()
                          & ~dg.AutomationCondition.execution_failed())
    | dg.AutomationCondition.code_version_changed(),
    description="DEMO: the demo tenants (Harbor Foods, Summit Logistics), their grants, and Summit's dataset",
)
def demo_tenants() -> dg.MaterializeResult:
    import psycopg

    from playground_helpers import sandbox_url, source_creds, target_schema

    if target_schema("demo") != "demo":
        raise dg.Failure("demo_tenants writes the tenancy contract: run it in Dagster (a person can't write it)")
    ids = list(TENANTS)
    with psycopg.connect(source_creds("demo").dsn) as src:     # Summit's locations: depots and stations
        summit = [r[0] for r in src.execute(
            "SELECT location_id FROM locations WHERE location_type IN ('depot', 'station')").fetchall()]
    with psycopg.connect(sandbox_url()) as con:      # one transaction: readers never see it half-written
        for tid, spec in TENANTS.items():
            con.execute("""INSERT INTO entitlements.tenants (tenant_id, name, provider, external_id, active, version)
                           VALUES (%(t)s, %(n)s, %(p)s, %(t)s, true, %(v)s)
                           ON CONFLICT (tenant_id) DO UPDATE SET name = excluded.name, active = true,
                             version = excluded.version, synced_at = now()""",
                        {"t": tid, "n": spec["name"], "p": PROVIDER, "v": VERSION})
        con.execute("""UPDATE entitlements.tenants SET active = false, synced_at = now()
                       WHERE provider = %(p)s AND active AND tenant_id <> all(%(ids)s)""", {"p": PROVIDER, "ids": ids})
        con.execute("""DELETE FROM entitlements.grants g USING entitlements.tenants t
                       WHERE g.tenant_id = t.tenant_id AND t.provider = %(p)s""", {"p": PROVIDER})
        with con.cursor() as cur:
            cur.executemany("INSERT INTO entitlements.grants (tenant_id, dimension, value) VALUES (%s, %s, %s)",
                            grant_rows())
            cur.executemany("INSERT INTO entitlements.governed_columns (column_name) VALUES (%s) ON CONFLICT DO NOTHING",
                            [(c,) for c in GOVERNED])
        # Summit's own dataset: weekly visits of its locations (depots and stations), in its tenant schema.
        schema = con.execute("SELECT entitlements.ensure_tenant('demo:summit-logistics')").fetchone()[0]
        con.execute(f'DROP TABLE IF EXISTS "{schema}".visits_export')
        con.execute(f"""CREATE TABLE "{schema}".visits_export AS
            SELECT 'demo:summit-logistics'::text AS tenant_id, m.location_id,
                   date_trunc('week', m.period_start)::date AS week, sum(m.value)::int AS visits
            FROM demo.location_measurement m
            WHERE m.metric = 'visits' AND m.period = 'day'
              AND m.location_id = any(%(ids)s)
            GROUP BY 1, 2, 3""", {"ids": summit})
        rows = con.execute(f'SELECT count(*) FROM "{schema}".visits_export').fetchone()[0]
        active = con.execute("SELECT count(*) FROM entitlements.tenants WHERE provider = %(p)s AND active",
                             {"p": PROVIDER}).fetchone()[0]
    return dg.MaterializeResult(metadata={"active demo tenants": active, "grants": len(grant_rows()),
                                          "visits_export rows": rows, "version": VERSION})
