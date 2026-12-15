#!/usr/bin/env bash
# The pipelines image for one commit of main: clone it, build it with BuildKit
# (FROM the platform's pipeline base), push it as :main and :<commit>, then
# restart Dagster's code server, whose image is :main (pulled Always).
#
# Run by the projects repository's workflow on the platform's runner (host
# mode: in the runner's own container). Its environment comes from the
# workflow: GITEA_TOKEN (the job's token), BASE_IMAGE, IMAGE, BUILDKIT_ADDR,
# REGISTRY_INSECURE (repository variables, set by bootstrap-ci). Tools by full
# path, Kubernetes access spelled out: a host-mode job doesn't get the
# container's own environment.
set -euo pipefail
sha="${1:?commit}"
: "${GITEA_TOKEN:?}" "${BASE_IMAGE:?}" "${IMAGE:?}" "${BUILDKIT_ADDR:?}"
ns=$(cat /var/run/secrets/kubernetes.io/serviceaccount/namespace)
deploy=vetinari-pipelines-dagster-user-deployments-pipelines

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.extraHeader GIT_CONFIG_VALUE_0="Authorization: token $GITEA_TOKEN"
git init -q "$work/src"
git -C "$work/src" fetch -q --depth 1 "http://gitea.$ns.svc:3000/playground/projects.git" "$sha"
git -C "$work/src" checkout -q FETCH_HEAD
echo "building $IMAGE from ${sha:0:8} on $BASE_IMAGE"

# BuildKit starts with the runner (same chart), and the runner takes queued jobs
# (the seed commit's) the moment it registers: wait for BuildKit, up to 5 min.
for i in $(seq 1 60); do
  /tools/buildctl --addr "$BUILDKIT_ADDR" debug workers >/dev/null 2>&1 && break
  (( i == 60 )) && { echo "BuildKit at $BUILDKIT_ADDR doesn't answer" >&2; exit 1; }
  (( i == 1 )) && echo "waiting for BuildKit at $BUILDKIT_ADDR"
  sleep 5
done

out="type=image,\"name=$IMAGE:main,$IMAGE:$sha\",push=true"
[[ ${REGISTRY_INSECURE:-false} == true ]] && out+=",registry.insecure=true"
/tools/buildctl --addr "$BUILDKIT_ADDR" build \
  --frontend dockerfile.v0 --local context="$work/src" --local dockerfile="$work/src" \
  --opt build-arg:BASE_IMAGE="$BASE_IMAGE" --output "$out" --progress plain

sa=/var/run/secrets/kubernetes.io/serviceaccount
kc() {
  /usr/local/bin/kubectl --server=https://kubernetes.default.svc --certificate-authority=$sa/ca.crt \
    --token="$(cat $sa/token)" -n "$ns" "$@"
}
kc rollout restart "deploy/$deploy"
kc rollout status "deploy/$deploy" --timeout=900s
echo "Dagster's code server runs ${sha:0:8}"
