"""Transactions API (Stages 9–10) — including the dialog-box parser endpoint.

DELETE is a hard delete: the row is removed from the database, the
frontend drops it from every view, and only an audit-trail entry remains
(so a wrong entry is truly gone from frontend, backend and database).
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_workspace
from app.models import Account, AuditEvent, Category, Transaction, User, Workspace, WorkspaceMember
from app.schemas import ParseIn, TransactionIn, TransactionOut
from app.services.parser import get_or_create_category, parse_multi, parse_text

router = APIRouter(prefix="/transactions", tags=["transactions"])


def _audit(db: Session, workspace_id: str, user_id: str, entity: str, entity_id: str, action: str, detail: dict) -> None:
    db.add(AuditEvent(workspace_id=workspace_id, user_id=user_id, entity=entity,
                      entity_id=entity_id, action=action, detail=detail))


def _out(db: Session, txn: Transaction) -> TransactionOut:
    cat = db.query(Category).filter(Category.id == txn.category_id).first() if txn.category_id else None
    acct = db.query(Account).filter(Account.id == txn.account_id).first() if txn.account_id else None
    member = db.query(WorkspaceMember).filter(WorkspaceMember.id == txn.member_id).first() if txn.member_id else None
    return TransactionOut(
        id=txn.id, type=txn.type, amount=txn.amount, currency=txn.currency, date=txn.date,
        account_id=txn.account_id, account_name=acct.name if acct else None,
        category_id=txn.category_id, category_name=cat.name if cat else None,
        category_color=cat.color if cat else None,
        member_id=txn.member_id, member_name=member.name if member else None,
        quantity=txn.quantity, quantity_unit=txn.quantity_unit,
        description=txn.description, merchant=txn.merchant, notes=txn.notes,
        tags=txn.tags or [], source=txn.source, raw_text=txn.raw_text, created_at=txn.created_at,
    )


def _resolve_member(db: Session, workspace: Workspace, member_id: str | None) -> str | None:
    """Validate a member id (joint/business) — it must belong to this workspace."""
    if not member_id:
        return None
    member = db.query(WorkspaceMember).filter(
        WorkspaceMember.id == member_id, WorkspaceMember.workspace_id == workspace.id).first()
    if not member:
        raise HTTPException(status_code=400, detail="Member not found in this workspace")
    return member.id


def _default_account_id(db: Session, workspace: Workspace) -> str | None:
    """The workspace's one auto-created account — entries land there unless
    the caller picked an account explicitly."""
    account = db.query(Account).filter(Account.workspace_id == workspace.id).first()
    return account.id if account else None


@router.post("/parse")
def parse_sentence(data: ParseIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    """The dialog box: parse plain words into one or more entry drafts.

    Nothing is saved here. The frontend shows the draft(s) and asks the
    user to confirm (or correct) them first — money is never guessed.
    A message may hold several entries ("spent 500 on groceries and
    1000 on fuel", "bought a bike for 50000. I bought a car for
    300000."): the response carries them in ``items`` (one draft per
    entry) and repeats the first one at the top level, so a single
    entry behaves exactly as before.
    """
    items = parse_multi(data.text, db, workspace.id)
    out = items[0].to_dict()
    out["items"] = [it.to_dict() for it in items]
    return out


@router.post("", response_model=TransactionOut, status_code=201)
def create_transaction(data: TransactionIn, db: Session = Depends(get_db),
                       workspace: Workspace = Depends(get_workspace), user: User = Depends(get_current_user)):
    if data.account_id:
        account = db.query(Account).filter(Account.id == data.account_id, Account.workspace_id == workspace.id).first()
        if not account:
            raise HTTPException(status_code=400, detail="Account not found in this workspace")
    else:
        data.account_id = _default_account_id(db, workspace)
    member_id = _resolve_member(db, workspace, data.member_id)
    category_id = data.category_id
    if data.category_name and data.type in ("income", "expense"):
        category_id = get_or_create_category(db, workspace.id, data.type, data.category_name.strip()).id
    elif category_id:
        cat = db.query(Category).filter(Category.id == category_id, Category.workspace_id == workspace.id).first()
        if not cat:
            raise HTTPException(status_code=400, detail="Category not found in this workspace")
    if data.type == "expense":
        # An expense is a spend: it cannot cost more than the cash in
        # hand. Unless the user explicitly agreed to borrow the
        # shortfall, stop it here with a plain-words shortfall instead
        # of saving an expense the user cannot pay for.
        from app.services.cash import (
            create_borrow_liability, not_enough_cash_error, spend_shortfall)
        cash, shortfall = spend_shortfall(db, workspace.id, data.amount)
        if shortfall > 0:
            if not data.borrow_shortfall:
                raise not_enough_cash_error(cash, data.amount, shortfall)
            create_borrow_liability(
                db, workspace.id, shortfall,
                data.category_name or (data.description.strip() or "this expense"))
    txn = Transaction(
        workspace_id=workspace.id, account_id=data.account_id, category_id=category_id,
        type=data.type, amount=data.amount, currency="INR", date=data.date,
        description=data.description.strip(), merchant=data.merchant, notes=data.notes,
        tags=data.tags, raw_text=data.raw_text, source=data.source, member_id=member_id,
        quantity=data.quantity, quantity_unit=data.quantity_unit,
    )
    db.add(txn)
    db.flush()
    _audit(db, workspace.id, user.id, "transaction", txn.id, "create",
           {"type": txn.type, "amount": str(txn.amount), "date": txn.date.isoformat()})
    db.commit()
    return _out(db, txn)


@router.get("", response_model=list[TransactionOut])
def list_transactions(
    start: date | None = Query(default=None, description="First day (inclusive)"),
    end: date | None = Query(default=None, description="Last day (inclusive)"),
    type: str | None = Query(default=None),
    category_id: str | None = Query(default=None),
    account_id: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=200, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
):
    q = db.query(Transaction).filter(Transaction.workspace_id == workspace.id)
    if start:
        q = q.filter(Transaction.date >= start)
    if end:
        q = q.filter(Transaction.date <= end)
    if type:
        q = q.filter(Transaction.type == type)
    if category_id:
        q = q.filter(Transaction.category_id == category_id)
    if account_id:
        q = q.filter(Transaction.account_id == account_id)
    if search:
        like = f"%{search}%"
        q = q.filter(Transaction.description.ilike(like) | Transaction.merchant.ilike(like))
    rows = q.order_by(Transaction.date.desc(), Transaction.created_at.desc()).offset(offset).limit(limit).all()
    return [_out(db, t) for t in rows]


@router.get("/{txn_id}", response_model=TransactionOut)
def get_transaction(txn_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    txn = db.query(Transaction).filter(Transaction.id == txn_id, Transaction.workspace_id == workspace.id).first()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return _out(db, txn)


@router.put("/{txn_id}", response_model=TransactionOut)
def update_transaction(txn_id: str, data: TransactionIn, db: Session = Depends(get_db),
                       workspace: Workspace = Depends(get_workspace), user: User = Depends(get_current_user)):
    txn = db.query(Transaction).filter(Transaction.id == txn_id, Transaction.workspace_id == workspace.id).first()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")
    if data.type == "expense":
        # Editing an expense is a spend too: the cash available is what
        # is in hand once the old entry is taken away (removing an old
        # expense frees its amount; removing an old income takes it back).
        from decimal import Decimal

        from app.services.cash import (
            cash_in_hand, create_borrow_liability, not_enough_cash_error)
        cash = cash_in_hand(db, workspace.id)
        old = Decimal(str(txn.amount))
        if txn.type == "expense":
            available = cash + old
        elif txn.type == "income":
            available = cash - old
        else:
            available = cash
        if available < 0:
            available = Decimal("0")
        shortfall = data.amount - available
        if shortfall > 0:
            if not data.borrow_shortfall:
                raise not_enough_cash_error(available, data.amount, shortfall)
            create_borrow_liability(
                db, workspace.id, shortfall,
                data.category_name or (data.description.strip() or "this expense"))
    category_id = data.category_id
    if data.category_name and data.type in ("income", "expense"):
        category_id = get_or_create_category(db, workspace.id, data.type, data.category_name.strip()).id
    txn.type = data.type
    txn.amount = data.amount
    txn.date = data.date
    txn.account_id = data.account_id or _default_account_id(db, workspace)
    txn.category_id = category_id
    txn.member_id = _resolve_member(db, workspace, data.member_id)
    txn.description = data.description.strip()
    txn.merchant = data.merchant
    txn.notes = data.notes
    txn.tags = data.tags
    _audit(db, workspace.id, user.id, "transaction", txn.id, "update",
           {"type": txn.type, "amount": str(txn.amount), "date": txn.date.isoformat()})
    db.commit()
    return _out(db, txn)


@router.delete("/{txn_id}")
def delete_transaction(txn_id: str, db: Session = Depends(get_db),
                       workspace: Workspace = Depends(get_workspace), user: User = Depends(get_current_user)):
    """Total removal: the row is deleted from the database (and the
    frontend removes it from every view). Only an audit entry remains."""
    txn = db.query(Transaction).filter(Transaction.id == txn_id, Transaction.workspace_id == workspace.id).first()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")
    detail = {"type": txn.type, "amount": str(txn.amount), "date": txn.date.isoformat(),
              "description": txn.description}
    if txn.transfer_group:
        # A transfer is a pair: deleting one leg deletes both, so the books stay balanced.
        db.query(Transaction).filter(Transaction.transfer_group == txn.transfer_group).delete()
    else:
        db.delete(txn)
    _audit(db, workspace.id, user.id, "transaction", txn_id, "delete", detail)
    db.commit()
    return {"ok": True, "deleted": txn_id}
