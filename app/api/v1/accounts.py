"""Accounts API (Stage 8, v2) and Categories API (Stage 10).

Accounts are view-only now: each workspace gets exactly ONE account,
created automatically when the workspace is created (see
workspaces.create_workspace_account). There is deliberately no endpoint to
create, edit or delete an account — the user never manages accounts by
hand, and a second account in the same workspace is impossible.

Account balance = the workspace's cash in hand (see app.services.cash):
opening balance + income − expenses + cash received from borrowing −
asset purchases − investment purchases, floored at zero. Each workspace
has exactly one account, so the account's balance IS the cash in hand.
Balances are always computed from the database, never stored.
"""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_workspace
from app.models import Account, Category, Workspace
from app.schemas import AccountOut, CategoryIn, CategoryOut

router = APIRouter(tags=["accounts", "categories"])


def account_balance(db: Session, account_id: str) -> Decimal:
    """The cash in hand for the account's workspace.

    Each workspace has exactly one account, so the account's balance is
    the workspace's cash in hand (see app.services.cash for the full
    definition). It can never go below zero.
    """
    account = db.query(Account).filter(Account.id == account_id).first()
    if not account:
        return Decimal("0")
    from app.services.cash import cash_in_hand
    return cash_in_hand(db, account.workspace_id)


# --------------------------------------------------------------- accounts
@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    out = []
    for a in db.query(Account).filter(Account.workspace_id == workspace.id).order_by(Account.created_at).all():
        out.append(AccountOut(id=a.id, name=a.name, type=a.type, currency=a.currency,
                              opening_balance=a.opening_balance, balance=account_balance(db, a.id),
                              is_archived=a.is_archived))
    return out


# --------------------------------------------------------------- categories
@router.get("/categories", response_model=list[CategoryOut])
def list_categories(kind: str | None = None, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    q = db.query(Category).filter(Category.workspace_id == workspace.id)
    if kind:
        q = q.filter(Category.kind == kind)
    return [CategoryOut(id=c.id, name=c.name, kind=c.kind, color=c.color, icon=c.icon, keywords=c.keywords or [])
            for c in q.order_by(Category.kind, Category.name).all()]


@router.post("/categories", response_model=CategoryOut, status_code=201)
def create_category(data: CategoryIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    existing = db.query(Category).filter(Category.workspace_id == workspace.id, Category.kind == data.kind,
                                         Category.name == data.name.strip()).first()
    if existing:
        raise HTTPException(status_code=400, detail="A category with that name already exists")
    cat = Category(workspace_id=workspace.id, name=data.name.strip(), kind=data.kind,
                   color=data.color, icon=data.icon, keywords=data.keywords)
    db.add(cat)
    db.commit()
    return CategoryOut(id=cat.id, name=cat.name, kind=cat.kind, color=cat.color, icon=cat.icon, keywords=cat.keywords or [])


@router.put("/categories/{category_id}", response_model=CategoryOut)
def update_category(category_id: str, data: CategoryIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    cat = db.query(Category).filter(Category.id == category_id, Category.workspace_id == workspace.id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found")
    cat.name = data.name.strip()
    cat.color = data.color
    cat.icon = data.icon
    cat.keywords = data.keywords
    db.commit()
    return CategoryOut(id=cat.id, name=cat.name, kind=cat.kind, color=cat.color, icon=cat.icon, keywords=cat.keywords or [])


@router.delete("/categories/{category_id}")
def delete_category(category_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    cat = db.query(Category).filter(Category.id == category_id, Category.workspace_id == workspace.id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found")
    # Historical transactions keep their classification via SET NULL, so
    # deleting a category never destroys history.
    db.delete(cat)
    db.commit()
    return {"ok": True, "deleted": category_id}
