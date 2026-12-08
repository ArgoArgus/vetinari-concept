#!/usr/bin/env bash
# The embed demo's report page shows the made-up tenant Demo Brewing its own
# data without a backend: its token is issued (playgroundctl tenant-token) and
# served as /report-token.js from the ConfigMap embed-demo-report. A real
# report would carry the token in its HTML. Re-issued when the current one is
# missing, revoked or has less than a week left; otherwise left alone.
set -uo pipefail
cd "$(dirname "$0")/../.."
ctl() { uv run --quiet --project platform/tools/playgroundctl playgroundctl "$@"; }
TENANT=playground:demo-brewing
EMBED=embed-demo-tenants

current=$(kubectl -n data get configmap embed-demo-report -o jsonpath='{.data.jti}' 2>/dev/null || true)
if [[ -n $current ]]; then
  line=$(ctl tenant-tokens | grep "^$current " || true)
  until=$(sed -n 's/.* until \([0-9-]*\).*/\1/p' <<<"$line")
  if [[ -n $until && $(date -d "$until" +%s) -gt $(( $(date +%s) + 7 * 86400 )) ]]; then
    echo "report token $current: valid until $until"
    exit 0
  fi
fi
if ! token=$(ctl tenant-token "$TENANT" --embed "$EMBED" --days 30 --note "embed demo report" --quiet 2>&1); then
  echo "no report token yet: $token"
  echo "(materialise the entitlements asset in Dagster, group entitlements, then re-run this resource)"
  exit 0
fi
jti=$(python3 -c 'import base64,json,sys; p=sys.argv[1].split(".")[0]; print(json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))["jti"])' "$token")
kubectl -n data create configmap embed-demo-report \
  --from-literal=jti="$jti" \
  --from-literal=report-token.js="window.PG_REPORT_TOKEN = \"$token\";" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
[[ -n $current ]] && ctl revoke-token "$current" >/dev/null 2>&1
echo "report token $jti: issued for $TENANT (30 days)"
