"""How many locations sell bread: enabled warehouse locations counted per
country, province, location type and verification status, with how many of
them list Bread among their products (curated.bread_outlets).

Small enough to build in one go: a single aggregate query on the warehouse.
apps/bread_outlets.py reads it.
"""

import dagster as dg
import pandas as pd
import psycopg

from playground_helpers import source_creds, target_schema

from ..sandbox import duckdb_with_sandbox

PRODUCT = "Bread"


@dg.asset(
    group_name="products",
    kinds={"postgres"},
    description=f"Enabled locations per country, province, location type and verification status, and how many "
                f"of them sell {PRODUCT} (warehouse.location_products), as curated.bread_outlets.",
)
def bread_outlets(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    schema = target_schema()   # curated in Dagster; your own schema in a notebook
    with psycopg.connect(source_creds("warehouse").dsn) as conn:
        cur = conn.execute(
            """
            SELECT coalesce(nullif(split_part(g.iso3166_2, '-', 1), ''), 'Unknown') AS country,
                   coalesce(g.admin_1, 'Unknown') AS province,
                   coalesce(s.location_type, 'Unknown') AS location_type,
                   coalesce(v.name = 'Verified', false) AS verified,
                   count(*) AS locations,
                   count(*) FILTER (WHERE EXISTS (
                       SELECT 1 FROM warehouse.location_products p
                       WHERE p.location_id = l.id AND p.product = %s)) AS bread_locations
            FROM warehouse.locations l
            LEFT JOIN warehouse.location_geometry g ON g.location_id = l.id
            LEFT JOIN warehouse.location_segmentation s ON s.id = l.location_segmentation_id
            LEFT JOIN warehouse.verification_statuses v ON v.id = l.verification_status_id
            WHERE l.enabled
            GROUP BY 1, 2, 3, 4
            """,
            (PRODUCT,),
        )
        rows = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])

    con = duckdb_with_sandbox()
    con.register("rows_df", rows)
    con.execute(f'DROP TABLE IF EXISTS sb."{schema}".bread_outlets')
    con.execute(f"""
        CREATE TABLE sb."{schema}".bread_outlets AS
        SELECT country, province, location_type, verified,
               locations::BIGINT AS locations, bread_locations::BIGINT AS bread_locations
        FROM rows_df ORDER BY country, province, location_type, verified
    """)
    total, bread = int(rows["locations"].sum()), int(rows["bread_locations"].sum())
    context.log.info(f"{bread:,} of {total:,} enabled locations sell {PRODUCT}")
    return dg.MaterializeResult(metadata={
        "rows": len(rows), "locations": total, "bread_locations": bread,
        "countries": int(rows["country"].nunique()),
    })
