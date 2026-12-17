#!/usr/bin/env bash
# Every current tenant's schema, folder of files (tenants/tenant_<id>/) and the S3 login that reads only that
# folder; tenants that aren't current lose their login (docs/tenant-storage-plan.md). After every upgrade and,
# from the CronJob of the same name, every few minutes: a tenant a pipeline adds is complete within minutes.
set -euo pipefail
playgroundctl sync-tenants
