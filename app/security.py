"""Password hashing and server-side session tokens.

No third-party crypto dependency: PBKDF2-HMAC-SHA256 from the standard
library (600,000 iterations, per-user 16-byte salt) is the OWASP-recommended
configuration and works identically on Python 3.12 and 3.14.

Sessions are random tokens stored hashed in the database; the cookie only
carries the token itself and is HTTP-only + SameSite=Lax. The short
6-digit codes (email verification, password reset) are HMAC-peppered
with the app secret (settings.secret_key) — see hash_code.
"""
import hashlib
import hmac
import os
import secrets

PBKDF2_ITERATIONS = 600_000


def hash_password(password: str) -> str:
    """Return 'pbkdf2_sha256$iterations$salt_hex$hash_hex'."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt_hex, hash_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def new_session_token() -> str:
    """A raw token for the cookie; only its SHA-256 is stored in the DB."""
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_code(code: str) -> str:
    """HMAC-SHA256 of a short 6-digit code, peppered with the app secret
    (settings.secret_key). A 6-digit code has only a million possible
    values, so a plain SHA-256 hash would let anyone holding a copy of
    the database brute-force it offline. With the server-side secret as
    the HMAC key, the database alone is not enough. Used for the
    email-verification and password-reset codes only — the long link
    tokens and session tokens are 256+ bits of randomness, so plain
    SHA-256 (hash_token) is enough for them."""
    from app.config import settings

    return hmac.new(
        settings.secret_key.encode("utf-8"), code.encode("utf-8"), hashlib.sha256
    ).hexdigest()
