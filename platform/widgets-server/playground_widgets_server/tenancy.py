"""Tenant tokens: how a page proves which tenant it shows widgets for.

An embed marked `tenant` (playgroundctl add-embed --tenant) answers only with
a valid token, and every render, lookup and map tile is then scoped to that
token's tenant (playground_helpers.widgets._scope).

A token is `<payload>.<signature>`: base64url JSON {v, t (tenant), a (embed),
iat, exp, jti, iss} and an HMAC-SHA256 over it with the platform's signing
key. Two issuers:

- app: a web app's backend (where its users sign in) calls POST /api/v1/tenant-token
  with its embed's server secret and the signed-in user's tenant, and hands
  the 10-minute token to its page. The secret never reaches a browser.
- issued: `playgroundctl tenant-token` for pages without a backend (a report
  for a customer): long-lived, recorded by jti, revocable with
  `playgroundctl revoke-token`.

The signing key, the embeds' secret hashes and the issued tokens live in
OpenBao KV playground/widgets/tenancy (written by playgroundctl, read here
every 15 seconds).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import dataclass

log = logging.getLogger("widgets.tenancy")
KV = "kv/data/playground/widgets/tenancy"
TTL = 15.0
APP_TOKEN_SECONDS = 600
LEEWAY = 30


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(key: bytes, claims: dict) -> str:
    payload = _b64(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode())
    return payload + "." + _b64(hmac.new(key, payload.encode(), hashlib.sha256).digest())


class TokenError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class State:
    key: bytes = b""
    secret_hashes: dict = None       # embed -> sha256 hex of its server secret
    tokens: dict = None              # jti -> {tenant, embed, exp, note, created}


class Tenancy:
    def __init__(self):
        self.state = State(b"", {}, {})
        self.loaded = 0.0
        self.lock = asyncio.Lock()

    def _load(self) -> State:
        from playground_helpers import _bao

        try:
            d = _bao.read(KV)["data"]["data"]
        except _bao.PlaygroundError:
            d = {}
        key = base64.b64decode(d["signing_key"]) if d.get("signing_key") else b""
        return State(key, dict(d.get("secrets") or {}), dict(d.get("tokens") or {}))

    async def refresh(self, force: bool = False) -> State:
        async with self.lock:
            if force or time.time() - self.loaded > TTL:
                try:
                    self.state = await asyncio.to_thread(self._load)
                except Exception as e:      # keep the last good state if OpenBao hiccups
                    log.warning("can't read tenancy settings: %s", e)
                self.loaded = time.time()
        return self.state

    async def check_secret(self, embed: str, secret: str) -> bool:
        st = await self.refresh()
        want = st.secret_hashes.get(embed)
        got = hashlib.sha256((secret or "").encode()).hexdigest()
        return bool(want) and hmac.compare_digest(want, got)

    async def mint(self, embed: str, tenant: str, seconds: int = APP_TOKEN_SECONDS) -> tuple[str, int]:
        st = await self.refresh()
        if not st.key:
            raise TokenError("tenancy_unconfigured", "tenant tokens aren't set up (playgroundctl sync-tenancy)")
        now = int(time.time())
        claims = {"v": 1, "t": tenant, "a": embed, "iat": now, "exp": now + seconds, "jti": secrets.token_hex(8),
                  "iss": "app"}
        return sign(st.key, claims), claims["exp"]

    async def verify(self, token: str, embed: str) -> dict:
        """The token's claims, if it is genuine, current, for this embed and (if issued) not revoked."""
        st = await self.refresh()
        try:
            payload, sig = token.split(".", 1)
            if not st.key or not hmac.compare_digest(
                    _b64(hmac.new(st.key, payload.encode(), hashlib.sha256).digest()), sig):
                raise ValueError("signature")
            claims = json.loads(_unb64(payload))
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
            raise TokenError("bad_token", "the tenant token isn't valid") from None
        now = time.time()
        if claims.get("exp", 0) + LEEWAY < now:
            raise TokenError("token_expired", "the tenant token has expired")
        if claims.get("a") != embed:
            raise TokenError("bad_token", "the tenant token was issued for another embed")
        if claims.get("iss") == "issued":
            entry = st.tokens.get(claims.get("jti", ""))
            if entry is None:      # revoked (or OpenBao lost it): look again before refusing
                st = await self.refresh(force=True)
                entry = st.tokens.get(claims.get("jti", ""))
            if entry is None or entry.get("tenant") != claims.get("t"):
                raise TokenError("token_revoked", "the tenant token has been revoked")
        elif claims.get("iss") != "app" or claims.get("exp", 0) - claims.get("iat", 0) > APP_TOKEN_SECONDS + 60:
            raise TokenError("bad_token", "the tenant token isn't valid")
        return claims


def bearer(request) -> str | None:
    h = request.headers.get("authorization") or ""
    return h[7:].strip() if h.lower().startswith("bearer ") else None
