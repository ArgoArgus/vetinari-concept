#!/usr/bin/env bash
# The ops image (vetinari-ops: playgroundctl and the charts' setup scripts), one build per content.
#
#   deploy/ops-image.sh tag            the tag for what is on disk now: c-<hash of the image's files>
#   deploy/ops-image.sh build REPO     build and push REPO/vetinari-ops:<tag>, unless REPO already has it
#
# The Tiltfile computes the tag as it loads and gives every chart that exact reference; the resource
# ops-image builds it. (As a docker_build, each chart built its own copy at its own time behind one image
# map, and a chart could deploy an older one: the demo's setup hooks once ran 18-hour-old code.)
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
  *) echo "usage: deploy/ops-image.sh tag | build REPO" >&2; exit 2 ;;
esac
