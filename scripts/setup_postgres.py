"""One-command PostgreSQL setup for ORION.

Creates the `orion` role and the `orion` database (skipping anything that
already exists) and writes the connection string to `.env`.

Run:  python scripts/setup_postgres.py
You will be asked for:
  1. Your PostgreSQL superuser (postgres) password — the one you chose
     when you installed PostgreSQL.
  2. A password for the new `orion` app role (press Enter for the default).

Works on Windows and Linux. Requires psycopg (installed with requirements).
"""
import getpass
import sys
from pathlib import Path
from urllib.parse import quote

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
APP_ROLE = "orion"
APP_DB = "orion"


def main() -> int:
    print("ORION — PostgreSQL setup")
    print("This creates the 'orion' database role and database on your computer.")
    super_pw = getpass.getpass("PostgreSQL 'postgres' password: ")
    app_pw = getpass.getpass("Password for the new 'orion' role [Enter = orion123]: ") or "orion123"
    try:
        conn = psycopg.connect(host="localhost", port=5432, dbname="postgres",
                               user="postgres", password=super_pw, autocommit=True)
    except Exception as exc:  # noqa: BLE001
        print(f"\nCould not connect to PostgreSQL: {exc}")
        print("Check that PostgreSQL is running and the password is right.")
        return 1
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP_ROLE,))
        if cur.fetchone():
            cur.execute(sql.SQL("ALTER ROLE {} WITH PASSWORD {}").format(
                sql.Identifier(APP_ROLE), sql.Literal(app_pw)))
            print(f"Role '{APP_ROLE}' already exists — password updated to the one you entered.")
        else:
            cur.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(APP_ROLE), sql.Literal(app_pw)))
            print(f"Role '{APP_ROLE}' created.")
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (APP_DB,))
        if cur.fetchone():
            print(f"Database '{APP_DB}' already exists — keeping it.")
        else:
            cur.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(
                sql.Identifier(APP_DB), sql.Identifier(APP_ROLE)))
            print(f"Database '{APP_DB}' created.")
    conn.close()
    env_path = ROOT / ".env"
    url = f"postgresql+psycopg://{APP_ROLE}:{quote(app_pw, safe='')}@localhost:5432/{APP_DB}"
    lines = []
    if env_path.exists():
        lines = [ln for ln in env_path.read_text(encoding="utf-8").splitlines()
                 if not ln.startswith("DATABASE_URL=")]
    lines.append(f"DATABASE_URL={url}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nDone. Connection saved to {env_path}.")
    print("Next step: python start.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
