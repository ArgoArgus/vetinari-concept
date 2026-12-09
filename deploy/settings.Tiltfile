# Where the playground is deployed, from the environment (never from git).
#
#   VETINARI_TARGET=local (default)  the k3d cluster (task up), *.playground.localhost
#   VETINARI_TARGET=dev              a shared k3s cluster, set in .envrc.local:
#       VETINARI_DEV_KUBECONFIG      its kubeconfig file (the Taskfile points KUBECONFIG at it)
#       VETINARI_DEV_CONTEXT         the context in that file; Tilt refuses any other
#       VETINARI_DEV_REGISTRY        a registry the cluster pulls from, e.g. registry.example:5000
#       VETINARI_DEV_DOMAIN          default vetinari.home.arpa (wildcard DNS to the cluster's ingress)
#       VETINARI_DEV_INGRESS_CLASS   optional: the IngressClass of the wildcard Ingress (default: the cluster's default)
#
# Everything the playground runs lives in one namespace, NAMESPACE. What lives
# outside it is listed in deploy/cluster-scoped.md.

NAMESPACE = 'vetinari'
LOCAL_DOMAIN = 'playground.localhost'

TARGET = os.getenv('VETINARI_TARGET', 'local')

def _required(name):
    v = os.getenv(name, '')
    if not v:
        fail('VETINARI_TARGET=dev needs %s (set it in .envrc.local)' % name)
    return v

if TARGET == 'local':
    CONTEXT = 'k3d-playground'
    REGISTRY = ''                      # ctlptl's local registry, found by Tilt itself
    DOMAIN = LOCAL_DOMAIN
    INGRESS_CLASS = ''
elif TARGET == 'dev':
    CONTEXT = _required('VETINARI_DEV_CONTEXT')
    REGISTRY = _required('VETINARI_DEV_REGISTRY')
    DOMAIN = os.getenv('VETINARI_DEV_DOMAIN', 'vetinari.home.arpa')
    INGRESS_CLASS = os.getenv('VETINARI_DEV_INGRESS_CLASS', '')
else:
    fail('VETINARI_TARGET must be local or dev, got %s' % TARGET)

# Passed to every script Tilt runs on the workstation (certificates, the
# CoreDNS key, the Anthropic and Mapbox keys).
ENV = {
    'PLAYGROUND_DOMAIN': DOMAIN,
    'PLAYGROUND_NAMESPACE': NAMESPACE,
    'VETINARI_TARGET': TARGET,
}
