"""Production middleware (v17): security headers + auth rate limiting.

Security headers go on every response, including errors. The rate limit
is deliberately simple — in-memory, stdlib only, no new dependency —
and deliberately narrow: only the auth endpoints that accept an email
can be hammered, and the limit is per (endpoint, email), so guessing
passwords or codes for one account is capped at 5 attempts a minute,
while other accounts and other users are untouched. A wrong-password
limit per account is what stops credential guessing; the per-IP half
is the email itself, because one IP can be many people behind NAT.
"""
import json
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

RATE_LIMIT = 5
RATE_WINDOW_SECONDS = 60
_RATE_MESSAGE = "Too many attempts. Please wait a minute and try again."

# POST endpoints where a wrong guess is cheap for an attacker. The
# password-reset endpoint itself is NOT here: its 6-digit code already
# burns after 5 wrong guesses and its link token is 256-bit.
LIMITED_PATHS = {
    "/api/v1/auth/register",
    "/api/v1/auth/login",
    "/api/v1/auth/forgot-password",
    "/api/v1/auth/verify-email",
    "/api/v1/auth/resend-verification",
}

_attempts: dict[tuple[str, str], deque] = defaultdict(deque)


def reset_rate_limit_state() -> None:
    """Clear all recorded attempts (used by the tests)."""
    _attempts.clear()


def _identifier(request: Request, body: bytes) -> str:
    """The account being attempted, from the JSON body when there is
    one; the client IP when there is not (e.g. a link-token verify)."""
    try:
        data = json.loads(body.decode("utf-8"))
        email = data.get("email") if isinstance(data, dict) else None
        if isinstance(email, str) and email:
            return f"email:{email.strip().lower()}"
    except (ValueError, UnicodeDecodeError):
        pass
    client = request.client.host if request.client else "unknown"
    return f"ip:{client}"


def _allowed(key: tuple[str, str], now: float) -> bool:
    window = _attempts[key]
    while window and window[0] <= now - RATE_WINDOW_SECONDS:
        window.popleft()
    if len(window) >= RATE_LIMIT:
        return False
    window.append(now)
    return True


class RateLimitMiddleware(BaseHTTPMiddleware):
    """5 attempts per minute per (auth endpoint, email). Over the limit
    the answer is a plain-words 429; nothing is logged, nothing else
    changes. Local behaviour is identical — a human signing in or
    registering will never make 5 attempts in a minute for one email."""

    async def dispatch(self, request, call_next):
        if request.method == "POST" and request.url.path in LIMITED_PATHS:
            body = await request.body()
            key = (request.url.path, _identifier(request, body))
            if not _allowed(key, time.time()):
                return JSONResponse(status_code=429, content={"detail": _RATE_MESSAGE})
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Small, fixed set of headers on every response. X-Frame-Options
    DENY: the app is never embedded in another page. nosniff: the
    browser must not guess a file's type. Referrer-Policy: send the
    origin at most, and only to the same site."""

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response
