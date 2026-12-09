#!/usr/bin/env bash
# The ConfigMap playground-ca that pods mount: the demo CA (ca.crt) and a
# bundle of it with the system CAs (ca-bundle.crt, for SSL_CERT_FILE and
# REQUESTS_CA_BUNDLE), so pods trust our certificates and public ones alike.
set -euo pipefail
ns="$PLAYGROUND_NAMESPACE"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
printf '%s\n' "$DEMO_CA" > "$work/ca.crt"
cat /etc/ssl/certs/ca-certificates.crt "$work/ca.crt" > "$work/ca-bundle.crt"
kubectl -n "$ns" create configmap playground-ca \
  --from-file=ca.crt="$work/ca.crt" --from-file=ca-bundle.crt="$work/ca-bundle.crt" \
  --dry-run=client -o yaml | kubectl -n "$ns" apply -f - >/dev/null
kubectl -n "$ns" label configmap playground-ca app.kubernetes.io/part-of=vetinari --overwrite >/dev/null
echo "playground-ca: the demo CA and the CA bundle are in place"
