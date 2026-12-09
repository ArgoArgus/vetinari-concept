# What the playground puts outside its namespace

Everything the playground runs lives in one namespace, `vetinari`, stand-ins
included: our own Traefik, OpenBao, External Secrets, Keycloak, Gitea,
SeaweedFS, MLflow, JupyterHub, Dagster, the app and widget servers. A shared
cluster gets only these few things outside it, and `task dev:clean` finds and
removes them by owner, never by name (`platform/tools/dev/clean.sh`).

| What | Why | Installed when | Found by |
|---|---|---|---|
| CRDs of External Secrets (`*.external-secrets.io`, namespaced kinds only) | ESO's API types are cluster-wide by nature | only if the cluster has none from another ESO install (Tilt and `task dev:deploy` check; another install's CRDs are left alone) | Helm annotation `meta.helm.sh/release-namespace: vetinari` |
| ClusterRoleBinding `openbao-server-binding` to `system:auth-delegator` | OpenBao's Kubernetes auth checks service-account tokens with the TokenReview API, which is cluster-scoped | always | Helm annotation `meta.helm.sh/release-namespace: vetinari` |
| Key `vetinari.override` in `kube-system/coredns-custom` | pods resolve `*.<domain>` to our Traefik, as browsers do | always | field manager `vetinari` (server-side apply; other keys in the ConfigMap are not touched) |

Not installed by the playground, and expected from the cluster:

- **CloudNativePG** (operator and CRDs): the playground's Postgres clusters
  (`sandbox`, `keycloak-db`) are `Cluster` objects in the namespace. Tilt
  checks for the CRD.
- **An ingress controller** with a default IngressClass (or
  `VETINARI_DEV_INGRESS_CLASS`): the namespace's one Ingress, `vetinari`, hands
  every `*.<domain>` request to our Traefik. Our Traefik reads its routes from
  a file (`charts/vetinari-base/templates/routes.yaml`), not from Ingress or IngressRoute
  objects, so a cluster-wide Traefik doesn't pick them up.
- **NetworkPolicy enforcement** (k3s has it built in), and a default
  StorageClass (about 25 GiB of volumes in all, most of it the sandbox,
  SeaweedFS and BuildKit's cache).
- **A registry** the nodes pull from and the namespace's pods can push to
  (`VETINARI_DEV_REGISTRY`; plain HTTP is allowed for BuildKit's push,
  `ci.registry.insecure`).
- **Pods that may run unconfined**: rootless BuildKit (CI for the pipelines
  image, `charts/vetinari-pipelines`) runs unprivileged but with seccomp and
  AppArmor `Unconfined`, which a namespace with Pod Security `baseline` or
  `restricted` enforcement refuses.
- **Wildcard DNS** for `*.<domain>` to the cluster's ingress, on the network
  the browsers use. The certificate is the mkcert wildcard from
  `task dev:certs`; browsers need its CA (`.certs/ca/rootCA.pem`) trusted.

Locally (k3d), Tilt stands in for these two: a Traefik in `kube-system` as the
cluster's ingress, and the CNPG operator in `cnpg-system`
(`platform/local-cluster`).

How the playground's own controllers keep to the namespace:

- **External Secrets**: `scopedNamespace`/`scopedRBAC` (Roles, not
  ClusterRoles), no cluster-wide stores, no webhook, and `controllerClass:
  vetinari`; our stores carry `spec.controller: vetinari`, so a cluster-wide
  ESO, if there is one, ignores them.
- **Traefik**: no Kubernetes providers at all (file provider only), so no RBAC,
  CRDs or IngressClass.
- **OpenBao**: no injector (its webhook is cluster-wide).
