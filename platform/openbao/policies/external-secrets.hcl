# External Secrets Operator's own identity: syncs platform secrets from KV.
path "kv/data/*" {
  capabilities = ["read"]
}
path "kv/metadata/*" {
  capabilities = ["read", "list"]
}

# The Anthropic key is only readable as the MLflow gateway's service account
# (a namespaced SecretStore that logs in with role `mlflow-gateway`).
path "kv/data/playground/anthropic" {
  capabilities = ["deny"]
}
path "kv/metadata/playground/anthropic" {
  capabilities = ["deny"]
}
