import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium", app_title="Rugby and bars")


@app.cell
def _():
    # Reads only curated tables written by the rugby pipeline (Dagster group
    # "rugby"): rugby_events, rugby_bar_uplift, rugby_sentiment.
    import math

    import altair as alt
    import marimo as mo
    import pandas as pd
    import plotly.express as px
    import psycopg

    from playground_helpers import basemap, sandbox_url

    def query(sql: str, params=()) -> pd.DataFrame:
        with psycopg.connect(sandbox_url()) as conn:
            cur = conn.execute(sql, params)
            return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])

    SENTIMENT_COLORS = {"positive": "#1a9850", "neutral": "#8a8f98", "negative": "#d73027", "unknown": "#c7c7c7"}
    return SENTIMENT_COLORS, alt, basemap, math, mo, pd, px, query


@app.cell
def _(mo):
    mo.md("""
    # Which bars get busy when the Springboks play?

    For every bar-type place in South Africa (from the warehouse), the phones
    seen in its H3 cell while a Springbok Test was on (an hour before kick-off
    to three hours after, in day parts) compared with the **same weekday and
    day parts in the four weeks before and after**. Where the match was played
    doesn't matter: people watch on TV anywhere, so every bar is compared with
    itself. The sentiment and summaries come from the LLM, which read the same
    figures.
    """)
    return


@app.cell
def _(mo, pd, query):
    try:
        events = query("""SELECT e.*, (SELECT count(*) FROM curated.rugby_bar_uplift u WHERE u.event_id = e.event_id) AS bars
                          FROM curated.rugby_events e ORDER BY event_date""")
        uplift = query("SELECT * FROM curated.rugby_bar_uplift")
    except Exception as exc:  # tables not there yet
        mo.stop(True, mo.md(f"**No data yet.** Materialise the `rugby` assets in Dagster first.\n\n<small>{exc}</small>"))
    mo.stop(uplift.empty, mo.md("**No match data yet.** Materialise partitions of `rugby_bar_activity`, then `rugby_bar_uplift`."))
    events["event_date"] = pd.to_datetime(events["event_date"])
    events = events[events["bars"] > 0].reset_index(drop=True)
    events["label"] = events["event_date"].dt.strftime("%Y-%m-%d") + "  " + events["title"] + "  (" + events["kickoff_sast"] + ")"
    try:
        sentiment = query("SELECT * FROM curated.rugby_sentiment")
    except Exception:
        sentiment = pd.DataFrame(columns=["subject_kind", "subject_id", "subject_name", "sentiment", "label", "summary"])
    return events, sentiment, uplift


@app.cell
def _(events, mo, uplift):
    match_pick = mo.ui.multiselect(options=dict(zip(events["label"], events["event_id"])), value=list(events["label"]),
                                   label="Matches", full_width=True)
    measure = mo.ui.radio(options={"All motion": "events", "People staying (stationary)": "stationary"},
                          value="All motion", label="Count", inline=True)
    province = mo.ui.dropdown(options=["All provinces", *sorted(uplift["province"].dropna().unique())],
                              value="All provinces", label="Province")
    mo.vstack([match_pick, mo.hstack([measure, province], justify="start", gap=3)])
    return match_pick, measure, province


@app.cell
def _(match_pick, measure, mo, province, uplift):
    mo.stop(not match_pick.value, mo.md("Pick at least one match."))
    _cols = {"events": ("match_events", "normal_events"), "stationary": ("match_stationary", "normal_stationary")}
    match_col, normal_col = _cols[measure.value]
    sel = uplift[uplift["event_id"].isin(match_pick.value)]
    if province.value != "All provinces":
        sel = sel[sel["province"] == province.value]
    mo.stop(sel.empty, mo.md("No bars with activity for this choice."))
    sel = sel.assign(match=sel[match_col], normal=sel[normal_col])
    return (sel,)


@app.cell
def _(SENTIMENT_COLORS, alt, mo, sel, sentiment):
    _t = (sel.assign(busier=sel["match"] > sel["normal"])
          .groupby("location_type", as_index=False)
          .agg(bars=("location_id", "nunique"), match=("match", "sum"), normal=("normal", "sum"), busier=("busier", "mean")))
    _t["uplift_pct"] = (_t["match"] - _t["normal"]) / _t["normal"].where(_t["normal"] > 0)
    _s = sentiment[sentiment["subject_kind"] == "bar_type"][["subject_id", "sentiment", "label", "summary"]]
    by_type = _t.merge(_s, left_on="location_type", right_on="subject_id", how="left").drop(columns="subject_id")
    by_type["sentiment"] = by_type["sentiment"].fillna("unknown")
    by_type = by_type.sort_values("uplift_pct", ascending=False)

    _chart = (
        alt.Chart(by_type).mark_bar()
        .encode(
            y=alt.Y("location_type:N", sort="-x", title=None),
            x=alt.X("uplift_pct:Q", axis=alt.Axis(format="+%"), title="Busier than normal during matches"),
            color=alt.Color("sentiment:N", title="LLM sentiment",
                            scale=alt.Scale(domain=list(SENTIMENT_COLORS), range=list(SENTIMENT_COLORS.values()))),
            tooltip=["location_type", alt.Tooltip("uplift_pct:Q", format="+.1%", title="vs normal"),
                     alt.Tooltip("busier:Q", format=".0%", title="share of bars busier"),
                     alt.Tooltip("bars:Q", title="bars with activity"),
                     alt.Tooltip("match:Q", format=",.0f", title="match-window events"),
                     alt.Tooltip("normal:Q", format=",.1f", title="normal events"), "label"],
        )
        .properties(height=34 * len(by_type) + 20)
    )
    _top = by_type.iloc[0]
    mo.vstack([
        mo.md(f"## Bar types\n**{_top['location_type']}** gets the biggest lift: "
              f"**{_top['uplift_pct']:+.0%}** against normal over the chosen matches, with "
              f"{_top['busier']:.0%} of its {_top['bars']} bars busier."),
        mo.ui.altair_chart(_chart),
        mo.ui.table(
            by_type.assign(uplift_pct=(by_type["uplift_pct"] * 100).round(1), busier=(by_type["busier"] * 100).round(0),
                           normal=by_type["normal"].round(1))
            .rename(columns={"location_type": "bar type", "uplift_pct": "vs normal %", "busier": "bars busier %",
                             "match": "match events", "normal": "normal events", "summary": "LLM summary (all matches)"}),
            selection=None, page_size=10),
    ])
    return


@app.cell
def _(mo):
    min_matches = mo.ui.slider(1, 10, value=3, label="Bar seen around at least this many matches", show_value=True)
    min_matches
    return (min_matches,)


@app.cell
def _(min_matches, mo, sel, sentiment):
    _b = (sel.assign(busier=sel["match"] > sel["normal"], ratio=(sel["match"] + 1) / (sel["normal"] + 1))
          .groupby("location_id", as_index=False)
          .agg(name=("name", "first"), bar_type=("location_type", "first"), province=("province", "first"),
               district=("district", "first"), lat=("lat", "first"), lng=("lng", "first"),
               matches=("event_id", "nunique"), busier_matches=("busier", "sum"),
               match=("match", "sum"), normal=("normal", "sum"), avg_ratio=("ratio", "mean")))
    _b = _b[_b["matches"] >= min_matches.value]
    _b["extra"] = _b["match"] - _b["normal"]
    _s = sentiment[sentiment["subject_kind"] == "bar"][["subject_id", "sentiment", "summary"]]
    top_bars = (_b.merge(_s, left_on="location_id", right_on="subject_id", how="left").drop(columns="subject_id")
                .sort_values(["avg_ratio", "extra"], ascending=False).head(100).reset_index(drop=True))
    mo.vstack([
        mo.md(f"## Busiest bars during matches ({len(_b):,} bars seen around ≥ {min_matches.value} matches; top 100)\n"
              "<small>Ranked by how many times their normal traffic they had in the match windows, on average. "
              "LLM sentiment is there for the bars the pipeline asked about (the top 25 over all matches).</small>"),
        mo.ui.table(top_bars.drop(columns=["location_id", "lat", "lng"]).round({"normal": 1, "avg_ratio": 2, "extra": 1}),
                    selection=None, page_size=10),
    ])
    return (top_bars,)


@app.cell
def _(basemap, math, mo, px, top_bars):
    mo.stop(top_bars.empty)
    _m = top_bars.assign(size=top_bars["extra"].clip(lower=1))
    _span = max(_m["lat"].max() - _m["lat"].min(), _m["lng"].max() - _m["lng"].min(), 0.05)
    _fig = px.scatter_map(
        _m, lat="lat", lon="lng", color="bar_type", size="size", size_max=24, hover_name="name",
        hover_data={"district": True, "matches": True, "avg_ratio": ":.2f", "extra": ":.0f", "size": False,
                    "lat": False, "lng": False},
        map_style="white-bg", zoom=max(3.5, min(12.0, math.log2(360 / _span) - 0.8)),
        center={"lat": _m["lat"].mean(), "lon": _m["lng"].mean()}, height=480,
    )
    _fig.update_layout(map_layers=[basemap("light").plotly_layer()], margin={"l": 0, "r": 0, "t": 0, "b": 0},
                       legend_title_text="Bar type",
                       legend={"orientation": "h", "yanchor": "bottom", "y": 0.01, "x": 0.01,
                               "bgcolor": "rgba(255,255,255,0.85)"})
    mo.vstack([mo.md("### Where they are (top 100, sized by extra events)"), mo.ui.plotly(_fig)])
    return


@app.cell
def _(alt, events, mo, pd, sel, sentiment):
    _e = (sel.groupby(["event_id", "location_type"], as_index=False).agg(match=("match", "sum"), normal=("normal", "sum")))
    _e["uplift_pct"] = (_e["match"] - _e["normal"]) / _e["normal"].where(_e["normal"] > 0)
    _e = _e.merge(events[["event_id", "label", "event_date"]], on="event_id")
    _q = _e["uplift_pct"].abs().quantile(0.95)
    _lim = float(_q) if pd.notna(_q) and _q > 0 else 0.5
    _heat = (
        alt.Chart(_e).mark_rect()
        .encode(
            y=alt.Y("label:N", sort=alt.EncodingSortField("event_date"), title=None),
            x=alt.X("location_type:N", title=None),
            color=alt.Color("uplift_pct:Q", title="vs normal", legend=alt.Legend(format="+%"),
                            scale=alt.Scale(scheme="redblue", reverse=True, domain=[-_lim, _lim], clamp=True)),
            tooltip=["label", "location_type", alt.Tooltip("uplift_pct:Q", format="+.1%", title="vs normal"),
                     alt.Tooltip("match:Q", format=",.0f"), alt.Tooltip("normal:Q", format=",.1f")],
        )
        .properties(height=24 * _e["label"].nunique() + 20)
    )
    _s = sentiment[sentiment["subject_kind"] == "event"][["subject_id", "sentiment", "label", "summary"]]
    _per_match = (events[["event_id", "label", "venue", "window_day_parts", "kickoff_checked"]]
                  .merge(_s.rename(columns={"label": "llm_label"}), left_on="event_id", right_on="subject_id", how="left")
                  .drop(columns=["subject_id", "event_id"]))
    mo.vstack([
        mo.md("## Match by match"),
        mo.ui.altair_chart(_heat),
        mo.md("<small>Kick-off times not yet checked against an official source have `kickoff_checked` false; "
              "the window uses those day parts.</small>"),
        mo.ui.table(pd.DataFrame(_per_match), selection=None, page_size=20),
    ])
    return


if __name__ == "__main__":
    app.run()
