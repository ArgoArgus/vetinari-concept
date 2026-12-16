#!/usr/bin/env bash
# The Tailwind stylesheets of the pages served outside the widget server: the home page (vetinari-workspace,
# files/home/home.css) and the demo M360 page (vetinari-demo, files/site/site.css). They are static files in
# ConfigMaps (no build step there), so they are built here and committed; `task validate` checks they're current.
# Their entries (<chart>/styles/*.css) take M360's theme from the gallery's styles/theme.css.
#
#   deploy/page-css.sh           build them
#   deploy/page-css.sh --check   fail if a committed one differs from what its entry builds
#
# The CLI is the gallery's (platform/widgets-server/vendor.py: pinned, SHA-256 checked), fetched once into
# .build/tools.
set -euo pipefail
cd "$(dirname "$0")/.."

PAGES=(
  "charts/vetinari-workspace/styles/home.css charts/vetinari-workspace/files/home/home.css"
  "charts/vetinari-demo/styles/site.css charts/vetinari-demo/files/site/site.css"
)
TW=.build/tools/tailwindcss
want=$(python3 -c 'import ast,sys; t=ast.parse(open("platform/widgets-server/vendor.py").read())
for n in ast.walk(t):
    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TOOLS":
        print(ast.literal_eval(n.value)["tailwindcss"][0])')
if [ ! -x "$TW" ] || ! "$TW" --help 2>&1 | grep -q "v$want"; then
  python3 platform/widgets-server/vendor.py --tools .build/tools >/dev/null
fi

check=${1:-}
stale=()
for p in "${PAGES[@]}"; do
  read -r entry out <<<"$p"
  if [ "$check" = "--check" ]; then
    tmp=$(mktemp)
    "$TW" -i "$entry" -o "$tmp" --minify 2>/dev/null
    cmp -s "$tmp" "$out" || stale+=("$out")
    rm -f "$tmp"
  else
    "$TW" -i "$entry" -o "$out" --minify 2>&1 | grep -v "^≈\|^$" || true
    echo "$out: $(wc -c <"$out") bytes"
  fi
done
if [ ${#stale[@]} -gt 0 ]; then
  echo "not current (run task css): ${stale[*]}" >&2
  exit 1
fi
[ "$check" = "--check" ] && echo "page stylesheets are current"
exit 0
