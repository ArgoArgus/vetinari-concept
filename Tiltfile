# The Data Playground demo: single entry point once the cluster exists.
# `task up` creates the cluster (ctlptl) and then runs `tilt up`.
#
# Bring up a subset (plus its dependencies) with:
#   tilt up -- --only 2-workspace

load('./platform/stand-ins/Tiltfile', 'stand_ins')
load('./platform/identity/Tiltfile', 'identity_and_storage')
load('./platform/llm/Tiltfile', 'llm')
load('./platform/workspace/Tiltfile', 'workspace')
load('./platform/pipelines/Tiltfile', 'pipelines')
load('./platform/apps/Tiltfile', 'apps')
load('./platform/widgets/Tiltfile', 'widgets')

allow_k8s_contexts('k3d-playground')
# One update at a time: image pulls and database inits otherwise pile onto
# the Docker disk together, which on an HDD stalls the API server.
update_settings(max_parallel_updates=1, k8s_upsert_timeout_secs=900)
# A first pull of an image can take minutes on a busy HDD-backed Docker disk.
ci_settings(timeout='60m', readiness_timeout='20m')
# Tilt's default prune also clears Docker build cache from unrelated projects.
docker_prune_settings(disable=True)

LABELS = ['0-stand-ins', '1-identity-and-storage', '2-workspace', '3-pipelines', '4-apps', '5-widgets']

config.define_string_list('only')
cfg = config.parse()
only = cfg.get('only', [])

def enabled(label):
    """Whether a label's resources should be loaded.

    A label pulls in every label before it, because each layer depends on the
    ones below it.
    """
    if not only:
        return True
    return LABELS.index(label) <= max([LABELS.index(o) for o in only])

for o in only:
    if o not in LABELS:
        fail('--only must be one of %s, got %s' % (LABELS, o))

# ---------------------------------------------------------------------------
# Demo URLs and logins, shown in the Tilt UI.
# ---------------------------------------------------------------------------
local_resource(
    'demo-info',
    cmd='cat platform/demo-info.txt',
    labels=['0-stand-ins'],
)

# ---------------------------------------------------------------------------
# Layers
# ---------------------------------------------------------------------------
if enabled('0-stand-ins'):
    stand_ins(protect_uis=enabled('2-workspace'), s3_artifacts=enabled('1-identity-and-storage'))
    llm(protect_uis=enabled('2-workspace'))
if enabled('1-identity-and-storage'):
    identity_and_storage()
if enabled('2-workspace'):
    workspace()
if enabled('3-pipelines'):
    pipelines()
if enabled('4-apps'):
    apps()
if enabled('5-widgets'):
    widgets()

# ---------------------------------------------------------------------------
# The end-to-end check (task check), as a button: it never runs by itself.
# With --only, it checks the layers that are up.
# ---------------------------------------------------------------------------
top = only and LABELS[max([LABELS.index(o) for o in only])] or LABELS[-1]
local_resource(
    'task-check',
    cmd='uv run --quiet --project platform/tools/check check' + (' --only ' + top if only else ''),
    trigger_mode=TRIGGER_MODE_MANUAL,
    auto_init=False,
    labels=[top],
)

