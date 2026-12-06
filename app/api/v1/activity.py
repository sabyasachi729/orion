"""Unified activity feed (v6) — one chronological history for everything
the user does with money: income/expense/transfer transactions, asset
operations (buying a car, Apple stocks, a flat…) and liability operations
(taking a loan). The Transactions page shows this feed instead of only
transactions, with the same row style, filters and search.

Selling an asset and repaying a loan already flow through as ordinary
transactions — "sold Apple stocks for ₹42,000" is an income transaction
and an EMI is an expense transaction — so they appear in this feed too,
next to the asset/liability rows they belong with. Closing a liability
is deleting it (from Assets & Net Worth), which removes its row here.

DELETE is a hard delete of the underlying record (transaction, asset or
liability), exactly like the existing delete endpoints — the row is gone
from the database, not merely hidden.
"""
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_workspace
from app.models import Asset, AuditEvent, Category, Liability, Transaction, User, Workspace
from app.schemas import ActivityItem

router = APIRouter(prefix="/activity", tags=["activity"])

_KIND_LABEL = {
    "vehicle": "Vehicle", "property": "Property", "investment": "Investment",
    "other": "Asset", "deposit": "Deposit",
    "loan": "Loan", "credit_card": "Credit card", "mortgage": "Mortgage",
}


def _audit(db: Session, workspace_id: str, user_id: str, entity: str, entity_id: str, action: str, detail: dict) -> None:
    db.add(AuditEvent(workspace_id=workspace_id, user_id=user_id, entity=entity,
                      entity_id=entity_id, action=action, detail=detail))


@router.get("", response_model=list[ActivityItem])
def list_activity(
    start: date | None = Query(default=None, description="First day (inclusive)"),
    end: date | None = Query(default=None, description="Last day (inclusive)"),
    kind: str | None = Query(default=None, description="income | expense | transfer | asset | liability"),
    category_id: str | None = Query(default=None, description="Transactions only: filter to one category. Assets and liabilities have no category, so they are left out when this is set."),
    search: str | None = Query(default=None),
    limit: int = Query(default=200, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
):
    if kind and kind not in ("income", "expense", "transfer", "asset", "liability"):
        raise HTTPException(status_code=400, detail="Unknown kind")
    items: list[ActivityItem] = []
    like = f"%{search}%" if search else None

    # --- transactions (income / expense / transfer)
    if kind is None or kind in ("income", "expense", "transfer"):
        q = db.query(Transaction).filter(Transaction.workspace_id == workspace.id)
        if start:
            q = q.filter(Transaction.date >= start)
        if end:
            q = q.filter(Transaction.date <= end)
        if kind in ("income", "expense", "transfer"):
            q = q.filter(Transaction.type == kind)
        if category_id:
            q = q.filter(Transaction.category_id == category_id)
        if like:
            q = q.filter(Transaction.description.ilike(like) | Transaction.merchant.ilike(like))
        for t in q.all():
            cat = db.query(Category).filter(Category.id == t.category_id).first() if t.category_id else None
            items.append(ActivityItem(
                id=f"txn:{t.id}", kind=t.type, entity="transaction", entity_id=t.id,
                name=t.description or (cat.name if cat else t.type),
                detail=cat.name if cat else None,
                amount=t.amount, currency=t.currency, date=t.date, created_at=t.created_at,
                quantity=t.quantity, quantity_unit=t.quantity_unit))

    # --- assets (bought / added). The date filter runs in Python below
    # because acquired_date may be NULL (then created_at is the date).
    # A category filter means "transactions in this category" — assets
    # and liabilities have no category, so they are left out.
    if (kind is None or kind == "asset") and not category_id:
        q = db.query(Asset).filter(Asset.workspace_id == workspace.id)
        for a in q.all():
            d = a.acquired_date or (a.created_at.date() if a.created_at else date.today())
            if start and d < start:
                continue
            if end and d > end:
                continue
            if like and like.strip("%").lower() not in a.name.lower():
                continue
            items.append(ActivityItem(
                id=f"asset:{a.id}", kind="asset", entity="asset", entity_id=a.id,
                name=a.name, detail=f"{_KIND_LABEL.get(a.kind, 'Asset')} · Asset",
                amount=a.current_value, currency=a.currency, date=d, created_at=a.created_at,
                quantity=a.quantity, quantity_unit=a.quantity_unit))

    # --- liabilities (taken on). Same category rule as assets.
    if (kind is None or kind == "liability") and not category_id:
        q = db.query(Liability).filter(Liability.workspace_id == workspace.id)
        for liab in q.all():
            d = liab.created_at.date() if liab.created_at else date.today()
            if start and d < start:
                continue
            if end and d > end:
                continue
            if like and like.strip("%").lower() not in liab.name.lower():
                continue
            items.append(ActivityItem(
                id=f"liability:{liab.id}", kind="liability", entity="liability", entity_id=liab.id,
                name=liab.name, detail=f"{_KIND_LABEL.get(liab.kind, 'Loan')} · Liability",
                amount=liab.outstanding_amount, currency=liab.currency, date=d,
                created_at=liab.created_at))

    items.sort(key=lambda i: (i.date, i.created_at), reverse=True)
    return items[offset:offset + limit]


@router.delete("/{item_id}")
def delete_activity_item(item_id: str, db: Session = Depends(get_db),
                         workspace: Workspace = Depends(get_workspace),
                         user: User = Depends(get_current_user)):
    """Delete the underlying record of one feed row — transaction, asset
    or liability — from the database."""
    try:
        prefix, entity_id = item_id.split(":", 1)
    except ValueError:
        raise HTTPException(status_code=400, detail="Bad activity id")
    if prefix == "txn":
        txn = db.query(Transaction).filter(
            Transaction.id == entity_id, Transaction.workspace_id == workspace.id).first()
        if not txn:
            raise HTTPException(status_code=404, detail="Transaction not found")
        detail = {"type": txn.type, "amount": str(txn.amount), "date": txn.date.isoformat(),
                  "description": txn.description}
        if txn.transfer_group:
            db.query(Transaction).filter(Transaction.transfer_group == txn.transfer_group).delete()
        else:
            db.delete(txn)
        _audit(db, workspace.id, user.id, "transaction", entity_id, "delete", detail)
    elif prefix == "asset":
        asset = db.query(Asset).filter(
            Asset.id == entity_id, Asset.workspace_id == workspace.id).first()
        if not asset:
            raise HTTPException(status_code=404, detail="Asset not found")
        _audit(db, workspace.id, user.id, "asset", entity_id, "delete",
               {"name": asset.name, "amount": str(asset.current_value)})
        db.delete(asset)
    elif prefix == "liability":
        liab = db.query(Liability).filter(
            Liability.id == entity_id, Liability.workspace_id == workspace.id).first()
        if not liab:
            raise HTTPException(status_code=404, detail="Liability not found")
        _audit(db, workspace.id, user.id, "liability", entity_id, "delete",
               {"name": liab.name, "amount": str(liab.outstanding_amount)})
        db.delete(liab)
    else:
        raise HTTPException(status_code=400, detail="Unknown activity kind")
    db.commit()
    return {"ok": True, "deleted": item_id}
