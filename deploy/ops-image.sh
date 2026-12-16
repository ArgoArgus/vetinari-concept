#!/usr/bin/env bash
# The ops image (vetinari-ops: playgroundctl and the charts' setup scripts), one build per content.
#
#   deploy/ops-image.sh tag            the tag for what is on disk now: c-<hash of the image's files>
#   deploy/ops-image.sh build REPO     build and push REPO/vetinari-ops:<tag>, unless REPO already has it
#   deploy/ops-image.sh check NS RELEASE...   fail (naming them) if a release isn't on $OPS_IMAGE
#
# The Tiltfile computes the tag and builds it as it loads, and gives every chart that exact reference. (As
# a docker_build, each chart built its own copy at its own time behind one image map, and a chart could
# deploy an older one: the demo's setup hooks once ran 18-hour-old code.)
set -euo pipefail
cd "$(dirname "$0")/.."

# The build context's files (platform/ops/Dockerfile.dockerignore lets in these, less caches).
PATHS=(platform/ops/Dockerfile platform/ops/Dockerfile.dockerignore platform/ops/bin
       platform/ops/playgroundctl/pyproject.toml platform/ops/playgroundctl/src projects demo/projects demo/dashboards)

tag() {
  local h
  h=$(find "${PATHS[@]}" -type f -not -path '*/__pycache__/*' -not -name '*.pyc' -not -path '*/.venv/*' \
        -not -path '*/.pytest_cache/*' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16)
  echo "c-$h"
}

case "${1:-}" in
  tag) tag ;;
  build)
    repo="${2:?usage: deploy/ops-image.sh build REPO}"
    ref="$repo/vetinari-ops:$(tag)"
    if docker manifest inspect --insecure "$ref" >/dev/null 2>&1; then
      echo "$ref: already in the registry"
    else
      docker build -f platform/ops/Dockerfile -t "$ref" .
      docker push "$ref"
      echo "$ref: built and pushed"
    fi ;;
  check)
    ns="${2:?usage: deploy/ops-image.sh check NAMESPACE RELEASE...}"; shift 2
    behind=()
    for r in "$@"; do
      have=$(helm -n "$ns" get values "$r" -a -o json 2>/dev/null | jq -r '.global.images.ops // ""')
      [ "$have" = "$OPS_IMAGE" ] || behind+=("$r (${have##*:})")
    done
    if [ ${#behind[@]} -gt 0 ]; then
      echo "not on ${OPS_IMAGE##*:}: ${behind[*]}" >&2
      echo "(Tilt skipped their deploy: trigger them; a trigger here is a plain helm upgrade)" >&2
      exit 1
    fi
    echo "every chart is on ${OPS_IMAGE##*:}" ;;
  *) echo "usage: deploy/ops-image.sh tag | build REPO | check NAMESPACE RELEASE..." >&2; exit 2 ;;
esac
