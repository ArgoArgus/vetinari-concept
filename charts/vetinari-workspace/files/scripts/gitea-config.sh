#!/usr/bin/env bash
# Gitea's admin, Keycloak sign-in, bot, org, repo and branch protection
# (playgroundctl bootstrap-git); the repository's first content (gitea-seed.sh);
# and each demo user's git account (onboard, idempotent).
set -euo pipefail
kubectl -n vetinari rollout status deploy/gitea --timeout=1200s >/dev/null
playgroundctl bootstrap-git
bash "$(dirname "$0")/gitea-seed.sh"
for u in "$@"; do
  playgroundctl onboard "$u"
done
