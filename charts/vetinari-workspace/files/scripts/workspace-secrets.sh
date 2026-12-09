#!/usr/bin/env bash
# Workspace secrets that no other system generates: oauth2-proxy's cookie
# secret and CloudBeaver's local admin password. Kept in OpenBao KV and synced
# by External Secrets. A pre-install step: the chart's pods need them.
set -euo pipefail

bao() { bao-root "$@"; }

if bao kv get -mount=kv -field=cookie_secret playground/services/oauth2-proxy >/dev/null 2>&1; then
  echo "kv/playground/services/oauth2-proxy: present"
else
  # 32 random bytes, URL-safe base64 (oauth2-proxy accepts 16, 24 or 32 bytes).
  jq -n --arg s "$(openssl rand -base64 32 | tr -- '+/' '-_')" '{cookie_secret: $s}' \
    | bao kv put -mount=kv playground/services/oauth2-proxy - >/dev/null
  echo "kv/playground/services/oauth2-proxy: created"
fi

# CloudBeaver keeps its admin in its own database (PVC), set once at first
# start; a new value here later is unused but harmless.
if bao kv get -mount=kv -field=admin_password playground/services/cloudbeaver >/dev/null 2>&1; then
  echo "kv/playground/services/cloudbeaver: present"
else
  # CloudBeaver's password policy wants mixed case and a digit.
  jq -n --arg p "$(openssl rand -base64 24 | tr -d '/+=')Aa1" '{admin_password: $p}' \
    | bao kv put -mount=kv playground/services/cloudbeaver - >/dev/null
  echo "kv/playground/services/cloudbeaver: created"
fi
