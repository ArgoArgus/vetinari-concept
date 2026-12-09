"""Dagster definitions for the team's pipelines.

Every module in `pipelines/assets` is picked up: a new asset (for example one
made with the pipeline-asset template) needs no change here.

Schedules and jobs are the team's to add, next to the assets they run, e.g.

    daily = dg.ScheduleDefinition(
        name="daily_refresh",
        target=dg.AssetSelection.groups("team"),
        cron_schedule="0 6 * * *",
        default_status=dg.DefaultScheduleStatus.RUNNING,
    )

and then `schedules=[daily]` below.
"""

import dagster as dg

from . import assets

defs = dg.Definitions(
    assets=dg.load_assets_from_package_module(assets),
)
