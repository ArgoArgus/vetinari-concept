#!/usr/bin/env bash
# Milestone 6 proof: Dagster's code location and curated's permissions
# (platform/check/src/check/m6.py). Materialising an asset: projects-workflow.sh.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
exec uv run --quiet --project platform/check python -m check.m6
