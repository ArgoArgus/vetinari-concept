#!/usr/bin/env bash
# Proof of the projects workflow: templates, a pull request reviewed in Gitea,
# and the app and asset going live from main (check/workflow.py). Takes a few
# minutes: the pipelines image is rebuilt twice (add, then remove).
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
exec uv run --quiet --project platform/tools/check python -m check.workflow
