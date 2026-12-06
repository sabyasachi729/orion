"""v11: forgot-password / reset-password / change-password.

Covers the two reset paths (email when SMTP is configured, on-screen
code when it is not), token expiry/reuse/wrong-code rejection, session
invalidation on reset, and change-password. The email path is proven
against a tiny fake SMTP server that captures the message — no real
mail is sent.
"""
import os
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import PasswordReset

GENERIC = "If an account exists for that email, a password reset has been started."


def _email():
    return f"reset_{os.urandom(4).hex()}@example.com"


def _register(client, email=None, password="oldpassword123", smtp=None):
    email = email or _email()
    r = client.post("/api/v1/auth/register", json={"name": "Reset", "email": email, "password": password})
    assert r.status_code == 201, r.text
    # v17: verify through the real flow (no email configured, so the
    # code comes back on screen) — otherwise the account cannot sign in.
    code = r.json().get("code")
    if code is None and smtp is not None:
        # SMTP is configured: the verification code went to the (fake)
        # inbox instead of the screen — read it from there.
        assert len(smtp.messages) == 1, smtp.messages
        m = re.search(r"\b\d{6}\b", smtp.messages[0])
        assert m, smtp.messages[0]
        code = m.group(0)
    assert code and re.fullmatch(r"\d{6}", code), r.text
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": code})
    assert r.status_code == 200, r.text
    return email


def _forgot(client, email):
    r = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert r.status_code == 200, r.text
    return r.json()


def _login(client, email, password):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


# ------------------------------------------------------------------- tests
def test_forgot_returns_code_when_no_smtp(client):
    email = _register(client)
    body = _forgot(client, email)
    assert body["message"] == GENERIC
    assert body["email_sent"] is False
    assert body["code"] is not None and re.fullmatch(r"\d{6}", body["code"])


def test_forgot_unknown_email_is_generic(client):
    body = _forgot(client, "nobody@example.com")
    assert body["message"] == GENERIC
    assert body["email_sent"] is False
    assert body["code"] is None


def test_reset_with_code_happy_path(client):
    email = _register(client)
    code = _forgot(client, email)["code"]
    r = client.post("/api/v1/auth/reset-password", json={"token": code, "new_password": "newpassword123"})
    assert r.status_code == 200, r.text
    assert _login(client, email, "oldpassword123").status_code == 401
    assert _login(client, email, "newpassword123").status_code == 200


def test_reset_wrong_code_and_token_rejected(client):
    email = _register(client)
    code = _forgot(client, email)["code"]
    assert code != "000000"
    r = client.post("/api/v1/auth/reset-password", json={"token": "000000", "new_password": "newpassword123"})
    assert r.status_code == 400, r.text
    r = client.post("/api/v1/auth/reset-password", json={"token": "a" * 43, "new_password": "newpassword123"})
    assert r.status_code == 400, r.text
    # The real code still works afterwards (wrong guesses do not burn it
    # until 5 failed attempts).
    r = client.post("/api/v1/auth/reset-password", json={"token": code, "new_password": "newpassword123"})
    assert r.status_code == 200, r.text


def test_reset_expired_code_rejected(client):
    email = _register(client)
    code = _forgot(client, email)["code"]
    db = SessionLocal()
    row = db.query(PasswordReset).filter(PasswordReset.user_id.isnot(None)).order_by(PasswordReset.created_at.desc()).first()
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    db.close()
    r = client.post("/api/v1/auth/reset-password", json={"token": code, "new_password": "newpassword123"})
    assert r.status_code == 400, r.text


def test_reset_reused_code_rejected(client):
    email = _register(client)
    code = _forgot(client, email)["code"]
    r = client.post("/api/v1/auth/reset-password", json={"token": code, "new_password": "newpassword123"})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/auth/reset-password", json={"token": code, "new_password": "anotherpass123"})
    assert r.status_code == 400, r.text
    # The first new password is the one that works.
    assert _login(client, email, "newpassword123").status_code == 200


def test_code_burns_after_five_wrong_guesses(client):
    email = _register(client)
    code = _forgot(client, email)["code"]
    for _ in range(5):
        r = client.post("/api/v1/auth/reset-password", json={"token": "000000", "new_password": "newpassword123"})
        assert r.status_code == 400, r.text
    r = client.post("/api/v1/auth/reset-password", json={"token": code, "new_password": "newpassword123"})
    assert r.status_code == 400, r.text
    assert _login(client, email, "oldpassword123").status_code == 200


def test_reset_invalidates_all_sessions(client):
    email = _register(client)  # client is signed in (session A)
    assert client.get("/api/v1/auth/me").status_code == 200
    with TestClient(app) as other:
        assert _login(other, email, "oldpassword123").status_code == 200
        assert other.get("/api/v1/auth/me").status_code == 200
        code = _forgot(other, email)["code"]
        r = other.post("/api/v1/auth/reset-password", json={"token": code, "new_password": "newpassword123"})
        assert r.status_code == 200, r.text
        # Both old sessions are dead now.
        assert other.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401
    assert _login(client, email, "newpassword123").status_code == 200


def test_change_password_happy_path(authed):
    client, _ws = authed
    r = client.post("/api/v1/auth/change-password",
                    json={"current_password": "password123", "new_password": "brandnewpass1"})
    assert r.status_code == 200, r.text
    # Current session stays signed in.
    assert client.get("/api/v1/auth/me").status_code == 200
    with TestClient(app) as other:
        assert _login(other, client.get("/api/v1/auth/me").json()["email"], "password123").status_code == 401
        assert _login(other, client.get("/api/v1/auth/me").json()["email"], "brandnewpass1").status_code == 200


def test_change_password_wrong_current_rejected(authed):
    client, _ws = authed
    r = client.post("/api/v1/auth/change-password",
                    json={"current_password": "nottherightone", "new_password": "brandnewpass1"})
    assert r.status_code == 400, r.text
    assert client.get("/api/v1/auth/me").status_code == 200


def test_change_password_invalidates_other_sessions(authed):
    client, _ws = authed
    email = client.get("/api/v1/auth/me").json()["email"]
    with TestClient(app) as other:
        assert _login(other, email, "password123").status_code == 200
        r = client.post("/api/v1/auth/change-password",
                        json={"current_password": "password123", "new_password": "brandnewpass1"})
        assert r.status_code == 200, r.text
        assert other.get("/api/v1/auth/me").status_code == 401
        assert client.get("/api/v1/auth/me").status_code == 200


def test_smtp_sends_email_and_link_resets(client, smtp_settings):
    email = _register(client, smtp=smtp_settings)
    body = _forgot(client, email)
    assert body["email_sent"] is True
    assert body["code"] is None
    # Two emails now: the sign-up verification plus this reset.
    assert len(smtp_settings.messages) == 2
    msg = [m for m in smtp_settings.messages if "Subject: Reset your ORION password" in m][0]
    assert "Subject: Reset your ORION password" in msg
    assert email in msg
    m = re.search(r"reset-password\?token=(\S+)", msg)
    assert m, msg
    token = m.group(1)
    assert re.search(r"\b\d{6}\b", msg), msg
    # The emailed link works.
    r = client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "newpassword123"})
    assert r.status_code == 200, r.text
    assert _login(client, email, "newpassword123").status_code == 200


def test_smtp_cooldown_sends_only_one_email(client, smtp_settings):
    email = _register(client, smtp=smtp_settings)
    assert _forgot(client, email)["email_sent"] is True
    body = _forgot(client, email)
    assert body["email_sent"] is True
    assert body["code"] is None
    # One verification email (sign-up) + one reset email; the second
    # forgot request inside the cooldown sent nothing more.
    assert len(smtp_settings.messages) == 2
    assert len([m for m in smtp_settings.messages if "Reset your ORION password" in m]) == 1


def test_forgot_no_smtp_issues_fresh_code_each_time(client):
    email = _register(client)
    first = _forgot(client, email)["code"]
    second = _forgot(client, email)["code"]
    assert first and second and first != second
    # Only the latest code works.
    r = client.post("/api/v1/auth/reset-password", json={"token": first, "new_password": "newpassword123"})
    assert r.status_code == 400, r.text
    r = client.post("/api/v1/auth/reset-password", json={"token": second, "new_password": "newpassword123"})
    assert r.status_code == 200, r.text
