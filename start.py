"""ORION one-command start.

Checks the database, applies migrations, then serves the app —
frontend and API from the same server.

Run:  python start.py

Locally this serves http://localhost:8000 (loopback only). On a server
set HOST=0.0.0.0 and PORT to the port the host gives you (Render sets
PORT itself), ENV=production, and APP_URL to the public address.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_SECRET_KEY = "orion-dev-secret-change-me-in-production"


def _load_env() -> None:
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def _production_warnings() -> None:
    """Loud warnings, not errors: a deployed app with the local-dev
    secrets is the easiest mistake to make, and the hardest to notice."""
    if os.environ.get("ENV", "local").strip().lower() != "production":
        return
    if os.environ.get("SECRET_KEY", DEFAULT_SECRET_KEY) == DEFAULT_SECRET_KEY:
        print("WARNING: running with ENV=production but the default SECRET_KEY.")
        print("         Set a long random SECRET_KEY, or anyone holding a database")
        print("         copy could brute-force the 6-digit codes.")
    db_url = os.environ.get("DATABASE_URL", "")
    if "orion123" in db_url:
        print("WARNING: running with ENV=production but the default database")
        print("         password (orion123). Set a real DATABASE_URL password.")


def main() -> int:
    _load_env()
    os.chdir(ROOT)
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    env = os.environ.get("ENV", "local").strip().lower()
    _production_warnings()
    print("ORION — starting up…")
    # 1. Database migrations.
    result = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"])
    if result.returncode != 0:
        print("\nDatabase migrations failed. Is PostgreSQL running?")
        print("Run:  python scripts/setup_postgres.py")
        return 1
    # 2. Serve.
    url = os.environ.get("APP_URL", f"http://localhost:{port}") if env == "production" else f"http://localhost:{port}"
    print(f"\nORION is running at {url}")
    print("Press Ctrl+C to stop.\n")
    result = subprocess.run([
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", host, "--port", str(port),
    ])
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
