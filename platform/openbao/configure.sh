#!/usr/bin/env bash
# Applies the OpenBao configuration to the dev server. Dev mode keeps nothing
# across restarts, so Tilt runs this on every start; every step is idempotent.
# `bao` runs inside the OpenBao pod, so this needs no host DNS or port-forward.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
ns=local-infra
pod=openbao-0

bao() {
  kubectl -n "$ns" exec -i "$pod" -- \
    env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN=root bao "$@"
}

has_mount() { bao secrets list -format=json | jq -e --arg p "$1/" 'has($p)' >/dev/null; }
has_auth()  { bao auth list -format=json    | jq -e --arg p "$1/" 'has($p)' >/dev/null; }

kubectl -n "$ns" wait --for=condition=Ready "pod/$pod" --timeout=180s >/dev/null

# --- KV v2 -----------------------------------------------------------------
has_mount kv || bao secrets enable -path=kv -version=2 kv

# --- Policies --------------------------------------------------------------
for f in "$here"/policies/*.hcl; do
  bao policy write "$(basename "$f" .hcl)" - < "$f" >/dev/null
done

# --- Kubernetes auth (k8s-playground) --------------------------------------
# OpenBao runs in-cluster, so it uses its own service account for TokenReview.
has_auth k8s-playground || bao auth enable -path=k8s-playground kubernetes
bao write auth/k8s-playground/config kubernetes_host=https://kubernetes.default.svc >/dev/null

bao write auth/k8s-playground/role/external-secrets \
  bound_service_account_names=external-secrets \
  bound_service_account_namespaces=external-secrets \
  token_policies=external-secrets token_ttl=1h >/dev/null

# The MLflow gateway's service account: the only identity that can read the
# Anthropic key (policy mlflow-gateway).
bao write auth/k8s-playground/role/mlflow-gateway \
  bound_service_account_names=mlflow-gateway \
  bound_service_account_namespaces=local-infra \
  token_policies=mlflow-gateway token_ttl=1h >/dev/null

echo "OpenBao configured."
