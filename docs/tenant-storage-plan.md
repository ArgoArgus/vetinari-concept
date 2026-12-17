# Tenant storage: plan

Each tenant gets its own files next to its own database schema: staff upload a tenant's files, and widgets
read them in that tenant's renders, joined with our data if they like. Proposed 17 December 2026.

**Status (17 December 2026):** step 1 is built: the `tenants` bucket, people's upload access,
`playgroundctl sync-tenants` (a setup step of vetinari-widgets and the CronJob `tenant-storage-sync`, every
5 minutes), and check m11's section 3c. Step 2 is built: `tenant_file()`, `tenant_files()`,
`@widget(tenant_files=...)` and offering by files (the files are part of the tenant's Scope, loaded with its
own login and cached a minute like its grants), the DuckDB secret per tenant render, `tenant_path()` and the
JupyterLab bucket panel. Step 3 is built: the demo seed writes Summit's `fleet.csv` and Harbor Foods'
`targets.csv`, the widgets `demo-fleet-coverage` and `demo-visit-targets` join them with our visits, and the
dashboards Fleet and Targets show them on the M360 page, each to its own tenant. Step 4 is built: the gallery's tenant page sums a tenant's files up (how
many, their size, the latest five, the files its widgets need, there or missing, and a link to its folder on
the files page: a tenant may have hundreds, so they aren't all listed), and widgets show who they are for: a
"needs fleet.csv" chip, and "only <tenant>" or "N of M tenants" when not every current tenant may use one (on
the widget's page with why: not granted, or missing a file; /gallery-api/v1/tenant-reach, over at most 200
current tenants). Uploading from the gallery is left out: the files page and JupyterLab do it.

## Where things stand

- **Schemas:** `entitlements.ensure_tenant(id)` (charts/vetinari-identity/files/config/sandbox-bootstrap.sql)
  makes `tenant_<id>` and a role of the same name. Postgres keeps tenants apart: the widget server
  `SET ROLE`s to the tenant for its renders. But only pipelines call it, when they write a tenant's
  tables, so a tenant has no schema until then. On 17 December: Summit has one (`visits_export`, from
  `demo_tenants`), Harbor Foods none, and two tenants left behind by `task check` (`check-a-…`,
  `check-b-…`) are still active, one with a schema.
- **Storage:** none per tenant. The buckets are `curated`, `team`, `demo`, `demo-images`,
  `mlflow-artifacts` and `user-<name>`. The widget server's S3 login reads only `curated`, and `dataset()`
  paths must be under `s3://curated/`. Tenant data in files today is rows with a tenant column in a shared
  curated file, filtered by the widget server (`tenant_scope`): code keeps tenants apart, not storage.
- **Only playgroundctl can make buckets and S3 logins** (SeaweedFS admin, `weed shell`), so this can't be
  pipeline code the way `ensure_tenant` is.

## Bucket or folder per tenant

**Folder per tenant in one `tenants` bucket**, each tenant with its own S3 login that reaches only its
folder. Tested on this SeaweedFS on 17 December with throwaway logins:

| Login with `Read:tenants/a/*,List:tenants/a/*` | Result |
|---|---|
| read or list its own folder (s3fs, and DuckDB including globs) | allowed |
| read or list another tenant's folder, or the bucket root | denied |

Two things the test showed:
- The `/*` matters: `Read:tenants/a` (no `/*`) denies everything.
- Listing must be granted on the folder only: `List:tenants` on the whole bucket shows every tenant's file
  names.

**Why not a bucket per tenant:** SeaweedFS makes every bucket a collection with volumes of its own (at least
2 here), and this node allows 64 volumes (`-volume.max=64` in seaweedfs.yaml). Seven buckets already use 14,
so room is left for about 25 tenants. Per-tenant prefixes in IAM policies work the same on AWS S3, and
widgets reach the files through one function (below), so moving to a bucket per tenant later changes the
platform, not the widgets.

## Isolation (compliance)

The same strength as the schemas: storage keeps tenants apart, not widget code.

- **One S3 login per tenant:** `tenant-<id>`, limited to `tenants/tenant_<id>/*` (Read, List). Its keys are
  in OpenBao (`kv/playground/tenants/<id>/s3`). The widget server reads them as its schema roles do today.
- **A tenant render reads only with that login.** The worker adds a DuckDB secret for the tenant's keys,
  SCOPEd to `s3://tenants/tenant_<id>/`, for that render. An internal render has no tenant files. A staff
  preview "as tenant X" uses X's login too, so the preview matches what X sees.
- **Staff access:** people (as with `team_writer` for the schemas) get Read, Write and List on `tenants`, to
  upload. Apps get none. Pipelines get Read, and Write if they're to export to tenants.
- **Leaving tenants:** when a tenant goes inactive its login is deleted at once. Its files are kept for now;
  how long, and who deletes them, is a retention decision (below).

## Making tenants whole: `playgroundctl sync-tenants`

One step makes every active tenant complete, and tidies up the rest:

1. For each active tenant in `entitlements.tenants`: `ensure_tenant` (the schema, now from the start, not
   only when a pipeline writes), the folder marker, and the S3 login with its keys in OpenBao.
2. For each inactive or deleted tenant: delete its S3 login (its tokens already stop working).
3. It runs as a CronJob every few minutes, and after demo setup. Within minutes of a pipeline adding a
   tenant, the tenant has both.
4. `task check` (m11) deletes the tenants it makes. Today it leaves them behind.

## Tenants have different files

Tenants won't all have the same files, so widgets must expect that.

- **`tenant_files()`:** the files the rendering tenant has (names, sizes, dates). **`tenant_file("fleet.csv")`**
  gives its path, for `query("duckdb", ...)`. Raises a tenant-facing "no data" error when the tenant
  doesn't have it.
- **A widget can say what files it needs:** `@widget(tenant=True, tenant_files=["fleet.csv"])`.
  - Tenants without those files aren't offered it. The gallery's tenant page and the dashboard rules show
    why.
  - A render for such a tenant answers like an ungranted widget, not with an error.
- **Joining is not limited:** a tenant render's DuckDB has curated, the tenant's own files and its schema
  (`query("tenant", ...)`). A widget can enrich a tenant's file with our data (join their depot list to our
  location measurements). The existing output checks still apply: ids outside the tenant's grants drop the
  render.

## Staff upload

- **JupyterLab:** the bucket panels list `tenants`, one folder per tenant.
- **Helper:** `tenant_path("demo:summit-logistics", "fleet.csv")` gives the `playground://` path, for
  `df.to_parquet(...)` and for uploads from a notebook.
- **Gallery (later):** the tenant page lists the tenant's files, and could take uploads.

## Demo

- **Summit Logistics:** a fleet list (vehicles, depots).
- **Harbor Foods:** a store list with its own targets.
- **A tenant widget that joins each tenant's file to the demo data.** For example, actual visits against the
  tenant's own targets per location. It shows on the M360 tenant pages, and Harbor Foods finally has data of
  its own.
- **Shown both ways:** each tenant sees only its own file. A tenant without the file isn't offered the widget.

## Steps

1. Platform: the `tenants` bucket, S3 logins per tenant and `sync-tenants` with its CronJob. The m11 check
   that tenant A can't read or list B's folder, and cleans up after itself.
2. SDK and widget server: the tenant DuckDB secret per render, `tenant_files()` and `tenant_file()`,
   `@widget(tenant_files=...)` and offering by files, `tenant_path()` for staff.
3. Demo: the two tenants' files, uploaded by demo setup, and the joining widget on the M360 tenant pages.
4. Gallery: the tenant page lists files (upload later).

## Open questions

- **Retention:** how long a departed tenant's files are kept, and whether deleting them is a playgroundctl
  command or a job.
- **Who writes:** may every person upload to every tenant, or only a staff group?
- **Formats:** CSV, Parquet and Excel to start (DuckDB reads all three here). What about size limits?
- **Audit:** do uploads need a record of who put what where, beyond SeaweedFS's own logs?
