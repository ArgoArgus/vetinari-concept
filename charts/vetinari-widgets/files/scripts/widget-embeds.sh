#!/usr/bin/env bash
# Embed keys: re-applied from their mirror (ConfigMap widget-embeds), then the
# embed demo's two keys if they're missing (DEMO-ONLY fixed keys, so its static
# pages can carry them). Args: <unscoped key> <tenant key>.
set -euo pipefail
origin="https://embed-demo.$PLAYGROUND_DOMAIN"
playgroundctl sync-embeds
playgroundctl sync-tenancy
playgroundctl add-embed embed-demo --origin "$origin" --all-widgets --key "$1" --unscoped --if-missing \
  --description "the embed demo's unscoped (internal) widgets and checks"
playgroundctl add-embed embed-demo-tenants --origin "$origin" --all-widgets --key "$2" --tenant \
  --secret-to vetinari/embed-demo-host --if-missing --description "the embed demo tenant pages"
