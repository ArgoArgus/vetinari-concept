#!/usr/bin/env bash
# The runner: registers with Gitea once (its registration is kept on the PVC),
# then takes jobs labelled `vetinari` and runs them in this container (host
# mode: the ops image's tools, buildctl in /tools).
set -euo pipefail
cd /data
if [[ ! -s /data/.runner ]]; then
  /tools/act_runner register --no-interactive --config /ci/config.yaml \
    --instance "$GITEA_INSTANCE_URL" --token "$(cat /token/token)" --name vetinari
fi
exec /tools/act_runner daemon --config /ci/config.yaml
