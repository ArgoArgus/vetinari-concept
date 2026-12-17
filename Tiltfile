# The Data Playground, for working on it: Tilt builds the images and installs
# the charts (charts/vetinari-*), in order, into one namespace (vetinari), and
# reinstalls a chart when its files or images change.
#
#   task start                   the local k3d cluster (*.playground.localhost)
#   task dev:up                  the shared dev cluster (settings in .envrc.local, deploy/settings.Tiltfile)
#   tilt up -- --only workspace  a chart and the ones it needs (those before it)
#
# The dev cluster's own deploy is Helmsman (deploy/helmsman.yaml, task dev:deploy):
# the same charts and steps, nothing running on the workstation afterwards.
# Each chart's setup steps are Helm hook Jobs (in the cluster), so Tilt only
# runs what has to come from this machine: certificates, the CoreDNS key, and
# the Anthropic and Mapbox keys from your environment.

load('ext://helm_resource', _helm_resource='helm_resource')

def helm_resource(*args, **kwargs):
    """The extension's helm_resource, but Tilt never uninstalls: a manual trigger (`tilt trigger`, or
    the UI's trigger button) is a force update, which runs the delete command (`helm uninstall`) before
    installing again, and that deletes the release's volumes and databases. `--dry-run` makes the
    delete a no-op, so a trigger is a plain upgrade. task down deletes the whole cluster, and
    deploy/clean.sh (task dev:clean) uninstalls the releases itself."""
    kwargs['uninstall_flags'] = ['--dry-run']
    _helm_resource(*args, **kwargs)
load('./deploy/settings.Tiltfile', 'NAMESPACE', 'TARGET', 'CONTEXT', 'REGISTRY', 'DOMAIN', 'INGRESS_CLASS', 'ENV')

# Only the target's own cluster, never whatever context happens to be current.
if k8s_context() != CONTEXT:
    fail('Target %s deploys to context %s, but the current context is %s' % (TARGET, CONTEXT, k8s_context()))
allow_k8s_contexts(CONTEXT)
if REGISTRY:
    default_registry(REGISTRY)
# One update at a time: image pulls and database inits otherwise pile onto
# the disk together, which on an HDD stalls the API server.
# Longer than helm's --timeout 30m (below): Tilt kills an apply that runs past this, and a helm
# upgrade killed while its setup steps run leaves the release locked ("pending-upgrade").
update_settings(max_parallel_updates=1, k8s_upsert_timeout_secs=2400)
ci_settings(timeout='60m', readiness_timeout='20m')
# Tilt's default prune also clears Docker build cache from unrelated projects.
docker_prune_settings(disable=True)
# Helm writes these when it fetches a chart's dependencies: not changes.
# Caches tests and tools write are not changes either (the ops image's tag leaves them out too).
watch_settings(ignore=['charts/*/charts/', 'charts/*/Chart.lock', '.build/', '**/__pycache__', '**/.pytest_cache',
                       '**/.venv'])

# The charts, in install order. A chart's setup jobs wait for what they need
# from the charts before it.
CHARTS = ['base', 'secrets', 'identity', 'llm', 'workspace', 'pipelines', 'apps', 'widgets']
# The check tool's layers (task check --only), by chart.
CHECK_LAYER = {'base': '0-stand-ins', 'secrets': '0-stand-ins', 'identity': '1-identity-and-storage',
               'llm': '1-identity-and-storage', 'workspace': '2-workspace', 'pipelines': '3-pipelines',
               'apps': '4-apps', 'widgets': '5-widgets'}

config.define_string_list('only')
# The demo set (docs/demo-plan.md), opt-in: `tilt up -- --demo`, or `task demo` on a running Tilt.
config.define_bool('demo')
cfg = config.parse()
only = cfg.get('only', [])
for o in only:
    if o not in CHARTS:
        fail('--only must be among %s, got %s' % (CHARTS, o))
last = max([CHARTS.index(o) for o in only]) if only else len(CHARTS) - 1
enabled = CHARTS[:last + 1]
DEMO = cfg.get('demo', False)
if DEMO and only:
    fail('--demo needs every chart (it uses the pipelines, apps and widgets): leave out --only')

def sh(cmd):
    """A command's output, or '' when it fails (e.g. the cluster isn't up yet)."""
    return str(local('(%s) 2>/dev/null || true' % cmd, quiet=True, echo_off=True)).strip()

# ---------------------------------------------------------------------------
# The workstation's part: certificates, the namespace, the CoreDNS key, and
# what the cluster provides (on k3d: installed here; on dev: checked).
# ---------------------------------------------------------------------------
local_resource('demo-info', cmd='cat deploy/demo-info.txt', labels=['0-cluster'])
local_resource('certs', cmd='bash deploy/mkcert.sh', env=ENV, deps=['deploy/mkcert.sh'], labels=['0-cluster'])
local_resource('namespace', cmd='kubectl apply -f deploy/namespace.yaml', deps=['deploy/namespace.yaml'],
               labels=['0-cluster'])
local_resource('coredns', cmd='bash deploy/coredns.sh', env=ENV,
               deps=['deploy/coredns.sh', 'deploy/coredns-custom.yaml'], labels=['0-cluster'])

if TARGET == 'local':
    # Stand-ins for what the dev cluster has: its ingress (Traefik, default
    # IngressClass) and the CloudNativePG operator.
    helm_resource('cluster-ingress', 'traefik', release_name='cluster-ingress', namespace='kube-system',
                  flags=['--repo', 'https://traefik.github.io/charts', '--version', '42.0.0',
                         '--values', 'deploy/local/traefik-values.yaml'],
                  deps=['deploy/local/traefik-values.yaml'], labels=['0-cluster'])
    helm_resource('cnpg-operator', 'cloudnative-pg', release_name='cnpg-operator', namespace='cnpg-system',
                  flags=['--repo', 'https://cloudnative-pg.github.io/charts', '--version', '0.29.1',
                         '--create-namespace', '--values', 'deploy/local/cnpg-values.yaml'],
                  deps=['deploy/local/cnpg-values.yaml'], labels=['0-cluster'])
    # ctlptl's registry, as the node pulls from it and as pods reach it (KEP-1755).
    hosting = decode_yaml(sh("kubectl -n kube-public get configmap local-registry-hosting " +
                             "-o jsonpath='{.data.localRegistryHosting\\.v1}'") or '{}') or {}
    PULL = hosting.get('hostFromContainerRuntime', 'localhost:5005')
    PUSH = hosting.get('hostFromClusterNetwork', PULL)
    HOST = hosting.get('host', '127.0.0.1:5005')            # as this machine pushes to it
else:
    local_resource('cluster-ingress', labels=['0-cluster'],
                   cmd='kubectl get ingressclass -o name | grep -q . || ' +
                       '{ echo "the cluster has no IngressClass" >&2; exit 1; }')
    local_resource('cnpg-operator', labels=['0-cluster'],
                   cmd='kubectl get crd clusters.postgresql.cnpg.io >/dev/null || ' +
                       '{ echo "the cluster has no CloudNativePG (CRD clusters.postgresql.cnpg.io)" >&2; exit 1; }')
    PULL = REGISTRY
    PUSH = REGISTRY
    HOST = REGISTRY

# External Secrets: its own release (it brings CRDs). When another install
# already owns the CRD, ours leaves it alone.
owner = sh("kubectl get crd externalsecrets.external-secrets.io " +
           "-o jsonpath='{.metadata.annotations.meta\\.helm\\.sh/release-name}'")
helm_resource('external-secrets', 'external-secrets', release_name='external-secrets', namespace=NAMESPACE,
              flags=['--repo', 'https://charts.external-secrets.io', '--version', '2.13.0',
                     '--values', 'deploy/external-secrets.yaml'] +
                    (['--set', 'installCRDs=false'] if owner and owner != 'external-secrets' else []),
              deps=['deploy/external-secrets.yaml'], resource_deps=['namespace'], labels=['0-cluster'])

# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------
# The ops image (playgroundctl and the setup scripts): one build per content, and every chart gets that exact
# reference. Its tag is a hash of its files. It is built (if the registry doesn't have it) here, as this file
# loads, so no chart can ask for it before it exists; a failed build fails the load and Tilt keeps what runs.
# (As a docker_build each chart built its own copy at its own time, and a chart could deploy an older one: the
# demo's setup hooks once ran 18-hour-old code. As a separate resource, charts upgraded before it was built.)
# A change to its files reloads this file: a new tag, and every chart upgrades to the same new image.
# deploy/validate.sh sets VETINARI_TILTFILE_DRY: it evaluates this file without a registry, so no build.
OPS_PATHS = ['platform/ops/Dockerfile', 'platform/ops/Dockerfile.dockerignore', 'platform/ops/bin',
             'platform/ops/playgroundctl/pyproject.toml', 'platform/ops/playgroundctl/src', 'projects',
             'demo/dashboards', 'deploy/ops-image.sh']
for p in OPS_PATHS:
    watch_file(p)
OPS_TAG = str(local('bash deploy/ops-image.sh tag', quiet=True, echo_off=True)).strip()
OPS_IMAGE = '%s/vetinari-ops:%s' % (PULL, OPS_TAG)
if not os.getenv('VETINARI_TILTFILE_DRY', ''):
    local('bash deploy/ops-image.sh build %s' % HOST)
# The library chart, packaged into every chart that uses it whenever it changes (helm's --dependency-update
# keeps a chart's existing copy of the same version, so an edit wouldn't reach the charts otherwise).
watch_file('charts/vetinari-lib')
if not os.getenv('VETINARI_TILTFILE_DRY', ''):
    local('bash deploy/chart-lib.sh')
OPS_CHARTS = ['base', 'secrets', 'identity', 'llm', 'workspace', 'pipelines', 'widgets', 'demo']
docker_build('playground-mlflow', 'platform/mlflow')
docker_build('playground-notebook', 'sdk', dockerfile='sdk/images/notebook/Dockerfile')
docker_build('playground-pipeline-base', 'sdk', dockerfile='sdk/images/pipeline-base/Dockerfile',
             only=['images/pipeline-base', 'helpers'])
# Server edits sync into the pod and uvicorn reloads; front-end edits (web/src, TypeScript) sync and esbuild
# bundles them in the pod; helper edits rebuild.
docker_build('playground-widgets', 'platform/widgets-server',
             only=['Dockerfile', 'vendor.py', 'playground_widgets_server', 'web/build.sh', 'web/tsconfig.json', 'web/src'],
             # bundles built on a workstation (task web) never reach the pod: it bundles web/src itself
             ignore=['playground_widgets_server/static/js'],
             live_update=[sync('platform/widgets-server/playground_widgets_server',
                               '/opt/widgets-server/playground_widgets_server'),
                          sync('platform/widgets-server/web/src', '/opt/widgets-server/web/src'),
                          run('ESBUILD=/opt/tools/esbuild bash /opt/widgets-server/web/build.sh',
                              trigger=['platform/widgets-server/web/src']),
                          # the gallery's Tailwind stylesheet, when what it reads changes
                          run('/opt/tools/tailwindcss -i /opt/widgets-server/playground_widgets_server/styles/app.css ' +
                              '-o /opt/widgets-server/playground_widgets_server/static/build/app.css --minify',
                              trigger=['platform/widgets-server/playground_widgets_server/styles',
                                       'platform/widgets-server/playground_widgets_server/templates',
                                       'platform/widgets-server/web/src',
                                       'platform/widgets-server/playground_widgets_server/static/integration.html'])])

# ---------------------------------------------------------------------------
# The charts
# ---------------------------------------------------------------------------
IMAGES = {   # chart: [(image, values key of its full reference)]
    # (vetinari-ops isn't here: OPS_CHARTS get OPS_IMAGE, above)
    'base': [],
    'secrets': [],
    'identity': [],
    'llm': [('playground-mlflow', 'global.images.mlflow')],
    'workspace': [('playground-notebook', ('jupyterhub.singleuser.image.name', 'jupyterhub.singleuser.image.tag'))],
    'pipelines': [('playground-pipeline-base', 'global.images.pipelineBase')],
    'apps': [('playground-notebook', 'global.images.notebook')],
    'widgets': [('playground-widgets', 'global.images.widgets')],
    'demo': [('playground-pipeline-base', 'global.images.pipelineBase')],
}
# Steps from this machine that a chart needs first.
local_resource('llm-key', cmd='bash deploy/llm-key.sh', labels=['llm'],
               env=dict(ENV, LLM_MODE='claude' if os.getenv('ANTHROPIC_API_KEY', '') and os.getenv('LLM_STUB', '') != '1' else 'stub'),
               deps=['deploy/llm-key.sh'], resource_deps=['secrets'])
local_resource('mapbox-token', cmd='bash deploy/mapbox-token.sh', env=ENV, labels=['apps'],
               deps=['deploy/mapbox-token.sh'], resource_deps=['secrets'])
LLM_MODE = 'claude' if os.getenv('ANTHROPIC_API_KEY', '') and os.getenv('LLM_STUB', '') != '1' else 'stub'

EXTRA = {   # chart: (flags, resource deps)
    'base': ([
        '--set-file', 'tls.crt=.certs/%s/tls.crt' % DOMAIN, '--set-file', 'tls.key=.certs/%s/tls.key' % DOMAIN,
        '--set-file', 'ca.crt=.certs/ca/rootCA.pem'] +
        (['--set', 'ingress.className=' + INGRESS_CLASS] if INGRESS_CLASS else []),
        ['certs', 'namespace', 'cluster-ingress']),
    'secrets': ([], ['external-secrets']),
    'identity': ([], ['cnpg-operator', 'coredns']),
    'llm': (['--set', 'llm.mode=' + LLM_MODE], ['llm-key']),
    'workspace': ([], []),
    'pipelines': ([
        '--values', 'charts/vetinari-pipelines/code-server.yaml',
        '--set', 'ci.registry.pull=' + PULL, '--set', 'ci.registry.push=' + PUSH,
        '--set', 'dagster.dagster-user-deployments.deployments[0].image.repository=%s/playground-pipelines' % PULL],
        []),
    'apps': ([], ['mapbox-token']),
    'widgets': ([], []),
    'demo': ([], []),
}

previous = None
for c in enabled + (['demo'] if DEMO else []):
    flags, deps = EXTRA[c]
    images = IMAGES[c]
    if c in OPS_CHARTS:
        flags = flags + ['--set', 'global.images.ops=' + OPS_IMAGE]
    helm_resource(
        c,
        'charts/vetinari-' + c,
        release_name='vetinari-' + c,
        namespace=NAMESPACE,
        # No --wait: some objects only become ready through the chart's own
        # post-install steps (charts/vetinari-lib). Helm waits for the steps.
        flags=['--dependency-update', '--timeout', '30m', '--set', 'global.domain=' + DOMAIN] + flags,
        deps=['charts/vetinari-' + c, 'charts/vetinari-lib'],
        image_deps=[i for i, _ in images],
        image_keys=[k for _, k in images],
        resource_deps=deps + ([previous] if previous else []),
        labels=[c],
        links=[link('https://home.' + DOMAIN, 'home page')] if c == 'workspace' else [],
    )
    previous = c

# Every chart on the current ops image? Tilt skips a chart's deploy when its update is a live update (the widget
# server's code), even if its settings changed meanwhile: a chart left behind is triggered here (a plain upgrade:
# see helm_resource above), and the check says which.
local_resource('ops-image-check', labels=['0-cluster'], resource_deps=[previous],
               cmd='bash deploy/ops-image.sh catch-up %s %s  # %s' % (NAMESPACE, ' '.join(
                   ['vetinari-' + c for c in enabled + (['demo'] if DEMO else []) if c in OPS_CHARTS]), OPS_IMAGE),
               env={'OPS_IMAGE': OPS_IMAGE})

# The end-to-end check (task check), as a button: it never runs by itself.
local_resource(
    'task-check',
    cmd='uv run --quiet --project platform/check check' + (' --only ' + CHECK_LAYER[enabled[-1]] if only else ''),
    env=ENV,
    trigger_mode=TRIGGER_MODE_MANUAL,
    auto_init=False,
    labels=[enabled[-1]],
)
