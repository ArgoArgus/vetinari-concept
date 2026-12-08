import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import duckdb
    import geopandas as gpd
    import marimo as mo
    import mlflow
    import pandas as pd
    import sqlalchemy as sa

    from playground_helpers import (identity, list_sources, llm_chat, s3_filesystem, s3_setup,
                                    sandbox_url, source_creds)

    me = identity().name
    mo.md(f"""
    # Data Playground walkthrough

    Signed in as **{me}**. Nothing below contains a password: every
    credential comes from OpenBao, using the token your server got when you
    signed in.
    """)
    return (duckdb, gpd, list_sources, llm_chat, me, mlflow, mo, pd, s3_filesystem, s3_setup, sa,
            sandbox_url, source_creds)


@app.cell
def _(list_sources, mo, pd, sa, source_creds):
    # 1. Read from the warehouse (a real source, registered with `playgroundctl add-source`) with its
    #    read-only login, which OpenBao hands to you.
    mo.stop("warehouse" not in list_sources(), mo.callout(mo.md(
        "The **warehouse** source isn't registered yet (`task ctl -- add-source warehouse ...`, office network): "
        "this walkthrough reads it."), kind="warn"))
    wh = source_creds("warehouse")
    outlets = pd.read_sql(
        """SELECT coalesce(nullif(split_part(g.iso3166_2, '-', 1), ''), 'Unknown') AS country,
                  coalesce(g.admin_1, 'Unknown') AS province,
                  coalesce(s.location_type, 'Unknown') AS location_type, count(*) AS outlets
           FROM warehouse.locations l
           LEFT JOIN warehouse.location_geometry g ON g.location_id = l.id
           LEFT JOIN warehouse.location_segmentation s ON s.id = l.location_segmentation_id
           WHERE l.enabled GROUP BY 1, 2, 3""",
        sa.create_engine(wh.url),
    )
    mo.vstack([
        mo.md(f"**1. Warehouse outlets** via the read-only login `{wh.username}` (from OpenBao, never typed): "
              f"{int(outlets['outlets'].sum()):,} enabled outlets in {len(outlets)} country, province and type groups"),
        mo.ui.table(outlets.sort_values("outlets", ascending=False).head(10)),
    ])
    return outlets, wh


@app.cell
def _(outlets):
    by_province = (outlets.groupby(["country", "province"], as_index=False)["outlets"].sum()
                   .sort_values("outlets", ascending=False))
    by_province
    return (by_province,)


@app.cell
def _(llm_chat, mo):
    # 3. Ask the model through the playground's model gateway (no key in the notebook).
    reply = llm_chat(
        [{"role": "system", "content": "Classify the outlet by its name into one label: tavern, spaza, "
                                       "supermarket, bottle_store, restaurant or other. Answer with the label only."},
         {"role": "user", "content": "Mama Thandi's Spaza & Tuck Shop"}],
        max_tokens=16, raw=True)
    answer = reply["choices"][0]["message"]["content"]
    mo.md(f"""
    **3. LLM** (`chat-default`, model `{reply.get('model')}`): **{answer}**
    — {reply.get('usage', {}).get('total_tokens', '?')} tokens.
    """)
    return answer, reply


@app.cell
def _(answer, by_province, me, mlflow, mo, outlets, reply):
    # 2. Log a run to MLflow.
    mlflow.set_experiment(f"walkthrough-{me}")
    with mlflow.start_run(run_name="walkthrough") as run:
        mlflow.log_params({"source": "warehouse", "llm_endpoint": "chat-default",
                           "llm_model": reply.get("model")})
        mlflow.log_metrics({"outlets": int(outlets["outlets"].sum()), "provinces": len(by_province)})
        mlflow.log_text(answer, "llm_answer.txt")
    mo.md(f"**2. MLflow**: run `{run.info.run_id}` in experiment `walkthrough-{me}`")
    return (run,)


@app.cell
def _(by_province, me, mo, outlets, pd, sa, sandbox_url):
    # 4. Write to your own sandbox schema, then to the shared team schema.
    mine = sa.create_engine(sandbox_url(sqlalchemy=True))
    outlets.to_sql("outlets_by_province", mine, schema=me, if_exists="replace", index=False)
    team = sa.create_engine(sandbox_url(shared="team", sqlalchemy=True))
    by_province.groupby("country", as_index=False)["outlets"].sum().to_sql(
        "outlets_by_country", team, schema="team", if_exists="replace", index=False)
    with team.connect() as conn:
        owners = pd.read_sql(
            "SELECT schemaname, tablename, tableowner FROM pg_tables "
            f"WHERE (schemaname, tablename) IN (('{me}', 'outlets_by_province'), ('team', 'outlets_by_country'))",
            conn)
    mo.vstack([mo.md("**4. Sandbox**: one table in your schema, one in `team` (owned by the team)"), owners])
    return (owners,)


@app.cell
def _(duckdb, gpd, me, mo, pd, s3_filesystem, s3_setup, sa, wh):
    # 5. A sample of outlet locations as GeoParquet in your own bucket.
    points = pd.read_sql(
        """SELECT l.id::text AS id, l.name, l.start_latitude AS lat, l.start_longitude AS lon
           FROM warehouse.locations l
           WHERE l.enabled AND l.start_latitude IS NOT NULL AND l.start_longitude IS NOT NULL
           LIMIT 2000""",
        sa.create_engine(wh.url))
    gdf = gpd.GeoDataFrame(points, geometry=gpd.points_from_xy(points.lon, points.lat), crs="EPSG:4326")
    target = f"s3://user-{me}/outlets.parquet"
    gdf.to_parquet(target, filesystem=s3_filesystem())

    con = s3_setup(duckdb.connect())
    con.execute("LOAD spatial")
    back = con.sql(f"SELECT count(*) AS outlets, any_value(ST_GeometryType(geometry)) AS geometry "
                   f"FROM '{target}'").df()
    mo.vstack([mo.md(f"**5. GeoParquet** written to `{target}` and read back with DuckDB"), back])
    return back, con, gdf, points, target


if __name__ == "__main__":
    app.run()
