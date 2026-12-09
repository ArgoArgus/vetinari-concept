#!/usr/bin/env bash
# The bao CLI inside the OpenBao pod, as root: the setup scripts' way in (no
# host DNS or port-forward needed). The root token is the one init.sh kept in
# the Secret openbao-root (DEMO ONLY), read once per call or taken from
# BAO_ROOT_TOKEN.
set -euo pipefail
ns="${PLAYGROUND_NAMESPACE:-vetinari}"
token="${BAO_ROOT_TOKEN:-$(kubectl -n "$ns" get secret openbao-root -o jsonpath='{.data.token}' | base64 -d)}"
exec kubectl -n "$ns" exec -i openbao-0 -- env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN="$token" bao "$@"
