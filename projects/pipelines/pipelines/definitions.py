"""Dagster definitions for the team's pipelines.

Assets are loaded from every module in `pipelines/assets`.
"""

import dagster as dg

from . import assets

all_assets_job = dg.define_asset_job(
    "all_assets_job",
    # The rugby assets are partitioned per match and read the motion store:
    # they run on demand (Dagster: Assets -> group rugby), not every day.
    selection=dg.AssetSelection.all() - dg.AssetSelection.groups("rugby"),
    description="Every daily asset: entitlements, the scope index, tenant data and the curated tables.",
)

daily = dg.ScheduleDefinition(
    name="daily_refresh",
    job=all_assets_job,
    cron_schedule="0 6 * * *",
    execution_timezone="UTC",
    default_status=dg.DefaultScheduleStatus.RUNNING,
)

# Every module in pipelines/assets is picked up: a new asset (for example one
# made with the pipeline-asset template) needs no change here.
defs = dg.Definitions(
    assets=dg.load_assets_from_package_module(assets),
    jobs=[all_assets_job],
    schedules=[daily],
)
