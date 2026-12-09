#!/usr/bin/env bash
# The gateway's endpoints, through MLflow's store API inside the gateway pod
# (gateway-configure.py). In claude mode the key is read there, from the
# mounted Secret: it never passes through this job.
set -euo pipefail
mode="${1:?stub or claude}"
if [[ $mode == claude ]]; then
  # The Secret comes from OpenBao (task llm-key put it there); wait for it.
  for i in $(seq 60); do
    kubectl -n vetinari get secret anthropic >/dev/null 2>&1 && break
    [[ $i == 60 ]] && { echo "no Secret anthropic: is the key in OpenBao (task llm-key)?" >&2; exit 1; }
    sleep 5
  done
fi
kubectl -n vetinari rollout status deploy/mlflow-gateway --timeout=1200s >/dev/null
kubectl -n vetinari exec -i deploy/mlflow-gateway -- python - "$mode" < /files/gateway-configure.py
