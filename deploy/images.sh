#!/usr/bin/env bash
# Build the playground's images and push them to $VETINARI_DEV_REGISTRY, all
# tagged $VETINARI_TAG (default: the commit, plus -dirty-<time> when the
# working tree has changes). The tag is kept in .build/vetinari-tag for
# deploy.sh. The pipelines image isn't here: CI builds it in the cluster.
set -euo pipefail
cd "$(dirname "$0")/.."
reg="${VETINARI_DEV_REGISTRY:?set it in .envrc.local}"
tag="${VETINARI_TAG:-}"
if [[ -z $tag ]]; then
  tag=$(git rev-parse --short=12 HEAD)
  [[ -z $(git status --porcelain) ]] || tag="$tag-dirty-$(date +%Y%m%d%H%M%S)"
fi

build() {  # <name> <dockerfile> <context> [docker build args...]
  local name=$1 file=$2 context=$3; shift 3
  echo "== $name"
  docker build -t "$name" -t "$reg/$name:$tag" -f "$file" "$@" "$context"
  docker push "$reg/$name:$tag"
}
build vetinari-ops platform/ops/Dockerfile .
build playground-mlflow platform/mlflow/Dockerfile platform/mlflow
build playground-notebook sdk/images/notebook/Dockerfile sdk
build playground-pipeline-base sdk/images/pipeline-base/Dockerfile sdk
build playground-widgets platform/widgets-server/Dockerfile platform/widgets-server   # FROM playground-notebook (just built)

mkdir -p .build
echo "$tag" > .build/vetinari-tag
echo "images pushed to $reg, tag $tag"
