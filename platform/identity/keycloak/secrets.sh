#!/usr/bin/env bash
# Keycloak's bootstrap admin password: generated once, kept in a Secret because
# Keycloak's own database (and so the admin account) survives restarts.
set -euo pipefail
kubectl -n data get secret keycloak-admin >/dev/null 2>&1 || {
  kubectl -n data create secret generic keycloak-admin \
    --from-literal=password="$(openssl rand -hex 16)" >/dev/null
  echo "created keycloak-admin"
}
kubectl create configmap keycloak-realm -n data \
  --from-file=playground.json="$(dirname "$0")/realm-playground.json" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
echo "keycloak secrets and realm ConfigMap ready"
