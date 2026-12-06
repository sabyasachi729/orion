"""ORION configuration. All settings come from environment variables or .env.

Defaults are for a local install: PostgreSQL on localhost, database `orion`,
role `orion`. The setup script (scripts/setup_postgres.py) creates that role
and database for you, or set DATABASE_URL yourself in .env.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ORION"
    # "local" (default) or "production". Production turns off the API
    # docs, requires HTTPS cookies, and trusts the proxy headers the
    # host sets (see app/main.py). Set ENV=production on the server.
    env: str = "local"
    debug: bool = False

    # App secret. Used ONLY as the HMAC pepper for the short 6-digit
    # codes (email verification, password reset) — a code is only
    # 6 digits, so without a server-side secret anyone holding a
    # database copy could brute-force it offline. Sessions are random
    # 384-bit tokens stored hashed, so they need no pepper. Local
    # default is fine on your own PC; set a long random value in
    # production (python -c "import secrets; print(secrets.token_hex(32))").
    # The server warns at startup if the default is in use in production.
    secret_key: str = "orion-dev-secret-change-me-in-production"

    @property
    def is_production(self) -> bool:
        return self.env.strip().lower() == "production"

    @property
    def cookie_secure(self) -> bool:
        """Session cookies get the Secure flag exactly when the app is
        served over HTTPS. Localhost (http) stays exactly as before."""
        return self.app_url.strip().lower().startswith("https://")

    # CORS origins (comma-separated), e.g. "https://orion.example.com".
    # Empty (the default) means NO CORS middleware at all: the app is
    # one origin — the frontend is served by this same server — so
    # cross-origin requests are refused by the browser by default.
    # Only set this if the frontend is hosted on a different origin.
    cors_origins: str = ""

    # PostgreSQL. Override in .env, e.g.:
    # DATABASE_URL=postgresql+psycopg://orion:YOUR_PASSWORD@localhost:5432/orion
    database_url: str = "postgresql+psycopg://orion:orion123@localhost:5432/orion"

    # Server-side sessions (tokens stored in the database, cookie is HTTP-only).
    session_cookie_name: str = "orion_session"
    session_expire_days: int = 30

    # Money
    default_currency: str = "INR"
    currency_symbol: str = "₹"

    # Public URL the app is served at. Reset links point here — for a
    # local install that is http://localhost:8000, so a reset link only
    # opens on this PC.
    app_url: str = "http://localhost:8000"

    # Email (optional) — used for password-reset links and for the
    # email-verification code sent when someone signs up. Leave all of
    # these unset and ORION shows the 6-digit code on screen instead.
    # With them set, ORION sends from your own email account (SMTP).
    # Localhost does not block sending mail: the app connects out to
    # your mail provider just like any mail client. For Gmail use an
    # App Password (never your normal Gmail password).
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True

    # Budget warning: warn when spending reaches this fraction of the limit.
    budget_warning_threshold: float = 0.75

    # Forecasting
    forecast_min_months: int = 3

    # Uploads
    max_upload_mb: int = 10


settings = Settings()
