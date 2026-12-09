#!/usr/bin/env bash
# Runs bootstrap.sql against the sandbox primary as the postgres superuser
# (local socket inside the pod, so no superuser password is needed or stored).
set -euo pipefail

# Wait for CNPG to create and promote the primary (first start pulls the image).
for i in $(seq 180); do
  pod=$(kubectl -n vetinari get pods -l cnpg.io/cluster=sandbox,cnpg.io/instanceRole=primary \
        -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)
  [[ -n "$pod" ]] && kubectl -n vetinari wait --for=condition=Ready "pod/$pod" --timeout=10s >/dev/null 2>&1 && break
  [[ $i == 180 ]] && { echo "sandbox primary not ready" >&2; exit 1; }
  sleep 10
done

kubectl -n vetinari exec -i "$pod" -c postgres -- psql -U postgres -d sandbox -qX < /files/sandbox-bootstrap.sql
echo "sandbox: bootstrapped on $pod ($(kubectl -n vetinari exec "$pod" -c postgres -- \
  psql -U postgres -d sandbox -AtXc "SELECT 'pgvector ' || extversion FROM pg_extension WHERE extname='vector'"))"
