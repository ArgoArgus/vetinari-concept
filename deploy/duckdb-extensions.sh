#!/usr/bin/env bash
# DuckDB's httpfs extension for this workstation, so `task test` and notebooks
# run outside the cluster can LOAD it (the images bake their extensions into
# /opt/duckdb). Run by devbox's init hook: quiet and instant when the extension
# for the pinned DuckDB (platform/versions.yaml) is there; otherwise it installs
# it with the SDK's own DuckDB into ~/.duckdb/extensions/v<version>/<platform>/,
# which needs the internet once. Never fails the shell.
set -uo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
version="$(sed -n 's/^ *duckdb: *\([0-9.]*\).*/\1/p' "$root/platform/versions.yaml" | head -n1)"
os="$(uname -s | tr '[:upper:]' '[:lower:]' | sed 's/darwin/osx/')"
arch="$(uname -m | sed 's/x86_64/amd64/; s/aarch64/arm64/')"
ext="${DUCKDB_EXTENSIONS:-httpfs}"

missing=""
for e in $ext; do
  [[ -f "$HOME/.duckdb/extensions/v$version/${os}_$arch/$e.duckdb_extension" ]] || missing="$missing $e"
done
[[ -z "$missing" ]] && exit 0

echo "DuckDB $version: installing extension(s)$missing into ~/.duckdb ..." >&2
# DuckDB's module needs the C++ runtime that devbox's gcc ships (as in task test).
if command -v gcc >/dev/null; then
  LD_LIBRARY_PATH="$(dirname "$(gcc -print-file-name=libstdc++.so.6)")${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  export LD_LIBRARY_PATH
fi
if uv run --quiet --project "$root/sdk/helpers" python -c "
import sys, duckdb
con = duckdb.connect()
for e in sys.argv[1:]:
    con.install_extension(e)
" $missing; then
  echo "DuckDB $version: installed$missing" >&2
else
  echo "DuckDB: couldn't install$missing (the error is above; it needs the internet once). task test's" \
       "S3 test needs httpfs; a new devbox shell tries again." >&2
fi
exit 0
