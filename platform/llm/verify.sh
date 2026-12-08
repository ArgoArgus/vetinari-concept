#!/usr/bin/env bash
# Milestone 4 proof: the LLM gateway (MLflow's gateway in `mlflow server`). Runs in whichever mode Tilt is in; when
# ANTHROPIC_API_KEY is in this script's environment it also proves the key's
# value appears nowhere it shouldn't (the value is compared, never printed).
set -uo pipefail
cd "$(dirname "$0")/../.."
fail=0
ok()  { printf '  ok    %s\n' "$*"; }
bad() { printf '  FAIL  %s\n' "$*"; fail=1; }
expect() { if [[ "$3" == "$2" ]]; then ok "$1 ($3)"; else bad "$1: expected $2, got ${3:-<empty>}"; fi; }

mode=$(kubectl -n local-infra get deploy mlflow-gateway -o jsonpath='{.spec.template.metadata.annotations.playground/llm-mode}')
echo "Gateway mode: $mode"

# A debug pod in `data`, where notebooks and pipelines run.
PY=$(cat <<'EOF'
import json, socket, time, urllib.request as u, urllib.error as e
# A new pod: wait for DNS, then a little longer for its NetworkPolicies.
for _ in range(30):
    try:
        socket.getaddrinfo("mlflow-gateway.local-infra.svc", 5000); break
    except OSError:
        time.sleep(1)
time.sleep(5)
G = "http://mlflow-gateway.local-infra.svc:5000/gateway"
def post(route, endpoint, body):
    body = {"model": endpoint, **body}
    req = u.Request(f"{G}/{route}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        r = u.urlopen(req, timeout=120); return r.status, json.load(r)
    except e.HTTPError as err:
        return err.code, {}
out = {}
s, chat = post("mlflow", "chat-default", {"messages": [
    {"role": "system", "content": "Classify the support ticket into one label: billing, delivery, account, feature_request, product_issue or other. Answer with the label only."},
    {"role": "user", "content": "I was charged twice on my last invoice, please refund one payment."}],
    "max_tokens": 64})
out["chat_status"] = s
out["chat_model"] = chat.get("model")
out["chat_text"] = ((chat.get("choices") or [{}])[0].get("message") or {}).get("content", "")
out["chat_usage"] = chat.get("usage")
# marimo's path: the Anthropic passthrough (ANTHROPIC_BASE_URL in notebooks) with a nested tool schema
# ($defs/$ref, as pydantic-ai sends it), which the gateway's own chat route would flatten.
cells = {"type": "object", "required": ["cells"], "properties": {"cells": {"type": "array", "minItems": 1,
         "items": {"$ref": "#/$defs/Cell"}}}, "$defs": {"Cell": {"type": "object", "required": ["language", "code"],
         "properties": {"language": {"type": "string", "enum": ["python", "markdown", "sql"]}, "code": {"type": "string"}}}}}
req = u.Request(f"{G}/anthropic/v1/messages", json.dumps({"model": "claude-haiku-5-5", "max_tokens": 256,
    "tools": [{"name": "final_result", "input_schema": cells}], "tool_choice": {"type": "tool", "name": "final_result"},
    "messages": [{"role": "user", "content": "Two marimo cells: a markdown title, and print(1)."}]}).encode(),
    {"Content-Type": "application/json", "anthropic-version": "2023-06-01", "x-api-key": "unused-the-gateway-holds-the-key"})
try:
    r = u.urlopen(req, timeout=120); s, tool = r.status, json.load(r)
except e.HTTPError as err:
    s, tool = err.code, {}
out["marimo_status"] = s
try:
    got = next(b["input"]["cells"] for b in tool.get("content", []) if b.get("type") == "tool_use")
    out["marimo_cells"] = "objects" if got and all(isinstance(c, dict) and "code" in c for c in got) else "not objects"
except Exception:
    out["marimo_cells"] = "none"
try:
    u.urlopen("https://api.anthropic.com", timeout=5); out["internet"] = "reachable"
except Exception:
    out["internet"] = "blocked"
print(json.dumps(out))
EOF
)
OVR=$(jq -nc --arg py "$PY" '{spec:{containers:[{name:"c",image:"python:3.13.16-slim-trixie",command:["python","-c",$py]}]}}')
kubectl -n data delete pod m4-debug --ignore-not-found >/dev/null 2>&1
res=$(kubectl -n data run m4-debug --rm -i --restart=Never --quiet --image=python:3.13.16-slim-trixie \
      --overrides="$OVR" --pod-running-timeout=5m 2>/dev/null | tail -1)

echo "Endpoints (from a debug pod in data)"
expect "chat-default answers"   200 "$(jq -r .chat_status <<<"$res")"
printf '        model=%s answer=%q usage=%s\n' "$(jq -r .chat_model <<<"$res")" "$(jq -r .chat_text <<<"$res")" "$(jq -c .chat_usage <<<"$res")"
if [[ $mode == claude ]]; then
  expect "chat came from Claude" true "$(jq -r '.chat_model|startswith("claude-haiku-5-5")' <<<"$res")"
  expect "claude-haiku-5-5 answers (Anthropic passthrough, marimo's path)" 200 "$(jq -r .marimo_status <<<"$res")"
  expect "a nested tool schema reaches the model intact" objects "$(jq -r .marimo_cells <<<"$res")"
else
  expect "chat came from the stub" stub-chat "$(jq -r .chat_model <<<"$res")"
  expect "stub label is plausible" billing "$(jq -r .chat_text <<<"$res")"
fi
expect "endpoints are chat-default, chat-marimo and claude-haiku-5-5" "chat-default,chat-marimo,claude-haiku-5-5" "$(kubectl -n local-infra exec deploy/mlflow-gateway -- python -c \
  'import json, urllib.request as u; print(",".join(sorted(m["id"] for m in json.load(u.urlopen("http://localhost:5000/gateway/mlflow/v1/models"))["data"])))' 2>/dev/null)"

echo "Who can read the key"
bao() { kubectl -n local-infra exec -i openbao-0 -- env BAO_ADDR=http://127.0.0.1:8200 BAO_TOKEN=root bao "$@"; }
expect "ESO's cluster policy denies kv/playground/anthropic" deny \
  "$(bao policy read external-secrets | grep -A2 'kv/data/playground/anthropic' | grep -q deny && echo deny)"
# Only the mlflow-gateway role carries the mlflow-gateway policy.
expect "k8s roles with policy mlflow-gateway" mlflow-gateway "$(for r in $(bao list -format=json auth/k8s-playground/role | jq -r '.[]'); do
  bao read -format=json auth/k8s-playground/role/$r | jq -e '.data.token_policies|index("mlflow-gateway")' >/dev/null && echo $r; done | paste -sd,)"
expect "no pod spec mentions ANTHROPIC_API_KEY" 0 "$(kubectl get pods -A -o json | grep -c ANTHROPIC_API_KEY)"
expect "only the gateway mounts the anthropic Secret" "local-infra/mlflow-gateway" \
  "$(kubectl get pods -A -o json | jq -r '.items[] | select([.spec.volumes[]?.secret.secretName]|index("anthropic")) | "\(.metadata.namespace)/\(.metadata.labels["app.kubernetes.io/name"])"' | sort -u | paste -sd,)"

if [[ -n "${ANTHROPIC_API_KEY:-}" ]]; then
  echo "The key's value (compared, never printed)"
  leaks() { grep -cF -- "$ANTHROPIC_API_KEY" || true; }
  expect "not in any pod spec"        0 "$(kubectl get pods -A -o yaml | leaks)"
  expect "not in any ConfigMap"       0 "$(kubectl get configmaps -A -o yaml | leaks)"
  expect "not in gateway/ESO/OpenBao logs" 0 "$( (kubectl -n local-infra logs deploy/mlflow-gateway --tail=-1; \
    kubectl -n external-secrets logs deploy/external-secrets --tail=-1; kubectl -n local-infra logs openbao-0 --tail=-1) 2>/dev/null | leaks)"
  expect "not in the Tilt log"         0 "$(tilt logs 2>/dev/null | leaks)"
  expect "not in the repository"       0 "$(git grep -cF -- "$ANTHROPIC_API_KEY" | wc -l)"
fi

echo "Network"
expect "gateway can reach api.anthropic.com:443" open "$(kubectl -n local-infra exec deploy/mlflow-gateway -- python -c \
  'import socket; socket.create_connection(("api.anthropic.com", 443), 10); print("open")' 2>/dev/null)"
expect "gateway can't reach other ports (1.1.1.1:80)" blocked "$(kubectl -n local-infra exec deploy/mlflow-gateway -- python -c \
  'import socket
try: socket.create_connection(("1.1.1.1", 80), 5); print("open")
except Exception: print("blocked")' 2>/dev/null)"
expect "the stub can't reach the internet" blocked "$(kubectl -n local-infra exec deploy/llm-stub -- python -c \
  'import socket
try: socket.create_connection(("1.1.1.1", 443), 5); print("open")
except Exception: print("blocked")' 2>/dev/null)"

echo
[[ $fail == 0 ]] && echo "MILESTONE 4 ($mode mode): all checks passed" || echo "MILESTONE 4 ($mode mode): some checks FAILED"
exit $fail
