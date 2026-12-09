#!/usr/bin/env bash
# Fill the empty playground/projects repository with the seed copy of this
# repository's projects/ folder (in the ops image at $PLAYGROUND_SEED_ROOT),
# pushed by the platform bot. After that,
# Gitea is where pipelines and apps change: through pull requests. Does
# nothing once the repository has a main branch.
set -euo pipefail
domain="$PLAYGROUND_DOMAIN"
root="${PLAYGROUND_SEED_ROOT:?the seed copy of projects/}"

bao() { bao-root "$@"; }
token=$(bao kv get -mount=kv -field=token playground/services/git)
url=https://git.${domain}/playground/projects.git

# The token goes in through git's environment config, never argv or a file.
export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=http.extraHeader GIT_CONFIG_VALUE_0="Authorization: token $token"
export GIT_CONFIG_KEY_1=http.sslCAInfo GIT_CONFIG_VALUE_1="$PLAYGROUND_CA"

if [[ -n "$(git ls-remote "$url" refs/heads/main)" ]]; then
  echo "playground/projects: main exists, nothing to seed"
  exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -r "$root/projects" "$work/projects"
cd "$work/projects"
git init -q -b main
git -c user.name="playground-bot" -c user.email="bot@${domain}" add -A
git -c user.name="playground-bot" -c user.email="bot@${domain}" \
  commit -q -m "Initial import of the example pipelines and apps"
git push -q "$url" main
echo "playground/projects: seeded from projects/ ($(git rev-parse --short HEAD))"
