"""Reference: a bar on Springbok match days (curated rugby_* tables, written by
the rugby pipeline), optionally enriched from the warehouse when it is
connected. The parameter is the warehouse location id, like the frontend's."""

from playground_helpers.widgets import UUID, Chart, Kpi, Map, Param, Text, available, query, widget


def bars(q: str, limit: int):
    return query("curated", """
        select location_id, name || coalesce(' · ' || district, '') from rugby_bars
        where name ilike %(q)s order by name limit %(n)s""", q=f"%{q}%", n=limit)


@widget(title="Bar on match days", cache=3600, params={
    "location_id": Param(UUID, label="Bar", lookup=bars, example="019e971d-0447-703a-835f-6a1c6712864a")})
def rugby_bar(location_id: str):
    """How much busier a bar is during Springbok matches than on the same weekday normally."""
    matches = query("curated", """
        select e.event_date, e.title, u.name, u.location_type, u.district, u.lat, u.lng,
               u.match_events, u.normal_events, u.busier_ratio
        from rugby_bar_uplift u join rugby_events e using (event_id)
        where u.location_id = %(id)s order by e.event_date""", id=location_id)
    if matches.empty:
        return Text("This bar has no match-day figures yet (is the rugby pipeline materialised?).")
    bar = matches.iloc[[0]].copy()
    bar["matches"] = len(matches)
    bar["avg_ratio"] = matches["busier_ratio"].mean()
    blocks = [Kpi(bar, value=["name", "avg_ratio", "matches"], label=["Bar", "Busier on match days", "Matches"],
                  caption=["district", None, None], format=[None, "decimal:2", "int"], span="full"),
              Chart(matches, kind="bar", x="title", y=["match_events", "normal_events"], title="Events: match vs normal",
                    span="full", option={"xAxis": {"axisLabel": {"rotate": 30}}})]
    take = query("curated", "select label, summary from rugby_sentiment where subject_kind = 'bar' "
                            "and subject_id = %(id)s", id=location_id)
    if len(take):
        blocks.append(Text(f"**{take.iloc[0]['label'].capitalize()}.** {take.iloc[0]['summary']}"))
    if available("warehouse"):
        seg = query("warehouse", "select outlet_size, has_bigscreen_tvcontent from warehouse.location_features "
                                 "where location_id = %(id)s", id=location_id)
        if len(seg):
            tv = seg.iloc[0]["has_bigscreen_tvcontent"]
            blocks.append(Text(f"Survey: size {seg.iloc[0]['outlet_size'] or 'unknown'}, big screen TV: "
                               f"{'yes' if tv else 'no' if tv is False else 'unknown'}."))
    blocks.append(Map(bar, lat="lat", lon="lng", label="name", zoom=14, height=220))
    return blocks
