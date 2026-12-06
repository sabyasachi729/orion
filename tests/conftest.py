"""Pytest fixtures: a fresh test database (orion_test) per session and an
authenticated TestClient with a workspace + account ready to use."""
import os
import re
import socketserver
import threading

os.environ["DATABASE_URL"] = "postgresql+psycopg://orion:orion_local_dev@localhost:5432/orion_test"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app
from app.middleware import reset_rate_limit_state


@pytest.fixture(scope="session", autouse=True)
def _db_schema():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """The auth rate limit is per (endpoint, email); a test that makes
    6 attempts for one email must see the limit, but state must never
    leak between tests."""
    reset_rate_limit_state()
    yield
    reset_rate_limit_state()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def register_verified(client, name, email, password="password123"):
    """Register + verify through the real flow (v17): sign-up returns
    the 6-digit code when no email is configured, the code is entered
    on the verify endpoint, and only then is the user signed in. The
    returned client carries the session cookie, exactly as before."""
    r = client.post("/api/v1/auth/register", json={"name": name, "email": email, "password": password})
    assert r.status_code == 201, r.text
    code = r.json().get("code")
    assert code and re.fullmatch(r"\d{6}", code), r.text
    r = client.post("/api/v1/auth/verify-email", json={"email": email, "token": code})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def authed(client):
    """Registers a fresh user, creates a workspace, returns (client, workspace_id)."""
    email = f"user_{os.urandom(4).hex()}@example.com"
    register_verified(client, "Test", email)
    r = client.post("/api/v1/workspaces", json={"name": "My Money", "type": "personal"})
    assert r.status_code == 201, r.text
    ws = r.json()["id"]
    return client, ws


# ------------------------------------------------------- fake SMTP server
# (shared by the password-reset and email-verification tests: a tiny
# server that captures the message — no real mail is ever sent.)
class _SMTPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"220 localhost fake SMTP\r\n")
        while True:
            line = self.rfile.readline()
            if not line:
                return
            upper = line.decode("utf-8", "ignore").strip().upper()
            if upper.startswith("EHLO") or upper.startswith("HELO"):
                self.wfile.write(b"250-localhost\r\n250-AUTH PLAIN LOGIN\r\n250 OK\r\n")
            elif upper.startswith("AUTH"):
                self.wfile.write(b"235 OK\r\n")
            elif upper.startswith("MAIL FROM") or upper.startswith("RCPT TO"):
                self.wfile.write(b"250 OK\r\n")
            elif upper == "DATA":
                self.wfile.write(b"354 End data\r\n")
                body = []
                while True:
                    chunk = self.rfile.readline()
                    if not chunk or chunk.strip() == b".":
                        break
                    body.append(chunk)
                self.server.messages.append(b"".join(body).decode("utf-8", "ignore"))
                self.wfile.write(b"250 OK\r\n")
            elif upper == "QUIT":
                self.wfile.write(b"221 Bye\r\n")
                return
            else:
                self.wfile.write(b"250 OK\r\n")


class _FakeSMTPServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr):
        self.messages: list[str] = []
        super().__init__(addr, _SMTPHandler)


@pytest.fixture()
def fake_smtp():
    srv = _FakeSMTPServer(("127.0.0.1", 0))
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture()
def smtp_settings(monkeypatch, fake_smtp):
    """Point ORION's SMTP at the fake server (no TLS — the fake server
    speaks plain SMTP). Restored automatically after the test."""
    from app.config import settings

    port = fake_smtp.server_address[1]
    monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")
    monkeypatch.setattr(settings, "smtp_port", port)
    monkeypatch.setattr(settings, "smtp_user", "orion@example.com")
    monkeypatch.setattr(settings, "smtp_password", "not-a-real-password")
    monkeypatch.setattr(settings, "smtp_from", "orion@example.com")
    monkeypatch.setattr(settings, "smtp_use_tls", False)
    return fake_smtp


@pytest.fixture()
def account(authed):
    """The workspace's one auto-created account (v2: accounts are created
    automatically at onboarding, never by hand)."""
    client, ws = authed
    r = client.get("/api/v1/accounts", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    assert len(r.json()) == 1, r.text
    return client, ws, r.json()[0]["id"]


def make_txn(client, ws, account_id, type_, amount, date, description, category_name=None):
    body = {"type": type_, "amount": str(amount), "date": date, "description": description,
            "account_id": account_id, "source": "manual"}
    if category_name:
        body["category_name"] = category_name
    r = client.post("/api/v1/transactions", json=body, headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    return r.json()
