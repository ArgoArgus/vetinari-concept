#!/usr/bin/env bash
# Static checks of the deployment, no cluster needed (task validate):
#   - every chart: dependencies, helm lint, and helm template for both targets
#     (local k3d and the dev cluster), with the values Tilt and Helmsman pass;
#   - the rendered objects against Kubernetes' and the CRDs' schemas (kubeconform);
#   - the Tiltfile for both targets (tilt alpha tiltfile-result, dev with a
#     throwaway kubeconfig that points nowhere);
#   - the Helmsman file parses; shell scripts (shellcheck); Python (compile).
# Fetches charts and schemas from their public repositories; never contacts a cluster.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fails=0
ok()   { printf '  ok    %s\n' "$1"; }
fail() { printf '  FAIL  %s\n' "$1"; fails=$((fails + 1)); }
run()  { local what=$1; shift; if out=$("$@" 2>&1); then ok "$what"; else fail "$what"; printf '%s\n' "$out" | tail -20 | sed 's/^/        /'; fi; }

printf 'X\n' > "$work/pem"
CHARTS=(base secrets identity llm workspace pipelines apps widgets demo)
values() {  # <chart> <domain>
  local c=$1 d=$2
  echo --set global.domain="$d"
  case $c in
    base) echo --set-file tls.crt="$work/pem" --set-file tls.key="$work/pem" --set-file ca.crt="$work/pem" ;;
    pipelines) echo --values charts/vetinari-pipelines/code-server.yaml \
                    --set ci.registry.pull=reg.example:5000 --set ci.registry.push=reg.example:5000 \
                    --set "dagster.dagster-user-deployments.deployments[0].image.repository=reg.example:5000/playground-pipelines" ;;
    llm) echo --set llm.mode=claude ;;
  esac
}

echo "== charts"
for c in "${CHARTS[@]}"; do
  dir=charts/vetinari-$c
  run "$c: dependencies" helm dependency update "$dir"
  # shellcheck disable=SC2046
  run "$c: lint" helm lint "$dir" $(values "$c" playground.localhost)
  for d in playground.localhost vetinari.home.arpa; do
    # shellcheck disable=SC2046
    if helm template "vetinari-$c" "$dir" -n vetinari $(values "$c" "$d") > "$work/$c-$d.yaml" 2> "$work/err"; then
      ok "$c: renders for $d"
    else
      fail "$c: renders for $d"; tail -5 "$work/err" | sed 's/^/        /'
    fi
  done
  if grep -q "playground\.localhost" "$work/$c-vetinari.home.arpa.yaml"; then
    fail "$c: playground.localhost left in the dev rendering"; grep -n "playground\.localhost" "$work/$c-vetinari.home.arpa.yaml" | head -3 | sed 's/^/        /'
  else
    ok "$c: no playground.localhost in the dev rendering"
  fi
  if grep -q "namespace: \(data\|local-infra\)\b\|\.\(data\|local-infra\)\.svc" "$work/$c-vetinari.home.arpa.yaml"; then
    fail "$c: an old namespace (data, local-infra) is referenced"
  fi
done

echo "== schemas (kubeconform)"
CRDS='https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json'
for c in "${CHARTS[@]}"; do
  run "$c" kubeconform -strict -summary -schema-location default -schema-location "$CRDS" \
    "$work/$c-vetinari.home.arpa.yaml"
done

echo "== theme"
# The gallery's Tailwind theme is M360's (task theme:sync copies it). Only a warning: ../frontend may be absent
# or ahead.
if [ -d "${FRONTEND:-../frontend}" ]; then
  bash deploy/theme-sync.sh --check || echo "  (warning only: run task theme:sync when M360's theme should be taken over)"
else
  echo "  no ../frontend here: not compared"
fi

echo "== page stylesheets"
# The home and demo pages' Tailwind builds are committed (static files in ConfigMaps): they must be what their
# entries build now. Needs the pinned CLI (fetched once into .build/tools); offline, only a warning.
if python3 -c 'import urllib.request; urllib.request.urlopen("https://github.com", timeout=5)' 2>/dev/null \
   || [ -x .build/tools/tailwindcss ]; then
  run "page css" bash deploy/page-css.sh --check
else
  echo "  offline and no .build/tools/tailwindcss: not checked"
fi

echo "== Tiltfile"
# Its own Tilt instance (named after the port): tilt writes the kubeconfig it
# hands to commands under /run/user/<uid>/tilt-dev/<instance>/, so evaluating
# as the default instance overwrites a running `tilt up`'s copy, and that
# Tilt's next helm upgrade goes to the throwaway cluster below.
export TILT_PORT=10399
export VETINARI_TILTFILE_DRY=1     # no registry here: the Tiltfile mustn't build the ops image
run "local target" tilt alpha tiltfile-result
cat > "$work/kubeconfig" <<'YAML'
apiVersion: v1
kind: Config
clusters: [{name: nowhere, cluster: {server: "https://127.0.0.1:1"}}]
users: [{name: nobody, user: {token: x}}]
contexts: [{name: validate-dev, context: {cluster: nowhere, user: nobody}}]
current-context: validate-dev
YAML
run "dev target" env KUBECONFIG="$work/kubeconfig" VETINARI_TARGET=dev VETINARI_DEV_CONTEXT=validate-dev \
  VETINARI_DEV_REGISTRY=reg.example:5000 tilt alpha tiltfile-result

echo "== Helmsman"
run "deploy/helmsman.yaml parses" yq -e '.apps | length == 10' deploy/helmsman.yaml
for c in "${CHARTS[@]}"; do
  v=$(yq ".apps.\"vetinari-$c\".version" deploy/helmsman.yaml)
  cv=$(yq .version "charts/vetinari-$c/Chart.yaml")
  [[ $v == "$cv" ]] && ok "vetinari-$c: version $v matches the chart" || fail "vetinari-$c: helmsman says $v, the chart is $cv"
done

echo "== shell scripts (shellcheck)"
mapfile -t scripts < <(git ls-files -co --exclude-standard -- '*.sh' 'platform/ops/bin/*' | sort -u)
run "${#scripts[@]} scripts" shellcheck -S warning "${scripts[@]}"

echo "== Python (compile)"
mapfile -t py < <(git ls-files -co --exclude-standard -- '*.py' | grep -v '/\.venv/')
run "${#py[@]} files" env PYTHONPYCACHEPREFIX="$work/pycache" python3 -m py_compile "${py[@]}"

echo
if (( fails )); then echo "$fails check(s) failed"; exit 1; fi
echo "all checks passed"
