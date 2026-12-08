import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium", app_title="Widgets in an app")


@app.cell
def _():
    # Runs on the app server as service account marimo-apps: curated and team only (no sources). The widgets
    # below are the same functions the widget server runs for other teams' pages (widgets/ next to apps/ in this
    # repository); run() renders them here, as the app.
    import marimo as mo

    from playground_helpers.widgets import query, run

    WIDGETS = mo.notebook_dir().parent / "widgets"
    mo.md("""
    # Widgets in an app

    The same widgets the gallery shows and other teams embed, inside a marimo app: marimo's controls set their
    parameters, and they redraw when you change one. They run as this app, so the ones here read **curated** data
    (and the map's tiles come straight from the tile server to your browser). A widget that reads a source, such
    as the outlet profile, needs the widget server's identity: embed it with an embed key instead (the gallery's
    HTML tab, in `mo.iframe(...)`).
    """)
    return WIDGETS, mo, query, run


@app.cell
def _(mo, query):
    # The countries come from the data (curated.bread_outlets, made from the warehouse by a pipeline), not from a
    # list in the app.
    ready = query("curated", "select to_regclass('curated.bread_outlets') is not null as ok")["ok"].iloc[0]
    countries = query("curated", """select country from bread_outlets group by 1
                                    order by sum(locations) desc""")["country"].tolist() if ready else []
    country = mo.ui.dropdown(countries, value=countries[0] if countries else None, label="Country")
    verified = mo.ui.switch(value=True, label="Verified outlets only")
    mo.vstack([
        mo.hstack([country, verified], justify="start", gap=2),
        mo.md("") if countries else mo.callout(mo.md(
            "`curated.bread_outlets` is empty: materialise the **bread_outlets** asset in Dagster (it reads the "
            "warehouse)."), kind="warn"),
    ])
    return country, verified


@app.cell
def _(WIDGETS, country, mo, run, verified):
    # A widget on curated data, driven by the controls: outlets per province and how many sell bread.
    mo.stop(country.value is None)
    bread = run(WIDGETS / "bread_outlets.py", country=country.value, verified=verified.value, quiet=True)
    mo.vstack([mo.md(f"## {country.value}: outlets that sell bread"), bread])
    return


@app.cell
def _(WIDGETS, mo, run, verified):
    # The outlets map: Martin's vector tiles, drawn by your browser (office network). Without the warehouse (an
    # app can't read it) the map opens on its default view instead of a country's outline.
    outlets = run(WIDGETS / "outlet_map.py", verified=verified.value, quiet=True)
    mo.vstack([mo.md("## Outlets, from the tile server"), outlets])
    return


@app.cell
def _(mo):
    mo.md("""
    ---
    How it works: `run(path, **params)` imports the widget's file, checks the parameters, calls the function and
    returns its layout (`.json`), which marimo shows by drawing it with the widget server's `embed.js` in an iframe.
    In a notebook the same call draws below the cell (see `~/examples/widgets.ipynb`).
    """)
    return


if __name__ == "__main__":
    app.run()
