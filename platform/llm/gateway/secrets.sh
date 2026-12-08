#!/usr/bin/env bash
# The passphrase MLflow's gateway encrypts its stored provider key with
# (MLFLOW_CRYPTO_KEK_PASSPHRASE). Created once, kept as long as the gateway's
# database (PVC mlflow-gateway); never committed, never on a command line.
set -euo pipefail

if kubectl -n local-infra get secret mlflow-gateway-kek >/dev/null 2>&1; then
  echo "mlflow-gateway-kek: present"
else
  openssl rand -hex 32 | tr -d '\n' \
    | kubectl -n local-infra create secret generic mlflow-gateway-kek --from-file=passphrase=/dev/stdin >/dev/null
  echo "mlflow-gateway-kek: created"
fi
