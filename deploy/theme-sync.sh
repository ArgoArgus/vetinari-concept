#!/usr/bin/env bash
# Copy M360's Tailwind theme (../frontend, resources/css/app.css: its @theme block and dark variant) into
# Vetinari's (platform/widgets-server/playground_widgets_server/styles/theme.css), so the two can't drift.
#   task theme:sync            (FRONTEND=path to override ../frontend)
#   deploy/theme-sync.sh --check   exit 1 if they differ (task validate warns)
set -euo pipefail
cd "$(dirname "$0")/.."
src="${FRONTEND:-../frontend}/resources/css/app.css"
out=platform/widgets-server/playground_widgets_server/styles/theme.css
if [ ! -f "$src" ]; then echo "no $src (set FRONTEND=...)" >&2; exit 2; fi
new=$(mktemp)
{
  echo "/* M360's Tailwind theme, copied from ../frontend (resources/css/app.css) by task theme:sync."
  echo "   Change it there, then sync: Vetinari and M360 share one look. */"
  echo
  grep -m1 '^@custom-variant dark' "$src"
  echo
  awk '/^@theme[[:space:]]*\{/{on=1} on{print} on&&/^\}/{exit}' "$src" | tr -d '\r'
} > "$new"
if [ "${1:-}" = "--check" ]; then
  if cmp -s "$new" "$out"; then echo "theme: the same as ../frontend's"; rm -f "$new"; exit 0; fi
  echo "theme: differs from ../frontend's (task theme:sync copies it)" >&2; rm -f "$new"; exit 1
fi
mv "$new" "$out"
echo "theme: copied from $src"
