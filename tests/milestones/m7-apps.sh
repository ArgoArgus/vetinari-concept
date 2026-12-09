#!/usr/bin/env bash
# Milestone 7 proof: the marimo app server and its apps
# (platform/check/src/check/m7.py).
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
exec uv run --quiet --project platform/check python -m check.m7
