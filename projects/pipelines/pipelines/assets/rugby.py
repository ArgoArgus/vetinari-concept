"""Which bar-type places are busiest when the Springboks play.

For each match (one partition per match), the motion events in the H3 cell
(resolution 10) of every bar-type location in South Africa, on match day and
on the same weekday in the weeks around it. Then, per place and per bar type,
how much busier the match window was than normal. The stadium plays no part:
people watch on TV anywhere, so every bar in the country is compared with
itself. Last, the LLM reads the numbers and gives a sentiment for each bar
type, the busiest bars and each match.

Materialise in this order: rugby_bars and rugby_events, then ONE partition of
rugby_bar_activity to check it, then the other partitions, then
rugby_bar_uplift and rugby_sentiment.
"""

import json
import re
import time
from collections import Counter

import dagster as dg
import pandas as pd
import psycopg

from playground_helpers import llm_chat, s3_setup, sandbox_url, source_creds, target_schema

from ..sandbox import duckdb_with_sandbox
from ..sources.motion import motion_day_files
from ..sources.rugby import (BAR_TYPES, BASELINE_WEEKS, COUNTRY, FIXTURES, FIXTURES_BY_ID, WINDOW_AFTER_H,
                             WINDOW_BEFORE_H, baseline_dates)

GROUP = "rugby"
EVENTS = dg.StaticPartitionsDefinition([f.event_id for f in FIXTURES])
LLM_ENDPOINT = "chat-default"
TOP_BARS_FOR_LLM = 25
MIN_MATCHES_FOR_TOP = 3     # a bar must have activity around this many matches to be ranked


@dg.asset(
    group_name=GROUP,
    kinds={"postgres"},
    description=f"Enabled bar-type locations in {COUNTRY} from the warehouse ({', '.join(BAR_TYPES)}), "
                "with their H3 res-10 cell (curated.rugby_bars).",
)
def rugby_bars() -> dg.MaterializeResult:
    schema = target_schema()   # curated in Dagster; your own schema in a notebook
    with psycopg.connect(source_creds("warehouse").dsn) as conn:
        cur = conn.execute(
            """
            SELECT l.id::text AS location_id, l.name, s.location_type, g.admin_1 AS province,
                   g.admin_2 AS district, g.formatted_address AS address,
                   l.start_latitude AS lat, l.start_longitude AS lng, l.h3_l10
            FROM warehouse.locations l
            JOIN warehouse.location_segmentation s ON s.id = l.location_segmentation_id
            JOIN warehouse.location_geometry g ON g.location_id = l.id
            WHERE split_part(g.iso3166_2, '-', 1) = %s AND l.enabled
              AND s.location_type = ANY(%s) AND l.h3_l10 IS NOT NULL
            """,
            (COUNTRY, BAR_TYPES),
        )
        bars = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])

    con = duckdb_with_sandbox()
    con.register("bars_df", bars)
    con.execute(f'DROP TABLE IF EXISTS sb."{schema}".rugby_bars')
    con.execute(f'CREATE TABLE sb."{schema}".rugby_bars AS SELECT * FROM bars_df')
    by_type = bars["location_type"].value_counts().to_dict()
    return dg.MaterializeResult(metadata={
        "bars": len(bars), "cells": int(bars["h3_l10"].nunique()), "by_type": dg.MetadataValue.json(by_type)})


@dg.asset(
    group_name=GROUP,
    kinds={"postgres"},
    description="The Springbok matches analysed, with kick-off, event window (day parts) and baseline days "
                "(curated.rugby_events). Edit pipelines/sources/rugby.py to change them.",
)
def rugby_events() -> dg.MaterializeResult:
    schema = target_schema()   # curated in Dagster; your own schema in a notebook
    rows = pd.DataFrame([{
        "event_id": f.event_id, "event_date": f.date, "kickoff_sast": f.kickoff, "title": f.title,
        "home": f.home, "away": f.away, "venue": f.venue, "competition": f.competition,
        "kickoff_checked": f.kickoff_checked, "window_day_parts": ", ".join(f.window_day_parts()),
        "window": f"kick-off -{WINDOW_BEFORE_H} h to +{WINDOW_AFTER_H} h",
        "baseline": f"same weekday, {BASELINE_WEEKS} weeks before and after, without other match days",
    } for f in FIXTURES])
    con = duckdb_with_sandbox()
    con.register("events_df", rows)
    con.execute(f'DROP TABLE IF EXISTS sb."{schema}".rugby_events')
    con.execute(f'CREATE TABLE sb."{schema}".rugby_events AS SELECT * FROM events_df ORDER BY event_date')
    return dg.MaterializeResult(metadata={"events": len(rows)})


@dg.asset(
    group_name=GROUP,
    partitions_def=EVENTS,
    deps=[rugby_bars],
    kinds={"duckdb", "s3", "postgres"},
    description="Per match: motion events (all day parts) in each bar's H3 cell on match day and on the "
                "baseline days (curated.rugby_bar_activity, curated.rugby_event_days). One day of the "
                "motion store is read at a time.",
)
def rugby_bar_activity(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    schema = target_schema()   # curated in Dagster; your own schema in a notebook
    fixture = FIXTURES_BY_ID[context.partition_key]
    days = [fixture.date, *baseline_dates(fixture)]

    con = duckdb_with_sandbox()
    con.execute("SET memory_limit = '2GB'")
    s3_setup(con, store="motion")
    files = motion_day_files(con, COUNTRY, days)
    missing = [d for d in days if d not in files]
    if fixture.date not in files:
        raise dg.Failure(f"No motion data for match day {fixture.date} in {COUNTRY}.")
    context.log.info(f"{fixture.title} {fixture.date}: {len(files)} days with data, missing {missing}")

    con.execute("CREATE TEMP TABLE bar_cells AS SELECT DISTINCT location_id, h3_l10 FROM sb.curated.rugby_bars")
    con.execute(f"""
        CREATE TABLE IF NOT EXISTS sb."{schema}".rugby_bar_activity (
            event_id VARCHAR, location_id VARCHAR, activity_date DATE, is_event_day BOOLEAN,
            day_part VARCHAR, motion VARCHAR, events BIGINT, devices BIGINT, minutes DOUBLE)
    """)
    con.execute(f"""
        CREATE TABLE IF NOT EXISTS sb."{schema}".rugby_event_days (
            event_id VARCHAR, activity_date DATE, is_event_day BOOLEAN, files INTEGER)
    """)
    con.execute(f'DELETE FROM sb."{schema}".rugby_bar_activity WHERE event_id = ?', [fixture.event_id])
    con.execute(f'DELETE FROM sb."{schema}".rugby_event_days WHERE event_id = ?', [fixture.event_id])

    rows = 0
    for day, paths in sorted(files.items()):
        is_event = day == fixture.date
        # devices: unique_devices is per cell, day part and motion; summing it
        # over cells of one bar is an upper bound, kept for reference only.
        con.execute(
            f"""
            INSERT INTO sb."{schema}".rugby_bar_activity
            SELECT ?, b.location_id, ?::DATE, ?, m.day_part, m.motion,
                   sum(m.event_count), sum(m.unique_devices), sum(m.total_duration_minutes)
            FROM read_parquet(?) m
            JOIN bar_cells b ON b.h3_l10 = m.h3_index
            GROUP BY b.location_id, m.day_part, m.motion
            """,
            [fixture.event_id, day, is_event, paths],
        )
        con.execute(f'INSERT INTO sb."{schema}".rugby_event_days VALUES (?, ?, ?, ?)',
                    [fixture.event_id, day, is_event, len(paths)])
        n = con.execute(f'SELECT count(*) FROM sb."{schema}".rugby_bar_activity '
                        'WHERE event_id = ? AND activity_date = ?',
                        [fixture.event_id, day]).fetchone()[0]
        context.log.info(f"{day} ({'match day' if is_event else 'baseline'}): {len(paths)} files, {n} rows")
        rows += n

    return dg.MaterializeResult(metadata={
        "event": fixture.title, "date": str(fixture.date), "rows": rows,
        "baseline_days": len(files) - 1, "missing_days": dg.MetadataValue.json([str(d) for d in missing]),
        "window": ", ".join(fixture.window_day_parts()),
    })


@dg.asset(
    group_name=GROUP,
    deps=[rugby_bar_activity, rugby_events, rugby_bars],
    kinds={"duckdb", "postgres"},
    description="Per match and bar: events in the match window against the baseline average "
                "(curated.rugby_bar_uplift), and the same per bar type (curated.rugby_bar_type_uplift).",
)
def rugby_bar_uplift(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    schema = target_schema()   # curated in Dagster; your own schema in a notebook
    con = duckdb_with_sandbox()
    windows = pd.DataFrame([{"event_id": f.event_id, "day_part": p} for f in FIXTURES for p in f.window_day_parts()])
    con.register("windows", windows)
    con.execute(f'DROP TABLE IF EXISTS sb."{schema}".rugby_bar_uplift')
    con.execute(f"""
        CREATE TABLE sb."{schema}".rugby_bar_uplift AS
        WITH days AS (
            SELECT event_id, count(*) FILTER (WHERE NOT is_event_day) AS baseline_days
            FROM sb.curated.rugby_event_days GROUP BY event_id
            HAVING bool_or(is_event_day) AND count(*) FILTER (WHERE NOT is_event_day) > 0
        ),
        win AS (
            SELECT a.event_id, a.location_id,
                   sum(a.events) FILTER (WHERE a.is_event_day) AS ev_all,
                   sum(a.events) FILTER (WHERE NOT a.is_event_day) AS base_all,
                   sum(a.events) FILTER (WHERE a.is_event_day AND a.motion = 'stationary') AS ev_stat,
                   sum(a.events) FILTER (WHERE NOT a.is_event_day AND a.motion = 'stationary') AS base_stat,
                   sum(a.events) FILTER (WHERE a.is_event_day AND a.motion = 'moving') AS ev_move,
                   sum(a.events) FILTER (WHERE NOT a.is_event_day AND a.motion = 'moving') AS base_move
            FROM sb.curated.rugby_bar_activity a
            JOIN windows w ON w.event_id = a.event_id AND w.day_part = a.day_part
            GROUP BY a.event_id, a.location_id
        )
        SELECT w.event_id, b.location_id, b.name, b.location_type, b.province, b.district, b.lat, b.lng,
               d.baseline_days,
               coalesce(w.ev_all, 0)::DOUBLE AS match_events,
               coalesce(w.base_all, 0)::DOUBLE / d.baseline_days AS normal_events,
               coalesce(w.ev_stat, 0)::DOUBLE AS match_stationary,
               coalesce(w.base_stat, 0)::DOUBLE / d.baseline_days AS normal_stationary,
               coalesce(w.ev_move, 0)::DOUBLE AS match_moving,
               coalesce(w.base_move, 0)::DOUBLE / d.baseline_days AS normal_moving,
               match_events - normal_events AS extra_events,
               (match_events + 1) / (normal_events + 1) AS busier_ratio
        FROM win w
        JOIN days d ON d.event_id = w.event_id
        JOIN sb.curated.rugby_bars b ON b.location_id = w.location_id
    """)
    con.execute(f'DROP TABLE IF EXISTS sb."{schema}".rugby_bar_type_uplift')
    con.execute(f"""
        CREATE TABLE sb."{schema}".rugby_bar_type_uplift AS
        WITH per_event AS (
            SELECT event_id, location_type, count(*) AS active_bars,
                   count(*) FILTER (WHERE match_events > normal_events) AS busier_bars,
                   sum(match_events) AS match_events, sum(normal_events) AS normal_events,
                   sum(match_stationary) AS match_stationary, sum(normal_stationary) AS normal_stationary
            FROM sb."{schema}".rugby_bar_uplift GROUP BY ALL
        )
        SELECT *, busier_bars / active_bars AS share_busier,
               (match_events - normal_events) / nullif(normal_events, 0) AS uplift_pct,
               (match_stationary - normal_stationary) / nullif(normal_stationary, 0) AS stationary_uplift_pct
        FROM per_event
        UNION ALL BY NAME
        SELECT 'all matches' AS event_id, location_type,
               count(DISTINCT location_id) AS active_bars,
               -- a bar counts as busier when it was busier around most of its matches
               count(DISTINCT location_id) FILTER (WHERE busier_most) AS busier_bars,
               sum(match_events) AS match_events, sum(normal_events) AS normal_events,
               sum(match_stationary) AS match_stationary, sum(normal_stationary) AS normal_stationary,
               count(DISTINCT location_id) FILTER (WHERE busier_most) / count(DISTINCT location_id) AS share_busier,
               (sum(match_events) - sum(normal_events)) / nullif(sum(normal_events), 0) AS uplift_pct,
               (sum(match_stationary) - sum(normal_stationary)) / nullif(sum(normal_stationary), 0) AS stationary_uplift_pct
        FROM (SELECT *, avg((match_events > normal_events)::INT) OVER (PARTITION BY location_id) > 0.5 AS busier_most
              FROM sb."{schema}".rugby_bar_uplift)
        GROUP BY location_type
    """)
    n_rows, n_events = con.sql(
        f'SELECT count(*), count(DISTINCT event_id) FROM sb."{schema}".rugby_bar_uplift').fetchone()
    ranking = con.sql(f"""SELECT location_type, round(uplift_pct * 100, 1) AS pct
                         FROM sb."{schema}".rugby_bar_type_uplift
                         WHERE event_id = 'all matches' ORDER BY uplift_pct DESC""").fetchall()
    context.log.info(f"bar types by uplift: {ranking}")
    return dg.MaterializeResult(metadata={
        "rows": n_rows, "events": n_events,
        "uplift_pct_by_type": dg.MetadataValue.json({t: p for t, p in ranking})})


SENTIMENT_PROMPT = (
    "You are an analyst for a drinks company in South Africa. You get figures about foot traffic (motion events "
    "from phones) at bars while Springbok rugby matches were on, compared with the same weekday in normal weeks. "
    "Judge only from the figures given; do not invent facts about the place. Reply with JSON only: "
    '{"sentiment": "positive" | "neutral" | "negative", "label": one of "buzzing", "busier", "steady", "quieter", '
    '"summary": one or two plain sentences for a sales team}. Positive means rugby clearly brings people in.'
)


def _ask(facts: str) -> tuple[dict, dict]:
    reply = llm_chat([{"role": "system", "content": SENTIMENT_PROMPT}, {"role": "user", "content": facts}],
                     endpoint=LLM_ENDPOINT, max_tokens=200, raw=True)
    text = reply["choices"][0]["message"]["content"] or ""
    match = re.search(r"\{.*\}", text, re.S)
    try:
        out = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        out = {}
    sentiment = str(out.get("sentiment", "")).lower()
    label = str(out.get("label", "")).lower()
    return ({"sentiment": sentiment if sentiment in ("positive", "neutral", "negative") else "unknown",
             "label": label if label in ("buzzing", "busier", "steady", "quieter") else "unknown",
             "summary": str(out.get("summary") or text).strip()[:600],
             "model": reply.get("model")}, reply.get("usage") or {})


def _pct(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x * 100:+.0f}%"


@dg.asset(
    group_name=GROUP,
    deps=[rugby_bar_uplift],
    kinds={"llm", "mlflow", "postgres"},
    description=f"LLM sentiment ({LLM_ENDPOINT}) on match-time foot traffic for each bar type, the "
                f"{TOP_BARS_FOR_LLM} busiest bars and each match (curated.rugby_sentiment). Logs to MLflow.",
)
def rugby_sentiment(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    schema = target_schema()   # curated in Dagster; your own schema in a notebook
    import mlflow

    con = duckdb_with_sandbox()
    types = con.sql("SELECT * FROM sb.curated.rugby_bar_type_uplift WHERE event_id = 'all matches'").df()
    bars = con.sql(f"""
        SELECT location_id, any_value(name) AS name, any_value(location_type) AS location_type,
               any_value(province) AS province, any_value(district) AS district,
               count(*) AS matches, avg(busier_ratio) AS avg_ratio,
               sum(match_events) AS match_events, sum(normal_events) AS normal_events,
               sum(match_stationary) AS match_stationary, sum(normal_stationary) AS normal_stationary,
               count(*) FILTER (WHERE match_events > normal_events) AS busier_matches
        FROM sb.curated.rugby_bar_uplift GROUP BY location_id
        HAVING count(*) >= {MIN_MATCHES_FOR_TOP} AND sum(normal_events) > 0
        ORDER BY avg_ratio DESC LIMIT {TOP_BARS_FOR_LLM}
    """).df()
    events = con.sql("""
        SELECT e.event_id, e.title, e.event_date, e.kickoff_sast, e.venue, e.window_day_parts,
               t.location_type, t.uplift_pct, t.share_busier, t.active_bars
        FROM sb.curated.rugby_bar_type_uplift t JOIN sb.curated.rugby_events e USING (event_id)
        ORDER BY e.event_date, t.uplift_pct DESC
    """).df()

    items = []
    for t in types.itertuples():
        items.append(("bar_type", t.location_type, t.location_type,
            f"Bar type: {t.location_type}. Across all matches: {t.active_bars} bars with activity, "
            f"{t.share_busier:.0%} of them busier than normal in match windows. Events in match windows "
            f"{t.match_events:.0f} vs {t.normal_events:.0f} normally ({_pct(t.uplift_pct)}); people staying "
            f"(stationary) {_pct(t.stationary_uplift_pct)}."))
    for b in bars.itertuples():
        items.append(("bar", b.location_id, b.name,
            f"Bar: {b.name} ({b.location_type}, {b.district}, {b.province}). Around {b.matches} matches: "
            f"busier than normal in {b.busier_matches} of them; match-window events {b.match_events:.0f} vs "
            f"{b.normal_events:.0f} normally; stationary {b.match_stationary:.0f} vs {b.normal_stationary:.0f}; "
            f"average ratio to normal {b.avg_ratio:.2f}x."))
    for event_id, g in events.groupby("event_id", sort=False):
        e = g.iloc[0]
        lines = "; ".join(f"{r.location_type} {_pct(r.uplift_pct)} ({r.share_busier:.0%} of {r.active_bars} bars busier)"
                          for r in g.itertuples())
        items.append(("event", event_id, e.title,
            f"Match: {e.title} on {e.event_date} at {e.kickoff_sast} SAST in {e.venue} (window: {e.window_day_parts}). "
            f"Change in bar foot traffic vs normal, by bar type: {lines}."))

    rows, usage, started = [], Counter(), time.time()
    for kind, subject_id, name, facts in items:
        out, use = _ask(facts)
        usage.update({k: v for k, v in use.items() if isinstance(v, int)})
        rows.append((kind, subject_id, name, out["sentiment"], out["label"], out["summary"], facts, out["model"]))

    with psycopg.connect(sandbox_url(), autocommit=False) as conn:
        conn.execute(f'DROP TABLE IF EXISTS "{schema}".rugby_sentiment')
        conn.execute(f"""CREATE TABLE "{schema}".rugby_sentiment (
            subject_kind text NOT NULL, subject_id text NOT NULL, subject_name text, sentiment text,
            label text, summary text, facts text, model text, created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (subject_kind, subject_id))""")
        with conn.cursor() as cur:
            cur.executemany(f"""INSERT INTO "{schema}".rugby_sentiment
                (subject_kind, subject_id, subject_name, sentiment, label, summary, facts, model)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""", rows)

    counts = Counter(f"{r[0]}:{r[3]}" for r in rows)
    model = next((r[7] for r in rows if r[7]), None)
    mlflow.set_experiment("pipelines/rugby_sentiment")
    with mlflow.start_run(run_name=f"dagster-{context.run_id[:8]}") as run:
        mlflow.set_tags({"dagster_run_id": context.run_id, "asset": "rugby_sentiment"})
        mlflow.log_params({"endpoint": LLM_ENDPOINT, "model": model, "items": len(rows), "prompt": SENTIMENT_PROMPT})
        mlflow.log_metrics({k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens") if k in usage}
                           | {"seconds": round(time.time() - started, 2)})
        mlflow.log_dict(dict(counts), "sentiment_counts.json")
    return dg.MaterializeResult(metadata={
        "items": len(rows), "model": model, "sentiments": dg.MetadataValue.json(dict(counts)),
        "total_tokens": usage.get("total_tokens", 0), "mlflow_run_id": run.info.run_id})
