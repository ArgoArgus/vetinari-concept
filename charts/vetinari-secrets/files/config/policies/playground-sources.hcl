# Outside sources and stores registered with `playgroundctl add-source` /
# `add-store`: their fixed read-only logins, and the list of what exists.
path "kv/data/playground/sources/*"   { capabilities = ["read"] }
path "kv/data/playground/stores/*"    { capabilities = ["read"] }
path "kv/metadata/playground/sources" { capabilities = ["list"] }
path "kv/metadata/playground/sources/" { capabilities = ["list"] }
path "kv/metadata/playground/stores"  { capabilities = ["list"] }
path "kv/metadata/playground/stores/" { capabilities = ["list"] }

# Public settings every identity may read (the Mapbox browser token for basemaps).
path "kv/data/playground/public/*" { capabilities = ["read"] }
