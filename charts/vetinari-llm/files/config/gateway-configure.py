"""The gateway's endpoints, set through MLflow's own store API. Runs inside the gateway pod:

    kubectl -n vetinari exec -i deploy/mlflow-gateway -- python - <claude|stub> < gateway-configure.py

(the setup job gateway-config of charts/vetinari-llm). Idempotent: what exists is updated, so it can run at every start.
In Claude mode the key is read here, from the file the pod mounts (the `anthropic` Secret); it never
leaves the pod and is stored encrypted in the gateway's database (MLFLOW_CRYPTO_KEK_PASSPHRASE).

Endpoints (the model name callers send), all claude-haiku-5-5:
- chat-default: llm_chat() (notebooks, pipelines, widgets) and llm_client(), on the OpenAI-compatible
  route /gateway/mlflow/v1. Anthropic's native API.
- claude-haiku-5-5: marimo's "Generate with AI" and "Edit with AI" (cells), through the Anthropic
  passthrough /gateway/anthropic (the Anthropic SDK's ANTHROPIC_BASE_URL in notebook pods), which
  forwards marimo's requests as sent. Named after the model because pydantic-ai, which marimo uses,
  picks the model's abilities by name (structured output, so generated cells match their schema).
- chat-marimo: marimo's chat panel (agent mode), through the OpenAI passthrough /gateway/openai/v1
  to Anthropic's OpenAI-compatible API. The chat rebuilds its system prompt every turn (it carries
  the notebook's code) and replays earlier turns; on the native API the replayed thinking blocks
  fail Anthropic's check that they belong to the same conversation (a 400). The OpenAI format
  carries no thinking blocks, so nothing is checked.
In stub mode chat-default and chat-marimo go to the in-cluster stub; claude-haiku-5-5 has no endpoint
then (the stub doesn't speak Anthropic's API).
"""

import pathlib
import sys

from mlflow.entities.gateway_endpoint import GatewayEndpointModelConfig, GatewayModelLinkageType
from mlflow.exceptions import MlflowException
from mlflow.store.tracking.sqlalchemy_store import SqlAlchemyStore

MODE = sys.argv[1] if len(sys.argv) > 1 else "stub"
MODEL = "claude-haiku-5-5"
KEY_FILE = pathlib.Path("/secrets/anthropic/api_key")
STUB = "http://llm-stub.vetinari.svc:8080/v1"
MARIMO = MODEL                      # the endpoint name marimo's cell features send (see above)
MARIMO_CHAT = "chat-marimo"         # marimo's chat panel
COMPAT = "https://api.anthropic.com/v1"   # Anthropic's OpenAI-compatible API
RETIRED: list[str] = []             # earlier endpoint names, removed if present

store = SqlAlchemyStore("sqlite:////data/gateway.db", "/data/artifacts")


def secret(name: str, provider: str, value: dict, auth_config: dict | None) -> str:
    try:
        info = store.get_secret_info(secret_name=name)
        store.update_gateway_secret(info.secret_id, secret_value=value, auth_config=auth_config or {})
        return info.secret_id
    except MlflowException:
        return store.create_gateway_secret(name, value, provider=provider, auth_config=auth_config).secret_id


def model(name: str, secret_id: str, provider: str, model_name: str) -> str:
    found = [m for m in store.list_gateway_model_definitions() if m.name == name]
    if found:
        store.update_gateway_model_definition(found[0].model_definition_id, secret_id=secret_id,
                                              provider=provider, model_name=model_name)
        return found[0].model_definition_id
    return store.create_gateway_model_definition(name, secret_id, provider, model_name).model_definition_id


def drop_endpoint(name: str) -> None:
    try:
        store.delete_gateway_endpoint(store.get_gateway_endpoint(name=name).endpoint_id)
    except MlflowException:
        pass


def drop_model(name: str) -> None:
    for m in store.list_gateway_model_definitions():
        if m.name == name:
            store.delete_gateway_model_definition(m.model_definition_id)


def drop_secret(name: str) -> None:
    try:
        store.delete_gateway_secret(store.get_secret_info(secret_name=name).secret_id)
    except MlflowException:
        pass


def endpoint(name: str, model_definition_id: str) -> None:
    configs = [GatewayEndpointModelConfig(model_definition_id=model_definition_id,
                                          linkage_type=GatewayModelLinkageType.PRIMARY)]
    try:
        found = store.get_gateway_endpoint(name=name)
        store.update_gateway_endpoint(found.endpoint_id, model_configs=configs)
    except MlflowException:
        store.create_gateway_endpoint(name, configs)


if MODE == "claude":
    if not KEY_FILE.exists():
        sys.exit("claude mode, but the anthropic Secret isn't mounted yet (ExternalSecret still syncing?)")
    key = {"api_key": KEY_FILE.read_text().strip()}
    native = secret("anthropic", "anthropic", key, None)
    compat = secret("anthropic-openai-compatible", "openai", key, {"api_base": COMPAT})
    claude = model("claude", native, "anthropic", MODEL)
    endpoint("chat-default", claude)
    endpoint(MARIMO, claude)
    endpoint(MARIMO_CHAT, model("claude-openai-compatible", compat, "openai", MODEL))
else:
    stub = secret("stub", "openai", {"api_key": "not-a-secret-stub-mode"}, {"api_base": STUB})
    stub_model = model("stub", stub, "openai", "stub-chat")
    endpoint("chat-default", stub_model)
    endpoint(MARIMO_CHAT, stub_model)
    drop_endpoint(MARIMO)
    drop_model("claude")
    drop_model("claude-openai-compatible")
    drop_secret("anthropic")          # no key kept around in stub mode
    drop_secret("anthropic-openai-compatible")
for name in RETIRED:
    drop_endpoint(name)

for e in store.list_gateway_endpoints():
    targets = [f"{m.model_definition.provider}/{m.model_definition.model_name}"
               for m in e.model_mappings if m.model_definition]
    print(f"gateway endpoint {e.name}: {', '.join(targets)}")
