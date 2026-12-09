"""Tenant tokens: minted for one embed, refused when forged, expired, for another embed, or revoked."""

import asyncio
import time

import pytest

from playground_widgets_server import tenancy as t

KEY = b"k" * 32


@pytest.fixture
def tn(monkeypatch):
    x = t.Tenancy()
    x.state = t.State(KEY, {}, {})
    x.loaded = time.time()                        # fresh: no OpenBao read
    monkeypatch.setattr(x, "_load", lambda: x.state)
    return x


def run(coro):
    return asyncio.run(coro)


def test_a_minted_token_verifies_for_its_embed_only(tn):
    token, exp = run(tn.mint("demo", "playground:demo-brewing"))
    claims = run(tn.verify(token, "demo"))
    assert claims["t"] == "playground:demo-brewing" and claims["exp"] == exp
    with pytest.raises(t.TokenError) as e:
        run(tn.verify(token, "another-embed"))
    assert e.value.code == "bad_token"


def test_forged_and_expired_tokens_are_refused(tn):
    token, _ = run(tn.mint("demo", "playground:demo-brewing"))
    payload, sig = token.split(".")
    with pytest.raises(t.TokenError, match="isn't valid"):
        run(tn.verify(payload + "." + sig[::-1], "demo"))
    with pytest.raises(t.TokenError, match="isn't valid"):
        run(tn.verify(t.sign(b"another key", {"t": "x", "a": "demo", "iss": "app", "iat": 0, "exp": 2**40}), "demo"))
    now = int(time.time())
    old = t.sign(KEY, {"v": 1, "t": "x", "a": "demo", "iat": now - 3600, "exp": now - 3600 + 600, "jti": "j", "iss": "app"})
    with pytest.raises(t.TokenError) as e:
        run(tn.verify(old, "demo"))
    assert e.value.code == "token_expired"
    # an "app" token can't be made long-lived by its own claims
    long = t.sign(KEY, {"v": 1, "t": "x", "a": "demo", "iat": now, "exp": now + 86400, "jti": "j", "iss": "app"})
    with pytest.raises(t.TokenError, match="isn't valid"):
        run(tn.verify(long, "demo"))


def test_issued_tokens_stop_working_once_revoked(tn):
    now = int(time.time())
    issued = t.sign(KEY, {"v": 1, "t": "x", "a": "demo", "iat": now, "exp": now + 86400, "jti": "j1", "iss": "issued"})
    tn.state.tokens["j1"] = {"tenant": "x", "embed": "demo"}
    assert run(tn.verify(issued, "demo"))["jti"] == "j1"
    del tn.state.tokens["j1"]                     # revoked
    with pytest.raises(t.TokenError) as e:
        run(tn.verify(issued, "demo"))
    assert e.value.code == "token_revoked"


def test_server_secrets_are_compared_by_hash(tn):
    import hashlib
    tn.state.secret_hashes["demo"] = hashlib.sha256(b"pgs_right").hexdigest()
    assert run(tn.check_secret("demo", "pgs_right"))
    assert not run(tn.check_secret("demo", "pgs_wrong")) and not run(tn.check_secret("other", "pgs_right"))
