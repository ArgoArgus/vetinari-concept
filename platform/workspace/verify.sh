#!/usr/bin/env bash
# Milestone 5 proof: the SDK's unit tests, then the workspace walkthrough
# (platform/tools/check/src/check/m5.py). Restarts jaco's notebook server.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
fail=0
echo "playground_helpers unit tests"
if out=$(uv run --quiet --project sdk/helpers pytest -q sdk/helpers/tests 2>&1); then
  printf '  ok    %s\n' "$(tail -1 <<<"$out")"
else
  printf '  FAIL  %s\n' "$(tail -1 <<<"$out")"; fail=1
fi
uv run --quiet --project platform/tools/check python -m check.m5 || fail=1
exit $fail
