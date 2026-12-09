# marimo apps (service account vetinari/marimo-apps): their own sandbox login and
# S3 keys (curated and team), and the outside sources and stores, so apps can be
# shared internally on live data.
path "db-sandbox/static-creds/apps_reader"          { capabilities = ["read"] }
path "kv/data/playground/services/s3/apps"          { capabilities = ["read"] }
# Outside sources and stores registered with playgroundctl (fixed read-only logins).
path "kv/data/playground/sources/*"                 { capabilities = ["read"] }
path "kv/data/playground/stores/*"                  { capabilities = ["read"] }
path "kv/metadata/playground/sources"               { capabilities = ["list"] }
path "kv/metadata/playground/sources/"              { capabilities = ["list"] }
path "kv/metadata/playground/stores"                { capabilities = ["list"] }
path "kv/metadata/playground/stores/"               { capabilities = ["list"] }

# Public settings every identity may read (the Mapbox browser token for basemaps).
path "kv/data/playground/public/*" { capabilities = ["read"] }
