#!/usr/bin/env bash
# Milestone 10 proof: the widget server, embed keys, previews, the embed demo
# and the authoring loop (platform/check/src/check/m10.py).
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
exec uv run --quiet --project platform/check python -m check.m10 "$@"
