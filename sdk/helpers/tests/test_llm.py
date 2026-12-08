import pytest
import requests

import playground_helpers as ph
from playground_helpers import llm

CHAT_URL = "http://gateway.test:5000/gateway/mlflow/v1/chat/completions"
CHAT = {"model": "claude-haiku-5-5", "choices": [{"message": {"role": "assistant", "content": "billing"}}],
        "usage": {"prompt_tokens": 30, "completion_tokens": 2}}


@pytest.fixture
def sleeps(monkeypatch):
    calls = []
    monkeypatch.setattr(llm.time, "sleep", calls.append)
    return calls


def test_chat_returns_text_and_sends_safe_defaults(requests_mock):
    m = requests_mock.post(CHAT_URL, json=CHAT)
    assert ph.llm_chat("Label this ticket", max_tokens=16) == "billing"
    body = m.last_request.json()
    assert body["model"] == "chat-default"
    assert body["messages"] == [{"role": "user", "content": "Label this ticket"}]
    assert body["max_tokens"] == 16
    assert body["thinking"] == {"type": "disabled"}
    assert "temperature" not in body and "top_p" not in body


def test_chat_other_endpoint(requests_mock):
    m = requests_mock.post(CHAT_URL, json=CHAT)
    ph.llm_chat("x", endpoint="claude-haiku-5-5")
    assert m.last_request.json()["model"] == "claude-haiku-5-5"


def test_chat_drops_sampling_params_with_a_warning(requests_mock):
    m = requests_mock.post(CHAT_URL, json=CHAT)
    with pytest.warns(UserWarning, match="temperature, top_k, top_p"):
        assert ph.llm_chat("x", max_tokens=16, temperature=0, top_p=0.9, top_k=5) == "billing"
    body = m.last_request.json()
    assert not {"temperature", "top_p", "top_k"} & body.keys()
    assert body["max_tokens"] == 16


def test_chat_thinking_can_be_turned_on(requests_mock):
    m = requests_mock.post(CHAT_URL, json=CHAT)
    ph.llm_chat([{"role": "system", "content": "s"}, {"role": "user", "content": "u"}],
                thinking={"type": "adaptive"})
    assert m.last_request.json()["thinking"] == {"type": "adaptive"}


def test_chat_raw(requests_mock):
    requests_mock.post(CHAT_URL, json=CHAT)
    assert ph.llm_chat("x", raw=True)["usage"]["completion_tokens"] == 2


def test_chat_retries_429_and_5xx_then_succeeds(requests_mock, sleeps):
    m = requests_mock.post(CHAT_URL, [{"status_code": 429, "headers": {"Retry-After": "7"}},
                                      {"status_code": 503}, {"json": CHAT}])
    assert ph.llm_chat("x") == "billing"
    assert m.call_count == 3
    assert sleeps == [7.0, 4.0]          # Retry-After first, then backoff (doubled)


def test_chat_gives_up_after_the_last_attempt(requests_mock, sleeps):
    m = requests_mock.post(CHAT_URL, status_code=502)
    with pytest.raises(requests.HTTPError):
        ph.llm_chat("x")
    assert m.call_count == llm.ATTEMPTS


def test_chat_does_not_retry_client_errors(requests_mock, sleeps):
    m = requests_mock.post(CHAT_URL, status_code=422)
    with pytest.raises(requests.HTTPError):
        ph.llm_chat("x", max_tokens=5000)
    assert m.call_count == 1


def test_llm_client_points_at_the_gateway():
    pytest.importorskip("openai")
    c = ph.llm_client()
    assert str(c.base_url).rstrip("/") == "http://gateway.test:5000/gateway/mlflow/v1"


def test_endpoints(requests_mock):
    requests_mock.get("http://gateway.test:5000/gateway/mlflow/v1/models",
                      json={"data": [{"id": "claude-haiku-5-5"}, {"id": "chat-default"}]})
    assert ph.llm_endpoints() == ["chat-default", "claude-haiku-5-5"]
