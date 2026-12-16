#!/usr/bin/env bash
# The front end's unit tests (web/test/*.test.ts): bundled by esbuild for Node, run by Node's own test runner.
# They cover the pure parts (auto height, formatting, markdown, what a draft changes); fixed to UTC and en-US so
# dates and numbers read the same everywhere.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
esbuild="${ESBUILD:-$here/node_modules/.bin/esbuild}"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
"$esbuild" "$here"/test/*.test.ts --bundle --platform=node --format=esm --target=node22 \
  --outdir="$out" --out-extension:.js=.mjs --log-level=warning
cd "$out" && TZ=UTC LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8 node --test --test-reporter=dot ./*.test.mjs
