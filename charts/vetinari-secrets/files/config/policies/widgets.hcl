# The widget server (service account vetinari/widgets): read-only, but wider than
# apps. Widgets may read every source and store (through their fixed read-only
# logins) and curated; not `team` and not anyone's own schema or bucket.
path "db-sandbox/static-creds/widgets_reader"       { capabilities = ["read"] }
# The dashboards' writer (the gallery's builder saves and publishes through it): the dashboards tables only.
path "db-sandbox/static-creds/dashboards_writer"    { capabilities = ["read"] }
path "kv/data/playground/services/s3/widgets"       { capabilities = ["read"] }
path "kv/data/playground/sources/*"                 { capabilities = ["read"] }
path "kv/data/playground/stores/*"                  { capabilities = ["read"] }
path "kv/metadata/playground/sources"               { capabilities = ["list"] }
path "kv/metadata/playground/sources/"              { capabilities = ["list"] }
path "kv/metadata/playground/stores"                { capabilities = ["list"] }
path "kv/metadata/playground/stores/"               { capabilities = ["list"] }

# Embed keys (written by playgroundctl add-embed), checked on every API call.
path "kv/data/playground/widgets/embeds/*"          { capabilities = ["read"] }
path "kv/metadata/playground/widgets/embeds"        { capabilities = ["list"] }
path "kv/metadata/playground/widgets/embeds/"       { capabilities = ["list"] }

# Public settings every identity may read (the Mapbox browser token for basemaps).
path "kv/data/playground/public/*" { capabilities = ["read"] }

# Tenant tokens: the signing key, the tenant embeds' secret hashes and the
# issued tokens (written by playgroundctl; see the server's tenancy.py).
path "kv/data/playground/widgets/tenancy"           { capabilities = ["read"] }

# Each tenant's S3 login (playgroundctl sync-tenants): a tenant render reads that tenant's own files with it,
# and the gallery lists them. Each reaches only its tenant's folder of the tenants bucket.
path "kv/data/playground/tenants/+/s3"              { capabilities = ["read"] }
