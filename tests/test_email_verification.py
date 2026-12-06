"""v17: email verification on sign-up.

Covers the full flow (register -> code -> verify -> login works),
login blocked before verification, wrong/expired/reused code
rejection, the 5-guess burn, resend (generic replies, cooldown, and
the SMTP-on email path proven against the fake SMTP server from
conftest — no real mail is sent), and the SMTP-off on-screen-code
fallback. Mirrors the v11 password-reset tests.
"""
import os
import re
from datetime import datetime, timedelta, timezone

from app.database import SessionLocal
from app.models import EmailVerification, User

GENERIC = "If an account exists for that email and it still needs verification, a new code has been sent."


def _email():
    return f"verify_{os.urandom(4).hex()}@example.com"


def _register(client, email=None, password="password123"):
    email = email or _email()
    r = client.post("/api/v1/auth/register", json={"name": "Verify", "email": email, "password": password})
    assert r.status_code == 201, r.text
    return email, r.json()


def _login(client, email, password="password123"):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _row_for(user_id):
    db = SessionLocal()
    row = (
        db.query(EmailVerification)
        .filter(EmailVerification.user_id == user_id)
        .order_by(EmailVerification.created_at.desc())
        .first()
    )
    db.close()
    return row


def test_register_returns_code_when_no_smtp(client):
    email, body = _register(client)
    assert body["email_verified"] is False
    assert body["email_sent"] is False
    assert body["code"] is not None and re.fullmatch(r"\d{6}", body["code"])
    # No session cookie yet: the account exists but cannot sign in.
    assert client.get("/api/v1/auth/me").status_code == 401


def test_register_verify_login_happy_path(client):
    email, body = _register(client)
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": body["code"]})
    assert r.status_code == 200, r.text
    assert r.json()["email"] == email
    assert client.get("/api/v1/auth/me").status_code == 200
    db = SessionLocal()
    user = db.query(User).filter(User.email == email).first()
    assert user.email_verified is True
    db.close()
    # And the code cannot be used twice.
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": body["code"]})
    assert r.status_code == 400, r.text


def test_login_blocked_before_verification(client):
    email, body = _register(client)
    r = _login(client, email)
    assert r.status_code == 403, r.text
    assert "verify" in r.json()["detail"].lower()
    # Wrong password is still a plain 401 — the block only applies
    # once the password is right.
    r = _login(client, email, "wrongpassword")
    assert r.status_code == 401
    # After verifying, the same login works.
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": body["code"]})
    assert r.status_code == 200, r.text
    assert _login(client, email).status_code == 200


def test_verify_wrong_code_rejected(client):
    email, body = _register(client)
    assert body["code"] != "000000"
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": "000000"})
    assert r.status_code == 400, r.text
    # The real code still works afterwards.
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": body["code"]})
    assert r.status_code == 200, r.text


def test_verify_code_without_email_rejected(client):
    email, body = _register(client)
    r = client.post("/api/v1/auth/verify-email", json={"token": body["code"]})
    assert r.status_code == 400, r.text
    assert "email" in r.json()["detail"].lower()


def test_verify_expired_code_rejected(client):
    email, body = _register(client)
    db = SessionLocal()
    row = db.query(EmailVerification).filter(EmailVerification.user_id == body["id"]).first()
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    db.close()
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": body["code"]})
    assert r.status_code == 400, r.text


def test_verify_code_burns_after_five_wrong_guesses(client):
    from app.middleware import reset_rate_limit_state

    email, body = _register(client)
    for _ in range(5):
        r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": "000000"})
        assert r.status_code == 400, r.text
    # The 6th attempt for this email would hit the rate limit, so
    # clear it: the 400 below must come from the burnt code, not the limiter.
    reset_rate_limit_state()
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": body["code"]})
    assert r.status_code == 400, r.text
    assert _login(client, email).status_code == 403


def test_verify_wrong_guesses_do_not_burn_other_users(client):
    from app.middleware import reset_rate_limit_state

    email_a, body_a = _register(client)
    email_b, body_b = _register(client)
    for _ in range(5):
        client.post("/api/v1/auth/verify-email", json={"email": email_a, "token": "000000"})
    reset_rate_limit_state()
    # A's code is burnt; B's still works.
    r = client.post("/api/v1/auth/verify-email", json={"email": email_a, "token": body_a["code"]})
    assert r.status_code == 400, r.text
    r = client.post("/api/v1/auth/verify-email", json={"email": email_b, "token": body_b["code"]})
    assert r.status_code == 200, r.text


def test_resend_unknown_email_is_generic(client):
    r = client.post("/api/v1/auth/resend-verification", json={"email": "nobody@example.com"})
    assert r.status_code == 200, r.text
    assert r.json()["message"] == GENERIC
    assert r.json()["email_sent"] is False
    assert r.json()["code"] is None


def test_resend_verified_user_is_generic(client):
    email, body = _register(client)
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": body["code"]})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/auth/resend-verification", json={"email": email})
    assert r.status_code == 200, r.text
    assert r.json()["message"] == GENERIC
    assert r.json()["code"] is None


def test_resend_no_smtp_issues_fresh_code_each_time(client):
    email, first = _register(client)
    second = client.post("/api/v1/auth/resend-verification", json={"email": email}).json()
    assert second["code"] and second["code"] != first["code"]
    # Only the latest code works.
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": first["code"]})
    assert r.status_code == 400, r.text
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": second["code"]})
    assert r.status_code == 200, r.text


def test_smtp_sends_verification_email_and_link_verifies(client, smtp_settings):
    email, body = _register(client)
    assert body["email_sent"] is True
    assert body["code"] is None
    assert len(smtp_settings.messages) == 1
    msg = smtp_settings.messages[0]
    assert "Subject: Verify your ORION email" in msg
    assert email in msg
    m = re.search(r"verify-email\?token=(\S+)", msg)
    assert m, msg
    token = m.group(1)
    assert re.search(r"\b\d{6}\b", msg), msg
    # The emailed link works without the email (the token identifies it).
    r = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert r.status_code == 200, r.text
    assert _login(client, email).status_code == 200


def test_smtp_resend_cooldown_sends_only_one_email(client, smtp_settings):
    email, body = _register(client)
    assert len(smtp_settings.messages) == 1
    again = client.post("/api/v1/auth/resend-verification", json={"email": email}).json()
    assert again["email_sent"] is True
    assert again["code"] is None
    assert len(smtp_settings.messages) == 1


def test_register_existing_email_still_rejected(client):
    email, body = _register(client)
    r = client.post("/api/v1/auth/register", json={"name": "Again", "email": email, "password": "password123"})
    assert r.status_code == 400, r.text
