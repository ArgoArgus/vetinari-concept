#!/bin/bash
# Two fixes to marimo 0.25.2 for a pod with no internet behind JupyterLab's
# proxy. Each fails the build if marimo's code no longer matches, so a marimo
# upgrade can't silently drop them.
set -euo pipefail
m=/opt/conda/lib/python3.13/site-packages/marimo

# 1. PDF export: marimo asks nbconvert to (re)download Chromium on every
#    export, and `playwright install` waits forever without internet.
#    Chromium is already in the image (PLAYWRIGHT_BROWSERS_PATH).
f=$m/_export/_nbconvert.py
grep -q 'WebPDFExporter(allow_chromium_download=True)' "$f"
sed -i 's/WebPDFExporter(allow_chromium_download=True)/WebPDFExporter(allow_chromium_download=False)/' "$f"

# 2. MCP endpoint: marimo mounts it at /mcp at the server root, ignoring
#    --base-url, so behind the proxy (/user/<you>/marimo/...) it can't be
#    reached. Mount it under the base URL, which marimo-mcp passes in
#    PLAYGROUND_MARIMO_BASE_URL.
for f in $m/_mcp/server/main.py $m/_mcp/code_server/main.py; do
  grep -q 'Mount("/mcp", mcp_app)' "$f"
  sed -i 's|Mount("/mcp", mcp_app)|Mount(__import__("os").environ.get("PLAYGROUND_MARIMO_BASE_URL", "").rstrip("/") + "/mcp", mcp_app)|' "$f"
done
find $m -name '__pycache__' -path '*_mcp*' -prune -exec rm -rf {} + 2>/dev/null || true
echo "marimo patched: offline PDF export, MCP under --base-url"
