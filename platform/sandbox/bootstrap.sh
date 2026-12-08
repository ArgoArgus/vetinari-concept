#!/usr/bin/env bash
# Runs bootstrap.sql against the sandbox primary as the postgres superuser
# (local socket inside the pod, so no superuser password is needed or stored).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

# Wait for CNPG to create and promote the primary (first start pulls the image).
for i in $(seq 120); do
  pod=$(kubectl -n data get pods -l cnpg.io/cluster=sandbox,cnpg.io/instanceRole=primary \
        -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)
  [[ -n "$pod" ]] && kubectl -n data wait --for=condition=Ready "pod/$pod" --timeout=10s >/dev/null 2>&1 && break
  [[ $i == 120 ]] && { echo "sandbox primary not ready" >&2; exit 1; }
  sleep 10
done

kubectl -n data exec -i "$pod" -c postgres -- psql -U postgres -d sandbox -qX < "$here/bootstrap.sql"
echo "sandbox: bootstrapped on $pod ($(kubectl -n data exec "$pod" -c postgres -- \
  psql -U postgres -d sandbox -AtXc "SELECT 'pgvector ' || extversion FROM pg_extension WHERE extname='vector'"))"
