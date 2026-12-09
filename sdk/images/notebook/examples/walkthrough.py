import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import duckdb
    import geopandas as gpd
    import marimo as mo
    import mlflow
    import numpy as np
    import pandas as pd
    import sqlalchemy as sa

    from playground_helpers import (identity, list_sources, list_stores, llm_chat, s3_filesystem, s3_setup,
                                    sandbox_url)

    me = identity().name
    mo.md(f"""
    # Data Playground walkthrough

    Signed in as **{me}**. Nothing below contains a password: every
    credential comes from OpenBao, using the token your server got when you
    signed in. It needs no data of the team's: it makes up its own.
    """)
    return (duckdb, gpd, list_sources, list_stores, llm_chat, me, mlflow, mo, np, pd, s3_filesystem, s3_setup,
            sa, sandbox_url)


@app.cell
def _(list_sources, list_stores, mo, np, pd):
    # 1. What is registered, and some made-up data to work with: stations with daily passenger counts.
    #    With a source registered (task ctl -- add-source ...), read it with source_creds("<name>") instead.
    rng = np.random.default_rng(7)
    stations = pd.DataFrame({
        "station_id": [str(i) for i in range(1, 41)],
        "name": [f"Station {i}" for i in range(1, 41)],
        "region": rng.choice(["north", "south", "east", "west"], 40),
        "lat": -26.2 + rng.normal(0, 0.15, 40),
        "lon": 28.05 + rng.normal(0, 0.15, 40),
    })
    days = pd.date_range("2026-11-01", periods=28, freq="D")
    counts = pd.DataFrame([(s, d, int(rng.poisson(800 if d.dayofweek < 5 else 350)))
                           for s in stations.station_id for d in days],
                          columns=["station_id", "day", "passengers"])
    mo.vstack([
        mo.md(f"**1. Data**: sources registered: {', '.join(list_sources()) or 'none yet'}; "
              f"stores: {', '.join(list_stores()) or 'none yet'}. Made up here: {len(stations)} stations and "
              f"{len(counts):,} daily counts."),
        mo.ui.table(stations.head(10)),
    ])
    return counts, stations


@app.cell
def _(counts, stations):
    by_region = (counts.merge(stations[["station_id", "region"]], on="station_id")
                 .groupby("region", as_index=False)["passengers"].sum()
                 .sort_values("passengers", ascending=False))
    by_region
    return (by_region,)


@app.cell
def _(llm_chat, mo):
    # 3. Ask the model through the playground's model gateway (no key in the notebook).
    reply = llm_chat(
        [{"role": "system", "content": "Classify the place by its name into one label: station, depot, "
                                       "shop, office or other. Answer with the label only."},
         {"role": "user", "content": "Riverside Bus Depot"}],
        max_tokens=16, raw=True)
    answer = reply["choices"][0]["message"]["content"]
    mo.md(f"""
    **3. LLM** (`chat-default`, model `{reply.get('model')}`): **{answer}**
    — {reply.get('usage', {}).get('total_tokens', '?')} tokens.
    """)
    return answer, reply


@app.cell
def _(answer, by_region, counts, me, mlflow, mo, reply):
    # 2. Log a run to MLflow.
    mlflow.set_experiment(f"walkthrough-{me}")
    with mlflow.start_run(run_name="walkthrough") as run:
        mlflow.log_params({"data": "generated", "llm_endpoint": "chat-default", "llm_model": reply.get("model")})
        mlflow.log_metrics({"passengers": int(counts["passengers"].sum()), "regions": len(by_region)})
        mlflow.log_text(answer, "llm_answer.txt")
    mo.md(f"**2. MLflow**: run `{run.info.run_id}` in experiment `walkthrough-{me}`")
    return (run,)


@app.cell
def _(by_region, me, mo, pd, sa, sandbox_url, stations):
    # 4. Write to your own sandbox schema, then to the shared team schema.
    mine = sa.create_engine(sandbox_url(sqlalchemy=True))
    stations.to_sql("walkthrough_stations", mine, schema=me, if_exists="replace", index=False)
    team = sa.create_engine(sandbox_url(shared="team", sqlalchemy=True))
    by_region.to_sql("walkthrough_by_region", team, schema="team", if_exists="replace", index=False)
    with team.connect() as conn:
        owners = pd.read_sql(
            "SELECT schemaname, tablename, tableowner FROM pg_tables "
            f"WHERE (schemaname, tablename) IN (('{me}', 'walkthrough_stations'), ('team', 'walkthrough_by_region'))",
            conn)
    mo.vstack([mo.md("**4. Sandbox**: one table in your schema, one in `team` (owned by the team)"), owners])
    return (owners,)


@app.cell
def _(duckdb, gpd, me, mo, s3_filesystem, s3_setup, stations):
    # 5. The stations as GeoParquet in your own bucket, read back with DuckDB.
    gdf = gpd.GeoDataFrame(stations, geometry=gpd.points_from_xy(stations.lon, stations.lat), crs="EPSG:4326")
    target = f"s3://user-{me}/walkthrough_stations.parquet"
    gdf.to_parquet(target, filesystem=s3_filesystem())

    con = s3_setup(duckdb.connect())
    con.execute("LOAD spatial")
    back = con.sql(f"SELECT count(*) AS stations, any_value(ST_GeometryType(geometry)) AS geometry "
                   f"FROM '{target}'").df()
    mo.vstack([mo.md(f"**5. GeoParquet** written to `{target}` and read back with DuckDB"), back])
    return back, con, gdf, target


if __name__ == "__main__":
    app.run()
