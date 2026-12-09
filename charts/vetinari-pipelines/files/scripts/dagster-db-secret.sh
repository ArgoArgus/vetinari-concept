#!/usr/bin/env bash
# Dagster's Postgres password is the `dagster` role's static credential in
# OpenBao (db-sandbox/static-creds/dagster). Copy it into the Secret the chart
# reads, through stdin only; restart Dagster if it changed (OpenBao rotates
# static credentials on their schedule). A pre-install step: Dagster needs it.
set -euo pipefail

bao() { bao-root "$@"; }

new_hash=$(bao read -field=password db-sandbox/static-creds/dagster | sha256sum | cut -c1-16)
old_hash=$(kubectl -n vetinari get secret dagster-postgresql-secret -o jsonpath='{.metadata.annotations.playground/hash}' 2>/dev/null || true)

if [[ "$new_hash" == "$old_hash" ]]; then
  echo "dagster-postgresql-secret: up to date"
  exit 0
fi

bao read -field=password db-sandbox/static-creds/dagster \
  | kubectl -n vetinari create secret generic dagster-postgresql-secret \
      --from-file=postgresql-password=/dev/stdin --dry-run=client -o json \
  | jq --arg h "$new_hash" '.metadata.annotations["playground/hash"] = $h' \
  | kubectl apply -f - >/dev/null
echo "dagster-postgresql-secret: updated"

for d in $(kubectl -n vetinari get deploy -l app.kubernetes.io/instance=vetinari-pipelines -o name 2>/dev/null); do
  kubectl -n vetinari rollout restart "$d" >/dev/null && echo "restarted $d"
done
