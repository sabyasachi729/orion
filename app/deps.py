"""Shared API dependencies: current user (from the session cookie) and
workspace membership checks. Every workspace-scoped endpoint verifies the
caller actually belongs to that workspace — a workspace id from the
frontend is never trusted on its own."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Cookie, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Session as DbSession, User, Workspace, WorkspaceMember
from app.security import hash_token


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    session_token: str | None = Cookie(default=None, alias=settings.session_cookie_name),
) -> User:
    if not session_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")
    session = (
        db.query(DbSession)
        .filter(DbSession.token_hash == hash_token(session_token))
        .first()
    )
    if not session or session.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")
    user = db.query(User).filter(User.id == session.user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown user")
    session.last_seen_at = datetime.now(timezone.utc)
    db.commit()
    return user


def get_workspace(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Workspace:
    """Resolve the active workspace from the X-Workspace-Id header (or the
    ?workspace_id= query param), falling back to the user's first workspace."""
    workspace_id = request.headers.get("X-Workspace-Id") or request.query_params.get("workspace_id")
    if workspace_id:
        member = (
            db.query(WorkspaceMember)
            .filter(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user.id)
            .first()
        )
        if not member:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to that workspace")
        workspace = db.query(Workspace).filter(Workspace.id == workspace_id).first()
        if not workspace:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
        return workspace
    member = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.user_id == user.id)
        .order_by(WorkspaceMember.created_at)
        .first()
    )
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No workspace yet — finish onboarding first")
    return db.query(Workspace).filter(Workspace.id == member.workspace_id).first()
