#!/usr/bin/env bash
# Milestone 9 proof: outside sources and stores (in-cluster stand-ins; nothing
# outside this machine is contacted), MCP for local agents, PDF export
# (platform/tools/check/src/check/m9.py). Restarts jaco's notebook server if it
# runs an older image.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
exec uv run --quiet --project platform/tools/check python -m check.m9 "$@"
