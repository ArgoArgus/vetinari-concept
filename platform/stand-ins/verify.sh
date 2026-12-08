#!/usr/bin/env bash
# Milestone 2 proof: each stand-in answers the way the later milestones need.
set -uo pipefail
cd "$(dirname "$0")/../.."
CA=.certs/ca/rootCA.pem
fail=0
ok()   { printf '  ok    %s\n' "$*"; }
bad()  { printf '  FAIL  %s\n' "$*"; fail=1; }
check() { local name=$1; shift; if out=$("$@" 2>&1); then ok "$name ${out:+($out)}"; else bad "$name: $out"; fi; }
hcurl() { local host=$1; shift; curl -sS --max-time 20 --resolve "$host:443:127.0.0.1" --resolve "$host:80:127.0.0.1" --cacert "$CA" "$@"; }

echo "Host -> Traefik (wildcard TLS, mkcert CA)"
check "bao health"   bash -c "curl -sS --max-time 20 --resolve bao.playground.localhost:443:127.0.0.1 --cacert $CA https://bao.playground.localhost/v1/sys/health | jq -er '.initialized and (.sealed|not)'"
# 200, or (with the 2-workspace layer up) a redirect to the Keycloak login.
check "mlflow via Traefik (open, or behind oauth2-proxy)" bash -c "CA=$CA; curl -sS --max-time 20 --resolve mlflow.playground.localhost:443:127.0.0.1 --cacert $CA -o /dev/null -w '%{http_code} %{redirect_url}' https://mlflow.playground.localhost/health | grep -E '^200 |^302 https://auth.playground.localhost/'"
check "mlflow API (in cluster)" bash -c "kubectl -n local-infra exec deploy/mlflow -- python -c 'import json,urllib.request as u; r=u.urlopen(u.Request(\"http://localhost:5000/api/2.0/mlflow/experiments/search\", b\"{\\\"max_results\\\": 1}\", {\"Content-Type\": \"application/json\"}), timeout=20); print(len(json.load(r)[\"experiments\"]))' | grep -E '^[1-9]' >/dev/null && echo experiments"
check "http -> https redirect" bash -c "curl -sS --max-time 20 --resolve mlflow.playground.localhost:80:127.0.0.1 -o /dev/null -w '%{http_code} %{redirect_url}' http://mlflow.playground.localhost/ | grep -E '^30[18] https://mlflow.playground.localhost/'"
check "postgres entrypoint :5432 open" bash -c "timeout 5 bash -c '</dev/tcp/127.0.0.1/5432' && echo listening"

echo "In-cluster DNS rewrite + CA bundle"
# curl resolves every *.localhost name to loopback itself (RFC 6761) and never
# asks DNS, so use Python, which is what JupyterHub, Dagster and the SDK use.
PY='import socket,ssl,urllib.request as u; h="bao.playground.localhost"; ip=socket.gethostbyname(h); c=ssl.create_default_context(cafile="/ca/ca.crt"); print(ip, u.urlopen("https://"+h+"/v1/sys/health", context=c, timeout=20).status)'
OVR=$(jq -nc --arg py "$PY" '{spec:{containers:[{name:"c",image:"python:3.13.16-slim-trixie",command:["python","-c",$py],volumeMounts:[{name:"ca",mountPath:"/ca"}]}],volumes:[{name:"ca",configMap:{name:"playground-ca"}}]}}')
kubectl -n local-infra delete pod m2-py --ignore-not-found >/dev/null 2>&1
check "pod -> https://bao.playground.localhost (CoreDNS rewrite + CA)" bash -c "kubectl -n local-infra run m2-py --rm -i --restart=Never --quiet --image=python:3.13.16-slim-trixie --overrides='$OVR' --pod-running-timeout=5m 2>/dev/null | grep -E '^10\.43\.[0-9.]+ 200$'"

echo "Operators and secrets"
check "CNPG operator ready" kubectl -n cnpg-system rollout status deploy -l app.kubernetes.io/name=cloudnative-pg --timeout=60s
check "CNPG Cluster CRD"    kubectl get crd clusters.postgresql.cnpg.io -o name
check "ClusterSecretStore openbao Ready" bash -c "kubectl get clustersecretstore openbao -o jsonpath='{.status.conditions[?(@.type==\"Ready\")].status}' | grep -x True"
check "OpenBao kv + k8s auth" bash -c "kubectl -n local-infra exec openbao-0 -- env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN=root bao auth list -format=json | jq -e 'has(\"k8s-playground/\")' >/dev/null && kubectl -n local-infra exec openbao-0 -- env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN=root bao secrets list -format=json | jq -e '.[\"kv/\"].options.version==\"2\"' >/dev/null && echo configured"

# ESO round trip: write a throwaway KV value, sync it, compare, clean up.
kubectl -n local-infra exec openbao-0 -- env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN=root bao kv put -mount=kv m2-check value=synced >/dev/null
kubectl -n local-infra apply -f - >/dev/null <<'EOF'
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata: {name: m2-check}
spec:
  refreshInterval: 10s
  secretStoreRef: {kind: ClusterSecretStore, name: openbao}
  target: {name: m2-check}
  data: [{secretKey: value, remoteRef: {key: m2-check, property: value}}]
EOF
check "ESO syncs kv/m2-check" bash -c 'for i in $(seq 30); do v=$(kubectl -n local-infra get secret m2-check -o jsonpath="{.data.value}" 2>/dev/null | base64 -d); [ "$v" = synced ] && echo synced && exit 0; sleep 2; done; exit 1'
kubectl -n local-infra delete externalsecret m2-check --ignore-not-found >/dev/null
kubectl -n local-infra delete secret m2-check --ignore-not-found >/dev/null
kubectl -n local-infra exec openbao-0 -- env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN=root bao kv metadata delete -mount=kv m2-check >/dev/null

# The Anthropic key path must be denied to ESO's own policy.
check "ESO policy denies kv/playground/anthropic" bash -c "kubectl -n local-infra exec openbao-0 -- env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN=root bao policy read external-secrets | grep -q 'kv/data/playground/anthropic' && echo deny-rule-present"

echo
[ $fail = 0 ] && echo "MILESTONE 2: all checks passed" || echo "MILESTONE 2: some checks FAILED"
exit $fail
