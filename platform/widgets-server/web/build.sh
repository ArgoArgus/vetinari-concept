#!/usr/bin/env bash
# The widget server's front end: web/src (TypeScript) bundled by esbuild into playground_widgets_server/static/js,
# one file per page or element (embed.js for host pages, builder.js, gallery.js) and per lazily loaded block
# (blocks/chart.js, blocks/map.js). The browser libraries stay outside the bundles (/static/vendor/..., served
# from the image's vendored copies). Runs in the image build, in Tilt's live update and on a workstation.
#
#   web/build.sh [OUTDIR]      ESBUILD=<binary> to choose it (default: web/node_modules/.bin/esbuild)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
esbuild="${ESBUILD:-$here/node_modules/.bin/esbuild}"
out="${1:-$here/../playground_widgets_server/static/js}"
"$esbuild" "$here/src/embed.ts" "$here/src/builder.ts" "$here/src/gallery.ts" \
  "$here/src/blocks/chart.ts" "$here/src/blocks/map.ts" \
  --bundle --format=esm --target=es2022 --outbase="$here/src" --outdir="$out" \
  --external:'/static/vendor/*' --minify --sourcemap --log-level=warning
echo "web: built $(cd "$out" && find . -name '*.js' | wc -l) bundles into $out"
