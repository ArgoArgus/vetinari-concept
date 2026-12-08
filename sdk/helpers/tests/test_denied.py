"""When OpenBao refuses a read, the message says what the code's identity may read (apps above all:
their authors can't see the app server's log)."""

import pytest

from playground_helpers import _bao, _config


@pytest.fixture
def refused(monkeypatch, requests_mock):
    monkeypatch.setattr(_bao, "token", lambda: "t")
    requests_mock.get(f"{_config.bao_addr()}/v1/kv/data/playground/sources/warehouse", status_code=403)


@pytest.mark.parametrize("mode, says", [
    ("app", "An app reads sources, stores, and the curated and team"),
    ("widget", "not team, nor anyone's own schema or bucket"),
    ("pipeline", "writes curated"),
    ("notebook", "restart your server"),
])
def test_the_message_fits_where_the_code_runs(refused, monkeypatch, mode, says):
    monkeypatch.setenv("PLAYGROUND_MODE", mode)
    with pytest.raises(_bao.PlaygroundError, match=says):
        _bao.read("kv/data/playground/sources/warehouse")
