#!/usr/bin/env bash
# Gitea's own secrets, generated once into OpenBao KV at
# playground/services/gitea: SECRET_KEY and INTERNAL_TOKEN (synced to the pod
# by External Secrets) and the local admin's password (used by
# playgroundctl, never by people). A pre-install step: Gitea needs them.
set -euo pipefail

bao() { bao-root "$@"; }

if bao kv get -mount=kv -field=secret_key playground/services/gitea >/dev/null 2>&1; then
  echo "kv/playground/services/gitea: present"
else
  jq -n --arg k "$(openssl rand -hex 32)" --arg t "$(openssl rand -hex 48)" \
        --arg p "$(openssl rand -base64 24 | tr -d '/+=')Aa1" \
        '{secret_key: $k, internal_token: $t, admin_password: $p}' \
    | bao kv put -mount=kv playground/services/gitea - >/dev/null
  echo "kv/playground/services/gitea: created"
fi
