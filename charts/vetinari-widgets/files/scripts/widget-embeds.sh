#!/usr/bin/env bash
# Embed keys: re-applied from their mirror (ConfigMap widget-embeds), and the
# tenancy state (signing key, revoked tokens). New keys: task ctl -- add-embed.
set -euo pipefail
playgroundctl sync-embeds
playgroundctl sync-tenancy
