#!/usr/bin/env bash
# The demo's stand-in for CI on the projects repository: watch main of
# playground/projects in Gitea and export each new commit into
# .build/projects, the build context of the playground-pipelines image. Tilt
# sees the change, rebuilds the image and upgrades Dagster; run pods then use
# the new image too. Production builds and deploys the image in CI.
#
# Runs as a Tilt serve_cmd (resource pipelines-ci). Reads with the bot's
# read-only token, which never leaves this process's environment.
set -uo pipefail
cd "$(dirname "$0")/../.."
root=$PWD
out=.build/projects
mirror=.build/projects.git
url=https://git.playground.localhost/playground/projects.git
mkdir -p "$out"
[[ -d $mirror ]] || git init -q --bare "$mirror"

load_token() {
  token=$(kubectl -n local-infra exec -i openbao-0 -- env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN=root \
            bao kv get -mount=kv -field=token playground/services/git-sync 2>/dev/null) || token=""
  export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=http.extraHeader GIT_CONFIG_VALUE_0="Authorization: token $token"
  export GIT_CONFIG_KEY_1=http.sslCAInfo GIT_CONFIG_VALUE_1="$root/.certs/ca/rootCA.pem"
}

# A failed image build (for example a one-off `docker push` credential error)
# isn't retried by Tilt, which would leave main undeployed until the next
# pipelines change. So if Dagster's last update failed, nudge Tilt with a
# change inside the build context, up to 3 times per commit.
retries=0
retried_after=""
nudge_if_failed() {
  local status finished
  status=$(tilt get uiresource dagster -o jsonpath='{.status.updateStatus}' 2>/dev/null) || return
  finished=$(tilt get uiresource dagster -o jsonpath='{.status.buildHistory[0].finishTime}' 2>/dev/null)
  if [[ $status == error && $finished != "$retried_after" && $retries -lt 3 ]]; then
    retries=$((retries + 1))
    retried_after=$finished
    date +%s > "$out/pipelines/pipelines/.ci-retry"
    echo "$(date +%T) Dagster's last update failed; asking Tilt to rebuild (retry $retries of 3)"
  fi
}

load_token
last=$(cat "$out/.commit" 2>/dev/null || true)
echo "watching main of playground/projects (deployed: ${last:0:8})"
while true; do
  if ! sha=$(git ls-remote "$url" refs/heads/main 2>/dev/null | cut -f1) || [[ -z $sha ]]; then
    load_token   # OpenBao restarted (new token) or Gitea not ready yet
    sleep 15
    continue
  fi
  if [[ $sha != "$last" ]]; then
    tmp=$(mktemp -d)
    if git -C "$mirror" fetch -q "$url" "+refs/heads/main:refs/heads/main" &&
       git -C "$mirror" archive "$sha" | tar -x -C "$tmp"; then
      # By content only: git archive stamps every file with the commit time,
      # and touching unchanged files would make Tilt rebuild for nothing.
      rsync -r --checksum --delete --exclude .commit --exclude .ci-retry "$tmp/" "$out/"
      echo "$sha" > "$out/.commit"
      echo "$(date +%T) main is ${sha:0:8} ($(git -C "$mirror" log -1 --format=%s "$sha")): exported (Tilt rebuilds the image if pipelines/ or the Dockerfile changed)"
      last=$sha
      retries=0
    fi
    rm -rf "$tmp"
  fi
  nudge_if_failed
  sleep 10
done
