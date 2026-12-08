#!/usr/bin/env bash
# Loads the mkcert material from .certs/ into the cluster (idempotent):
#   - kube-system/wildcard-tls: Traefik's default certificate
#   - playground-ca ConfigMap (CA certificate only) in every namespace whose
#     pods call HTTPS, mounted as SSL_CERT_FILE / REQUESTS_CA_BUNDLE
set -euo pipefail

root="$(cd "$(dirname "$0")/../../.." && pwd)"
certs="$root/.certs"
ca="${CAROOT:-$certs/ca}/rootCA.pem"

for f in "$certs/tls.crt" "$certs/tls.key" "$ca"; do
  [[ -f "$f" ]] || { echo "missing $f: run 'task certs' first" >&2; exit 1; }
done

kubectl apply -f "$root/platform/stand-ins/namespaces.yaml"

kubectl -n kube-system create secret tls wildcard-tls \
  --cert="$certs/tls.crt" --key="$certs/tls.key" \
  --dry-run=client -o yaml | kubectl apply -f -

# The CA bundle pods use: the system CAs plus the demo CA, so pods can still
# reach public HTTPS endpoints (api.anthropic.com from the gateway).
bundle="$(mktemp)"
trap 'rm -f "$bundle"' EXIT
docker run --rm python:3.13.16-slim-trixie cat /etc/ssl/certs/ca-certificates.crt > "$bundle" 2>/dev/null \
  || : > "$bundle"
cat "$ca" >> "$bundle"

for ns in local-infra data; do
  kubectl -n "$ns" create configmap playground-ca \
    --from-file=ca.crt="$ca" --from-file=ca-bundle.crt="$bundle" \
    --dry-run=client -o yaml | kubectl apply -f -
done
