#!/usr/bin/env bash
# Milestone 3 proof: identity and storage, as jaco (admin) against second.
# Uses explicit addresses (curl --resolve, libpq hostaddr) so it works on hosts
# that don't resolve *.playground.localhost (WSL without `task hosts INSTALL=1`).
set -uo pipefail
cd "$(dirname "$0")/../.."
CA=.certs/ca/rootCA.pem
fail=0
ok()  { printf '  ok    %s\n' "$*"; }
bad() { printf '  FAIL  %s\n' "$*"; fail=1; }
expect() {  # expect <name> <expected> <actual>
  if [[ "$3" == "$2" ]]; then ok "$1 ($3)"; else bad "$1: expected $2, got ${3:-<empty>}"; fi
}
c() {  # curl with every playground name pinned to 127.0.0.1
  curl -sS --max-time 30 --cacert "$CA" \
    --resolve auth.playground.localhost:443:127.0.0.1 \
    --resolve bao.playground.localhost:443:127.0.0.1 \
    --resolve s3.playground.localhost:443:127.0.0.1 "$@"
}
ISSUER=https://auth.playground.localhost/realms/playground

echo "Keycloak"
expect "issuer seen from the host" "$ISSUER" "$(c "$ISSUER/.well-known/openid-configuration" | jq -r .issuer)"
PY='import json,ssl,urllib.request as u; c=ssl.create_default_context(cafile="/ca/ca.crt"); print(json.load(u.urlopen("'"$ISSUER"'/.well-known/openid-configuration", context=c, timeout=20))["issuer"])'
OVR=$(jq -nc --arg py "$PY" '{spec:{containers:[{name:"c",image:"python:3.13.16-slim-trixie",command:["python","-c",$py],volumeMounts:[{name:"ca",mountPath:"/ca"}]}],volumes:[{name:"ca",configMap:{name:"playground-ca"}}]}}')
kubectl -n data delete pod m3-py --ignore-not-found >/dev/null 2>&1
expect "issuer seen from a pod" "$ISSUER" "$(kubectl -n data run m3-py --rm -i --restart=Never --quiet --image=python:3.13.16-slim-trixie --overrides="$OVR" --pod-running-timeout=5m 2>/dev/null | tr -d '\r')"

token() {  # demo-check direct grant; DEMO-ONLY password
  c -d grant_type=password -d client_id=demo-check -d username="$1" -d password=demo \
    -d scope=openid "$ISSUER/protocol/openid-connect/token" | jq -r .access_token
}
claims() {  # decode a JWT payload (base64url, unpadded)
  local p; p=$(cut -d. -f2 <<<"$1" | tr '_-' '/+')
  while (( ${#p} % 4 )); do p+="="; done
  base64 -d <<<"$p"
}
JACO_KC=$(token jaco)
expect "jaco token has aud jupyterhub" true "$(claims "$JACO_KC" | jq -c '[.aud]|flatten|index("jupyterhub")!=null')"
expect "jaco groups" "playground-admins,playground-users" "$(claims "$JACO_KC" | jq -r '.groups|sort|join(",")')"
expect "second groups" "playground-users" "$(claims "$(token second)" | jq -r '.groups|sort|join(",")')"

echo "OpenBao (jwt-playground login with jaco's Keycloak token)"
JACO_BAO=$(c -X POST -d "$(jq -nc --arg j "$JACO_KC" '{role:"notebook",jwt:$j}')" \
  https://bao.playground.localhost/v1/auth/jwt-playground/login | jq -r .auth.client_token)
[[ -n "$JACO_BAO" && "$JACO_BAO" != null ]] && ok "login" || bad "jwt login failed"
code() { c -o /dev/null -w '%{http_code}' -H "X-Vault-Token: $JACO_BAO" "https://bao.playground.localhost/v1/$1"; }
expect "read own sandbox password"   200 "$(code db-sandbox/static-creds/jaco)"
expect "read second's sandbox password" 403 "$(code db-sandbox/static-creds/second)"
expect "read own S3 keys"            200 "$(code kv/data/playground/s3/jaco)"
expect "read second's S3 keys"       403 "$(code kv/data/playground/s3/second)"
expect "read the Anthropic key"      403 "$(code kv/data/playground/anthropic)"
expect "read pipelines' S3 keys"     403 "$(code kv/data/playground/services/s3/pipelines)"

echo "Sandbox via Traefik (sandbox.playground.localhost:5432, verify-full)"
export PGPASSWORD=$(c -H "X-Vault-Token: $JACO_BAO" https://bao.playground.localhost/v1/db-sandbox/static-creds/jaco | jq -r .data.password)
CONN="host=sandbox.playground.localhost hostaddr=127.0.0.1 port=5432 dbname=sandbox user=jaco sslmode=verify-full sslrootcert=$CA"
q() { psql "$CONN" -qAtX -v ON_ERROR_STOP=1 -c "$1" 2>&1; }
# Traefik terminates TLS, so check the client's side of the connection.
expect "connect as jaco, TLS + ALPN postgresql" "jaco|true|postgresql" "$(psql "$CONN" -X -c '\conninfo' 2>&1 | awk -F'|' '{gsub(/^ +| +$/,"",$1); gsub(/^ +| +$/,"",$2)} $1=="Client User"{u=$2} $1=="SSL Connection"{t=$2} $1=="ALPN"{a=$2} END{print u"|"t"|"a}')"
expect "create/read/drop in schema jaco" 1 "$(psql "$CONN" -qAtX -v ON_ERROR_STOP=1 2>&1 <<'SQL'
CREATE TABLE jaco.m3_check (n int); INSERT INTO jaco.m3_check VALUES (1);
SELECT count(*) FROM jaco.m3_check; DROP TABLE jaco.m3_check;
SQL
)"
expect "SET ROLE team_writer, create in team" team_writer "$(psql "$CONN" -qAtX -v ON_ERROR_STOP=1 2>&1 <<'SQL'
SET ROLE team_writer; CREATE TABLE team.m3_check (n int);
SELECT tableowner FROM pg_tables WHERE schemaname='team' AND tablename='m3_check'; DROP TABLE team.m3_check;
SQL
)"
out=$(q 'CREATE TABLE curated.m3_check (n int)')
expect "write to curated is denied" denied "$(grep -q 'permission denied for schema curated' <<<"$out" && echo denied)"
expect "pgvector available" t "$(q "SELECT '[1,2,3]'::vector <-> '[1,2,4]'::vector = 1")"
unset PGPASSWORD

echo "SeaweedFS via Traefik (s3.playground.localhost, jaco's keys)"
KEYS=$(c -H "X-Vault-Token: $JACO_BAO" https://bao.playground.localhost/v1/kv/data/playground/s3/jaco | jq -r '.data.data | "\(.access_key_id):\(.secret_access_key)"')
s3() { c --aws-sigv4 "aws:amz:us-east-1:s3" --user "$KEYS" "$@"; }
s3code() { s3 -o /dev/null -w '%{http_code}' "$@"; }
expect "list user-jaco"           200 "$(s3code https://s3.playground.localhost/user-jaco/)"
expect "put s3://user-jaco/m3.txt" 200 "$(echo hello | s3code -T - https://s3.playground.localhost/user-jaco/m3.txt)"
expect "get s3://user-jaco/m3.txt" hello "$(s3 https://s3.playground.localhost/user-jaco/m3.txt)"
s3code -X DELETE https://s3.playground.localhost/user-jaco/m3.txt >/dev/null
expect "list user-second is denied" 403 "$(s3code https://s3.playground.localhost/user-second/)"
expect "put to curated is denied"   403 "$(echo x | s3code -T - https://s3.playground.localhost/curated/m3.txt)"
expect "list team"                  200 "$(s3code https://s3.playground.localhost/team/)"
expect "anonymous list is denied"   403 "$(c -o /dev/null -w '%{http_code}' https://s3.playground.localhost/user-jaco/)"

echo "playgroundctl"
st=$(uv run --quiet --project platform/tools/playgroundctl playgroundctl status 2>&1)
for u in jaco second; do expect "status $u" complete "$(awk -v u="$u:" '$1==u {print $2}' <<<"$st")"; done

echo
[[ $fail == 0 ]] && echo "MILESTONE 3: all checks passed" || echo "MILESTONE 3: some checks FAILED"
exit $fail
