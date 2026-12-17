#!/usr/bin/env bash
# The library chart (charts/vetinari-lib: setup jobs, CronJobs, shared helpers) packaged into every chart that
# uses it, whenever its content changes.
#
#   deploy/chart-lib.sh
#
# Each chart carries its own copy, charts/<chart>/charts/vetinari-lib-<version>.tgz, and `helm upgrade
# --dependency-update` keeps an existing copy of the same version: an edit to the library would otherwise
# never reach a chart. The Tiltfile runs this as it loads, and reloads when the library changes.
set -euo pipefail
cd "$(dirname "$0")/.."

LIB=charts/vetinari-lib
hash=$(find "$LIB" -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16)
for chart in charts/vetinari-*/; do
  chart=${chart%/}
  [ "$chart" = "$LIB" ] && continue
  grep -q "name: vetinari-lib" "$chart/Chart.yaml" || continue
  stamp="$chart/charts/.vetinari-lib.sha"
  [ "$(cat "$stamp" 2>/dev/null)" = "$hash" ] && continue
  mkdir -p "$chart/charts"
  rm -f "$chart"/charts/vetinari-lib-*.tgz
  helm package "$LIB" -d "$chart/charts" >/dev/null
  echo "$hash" > "$stamp"
  echo "vetinari-lib $hash: packaged into $chart"
done
