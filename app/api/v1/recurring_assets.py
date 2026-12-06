"""Recurring API (Stage 13) and financial-position API (Stage 14:
assets, liabilities, investments, net worth)."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_workspace
from app.models import Account, Asset, Investment, Liability, Recurring, Valuation, Workspace
from app.schemas import (
    AssetIn, InvestmentIn, LiabilityIn, RecurringIn, RecurringOut, ValuationIn,
)
from app.services.recurring import run_due

router = APIRouter(tags=["recurring", "position"])


# --------------------------------------------------------------- recurring
@router.get("/recurring", response_model=list[RecurringOut])
def list_recurring(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    return [RecurringOut(id=r.id, type=r.type, amount=r.amount, description=r.description,
                         frequency=r.frequency, interval=r.interval, next_due_date=r.next_due_date,
                         end_date=r.end_date, is_active=r.is_active)
            for r in db.query(Recurring).filter(Recurring.workspace_id == workspace.id).order_by(Recurring.next_due_date).all()]


@router.post("/recurring", response_model=RecurringOut, status_code=201)
def create_recurring(data: RecurringIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    # There is exactly one account per workspace (auto-created). The UI no
    # longer asks for one, so land the schedule on that account unless the
    # caller picked one explicitly.
    account_id = data.account_id
    if not account_id:
        account = db.query(Account).filter(Account.workspace_id == workspace.id).first()
        account_id = account.id if account else None
    rec = Recurring(workspace_id=workspace.id, type=data.type, amount=data.amount,
                    description=data.description.strip(), account_id=account_id,
                    category_id=data.category_id, frequency=data.frequency, interval=data.interval,
                    next_due_date=data.next_due_date, end_date=data.end_date)
    db.add(rec)
    db.commit()
    return RecurringOut(id=rec.id, type=rec.type, amount=rec.amount, description=rec.description,
                        frequency=rec.frequency, interval=rec.interval, next_due_date=rec.next_due_date,
                        end_date=rec.end_date, is_active=rec.is_active)


@router.post("/recurring/run-due")
def run_due_now(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    created = run_due(db, workspace.id)
    return {"ok": True, "created": len(created), "transactions": created}


@router.put("/recurring/{rec_id}/pause")
def pause_recurring(rec_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    rec = db.query(Recurring).filter(Recurring.id == rec_id, Recurring.workspace_id == workspace.id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Recurring item not found")
    rec.is_active = False
    db.commit()
    return {"ok": True, "is_active": False}


@router.put("/recurring/{rec_id}/resume")
def resume_recurring(rec_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    rec = db.query(Recurring).filter(Recurring.id == rec_id, Recurring.workspace_id == workspace.id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Recurring item not found")
    rec.is_active = True
    if rec.next_due_date < date.today():
        rec.next_due_date = date.today()
    db.commit()
    return {"ok": True, "is_active": True}


@router.delete("/recurring/{rec_id}")
def delete_recurring(rec_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    rec = db.query(Recurring).filter(Recurring.id == rec_id, Recurring.workspace_id == workspace.id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Recurring item not found")
    db.delete(rec)
    db.commit()
    return {"ok": True, "deleted": rec_id}


# --------------------------------------------------------------- assets
@router.get("/assets")
def list_assets(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    return [{"id": a.id, "name": a.name, "kind": a.kind, "current_value": str(a.current_value),
             "acquired_date": a.acquired_date.isoformat() if a.acquired_date else None, "notes": a.notes}
            for a in db.query(Asset).filter(Asset.workspace_id == workspace.id).all()]


@router.post("/assets", status_code=201)
def create_asset(data: AssetIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    # Buying an asset is a spend: it cannot cost more than the cash in
    # hand. Unless the user explicitly agreed to borrow the shortfall,
    # stop it here with a plain-words shortfall.
    from app.services.cash import (
        create_borrow_liability, not_enough_cash_error, spend_shortfall)
    cash, shortfall = spend_shortfall(db, workspace.id, data.current_value)
    if shortfall > 0:
        if not data.borrow_shortfall:
            raise not_enough_cash_error(cash, data.current_value, shortfall)
        create_borrow_liability(db, workspace.id, shortfall, data.name.strip())
    asset = Asset(workspace_id=workspace.id, name=data.name.strip(), kind=data.kind,
                  current_value=data.current_value, acquired_date=data.acquired_date, notes=data.notes,
                  quantity=data.quantity, quantity_unit=data.quantity_unit)
    db.add(asset)
    db.commit()
    return {"ok": True, "id": asset.id}


@router.delete("/assets/{asset_id}")
def delete_asset(asset_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    asset = db.query(Asset).filter(Asset.id == asset_id, Asset.workspace_id == workspace.id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    db.delete(asset)
    db.commit()
    return {"ok": True, "deleted": asset_id}


# --------------------------------------------------------------- liabilities
@router.get("/liabilities")
def list_liabilities(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    return [{"id": l.id, "name": l.name, "kind": l.kind, "outstanding_amount": str(l.outstanding_amount),
             "interest_rate": str(l.interest_rate) if l.interest_rate is not None else None,
             "due_date": l.due_date.isoformat() if l.due_date else None, "notes": l.notes}
            for l in db.query(Liability).filter(Liability.workspace_id == workspace.id).all()]


@router.post("/liabilities", status_code=201)
def create_liability(data: LiabilityIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    # Whether this loan puts cash in the user's hands is decided here,
    # from the kind and the name — money borrowed from a person or a
    # personal loan does; a home or car loan pays the seller, so it
    # does not. Old liabilities keep cash_received False.
    from app.services.cash import liability_brings_cash
    liab = Liability(workspace_id=workspace.id, name=data.name.strip(), kind=data.kind,
                     outstanding_amount=data.outstanding_amount, interest_rate=data.interest_rate,
                     due_date=data.due_date, notes=data.notes,
                     cash_received=liability_brings_cash(data.kind, data.name))
    db.add(liab)
    db.commit()
    return {"ok": True, "id": liab.id}


@router.delete("/liabilities/{liability_id}")
def delete_liability(liability_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    liab = db.query(Liability).filter(Liability.id == liability_id, Liability.workspace_id == workspace.id).first()
    if not liab:
        raise HTTPException(status_code=404, detail="Liability not found")
    db.delete(liab)
    db.commit()
    return {"ok": True, "deleted": liability_id}


# --------------------------------------------------------------- investments
@router.get("/investments")
def list_investments(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    out = []
    for inv in db.query(Investment).filter(Investment.workspace_id == workspace.id).all():
        units = Decimal(str(inv.units)) if inv.units is not None else None
        purchase = Decimal(str(inv.purchase_price)) if inv.purchase_price is not None else None
        current = Decimal(str(inv.current_price))
        invested = (units * purchase) if units is not None and purchase is not None else None
        current_value = (units * current) if units is not None else current
        gain = (current_value - invested) if invested is not None else None
        out.append({"id": inv.id, "name": inv.name, "asset_type": inv.asset_type,
                    "units": str(units) if units is not None else None,
                    "purchase_price": str(purchase) if purchase is not None else None,
                    "current_price": str(current),
                    "invested": str(invested) if invested is not None else None,
                    "current_value": str(current_value),
                    "gain": str(gain) if gain is not None else None,
                    "purchase_date": inv.purchase_date.isoformat() if inv.purchase_date else None})
    return out


@router.post("/investments", status_code=201)
def create_investment(data: InvestmentIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    # Buying an investment is a spend, same as buying an asset: it
    # cannot cost more than the cash in hand unless the user explicitly
    # agreed to borrow the shortfall.
    from app.services.cash import (
        create_borrow_liability, investment_cost, not_enough_cash_error,
        spend_shortfall)
    cost = investment_cost(data.units, data.purchase_price, data.current_price)
    cash, shortfall = spend_shortfall(db, workspace.id, cost)
    if shortfall > 0:
        if not data.borrow_shortfall:
            raise not_enough_cash_error(cash, cost, shortfall)
        create_borrow_liability(db, workspace.id, shortfall, data.name.strip())
    inv = Investment(workspace_id=workspace.id, name=data.name.strip(), asset_type=data.asset_type,
                     units=data.units, purchase_price=data.purchase_price,
                     current_price=data.current_price, purchase_date=data.purchase_date, notes=data.notes)
    db.add(inv)
    db.commit()
    return {"ok": True, "id": inv.id}


@router.post("/investments/{inv_id}/valuations", status_code=201)
def add_valuation(inv_id: str, data: ValuationIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    inv = db.query(Investment).filter(Investment.id == inv_id, Investment.workspace_id == workspace.id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investment not found")
    db.add(Valuation(investment_id=inv_id, value_date=data.value_date, value=data.value))
    db.commit()
    return {"ok": True}


@router.get("/investments/{inv_id}/valuations")
def list_valuations(inv_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    inv = db.query(Investment).filter(Investment.id == inv_id, Investment.workspace_id == workspace.id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investment not found")
    return [{"value_date": v.value_date.isoformat(), "value": str(v.value)}
            for v in db.query(Valuation).filter(Valuation.investment_id == inv_id).order_by(Valuation.value_date).all()]


@router.delete("/investments/{inv_id}")
def delete_investment(inv_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    inv = db.query(Investment).filter(Investment.id == inv_id, Investment.workspace_id == workspace.id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investment not found")
    db.delete(inv)
    db.commit()
    return {"ok": True, "deleted": inv_id}


# --------------------------------------------------------------- net worth
@router.get("/net-worth")
def net_worth(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    """Net worth = total assets − total liabilities. Account balances are
    the cash in hand (opening + income − expenses + cash received from
    borrowing − asset and investment purchases, floored at zero);
    investments at current value. Nothing is double-counted: goal
    allocations are not separate money, and transfers net to zero."""
    from app.services.cash import cash_in_hand

    accounts_total = cash_in_hand(db, workspace.id)
    assets_total = sum((Decimal(str(a.current_value)) for a in
                        db.query(Asset).filter(Asset.workspace_id == workspace.id).all()), Decimal("0"))
    investments_total = Decimal("0")
    for inv in db.query(Investment).filter(Investment.workspace_id == workspace.id).all():
        units = Decimal(str(inv.units)) if inv.units is not None else Decimal("1")
        investments_total += units * Decimal(str(inv.current_price))
    liabilities_total = sum((Decimal(str(l.outstanding_amount)) for l in
                             db.query(Liability).filter(Liability.workspace_id == workspace.id).all()), Decimal("0"))
    total_assets = accounts_total + assets_total + investments_total
    return {
        "accounts": str(accounts_total),
        "assets": str(assets_total),
        "investments": str(investments_total),
        "total_assets": str(total_assets),
        "liabilities": str(liabilities_total),
        "net_worth": str(total_assets - liabilities_total),
    }
