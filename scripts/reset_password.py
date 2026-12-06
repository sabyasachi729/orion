"""ORION — reset a user's password from the command line (local backstop).

Run from the project root with the project's Python:

    Windows:  .\\.venv\\Scripts\\python.exe scripts\\reset_password.py
    Linux:    .venv/bin/python scripts/reset_password.py

It asks for the account email and a new password (typed hidden), then
updates the password in the database and signs out every session for
that account. All your data stays exactly as it is — only the password
changes.

Use this if you forgot your password and the in-app "Forgot password?"
flow is not available. The old password can never be recovered — it is
stored only as a one-way hash — so this sets a new one instead.
"""

import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import os

os.chdir(ROOT)

from app.database import SessionLocal  # noqa: E402
from app.models import Session as DbSession, User  # noqa: E402
from app.security import hash_password  # noqa: E402

MIN_PASSWORD_LENGTH = 8


def main() -> int:
    print("ORION — reset password")
    print("Your data stays exactly as it is; only the password changes.\n")

    email = input("Account email: ").strip().lower()
    if not email or "@" not in email:
        print("That does not look like an email address.")
        return 1

    new_password = getpass.getpass("New password (at least 8 characters): ")
    if len(new_password) < MIN_PASSWORD_LENGTH:
        print("Password must be at least 8 characters.")
        return 1
    confirm = getpass.getpass("Type the new password again: ")
    if new_password != confirm:
        print("The two passwords do not match. Nothing was changed.")
        return 1

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if not user:
            print(f"No account found for {email}. Nothing was changed.")
            return 1
        user.password_hash = hash_password(new_password)
        db.query(DbSession).filter(DbSession.user_id == user.id).delete()
        db.commit()
    except Exception:
        db.rollback()
        print("Could not reach the database. Is PostgreSQL running?")
        print("Run:  python scripts/setup_postgres.py")
        return 1
    finally:
        db.close()

    print(f"\nPassword changed for {email}.")
    print("You can now log in with the new password.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
