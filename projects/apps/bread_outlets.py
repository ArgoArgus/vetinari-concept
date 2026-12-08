import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium", app_title="Bread outlets")


@app.cell
def _():
    # Reads curated.bread_outlets, written by the bread_outlets pipeline asset
    # (pipelines/pipelines/assets/bread.py) from warehouse.location_products.
    import altair as alt
    import marimo as mo
    import pandas as pd
    import psycopg

    from playground_helpers import sandbox_url

    def query(sql: str) -> pd.DataFrame:
        with psycopg.connect(sandbox_url()) as conn:
            cur = conn.execute(sql)
            return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])

    BAR = "#2a78d6"
    return BAR, alt, mo, query


@app.cell
def _(mo, query):
    missing = query("SELECT to_regclass('curated.bread_outlets') IS NULL AS missing")["missing"][0]
    mo.stop(missing, mo.md("**No data yet.** Materialise the `bread_outlets` asset in Dagster once."))
    outlets = query("SELECT country, province, location_type, verified, locations, bread_locations "
                    "FROM curated.bread_outlets")
    countries = (outlets.groupby("country")["bread_locations"].sum().sort_values(ascending=False).index.tolist())
    return countries, outlets


@app.cell
def _(countries, mo):
    country = mo.ui.dropdown(options=["All countries", *countries],
                             value="ZA" if "ZA" in countries else "All countries", label="Country")
    verified = mo.ui.switch(value=False, label="Verified locations only")
    mo.vstack([
        mo.md("# Locations selling bread\n\nHow many enabled warehouse locations list **Bread** among their products."),
        mo.hstack([country, verified], justify="start", gap=2),
    ])
    return country, verified


@app.cell
def _(country, outlets, verified):
    shown = outlets if country.value == "All countries" else outlets[outlets["country"] == country.value]
    if verified.value:
        shown = shown[shown["verified"]]
    by_place = "country" if country.value == "All countries" else "province"

    def breakdown(col):
        out = shown.groupby(col, as_index=False)[["bread_locations", "locations"]].sum()
        # Floats, not int64: int64 reaches the browser as BigInt, which Vega can't plot.
        out[["bread_locations", "locations"]] = out[["bread_locations", "locations"]].astype("float64")
        out["share"] = out["bread_locations"] / out["locations"]
        out = out[out["bread_locations"] > 0].sort_values("bread_locations", ascending=False)
        return out.reset_index(drop=True)

    places, types = breakdown(by_place), breakdown("location_type")
    return by_place, places, shown, types


@app.cell
def _(mo, shown):
    bread, total = int(shown["bread_locations"].sum()), int(shown["locations"].sum())
    mo.hstack([
        mo.stat(f"{bread:,}", label="Locations selling bread"),
        mo.stat(f"{total:,}", label="Locations in total"),
        mo.stat(f"{bread / total:.0%}" if total else "-", label="Share selling bread"),
    ], justify="start", gap=2)
    return


@app.cell
def _(BAR, alt):
    def bars(df, col, title, top=None):
        df = df.head(top) if top else df
        return (
            alt.Chart(df)
            .mark_bar(color=BAR, size=14)   # no cornerRadiusEnd: marimo 0.25 draws no bars with it
            .encode(
                y=alt.Y(f"{col}:N", sort="-x", title=None),
                x=alt.X("bread_locations:Q", title="Locations selling bread", axis=alt.Axis(format=",d", grid=True)),
                tooltip=[alt.Tooltip(f"{col}:N", title=col.replace("_", " ").capitalize()),
                         alt.Tooltip("bread_locations:Q", title="Selling bread", format=","),
                         alt.Tooltip("locations:Q", title="All locations", format=","),
                         alt.Tooltip("share:Q", title="Share", format=".0%")],
            )
            .properties(title=title, height=max(120, 22 * len(df)), width=560)
            .configure_axis(gridOpacity=0.4, domain=False, tickColor="#d0d0cc")
            .configure_view(stroke=None)
        )
    return (bars,)


@app.cell
def _(bars, by_place, mo, places, types):
    mo.vstack([
        mo.ui.altair_chart(bars(places, by_place, f"By {by_place}")),
        mo.ui.altair_chart(bars(types, "location_type", "By location type (top 15)", top=15)),
        mo.accordion({"Table": mo.ui.table(places, selection=None, page_size=15)}),
    ])
    return


if __name__ == "__main__":
    app.run()
