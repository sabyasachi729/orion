"""Sending mail from ORION (forgot-password reset links and
email-verification codes).

Localhost does NOT block sending mail: this connects out to the mail
provider named in the SMTP settings (e.g. Gmail) just like any mail
client would. But with no SMTP settings configured, nothing is sent —
the caller falls back to showing the code on screen instead.

The SMTP password is never logged.
"""
import smtplib
import ssl
from email import policy
from email.message import EmailMessage

from app.config import settings

RESET_TOKEN_MINUTES = 30
VERIFY_TOKEN_MINUTES = 30


def smtp_configured() -> bool:
    """True only when every setting needed to send mail is present."""
    return bool(settings.smtp_host and settings.smtp_user and settings.smtp_password and settings.smtp_from)


def _is_local_app() -> bool:
    """True when the app is served from this PC (localhost) — only then
    is a link or code tied to this machine. A public deployment points
    APP_URL at its own address, so the mail must not claim otherwise."""
    return "localhost" in settings.app_url or "127.0.0.1" in settings.app_url


def _send(msg: EmailMessage) -> bool:
    """Send one message. Returns True if the mail server accepted it,
    False on any failure (caller falls back to the on-screen code).
    Never raises, never logs credentials."""
    if not smtp_configured():
        return False
    try:
        if settings.smtp_use_tls:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
            try:
                server.starttls(context=ssl.create_default_context())
                server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
            finally:
                server.quit()
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                if settings.smtp_user:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        return True
    except Exception:
        return False


def _message(subject: str, to_email: str, body: str) -> EmailMessage:
    # Long lines are NOT folded: the default 78-character fold would
    # split a link in half and the link would arrive broken in real
    # inboxes (a test caught exactly that for reset links).
    msg = EmailMessage(policy=policy.SMTP.clone(max_line_length=1000))
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg.set_content(body)
    return msg


def send_reset_email(to_email: str, reset_link: str, code: str) -> bool:
    """Send the password-reset email. Returns True if the mail server
    accepted it, False on any failure (caller falls back to the
    on-screen code). Never raises, never logs credentials."""
    local_note = (
        "The link only opens on the PC where ORION runs (it points to "
        "localhost), so it will not work on any other device.\n"
        if _is_local_app()
        else ""
    )
    return _send(_message(
        "Reset your ORION password",
        to_email,
        "You asked to reset your ORION password.\n"
        "\n"
        f"Reset it here (works for {RESET_TOKEN_MINUTES} minutes):\n"
        f"{reset_link}\n"
        "\n"
        "If the link does not open, use this code on the reset page instead:\n"
        f"{code}\n"
        "\n"
        f"{local_note}"
        "If you did not ask for this, ignore this email — your password "
        "has not been changed.\n",
    ))


def send_verification_email(to_email: str, verify_link: str, code: str) -> bool:
    """Send the sign-up verification email. Same pattern as the reset
    email: a link (30 minutes) plus the 6-digit code. Returns True if
    the mail server accepted it, False on any failure (caller falls
    back to showing the code on screen)."""
    local_note = (
        "The link only opens on the PC where ORION runs (it points to "
        "localhost), so it will not work on any other device.\n"
        if _is_local_app()
        else ""
    )
    return _send(_message(
        "Verify your ORION email",
        to_email,
        "Welcome to ORION — please confirm this is your email address.\n"
        "\n"
        f"Confirm it here (works for {VERIFY_TOKEN_MINUTES} minutes):\n"
        f"{verify_link}\n"
        "\n"
        "If the link does not open, use this code on the verify page instead:\n"
        f"{code}\n"
        "\n"
        f"{local_note}"
        "If you did not sign up for ORION, ignore this email — no "
        "account will be usable until the email is verified.\n",
    ))
