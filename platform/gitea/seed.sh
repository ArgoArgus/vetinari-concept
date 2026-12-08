#!/usr/bin/env bash
# Fill the empty playground/projects repository with this repo's projects/
# folder (the files git would track, as they are on disk), pushed by the
# platform bot. After that,
# Gitea is where pipelines and apps change: through pull requests. Does
# nothing once the repository has a main branch.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=$PWD

bao() {
  kubectl -n local-infra exec -i openbao-0 -- \
    env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN=root bao "$@"
}
token=$(bao kv get -mount=kv -field=token playground/services/git)
url=https://git.playground.localhost/playground/projects.git

# The token goes in through git's environment config, never argv or a file.
export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=http.extraHeader GIT_CONFIG_VALUE_0="Authorization: token $token"
export GIT_CONFIG_KEY_1=http.sslCAInfo GIT_CONFIG_VALUE_1="$root/.certs/ca/rootCA.pem"
# (git's libcurl sends *.localhost to 127.0.0.1, which on the laptop is Traefik.)

if [[ -n "$(git ls-remote "$url" refs/heads/main)" ]]; then
  echo "playground/projects: main exists, nothing to seed"
  exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git -C "$root" ls-files -z --cached --others --exclude-standard projects \
  | tar -C "$root" --null -T - -c | tar -x -C "$work"
cd "$work/projects"
git init -q -b main
git -c user.name="playground-bot" -c user.email="bot@playground.localhost" add -A
git -c user.name="playground-bot" -c user.email="bot@playground.localhost" \
  commit -q -m "Initial import of the example pipelines and apps"
git push -q "$url" main
echo "playground/projects: seeded from projects/ ($(git rev-parse --short HEAD))"
