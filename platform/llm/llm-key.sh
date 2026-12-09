#!/usr/bin/env bash
# Claude mode's one step on the workstation: writes the Anthropic key from
# this shell's environment into OpenBao KV (kv/playground/anthropic), where the
# gateway's own store reads it. OpenBao keeps it (persistent storage), so this
# runs once per key, not per start. The chart only gets llm.mode=claude.
#
# The key never touches argv, disk, a manifest or this log: jq reads it from
# the environment and hands JSON to `bao kv put` on stdin.
set -euo pipefail

if [[ "${LLM_MODE:?}" == claude ]]; then
  [[ -n "${ANTHROPIC_API_KEY:-}" ]] || { echo "LLM_MODE=claude but ANTHROPIC_API_KEY is empty" >&2; exit 1; }
  jq -n '{api_key: env.ANTHROPIC_API_KEY}' \
    | "$(dirname "${BASH_SOURCE[0]}")/../openbao/bao.sh" kv put -mount=kv playground/anthropic - >/dev/null
  # Make External Secrets pick up a new value now rather than at the next refresh.
  kubectl -n vetinari annotate externalsecret anthropic force-sync="$(date +%s)" --overwrite >/dev/null 2>&1 || true
  echo "LLM mode: CLAUDE. chat-default (llm_chat) and claude-haiku-5-5 (marimo) -> claude-haiku-5-5 (MLflow gateway)."
  echo "The key is in kv/playground/anthropic, readable only by the gateway's service account."
else
  why="ANTHROPIC_API_KEY is unset"; [[ "${LLM_STUB:-}" == 1 ]] && why="LLM_STUB=1"
  echo "LLM mode: STUB ($why). chat-default -> in-cluster stub with fixed answers (marimo's AI needs Claude mode)."
  echo "For Claude: export ANTHROPIC_API_KEY in your own terminal, then restart Tilt (task start)."
fi
