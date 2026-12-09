#!/usr/bin/env bash
# Deploy the playground to the dev cluster with Helmsman (deploy/helmsman.yaml),
# after the steps that aren't Helm releases: the namespace's CoreDNS key and,
# when ANTHROPIC_API_KEY is set, the Anthropic key in OpenBao (Claude mode).
# The images come first (deploy/images.sh, tag in .build/vetinari-tag).
# Extra arguments go to helmsman (e.g. --show-diff, --target vetinari-widgets).
set -euo pipefail
cd "$(dirname "$0")/.."
: "${VETINARI_DEV_CONTEXT:?}" "${VETINARI_DEV_REGISTRY:?}" "${PLAYGROUND_DOMAIN:?}"
[[ $(kubectl config current-context) == "$VETINARI_DEV_CONTEXT" ]] \
  || { echo "KUBECONFIG's current context isn't $VETINARI_DEV_CONTEXT" >&2; exit 1; }

export VETINARI_TAG="${VETINARI_TAG:-$(cat .build/vetinari-tag 2>/dev/null || true)}"
[[ -n $VETINARI_TAG ]] || { echo "no image tag: run task dev:images first" >&2; exit 1; }
export VETINARI_CERTS="$PWD/.certs/$PLAYGROUND_DOMAIN" VETINARI_CA="$PWD/.certs/ca/rootCA.pem"
export VETINARI_INGRESS_CLASS="${VETINARI_DEV_INGRESS_CLASS:-}"
for f in "$VETINARI_CERTS/tls.crt" "$VETINARI_CERTS/tls.key" "$VETINARI_CA"; do
  [[ -f $f ]] || { echo "missing $f: run task dev:certs" >&2; exit 1; }
done

# External Secrets' CRDs are cluster-wide: install them only if no other
# release owns them.
owner=$(kubectl get crd externalsecrets.external-secrets.io \
  -o jsonpath='{.metadata.annotations.meta\.helm\.sh/release-name}' 2>/dev/null || true)
if [[ -n $owner && $owner != external-secrets ]]; then export ESO_INSTALL_CRDS=false; else export ESO_INSTALL_CRDS=true; fi
# Claude mode when ANTHROPIC_API_KEY is in this shell: the key goes into
# OpenBao (below), never into a Helm value.
if [[ -n ${ANTHROPIC_API_KEY:-} && ${LLM_STUB:-} != 1 ]]; then export LLM_MODE=claude; else export LLM_MODE=stub; fi

bash deploy/coredns.sh
cd deploy
if [[ $LLM_MODE == claude ]]; then
  # OpenBao first, then the key into it (from this shell's environment, never
  # a Helm value), then the rest.
  helmsman -f helmsman.yaml --apply --update-deps --group foundation --keep-untracked-releases "$@"
  LLM_MODE=claude bash ../platform/llm/llm-key.sh
fi
helmsman -f helmsman.yaml --apply --update-deps "$@"
cd ..
echo
echo "Deployed. LLM mode: $LLM_MODE."
echo "Home page: https://home.$PLAYGROUND_DOMAIN"
