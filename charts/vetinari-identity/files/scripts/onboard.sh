#!/usr/bin/env bash
# Onboard each demo user given (idempotent: an onboarded user is left as is).
set -euo pipefail
for u in "$@"; do
  playgroundctl onboard "$u"
done
