"""Hardening for the hosted research API: request-size cap, per-client rate limits, security headers.

All in-process (no external store): fine for one free Render instance. Limits reset on restart.
"""
from __future__ import annotations

import time
from collections import OrderedDict

from fastapi import HTTPException, Request

MAX_BODY_BYTES = 16 * 1024 * 1024  # one photo (pipeline cap 15 MB) plus form overhead


class BodySizeLimit:
    """Reject oversized requests before the multipart parser spools them to disk."""

    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES):
        self.app, self.max = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        for k, v in scope.get("headers", []):
            if k == b"content-length":
                try:
                    if int(v) > self.max:
                        return await _reject(send, 413, b"Request too large")
                except ValueError:
                    return await _reject(send, 400, b"Bad Content-Length")
        seen = 0

        async def limited():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > self.max:
                    raise _TooLarge()
            return msg

        try:
            await self.app(scope, limited, send)
        except _TooLarge:
            await _reject(send, 413, b"Request too large")


class _TooLarge(Exception):
    pass


async def _reject(send, status: int, body: bytes) -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"text/plain"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


class SecurityHeaders:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def wrapped(msg):
            if msg["type"] == "http.response.start":
                h = list(msg.get("headers", []))
                h += [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"),
                      (b"referrer-policy", b"no-referrer"), (b"cross-origin-resource-policy", b"cross-origin"),
                      (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")]
                if scope.get("path", "").startswith("/api/analyze"):
                    h.append((b"cache-control", b"no-store"))
                msg = {**msg, "headers": h}
            await send(msg)

        await self.app(scope, receive, wrapped)


class RateLimiter:
    """Token bucket per client key. `rate` requests per `per` seconds, burst = rate."""

    def __init__(self, rate: int, per: float, max_keys: int = 10_000):
        self.rate, self.per, self.max_keys = rate, per, max_keys
        self.buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        tokens, last = self.buckets.pop(key, (float(self.rate), now))
        tokens = min(self.rate, tokens + (now - last) * self.rate / self.per)
        ok = tokens >= 1
        self.buckets[key] = (tokens - 1 if ok else tokens, now)
        while len(self.buckets) > self.max_keys:
            self.buckets.popitem(last=False)
        return ok


def client_key(request: Request) -> str:
    # uvicorn --proxy-headers (with Render's proxy trusted) has already resolved the client address.
    return request.client.host if request.client else "unknown"


def enforce(limiter: RateLimiter, request: Request) -> None:
    if not limiter.allow(client_key(request)):
        raise HTTPException(429, "Too many requests. Please wait a minute and try again.")
