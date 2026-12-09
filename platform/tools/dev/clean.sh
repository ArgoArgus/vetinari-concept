#!/usr/bin/env bash
# Removes the playground from the current cluster: the namespace and the few
# cluster-wide objects it adds (platform/cluster-scoped.md). Lists them first
# and asks, unless YES=1.
#
# Cluster-wide objects are found by owner, never by name: those a Helm release
# in the namespace installed (annotation meta.helm.sh/release-namespace), those
# labelled app.kubernetes.io/part-of=vetinari, and the namespace's one key in
# kube-system/coredns-custom (field manager vetinari).
set -euo pipefail
ns="${PLAYGROUND_NAMESPACE:-vetinari}"
ctx="$(kubectl config current-context)"

mapfile -t kinds < <(kubectl api-resources --namespaced=false --verbs=list,delete -o name)
owned=()
for k in "${kinds[@]}"; do
  [[ $k == namespaces ]] && continue
  while IFS= read -r name; do
    [[ -n $name ]] && owned+=("$k/$name")
  done < <(kubectl get "$k" -o json 2>/dev/null | jq -r --arg ns "$ns" '.items[]
      | select(.metadata.annotations["meta.helm.sh/release-namespace"] == $ns
               or .metadata.labels["app.kubernetes.io/part-of"] == $ns)
      | .metadata.name')
done
coredns_key=$(kubectl -n kube-system get configmap coredns-custom -o jsonpath="{.data.$ns\.override}" 2>/dev/null || true)
has_ns=$(kubectl get namespace "$ns" -o name 2>/dev/null || true)

echo "Context: $ctx"
echo "Will delete:"
[[ -n $has_ns ]] && echo "  namespace/$ns (everything in it)"
for o in "${owned[@]}"; do echo "  $o"; done
[[ -n $coredns_key ]] && echo "  the key $ns.override in kube-system/coredns-custom (other keys stay)"
if [[ -z $has_ns && ${#owned[@]} -eq 0 && -z $coredns_key ]]; then
  echo "  nothing: the playground isn't on this cluster"
  exit 0
fi
if [[ ${YES:-} != 1 ]]; then
  read -r -p "Delete these from $ctx? [y/N] " ok
  [[ $ok == y || $ok == Y ]] || { echo "Nothing deleted."; exit 1; }
fi

# Helm releases first, so their hooks and cluster-wide objects go with them.
if [[ -n $has_ns ]]; then
  for r in $(helm -n "$ns" list -q 2>/dev/null); do
    helm -n "$ns" uninstall "$r" --wait --timeout 5m || true
  done
  kubectl delete namespace "$ns" --wait=true --timeout=10m
fi
for o in "${owned[@]}"; do kubectl delete "$o" --ignore-not-found; done
if [[ -n $coredns_key ]]; then
  # Re-apply as the same field manager without the key: server-side apply
  # removes what this manager owned, and nothing else.
  kubectl apply --server-side --field-manager=vetinari -f - <<YAML
apiVersion: v1
kind: ConfigMap
metadata:
  name: coredns-custom
  namespace: kube-system
YAML
fi
echo "The playground is gone from $ctx."
