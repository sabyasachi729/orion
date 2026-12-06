"""Auth API (Stage 4 + v11 forgot/change password + v17 email verification):
register, login, logout, current user, verify-email, resend-verification,
forgot-password, reset-password, change-password.

Sessions are server-side: a random token is stored hashed in the database
and the cookie is HTTP-only. Logging out deletes the session row.

Passwords are stored ONLY as PBKDF2-SHA256 hashes (see app/security.py) —
the real password is never stored and can never be recovered. A forgotten
password is fixed by resetting it, two ways:
  * Email — when SMTP is configured in .env, the reset link is emailed.
    Localhost does not block sending mail: the app connects out to the
    mail provider just like any mail client.
  * On-screen code — with no SMTP configured, the 6-digit reset code is
    shown on screen instead. It always works, because the app runs on
    the user's own PC and they are the only user.
Reset tokens are random, stored hashed, valid 30 minutes, single-use.

Email verification (v17) works the same way: signing up creates the
account but does NOT sign the user in. A 6-digit code (and a link) is
sent to the email — or shown on screen when no email is configured —
and signing in is blocked until the code is entered. Accounts created
before v17 count as verified (see the v17 migration).
"""
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import EmailStr
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.deps import get_current_user
from app.models import EmailVerification, PasswordReset, Session as DbSession, User, UserSettings
from app.schemas import (
    ChangePasswordIn,
    ForgotPasswordIn,
    ForgotPasswordOut,
    LoginIn,
    RegisterIn,
    RegisterOut,
    ResendVerificationIn,
    ResetPasswordIn,
    UserOut,
    VerifyEmailIn,
    VerifyEmailOut,
)
from app.security import hash_code, hash_password, hash_token, new_session_token, verify_password
from app.services.email import (
    RESET_TOKEN_MINUTES,
    VERIFY_TOKEN_MINUTES,
    send_reset_email,
    send_verification_email,
    smtp_configured,
)

router = APIRouter(prefix="/auth", tags=["auth"])

RESET_COOLDOWN_SECONDS = 60
VERIFY_COOLDOWN_SECONDS = 60
MAX_CODE_ATTEMPTS = 5

_GENERIC_FORGOT = "If an account exists for that email, a password reset has been started."
_GENERIC_VERIFY = "If an account exists for that email and it still needs verification, a new code has been sent."
_BAD_TOKEN = "That code or link is wrong or has expired."
_NOT_VERIFIED = "Please verify your email first — we sent a 6-digit code to your email. Enter it on the verify page to continue."


def _set_session_cookie(response: Response, db: Session, user: User) -> None:
    token = new_session_token()
    expires = datetime.now(timezone.utc) + timedelta(days=settings.session_expire_days)
    db.add(DbSession(user_id=user.id, token_hash=hash_token(token), expires_at=expires))
    db.commit()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        # Secure exactly when the app is served over HTTPS (APP_URL).
        # Localhost over plain HTTP stays exactly as before.
        secure=settings.cookie_secure,
        max_age=settings.session_expire_days * 86400,
        path="/",
    )


def _new_verification_credentials() -> tuple[str, str]:
    """(long link token, 6-digit code). Both are random; only their
    hashes are ever stored. The code hash is HMAC-peppered with the
    app secret (see app.security.hash_code) because 6 digits alone
    are brute-forceable from a plain hash."""
    return secrets.token_urlsafe(32), f"{secrets.randbelow(1_000_000):06d}"


def _live_verification(db: Session, user_id: str, now: datetime):
    return (
        db.query(EmailVerification)
        .filter(
            EmailVerification.user_id == user_id,
            EmailVerification.used_at.is_(None),
            EmailVerification.expires_at > now,
        )
        .order_by(EmailVerification.created_at.desc())
        .first()
    )


def _start_verification(db: Session, user: User, now: datetime) -> tuple[str, str, bool]:
    """Create one live verification row for the user (dropping any older
    live ones) and send the email if SMTP is configured. Returns
    (token, code, emailed). The caller decides what to show: the code
    only ever reaches the screen when no email went out."""
    for old in (
        db.query(EmailVerification)
        .filter(
            EmailVerification.user_id == user.id,
            EmailVerification.used_at.is_(None),
            EmailVerification.expires_at > now,
        )
        .all()
    ):
        db.delete(old)
    token, code = _new_verification_credentials()
    row = EmailVerification(
        user_id=user.id,
        token_hash=hash_token(token),
        code_hash=hash_code(code),
        expires_at=now + timedelta(minutes=VERIFY_TOKEN_MINUTES),
    )
    db.add(row)
    db.commit()
    emailed = False
    if smtp_configured():
        link = f"{settings.app_url.rstrip('/')}/verify-email?token={token}"
        emailed = send_verification_email(user.email, link, code)
        row.emailed = emailed
        db.commit()
    return token, code, emailed


def _burn_failed_verification_attempts(db: Session, user_id: str, now: datetime) -> None:
    """A wrong 6-digit guess burns one attempt on that user's live
    verification rows only — never anyone else's. At 5 attempts the
    row is invalidated, so a code can be guessed at most 5 times.
    Long link tokens are 256-bit and unguessable, so they are not
    counted. (Scoping the burn to the one user matters on a public
    app: burning every live row in the system would let one person's
    wrong guesses invalidate everyone else's codes.)"""
    live = (
        db.query(EmailVerification)
        .filter(
            EmailVerification.user_id == user_id,
            EmailVerification.used_at.is_(None),
            EmailVerification.expires_at > now,
        )
        .all()
    )
    for row in live:
        row.attempts = (row.attempts or 0) + 1
        if row.attempts >= MAX_CODE_ATTEMPTS:
            row.used_at = now
    db.commit()


@router.post("/register", response_model=RegisterOut, status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == data.email.lower()).first()
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email already exists")
    user = User(name=data.name.strip(), email=data.email.lower(), password_hash=hash_password(data.password))
    db.add(user)
    db.flush()
    db.add(UserSettings(user_id=user.id))
    db.commit()
    # No session cookie here: the account is created, but signing in
    # stays blocked until the email is verified (see /login and
    # /verify-email). The code is shown on screen only when no
    # verification email went out.
    _token, code, emailed = _start_verification(db, user, datetime.now(timezone.utc))
    return RegisterOut(
        id=user.id, name=user.name, email=user.email,
        email_verified=False, email_sent=emailed, code=None if emailed else code,
    )


@router.post("/verify-email", response_model=UserOut)
def verify_email(data: VerifyEmailIn, response: Response, db: Session = Depends(get_db)):
    credential = data.token.strip()
    now = datetime.now(timezone.utc)
    row = None
    if len(credential) == 6 and credential.isdigit():
        # A 6-digit code on its own is not unique across users, so the
        # email must come with it.
        if not data.email:
            raise HTTPException(status_code=400, detail="Enter the email address you signed up with.")
        user = db.query(User).filter(User.email == data.email.lower()).first()
        if user:
            row = (
                db.query(EmailVerification)
                .filter(
                    EmailVerification.user_id == user.id,
                    EmailVerification.code_hash == hash_code(credential),
                    EmailVerification.used_at.is_(None),
                    EmailVerification.expires_at > now,
                )
                .order_by(EmailVerification.created_at.desc())
                .first()
            )
        if row is None:
            if user:
                _burn_failed_verification_attempts(db, user.id, now)
            raise HTTPException(status_code=400, detail=_BAD_TOKEN)
    else:
        row = (
            db.query(EmailVerification)
            .filter(
                EmailVerification.token_hash == hash_token(credential),
                EmailVerification.used_at.is_(None),
                EmailVerification.expires_at > now,
            )
            .first()
        )
        if row is None:
            raise HTTPException(status_code=400, detail=_BAD_TOKEN)
    if (row.attempts or 0) >= MAX_CODE_ATTEMPTS:
        raise HTTPException(status_code=400, detail=_BAD_TOKEN)
    user = db.query(User).filter(User.id == row.user_id).first()
    if not user:
        raise HTTPException(status_code=400, detail=_BAD_TOKEN)
    user.email_verified = True
    row.used_at = now
    # No more verification rows for this user — the email is proven.
    # The row just used is excluded: a bulk delete would remove it
    # from the database while this session still holds it dirty, and
    # the flush would then fail (StaleDataError) trying to update it.
    db.query(EmailVerification).filter(
        EmailVerification.user_id == user.id,
        EmailVerification.id != row.id,
        EmailVerification.used_at.is_(None),
    ).delete(synchronize_session=False)
    db.commit()
    _set_session_cookie(response, db, user)
    return UserOut(id=user.id, name=user.name, email=user.email)


@router.post("/resend-verification", response_model=VerifyEmailOut)
def resend_verification(data: ResendVerificationIn, db: Session = Depends(get_db)):
    # The reply never reveals whether the email is registered or
    # already verified.
    user = db.query(User).filter(User.email == data.email.lower()).first()
    if not user or user.email_verified:
        return VerifyEmailOut(message=_GENERIC_VERIFY, email_sent=False, code=None)
    now = datetime.now(timezone.utc)
    # Cooldown (email path only): if a verification email already went
    # out less than a minute ago, do not send another one. With no
    # email configured there is nothing to spam, so a fresh code is fine.
    if smtp_configured():
        recent = _live_verification(db, user.id, now)
        if (
            recent
            and recent.emailed
            and recent.created_at
            and (now - recent.created_at).total_seconds() < VERIFY_COOLDOWN_SECONDS
        ):
            return VerifyEmailOut(message=_GENERIC_VERIFY, email_sent=True, code=None)
    _token, code, emailed = _start_verification(db, user, now)
    if emailed:
        return VerifyEmailOut(message=_GENERIC_VERIFY, email_sent=True, code=None)
    # No email configured (or sending failed): show the code on screen.
    return VerifyEmailOut(message=_GENERIC_VERIFY, email_sent=False, code=code)


@router.post("/login", response_model=UserOut)
def login(data: LoginIn, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.email.lower()).first()
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is wrong")
    if not user.email_verified:
        # The password was right, so this only tells the account's own
        # owner that verification is still pending — nothing leaks to
        # anyone who does not already know the password.
        raise HTTPException(status_code=403, detail=_NOT_VERIFIED)
    _set_session_cookie(response, db, user)
    return UserOut(id=user.id, name=user.name, email=user.email)


@router.post("/logout")
def logout(response: Response, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.query(DbSession).filter(DbSession.user_id == user.id).delete()
    db.commit()
    response.delete_cookie(
        key=settings.session_cookie_name, path="/",
        secure=settings.cookie_secure, httponly=True, samesite="lax",
    )
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut(id=user.id, name=user.name, email=user.email)


# ------------------------------------------------------------------ v11: reset
def _new_reset_credentials() -> tuple[str, str]:
    """(long link token, 6-digit code). Both are random; only their
    hashes are ever stored — the token as plain SHA-256, the code
    HMAC-peppered with the app secret (see app.security.hash_code)."""
    return secrets.token_urlsafe(32), f"{secrets.randbelow(1_000_000):06d}"


def _live_reset(db: Session, user_id: str, now: datetime):
    return (
        db.query(PasswordReset)
        .filter(
            PasswordReset.user_id == user_id,
            PasswordReset.used_at.is_(None),
            PasswordReset.expires_at > now,
        )
        .order_by(PasswordReset.created_at.desc())
        .first()
    )


def _burn_failed_code_attempts(db: Session, now: datetime) -> None:
    """A wrong 6-digit guess burns one attempt on every live reset row
    (a single-user local app has at most a handful). At 5 attempts the
    row is invalidated, so a code can be guessed at most 5 times. Long
    link tokens are 256-bit and unguessable, so they are not counted."""
    live = (
        db.query(PasswordReset)
        .filter(PasswordReset.used_at.is_(None), PasswordReset.expires_at > now)
        .all()
    )
    for row in live:
        row.attempts = (row.attempts or 0) + 1
        if row.attempts >= MAX_CODE_ATTEMPTS:
            row.used_at = now
    db.commit()


@router.post("/forgot-password", response_model=ForgotPasswordOut)
def forgot_password(data: ForgotPasswordIn, db: Session = Depends(get_db)):
    # The reply never reveals whether the email is registered.
    user = db.query(User).filter(User.email == data.email.lower()).first()
    if not user:
        return ForgotPasswordOut(message=_GENERIC_FORGOT, email_sent=False, code=None)
    now = datetime.now(timezone.utc)
    # Cooldown (email path only): if a reset email already went out less
    # than a minute ago, do not send another one. With no email
    # configured there is nothing to spam, so a fresh code is fine.
    if smtp_configured():
        recent = _live_reset(db, user.id, now)
        if (
            recent
            and recent.emailed
            and recent.created_at
            and (now - recent.created_at).total_seconds() < RESET_COOLDOWN_SECONDS
        ):
            return ForgotPasswordOut(message=_GENERIC_FORGOT, email_sent=True, code=None)
    # Only one live reset per user: drop any older ones first.
    for old in (
        db.query(PasswordReset)
        .filter(
            PasswordReset.user_id == user.id,
            PasswordReset.used_at.is_(None),
            PasswordReset.expires_at > now,
        )
        .all()
    ):
        db.delete(old)
    token, code = _new_reset_credentials()
    row = PasswordReset(
        user_id=user.id,
        token_hash=hash_token(token),
        code_hash=hash_code(code),
        expires_at=now + timedelta(minutes=RESET_TOKEN_MINUTES),
    )
    db.add(row)
    db.commit()
    emailed = False
    if smtp_configured():
        link = f"{settings.app_url.rstrip('/')}/reset-password?token={token}"
        emailed = send_reset_email(user.email, link, code)
        row.emailed = emailed
        db.commit()
    if emailed:
        return ForgotPasswordOut(message=_GENERIC_FORGOT, email_sent=True, code=None)
    # No email configured (or sending failed): show the code on screen.
    # The app runs on the user's own PC, so this always works.
    return ForgotPasswordOut(message=_GENERIC_FORGOT, email_sent=False, code=code)


@router.post("/reset-password")
def reset_password(data: ResetPasswordIn, db: Session = Depends(get_db)):
    credential = data.token.strip()
    now = datetime.now(timezone.utc)
    row = None
    if len(credential) == 6 and credential.isdigit():
        row = (
            db.query(PasswordReset)
            .filter(
                PasswordReset.code_hash == hash_code(credential),
                PasswordReset.used_at.is_(None),
                PasswordReset.expires_at > now,
            )
            .order_by(PasswordReset.created_at.desc())
            .first()
        )
        if row is None:
            _burn_failed_code_attempts(db, now)
            raise HTTPException(status_code=400, detail=_BAD_TOKEN)
    else:
        row = (
            db.query(PasswordReset)
            .filter(
                PasswordReset.token_hash == hash_token(credential),
                PasswordReset.used_at.is_(None),
                PasswordReset.expires_at > now,
            )
            .first()
        )
        if row is None:
            raise HTTPException(status_code=400, detail=_BAD_TOKEN)
    if (row.attempts or 0) >= MAX_CODE_ATTEMPTS:
        raise HTTPException(status_code=400, detail=_BAD_TOKEN)
    user = db.query(User).filter(User.id == row.user_id).first()
    if not user:
        raise HTTPException(status_code=400, detail=_BAD_TOKEN)
    user.password_hash = hash_password(data.new_password)
    row.used_at = now
    # A reset logs the user out everywhere, so a stolen session cannot
    # survive it.
    db.query(DbSession).filter(DbSession.user_id == user.id).delete()
    db.commit()
    if user.email_verified:
        return {"ok": True, "message": "Password changed. Sign in with your new password."}
    # The password is changed, but signing in still needs the email
    # verified first — say so plainly instead of sending the user to a
    # sign-in that would refuse them.
    return {"ok": True, "message": "Password changed. Please verify your email first, then sign in with your new password."}


@router.post("/change-password")
def change_password(
    data: ChangePasswordIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session_token: str | None = Cookie(default=None, alias=settings.session_cookie_name),
):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is wrong")
    user.password_hash = hash_password(data.new_password)
    # Log out everywhere else; the session making this request stays signed in.
    query = db.query(DbSession).filter(DbSession.user_id == user.id)
    if session_token:
        query = query.filter(DbSession.token_hash != hash_token(session_token))
    query.delete()
    db.commit()
    return {"ok": True, "message": "Password changed."}
