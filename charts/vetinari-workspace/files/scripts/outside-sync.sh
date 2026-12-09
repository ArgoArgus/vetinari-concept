#!/usr/bin/env bash
# Outside sources and stores, and tile servers, as registered with
# playgroundctl add-source / add-store / add-tiles (mirrored in ConfigMaps):
# re-applies the egress allow-list and the per-source NetworkPolicies.
set -euo pipefail
playgroundctl sync-outside
playgroundctl sync-tiles
