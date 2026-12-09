#!/usr/bin/env bash
# OpenBao's base configuration: the KV store, the policies (/files) and
# Kubernetes auth for External Secrets and the LLM gateway. Idempotent; runs
# after every install and upgrade, which keeps it in step with the chart.
set -euo pipefail
ns="$PLAYGROUND_NAMESPACE"

has_mount() { bao-root secrets list -format=json | jq -e --arg p "$1/" 'has($p)' >/dev/null; }
has_auth()  { bao-root auth list -format=json    | jq -e --arg p "$1/" 'has($p)' >/dev/null; }

kubectl -n "$ns" wait --for=condition=Ready pod/openbao-0 --timeout=300s >/dev/null

# --- KV v2 -----------------------------------------------------------------
has_mount kv || bao-root secrets enable -path=kv -version=2 kv

# --- Policies --------------------------------------------------------------
for f in /files/policies__*.hcl; do
  name=$(basename "$f" .hcl)
  bao-root policy write "${name#policies__}" - < "$f" >/dev/null
done

# --- Kubernetes auth (k8s-playground) --------------------------------------
# OpenBao runs in the cluster, so it uses its own service account for
# TokenReview (the chart's auth-delegator binding).
has_auth k8s-playground || bao-root auth enable -path=k8s-playground kubernetes
bao-root write auth/k8s-playground/config kubernetes_host=https://kubernetes.default.svc >/dev/null

bao-root write auth/k8s-playground/role/external-secrets \
  bound_service_account_names=external-secrets \
  bound_service_account_namespaces="$ns" \
  token_policies=external-secrets token_ttl=1h >/dev/null

# The MLflow gateway's service account: the only identity that can read the
# Anthropic key (policy mlflow-gateway).
bao-root write auth/k8s-playground/role/mlflow-gateway \
  bound_service_account_names=mlflow-gateway \
  bound_service_account_namespaces="$ns" \
  token_policies=mlflow-gateway token_ttl=1h >/dev/null

echo "OpenBao configured."
