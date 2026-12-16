import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    from playground_helpers import check
    from playground_helpers.widgets import Chart, Kpi, Param, Table, run, save_widget, widget

    mo.md("""
    # Prototype a widget

    A widget is a Python function that reads data and returns blocks (KPIs, charts, tables, maps); web
    pages embed it with `<pg-widget>`. Here you build one in a notebook: change the function, and
    `run()` draws it below as the widget server will, with marimo controls for its parameters. Nothing
    is written anywhere until you save it at the end; no repository to clone (your server keeps
    `~/projects` for you).

    It uses made-up data so it runs anywhere. With a source or store registered, read it with
    `query()` instead (the comment in the next cell).

    - **Your data in marimo's panels:** the Data sources panel lists only connections a notebook
      defines itself. Insert the snippet *Playground: my data* (Ctrl+K, "snippets": Helper panel >
      Snippets; pick it, then *Insert snippet*) and run it: one connection per source and store you may
      use, to browse tables and run SQL cells. `query()` needs none of them.
    - **What `playground_helpers` is:** the package these imports come from, installed with your
      server. Read it in `~/reference/playground_helpers` (read-only), or `help(run)`.
    """)
    return Chart, Kpi, Param, Table, check, mo, run, save_widget, widget


@app.cell
def _(Chart, Kpi, Param, Table, widget):
    # 1. The widget: a function with @widget. Its parameters are what a page (or a dashboard filter) sets.
    #    With real data: df = query("<source>", "select ... where region = %(region)s", region=region)
    REGIONS = ["north", "south", "east", "west"]

    @widget(title="Visits by station", category="Examples", kind="summary",
            params={"region": Param(str, required=False, choices=REGIONS, label="Region", example="north"),
                    "days": Param(int, required=False, default=7, choices=[7, 30, 90], label="Days")})
    def visits_by_station(region=None, days=7):
        """Daily visits to the stations of a region (all of them without one): the total, the trend and
        the busiest stations."""
        import numpy as np
        import pandas as pd

        rng = np.random.default_rng(7)
        stations = pd.DataFrame({"station": [f"Station {i}" for i in range(1, 21)],
                                 "region": [REGIONS[i % 4] for i in range(20)],
                                 "busy": rng.uniform(40, 400, 20)})
        if region:
            stations = stations[stations.region == region]
        days_shown = pd.date_range(end="2026-12-15", periods=days).strftime("%d %b")
        visits = pd.DataFrame([{"day": d, "station": s.station, "visits": int(rng.poisson(s.busy))}
                               for d in days_shown for s in stations.itertuples()])
        daily = visits.groupby("day", sort=False, as_index=False).visits.sum()
        busiest = (visits.groupby("station", as_index=False).visits.sum()
                   .sort_values("visits", ascending=False).head(5))
        return [Kpi(int(visits.visits.sum()), label=f"Visits, last {days} days", format="int"),
                Chart(daily, kind="line", x="day", y="visits", title="Each day"),
                Table(busiest, title="Busiest stations", format={"visits": "int"})]
    return REGIONS, visits_by_station


@app.cell
def _(REGIONS, mo):
    # 2. Controls for its parameters: change them and the widget below is drawn again.
    region = mo.ui.dropdown(REGIONS, value="north", label="Region")
    days = mo.ui.dropdown(["7", "30", "90"], value="7", label="Days")
    mo.hstack([region, days], justify="start")
    return days, region


@app.cell
def _(days, region, run, visits_by_station):
    # 3. Drawn as the widget server draws it (with embed.js), and a line on what it returned.
    #    run(visits_by_station, lookups=True) also tries its lookups; tenant="<id>" draws it as a customer
    #    would see it (for a widget marked tenant=True).
    run(visits_by_station, region=region.value, days=int(days.value), quiet=True)
    return


@app.cell
def _(mo):
    # 4. Make it real: write it to a file in ~/projects/widgets and test it as the platform will.
    where = mo.ui.text(value="visits_by_station.py", label="Save as ~/projects/widgets/", full_width=True)
    replace = mo.ui.checkbox(label="replace the file if it is there")
    save = mo.ui.run_button(label="Save and check")
    mo.vstack([
        mo.md("""
        ## Save it

        `save_widget()` writes the function to a file with the imports and values it uses; `check()` then
        runs that file as the widget server will (its access, not yours: a widget can't read `team` or
        your own schema). One widget per file; widgets that belong together go in a folder of their own
        (`stations/visits_by_station.py`), what they share in a `_stations.py` beside them
        (`~/projects/widgets/README.md`).
        """),
        where, replace, save,
    ])
    return replace, save, where


@app.cell
def _(check, mo, replace, save, save_widget, visits_by_station, where):
    mo.stop(not save.value, mo.md("_Nothing saved yet._"))
    path = save_widget(visits_by_station, where.value, overwrite=replace.value)
    mo.vstack([mo.md(f"Saved `{path}`."), check(path)])
    return


@app.cell
def _(mo):
    mo.md("""
    ## Deliver it

    When `check()` says ok, open a pull request from here (no git needed):

    ```python
    from playground_helpers import deliver
    deliver(["widgets/visits_by_station.py"], "Visits by station widget",
            "Daily visits per region, the trend and the busiest stations.")
    ```

    The pull request's preview link shows it in the gallery; once merged, it is live within about 20
    seconds and any page with an embed key shows it:
    `<pg-widget name="visits-by-station" region="north"></pg-widget>`.
    """)
    return


if __name__ == "__main__":
    app.run()
