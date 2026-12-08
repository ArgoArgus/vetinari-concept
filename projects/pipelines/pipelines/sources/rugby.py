"""Rugby fixtures and the bar types the rugby pipeline looks at.

The fixtures are the Springbok Tests in the period the motion store covers
for South Africa (2025-01 to 2026-10). Dates and opponents agree across
sources; most kick-off times are the usual SA times for that venue, not
checked one by one (`kickoff_checked=False`). The analysis works in day
parts, so a kick-off that is off by a few minutes doesn't matter, but one in
a different day part does: fix the time here and re-materialise that
event's partition.

Each event is one partition of `rugby_bar_activity`. To add an event, add a
row: Dagster shows it as a new partition after the merge.
"""

import datetime as dt
from dataclasses import dataclass

COUNTRY = "ZA"
TIMEZONE = "Africa/Johannesburg"

# warehouse.location_segmentation.location_type values that serve drinks
# on the premises.
BAR_TYPES = ["Bar or Pub", "Sports Bar", "Tavern", "Shebeen", "Lounge", "Night Club", "Sport Club"]

# Local hours of each day part in h3_motion_day_parts (read from first_seen
# and last_seen in the store). Late Night wraps past midnight.
DAY_PART_HOURS = {
    "Early Morning": range(2, 6),
    "Morning": range(6, 10),
    "Midday": range(10, 14),
    "Afternoon": range(14, 18),
    "Early Evening": range(18, 21),
    "Late Night": [21, 22, 23, 0, 1],
}
DAY_PARTS = list(DAY_PART_HOURS)

# The event window: from an hour before kick-off (people arriving) to three
# hours after (the match and the hour after it).
WINDOW_BEFORE_H = 1
WINDOW_AFTER_H = 3
BASELINE_WEEKS = 4   # same weekday, this many weeks before and after


@dataclass(frozen=True)
class Fixture:
    event_id: str
    date: dt.date          # local (SAST) date of kick-off
    kickoff: str           # HH:MM SAST
    home: str
    away: str
    venue: str
    competition: str
    kickoff_checked: bool = False

    @property
    def title(self) -> str:
        return f"{self.home} v {self.away}"

    def window_day_parts(self) -> list[str]:
        """The day parts that the event window touches (local clock)."""
        h, m = map(int, self.kickoff.split(":"))
        start = dt.datetime.combine(self.date, dt.time(h, m)) - dt.timedelta(hours=WINDOW_BEFORE_H)
        end = dt.datetime.combine(self.date, dt.time(h, m)) + dt.timedelta(hours=WINDOW_AFTER_H)
        hours, t = set(), start.replace(minute=0)
        while t < end:
            hours.add(t.hour)
            t += dt.timedelta(hours=1)
        return [p for p, hs in DAY_PART_HOURS.items() if hours & set(hs)]


def _f(date, kickoff, home, away, venue, competition, checked=False):
    d = dt.date.fromisoformat(date)
    slug = f"{home}-v-{away}".lower().replace(" ", "-")
    return Fixture(f"{date}_{slug}", d, kickoff, home, away, venue, competition, checked)


FIXTURES = [
    # 2025
    _f("2025-06-28", "17:10", "South Africa", "Barbarians", "Cape Town", "Friendly"),
    _f("2025-07-05", "17:10", "South Africa", "Italy", "Pretoria", "Incoming series"),
    _f("2025-07-12", "17:10", "South Africa", "Italy", "Gqeberha", "Incoming series"),
    _f("2025-07-19", "17:10", "South Africa", "Georgia", "Mbombela", "Incoming series"),
    _f("2025-08-16", "17:10", "South Africa", "Australia", "Johannesburg", "Rugby Championship"),
    _f("2025-08-23", "17:10", "South Africa", "Australia", "Cape Town", "Rugby Championship"),
    _f("2025-09-06", "09:05", "New Zealand", "South Africa", "Auckland", "Rugby Championship"),
    _f("2025-09-13", "09:05", "New Zealand", "South Africa", "Wellington", "Rugby Championship"),
    _f("2025-09-27", "17:10", "South Africa", "Argentina", "Durban", "Rugby Championship"),
    _f("2025-10-04", "16:10", "Argentina", "South Africa", "London", "Rugby Championship"),
    _f("2025-11-01", "17:10", "South Africa", "Japan", "London", "End-of-year tour"),
    _f("2025-11-08", "22:10", "France", "South Africa", "Paris", "End-of-year tour"),
    _f("2025-11-15", "15:40", "Italy", "South Africa", "Turin", "End-of-year tour"),
    _f("2025-11-22", "19:40", "Ireland", "South Africa", "Dublin", "End-of-year tour"),
    _f("2025-11-29", "19:40", "Wales", "South Africa", "Cardiff", "End-of-year tour"),
    # 2026 (Nations Championship). Aug-Oct 2026 away Tests are left out
    # until their dates and kick-offs are confirmed.
    _f("2026-07-04", "17:10", "South Africa", "England", "Johannesburg", "Nations Championship"),
    _f("2026-07-11", "17:10", "South Africa", "Scotland", "Pretoria", "Nations Championship"),
    _f("2026-07-18", "17:10", "South Africa", "Wales", "Durban", "Nations Championship"),
]
FIXTURES_BY_ID = {f.event_id: f for f in FIXTURES}
EVENT_DATES = {f.date for f in FIXTURES}


def baseline_dates(fixture: Fixture) -> list[dt.date]:
    """Same weekday, BASELINE_WEEKS before and after, skipping other match days."""
    out = []
    for k in range(1, BASELINE_WEEKS + 1):
        for sign in (-1, 1):
            d = fixture.date + dt.timedelta(weeks=sign * k)
            if d not in EVENT_DATES:
                out.append(d)
    return sorted(out)
