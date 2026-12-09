#!/usr/bin/env bash
# Initialise OpenBao on its first start (one recovery key; the static seal
# unseals it on every start) and keep the root token and recovery key in the
# Secret openbao-root (DEMO ONLY: production has no standing root token).
set -euo pipefail
ns="$PLAYGROUND_NAMESPACE"
status() { kubectl -n "$ns" exec openbao-0 -c openbao -- env BAO_ADDR=http://127.0.0.1:8200 bao status -format=json 2>/dev/null; }

out=""
for _ in $(seq 1 120); do
  out=$(status) || true          # exit code 2 (sealed) still prints the status
  [[ -n $out ]] && break
  sleep 5
done
[[ -n $out ]] || { echo "OpenBao doesn't answer" >&2; exit 1; }

if [[ $(jq -r .initialized <<<"$out") == true ]]; then
  kubectl -n "$ns" get secret openbao-root >/dev/null 2>&1 \
    || { echo "OpenBao is initialised, but the Secret openbao-root is gone: its root token is lost" >&2; exit 1; }
  echo "OpenBao is initialised"
else
  init=$(kubectl -n "$ns" exec openbao-0 -c openbao -- env BAO_ADDR=http://127.0.0.1:8200 \
           bao operator init -recovery-shares=1 -recovery-threshold=1 -format=json)
  kubectl -n "$ns" create secret generic openbao-root \
    --from-literal=token="$(jq -r .root_token <<<"$init")" \
    --from-literal=recovery_key="$(jq -r '.recovery_keys_b64[0]' <<<"$init")" >/dev/null
  kubectl -n "$ns" label secret openbao-root app.kubernetes.io/part-of=vetinari >/dev/null
  echo "OpenBao initialised; its root token is in the Secret openbao-root"
fi

for _ in $(seq 1 60); do
  [[ $(status | jq -r .sealed) == false ]] && { echo "OpenBao is unsealed"; exit 0; }
  sleep 2
done
echo "OpenBao is still sealed (is the Secret openbao-unseal the key its data was sealed with?)" >&2
exit 1
