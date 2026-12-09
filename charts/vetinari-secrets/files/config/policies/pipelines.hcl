# Dagster runs (service account vetinari/dagster-run): their own sandbox login and
# S3 keys.
path "db-sandbox/static-creds/pipelines"            { capabilities = ["read"] }
path "kv/data/playground/services/s3/pipelines"     { capabilities = ["read"] }
# Outside sources and stores registered with playgroundctl (fixed read-only logins).
path "kv/data/playground/sources/*"                 { capabilities = ["read"] }
path "kv/data/playground/stores/*"                  { capabilities = ["read"] }
path "kv/metadata/playground/sources"               { capabilities = ["list"] }
path "kv/metadata/playground/sources/"              { capabilities = ["list"] }
path "kv/metadata/playground/stores"                { capabilities = ["list"] }
path "kv/metadata/playground/stores/"               { capabilities = ["list"] }

# Public settings every identity may read (the Mapbox browser token for basemaps).
path "kv/data/playground/public/*" { capabilities = ["read"] }
