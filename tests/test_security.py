"""Hosted-API hardening: size cap, rate limit, headers, no docs in public mode."""
from fastapi.testclient import TestClient

from backend.api import main
from backend.api.security import MAX_BODY_BYTES, RateLimiter

c = TestClient(main.app)


def test_oversized_upload_rejected_before_parsing():
    r = c.post("/api/analyze", content=b"x" * (MAX_BODY_BYTES + 10),
               headers={"content-type": "multipart/form-data; boundary=zz"})
    assert r.status_code == 413


def test_security_headers_present():
    r = c.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_rate_limiter_token_bucket():
    rl = RateLimiter(rate=3, per=60)
    assert [rl.allow("a", now=0) for _ in range(4)] == [True, True, True, False]
    assert rl.allow("b", now=0)          # other clients unaffected
    assert rl.allow("a", now=20.1)       # one token back after per/rate seconds


def test_predict_rate_limited(monkeypatch):
    monkeypatch.setattr(main, "PREDICT_LIMIT", RateLimiter(rate=2, per=60))
    body = {"hex": "#a59f5b"}
    codes = [c.post("/api/predict", json=body).status_code for _ in range(3)]
    assert codes[-1] == 429


def test_cors_rejects_unknown_origin():
    r = c.options("/api/analyze", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}
