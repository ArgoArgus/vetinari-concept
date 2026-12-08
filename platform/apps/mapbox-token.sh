#!/usr/bin/env bash
# Puts a Mapbox public token (pk.*) into OpenBao KV at kv/playground/public/mapbox,
# where notebooks, pipelines and apps read it through playground_helpers.basemap().
#
# Where the token comes from, first match wins:
#   1. MAPBOX_TOKEN in Tilt's environment;
#   2. the first pk.* token in the file MAPBOX_TOKEN_FILE names (any file that
#      carries the team's public token; set it in .envrc.local, gitignored).
# Without one, nothing is written (an earlier value is kept) and maps fall back
# to CARTO's free tiles.
#
# A pk.* token is a browser token: every map page hands it to the viewer, so it
# isn't a secret. It still stays out of this repo, argv, disk and this log; jq
# reads it from the environment and hands JSON to `bao kv put` on stdin.
# MAPBOX_STYLE_LIGHT / MAPBOX_STYLE_DARK pick the styles (classic styles only:
# the Static Tiles API returns blank tiles for Mapbox Standard ones).
set -euo pipefail

file="${MAPBOX_TOKEN_FILE:-}"
if [[ -z "${MAPBOX_TOKEN:-}" && -n "$file" && -r "$file" ]]; then
  MAPBOX_TOKEN="$(grep -o -m1 -E 'pk\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+' "$file" | head -n1 || true)"
  from="$file"
else
  from="MAPBOX_TOKEN"
fi
if [[ -z "${MAPBOX_TOKEN:-}" ]]; then
  echo "No Mapbox token (set MAPBOX_TOKEN, or MAPBOX_TOKEN_FILE). Maps use CARTO's free tiles."
  exit 0
fi
[[ "$MAPBOX_TOKEN" == pk.* ]] || { echo "The Mapbox token from $from is not a public (pk.*) token; refusing it." >&2; exit 1; }

export MAPBOX_TOKEN \
  MAPBOX_STYLE_LIGHT="${MAPBOX_STYLE_LIGHT:-mapbox/light-v11}" \
  MAPBOX_STYLE_DARK="${MAPBOX_STYLE_DARK:-mapbox/dark-v11}"
jq -n '{token: env.MAPBOX_TOKEN, style_light: env.MAPBOX_STYLE_LIGHT, style_dark: env.MAPBOX_STYLE_DARK}' \
  | kubectl -n local-infra exec -i openbao-0 -- \
      env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN=root bao kv put -mount=kv playground/public/mapbox - >/dev/null
echo "Mapbox token from $from is in kv/playground/public/mapbox (styles $MAPBOX_STYLE_LIGHT, $MAPBOX_STYLE_DARK)."
