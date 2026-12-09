#!/usr/bin/env bash
# The playground's CoreDNS key (coredns-custom.yaml) for $PLAYGROUND_DOMAIN:
# inside the cluster, *.<domain> resolves to our Traefik. Applied server-side
# with field manager vetinari, so the ConfigMap's other keys stay untouched;
# platform/tools/dev/clean.sh removes it. Not part of a chart: it lives in
# kube-system, outside the playground's namespace.
set -euo pipefail
domain="${PLAYGROUND_DOMAIN:-playground.localhost}"
ns="${PLAYGROUND_NAMESPACE:-vetinari}"
python3 - "$domain" "$ns" "$(dirname "$0")/coredns-custom.yaml" <<'PY' | kubectl apply --server-side --field-manager=vetinari -f -
import re, sys
domain, ns, path = sys.argv[1:]
text = open(path).read()
text = text.replace("__DOMAIN_REGEX__", re.escape(domain)).replace("__DOMAIN__", domain)
print(text.replace("traefik.vetinari.svc", f"traefik.{ns}.svc"))
PY
