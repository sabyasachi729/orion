"""Workspace API (Stage 5, v2): typed onboarding, list, create, delete.

Onboarding is typed: Personal (single user), Joint (several members),
Business (single person or a group with equity shares), Custom. The
workspace is only created once the type-specific details are complete —
creation, member rows and the workspace's one auto-created account happen
in a single transaction, so the user can never reach the dashboard with a
half-finished workspace.

A new workspace starts genuinely empty — no demo transactions, budgets or
goals. Exactly ONE account is created for it automatically, named after
the workspace type; accounts are never created by hand.
"""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.v1.accounts import account_balance
from app.database import get_db
from app.deps import get_current_user, get_workspace
from app.models import Account, User, Workspace, WorkspaceMember
from app.schemas import AccountOut, MemberOut, WorkspaceCreateIn, WorkspaceOut

router = APIRouter(prefix="/workspaces", tags=["workspaces"])

# The one auto-created account per workspace type.
AUTO_ACCOUNT_NAMES = {
    "personal": "My Account",
    "joint": "Joint Account",
    "household": "Joint Account",
    "business": "Business Account",
    "freelance": "My Account",
    "custom": "My Account",
}


def workspace_account(db: Session, workspace_id: str) -> Account | None:
    return db.query(Account).filter(Account.workspace_id == workspace_id).first()


def create_workspace_account(db: Session, workspace: Workspace) -> Account:
    """Create the workspace's one account (idempotent — never a second one)."""
    existing = workspace_account(db, workspace.id)
    if existing:
        return existing
    account = Account(
        workspace_id=workspace.id,
        name=AUTO_ACCOUNT_NAMES.get(workspace.type, "My Account"),
        type="bank",
        currency="INR",
        opening_balance=Decimal("0"),
    )
    db.add(account)
    db.flush()
    return account


def _members_out(db: Session, workspace_id: str) -> list[MemberOut]:
    rows = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.created_at)
        .all()
    )
    return [
        MemberOut(id=m.id, name=m.name, relation=m.relation, role=m.role,
                  equity_share=m.equity_share, user_id=m.user_id)
        for m in rows
    ]


def _account_out(db: Session, workspace: Workspace) -> AccountOut | None:
    account = workspace_account(db, workspace.id)
    if not account:
        return None
    return AccountOut(id=account.id, name=account.name, type=account.type,
                      currency=account.currency, opening_balance=account.opening_balance,
                      balance=account_balance(db, account.id), is_archived=account.is_archived)


def _out(db: Session, workspace: Workspace) -> WorkspaceOut:
    return WorkspaceOut(
        id=workspace.id, name=workspace.name, type=workspace.type,
        description=workspace.description, business_kind=workspace.business_kind,
        created_at=workspace.created_at,
        members=_members_out(db, workspace.id),
        account=_account_out(db, workspace),
    )


def _validate_members(data: WorkspaceCreateIn, user: User) -> list[dict]:
    """Validate the type-specific member details. Returns the cleaned list
    of member dicts (name, relation, role, equity_share, is_owner)."""
    wtype = data.type
    members = data.members or []
    names = [m.name.strip() for m in members]
    if len(names) != len({n.lower() for n in names}):
        raise HTTPException(status_code=400, detail="Two members cannot have the same name.")
    if any(not n for n in names):
        raise HTTPException(status_code=400, detail="Every member needs a name.")

    owner_name = user.name.strip()
    owner_in_list = any(n.lower() == owner_name.lower() for n in names)

    if wtype in ("personal", "custom"):
        # Single user only: at most the user's own details.
        if len(members) > 1:
            raise HTTPException(status_code=400, detail="A personal workspace has just one person.")
        if members and not owner_in_list:
            raise HTTPException(status_code=400, detail="For a personal workspace, enter your own name.")
        return [{"name": owner_name, "relation": None, "role": "owner",
                 "equity_share": None, "is_owner": True}]

    if wtype in ("joint", "household"):
        # The owner plus the other members: at least two people in total.
        total = len(members) if owner_in_list else len(members) + 1
        if total < 2:
            raise HTTPException(status_code=400, detail="A joint workspace needs at least 2 members.")
        cleaned = []
        for m in members:
            is_owner = m.name.strip().lower() == owner_name.lower()
            cleaned.append({"name": m.name.strip(), "relation": m.relation.strip() if m.relation else None,
                            "role": "owner" if is_owner else "member",
                            "equity_share": None, "is_owner": is_owner})
        if not owner_in_list:
            cleaned.insert(0, {"name": owner_name, "relation": None, "role": "owner",
                               "equity_share": None, "is_owner": True})
        return cleaned

    if wtype == "business":
        if data.business_kind not in ("single", "group"):
            raise HTTPException(
                status_code=400,
                detail="For a business workspace, say whether it is a single person or a group.",
            )
        if data.business_kind == "single":
            if len(members) > 1 or (members and not owner_in_list):
                raise HTTPException(status_code=400, detail="A single-person business has just you.")
            return [{"name": owner_name, "relation": None, "role": "owner",
                     "equity_share": None, "is_owner": True}]
        # Group: every member needs an equity share, and the shares must
        # add up to 100% — equity features are built on this later.
        total = len(members) if owner_in_list else len(members) + 1
        if total < 2:
            raise HTTPException(status_code=400, detail="A business group needs at least 2 members.")
        shares = [m.equity_share for m in members]
        if any(s is None for s in shares):
            raise HTTPException(status_code=400, detail="Every member of a business group needs an equity share.")
        if not owner_in_list:
            raise HTTPException(
                status_code=400,
                detail="Include yourself in the members list with your equity share.",
            )
        total_share = sum((Decimal(str(s)) for s in shares), Decimal("0"))
        if abs(total_share - Decimal("100")) > Decimal("0.01"):
            raise HTTPException(
                status_code=400,
                detail=f"Equity shares must add up to 100% (they add up to {total_share}%).",
            )
        return [{"name": m.name.strip(), "relation": m.relation.strip() if m.relation else None,
                 "role": "owner" if m.name.strip().lower() == owner_name.lower() else "member",
                 "equity_share": m.equity_share,
                 "is_owner": m.name.strip().lower() == owner_name.lower()}
                for m in members]

    if wtype == "freelance":
        if len(members) > 1:
            raise HTTPException(status_code=400, detail="A freelance workspace has just one person.")
        return [{"name": owner_name, "relation": None, "role": "owner",
                 "equity_share": None, "is_owner": True}]

    raise HTTPException(status_code=400, detail="Unknown workspace type.")


@router.get("", response_model=list[WorkspaceOut])
def list_workspaces(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (
        db.query(Workspace)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .filter(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at)
        .all()
    )
    return [_out(db, w) for w in rows]


@router.post("", response_model=WorkspaceOut, status_code=201)
def create_workspace(data: WorkspaceCreateIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    members = _validate_members(data, user)
    workspace = Workspace(owner_id=user.id, name=data.name.strip(), type=data.type,
                          description=data.description,
                          business_kind=data.business_kind if data.type == "business" else None)
    db.add(workspace)
    db.flush()
    for m in members:
        db.add(WorkspaceMember(
            workspace_id=workspace.id,
            user_id=user.id if m["is_owner"] else None,
            name=m["name"], role=m["role"], relation=m["relation"],
            equity_share=m["equity_share"],
        ))
    create_workspace_account(db, workspace)
    db.commit()
    db.refresh(workspace)
    return _out(db, workspace)


@router.get("/current", response_model=WorkspaceOut)
def current_workspace(workspace: Workspace = Depends(get_workspace), db: Session = Depends(get_db)):
    return _out(db, workspace)


@router.get("/{workspace_id}/members", response_model=list[MemberOut])
def list_members(workspace_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    member = db.query(WorkspaceMember).filter(
        WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user.id).first()
    if not member:
        raise HTTPException(status_code=403, detail="No access to that workspace")
    return _members_out(db, workspace_id)


@router.delete("/{workspace_id}")
def delete_workspace(workspace_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    workspace = db.query(Workspace).filter(Workspace.id == workspace_id, Workspace.owner_id == user.id).first()
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    db.delete(workspace)
    db.commit()
    return {"ok": True, "deleted": workspace_id}
