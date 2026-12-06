"""v17: production hardening.

Docs off in production, auth rate limiting, secure cookies over
HTTPS, security headers, CORS behaviour, and the health endpoint
(including the database-down case). The app is built by create_app(),
so the production behaviour is checked on a freshly built app with
the settings changed — not by trusting the config alone.
"""
import os

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app, create_app


def test_docs_available_locally(client):
    r = client.get("/docs")
    assert r.status_code == 200, r.text
    r = client.get("/openapi.json")
    assert r.status_code == 200, r.text


def test_docs_disabled_in_production(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    with TestClient(create_app()) as prod:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert prod.get(path).status_code == 404, path
        # The app itself still works in production.
        r = prod.get("/api/health")
        assert r.status_code == 200, r.text


def test_rate_limit_trips_after_five_login_attempts(client):
    email = f"rl_{os.urandom(4).hex()}@example.com"
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"email": email, "password": "wrongpassword"})
        assert r.status_code == 401, r.text
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "wrongpassword"})
    assert r.status_code == 429, r.text
    assert "too many attempts" in r.json()["detail"].lower()
    # Another email is untouched by this account's limit.
    other = f"rl_{os.urandom(4).hex()}@example.com"
    r = client.post("/api/v1/auth/login", json={"email": other, "password": "wrongpassword"})
    assert r.status_code == 401, r.text


def test_rate_limit_trips_on_register_too(client):
    email = f"rl_{os.urandom(4).hex()}@example.com"
    for _ in range(5):
        r = client.post("/api/v1/auth/register",
                        json={"name": "R", "email": email, "password": "password123"})
        # First creates the account (201); the rest are duplicates (400).
        assert r.status_code in (201, 400), r.text
    r = client.post("/api/v1/auth/register",
                    json={"name": "R", "email": email, "password": "password123"})
    assert r.status_code == 429, r.text


def test_secure_cookie_only_over_https(client, monkeypatch):
    monkeypatch.setattr(settings, "app_url", "https://orion.example.com")
    email = f"sec_{os.urandom(4).hex()}@example.com"
    r = client.post("/api/v1/auth/register", json={"name": "S", "email": email, "password": "password123"})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": r.json()["code"]})
    assert r.status_code == 200, r.text
    cookie = r.headers.get("set-cookie", "")
    assert "Secure" in cookie, cookie
    assert "HttpOnly" in cookie, cookie
    assert "SameSite=lax" in cookie, cookie

    monkeypatch.setattr(settings, "app_url", "http://localhost:8000")
    email2 = f"sec_{os.urandom(4).hex()}@example.com"
    r = client.post("/api/v1/auth/register", json={"name": "S", "email": email2, "password": "password123"})
    r = client.post("/api/v1/auth/verify-email", json={"email": email2, "token": r.json()["code"]})
    assert r.status_code == 200, r.text
    cookie = r.headers.get("set-cookie", "")
    assert "Secure" not in cookie, cookie
    assert "HttpOnly" in cookie, cookie


def test_security_headers_present(client):
    r = client.get("/api/health")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    r = client.get("/")
    assert r.headers.get("x-content-type-options") == "nosniff"


def test_health_ok(client):
    for path in ("/api/health", "/api/v1/health"):
        r = client.get(path)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True
        assert body["database"] == "ok"
        assert body["app"] == "ORION"


def test_health_503_when_database_down(client, monkeypatch):
    import app.database

    class BrokenEngine:
        def connect(self):
            raise RuntimeError("database is down")

    monkeypatch.setattr(app.database, "engine", BrokenEngine())
    r = client.get("/api/health")
    assert r.status_code == 503, r.text
    assert r.json()["ok"] is False
    assert r.json()["database"] == "unreachable"


def test_cors_preflight_when_origins_configured(monkeypatch):
    monkeypatch.setattr(settings, "cors_origins", "https://orion.example.com")
    with TestClient(create_app()) as prod:
        r = prod.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "https://orion.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert r.status_code == 200, r.text
        assert r.headers.get("access-control-allow-origin") == "https://orion.example.com"


def test_no_cors_headers_by_default(client):
    r = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "https://orion.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in r.headers
