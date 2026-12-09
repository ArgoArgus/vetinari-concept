#!/usr/bin/env bash
# Run one playgroundctl command (a setup step).
set -euo pipefail
exec playgroundctl "$@"
