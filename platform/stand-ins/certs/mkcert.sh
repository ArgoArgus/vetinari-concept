#!/usr/bin/env bash
# Creates the demo CA and a wildcard certificate for *.playground.localhost,
# and trusts the CA on the host. Idempotent; nothing here is committed
# (.certs/ is gitignored). Production uses a managed wildcard certificate.
set -euo pipefail

root="$(cd "$(dirname "$0")/../../.." && pwd)"
certs="$root/.certs"
export CAROOT="${CAROOT:-$certs/ca}"
mkdir -p "$CAROOT"

# Any mkcert run creates the CA if it's missing; -install is handled below.
if [[ ! -f "$certs/tls.crt" || ! -f "$certs/tls.key" ]]; then
  mkcert -cert-file "$certs/tls.crt" -key-file "$certs/tls.key" \
    "*.playground.localhost" "playground.localhost"
fi

ca="$CAROOT/rootCA.pem"
fingerprint="$(openssl x509 -in "$ca" -noout -fingerprint -sha256 2>/dev/null | cut -d= -f2 | tr -d : || sha256sum "$ca" | cut -d' ' -f1)"
marker="$certs/.trusted-$fingerprint"
[[ -f "$marker" ]] && exit 0

if grep -qi microsoft /proc/version 2>/dev/null; then
  # WSL: the browser runs on Windows, so trust the CA in the Windows user
  # store. Windows may show a confirmation dialog.
  echo "Trusting the demo CA in the Windows user certificate store..."
  certutil.exe -user -addstore Root "$(wslpath -w "$ca")" >/dev/null
else
  # macOS and Linux: system store plus Firefox/Chrome NSS stores.
  mkcert -install
fi
touch "$marker"
echo "Demo CA trusted. Restart your browser if it was open."
