#!/usr/bin/env bash
# Milestone 6 proof: Dagster and the daily assets
# (platform/tools/check/src/check/m6.py). Launches all_assets_job once, when the warehouse source is registered.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
exec uv run --quiet --project platform/tools/check python -m check.m6
