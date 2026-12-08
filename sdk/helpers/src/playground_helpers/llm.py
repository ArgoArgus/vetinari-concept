"""The shared LLM path: MLflow's gateway in local-infra (the gateway built into `mlflow server`).

The gateway holds the provider key; callers need no credentials. Endpoints, named as the model:

- chat-default: Claude, or the stub when the demo has no key (llm_chat, llm_client)
- claude-haiku-5-5: the same model for marimo's cell features, generate and edit (the gateway's
  Anthropic passthrough)
- chat-marimo: the same model for marimo's chat panel (the gateway's OpenAI passthrough, to
  Anthropic's OpenAI-compatible API), or the stub

Calls go to the gateway's OpenAI-compatible API at <gateway>/gateway/mlflow/v1.
"""

from __future__ import annotations

import time
import warnings
from typing import Any

import requests

from . import _config

SAMPLING_PARAMS = frozenset({"temperature", "top_p", "top_k"})
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
ATTEMPTS = 4
BACKOFF = 2.0     # seconds, doubled per attempt; a 429 waits for Retry-After when given
TIMEOUT = 120
API = "/gateway/mlflow/v1"


def api_url(path: str = "") -> str:
    """The gateway's OpenAI-compatible API (chat completions, models)."""
    return f"{_config.gateway_uri()}{API}{path}"


def _retry_after(resp: requests.Response) -> float | None:
    try:
        value = resp.headers.get("Retry-After")
        return float(value) if value is not None else None
    except ValueError:
        return None


def _chat_completion(payload: dict) -> dict:
    delay = BACKOFF
    for attempt in range(1, ATTEMPTS + 1):
        resp = requests.post(api_url("/chat/completions"), json=payload, timeout=TIMEOUT)
        if resp.status_code in RETRY_STATUS and attempt < ATTEMPTS:
            time.sleep(min(_retry_after(resp) or delay, 60.0))
            delay *= 2
            continue
        resp.raise_for_status()
        return resp.json()
    raise AssertionError("unreachable")


def _messages(messages) -> list[dict]:
    if isinstance(messages, str):
        return [{"role": "user", "content": messages}]
    return list(messages)


def llm_chat(messages, endpoint: str = "chat-default", *, raw: bool = False, **params: Any):
    """Send a chat to a gateway endpoint and return the reply text.

    `messages` is a string (one user turn) or OpenAI-style message dicts,
    including a `system` message. Extra keyword arguments go to the endpoint
    as-is (for example `max_tokens=64`, `stop=[...]`).

    Defaults chosen for short, cheap calls:
    - no sampling parameters are sent: current Claude models answer a 400 to
      any non-default temperature, top_p or top_k, so those arguments are
      dropped with a warning. Steer with the prompt instead.
    - thinking is off (`{"type": "disabled"}`): the demo's Claude model thinks
      by default and its thinking counts toward max_tokens. Pass
      `thinking={"type": "adaptive"}` to turn it back on.

    `raw=True` returns the gateway's whole response (choices, model, usage).
    Retries on 429 and 5xx with backoff.
    """
    dropped = sorted(SAMPLING_PARAMS.intersection(params))
    if dropped:
        warnings.warn(f"llm_chat: not sending {', '.join(dropped)}: Claude rejects non-default sampling "
                      "parameters; steer with the prompt instead", stacklevel=2)
    payload = {"model": endpoint, "messages": _messages(messages),
               **{k: v for k, v in params.items() if k not in SAMPLING_PARAMS}}
    payload.setdefault("thinking", {"type": "disabled"})
    resp = _chat_completion(payload)
    if raw:
        return resp
    choices = resp.get("choices") or [{}]
    return (choices[0].get("message") or {}).get("content") or ""


def llm_client():
    """An OpenAI client pointed at the gateway's OpenAI-compatible API.

    The model name is the endpoint name:

        client = llm_client()
        client.chat.completions.create(model="chat-default", messages=[...])

    Needs the `openai` package (installed in the notebook image).
    """
    from openai import OpenAI

    return OpenAI(base_url=api_url(), api_key="unused-the-gateway-holds-the-key", max_retries=ATTEMPTS - 1)


def llm_endpoints() -> list[str]:
    """The gateway's endpoint names."""
    r = requests.get(api_url("/models"), timeout=15)
    r.raise_for_status()
    return sorted(m["id"] for m in r.json().get("data", []))
