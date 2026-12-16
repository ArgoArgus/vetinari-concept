#!/usr/bin/env bash
# Fill the empty playground/projects repository with the seed copy of this
# repository's projects/ folder (in the ops image at $PLAYGROUND_SEED_ROOT),
# pushed by the platform bot. Once main exists, brings it up to date with
# projects/ instead: this repository is the source of truth and Gitea a copy
# of it, so files that differ are replaced (files only on main, a team's own
# work, are left alone).
set -euo pipefail
domain="$PLAYGROUND_DOMAIN"
root="${PLAYGROUND_SEED_ROOT:?the seed copy of projects/}"

bao() { bao-root "$@"; }
token=$(bao kv get -mount=kv -field=token playground/services/git)
# Gitea's in-cluster address, not https://git.<domain>: libcurl, which git
# uses, sends every *.localhost name to 127.0.0.1 without asking DNS, and in
# a pod that is the pod itself (the notebook start script does the same).
url=http://gitea.${PLAYGROUND_NAMESPACE:?}.svc:3000/playground/projects.git

# The token goes in through git's environment config, never argv or a file.
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.extraHeader GIT_CONFIG_VALUE_0="Authorization: token $token"

if [[ -n "$(git ls-remote "$url" refs/heads/main)" ]]; then
  mapfile -t paths < <(cd "$root/projects" && ls -A)
  playgroundctl publish-projects --update "${paths[@]}"
  exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -r "$root/projects" "$work/projects"
cd "$work/projects"
git init -q -b main
git -c user.name="playground-bot" -c user.email="bot@${domain}" add -A
git -c user.name="playground-bot" -c user.email="bot@${domain}" \
  commit -q -m "Initial import: the layout, guidance and skills"
git push -q "$url" main
echo "playground/projects: seeded from projects/ ($(git rev-parse --short HEAD))"
