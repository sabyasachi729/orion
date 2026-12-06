"""Cash in hand: the money the user actually has to spend, all-time.

Cash in hand = opening balances + income - expenses
               + cash received from borrowing
               - asset purchases - investment purchases,
floored at zero.

- Income and expenses are the workspace's transactions.
- Borrowing only counts when the money actually came into the user's
  hands (a personal loan, money borrowed from a person). A home or car
  loan pays the seller, not the user, so it does not add cash. Old
  liabilities were recorded before this existed, so they default to not
  adding cash — they never retroactively inflate the figure.
- Asset purchases spend cash. For an Asset record the amount spent is
  its current_value (the value at creation).
- Investment purchases spend cash too: units x purchase price, or the
  current value when no purchase price was given.
- Loan repayments and EMIs are already expenses, so they are counted
  once, in expenses — never again here.
- The figure is floored at zero: cash in hand can never be negative.
  For old data where the recorded history implies negative cash (money
  was spent that was never recorded as income or borrowing), the cash
  shows as zero and new spending needs borrowing until income covers it.
"""
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import Account, Asset, Investment, Liability, Transaction


def _dec(v) -> Decimal:
    return Decimal(str(v)) if v is not None else Decimal("0")


def investment_cost(units, purchase_price, current_price) -> Decimal:
    """What was actually spent to buy this investment: units x purchase
    price when both are known, otherwise the current value."""
    u = _dec(units) if units is not None else None
    p = _dec(purchase_price) if purchase_price is not None else None
    current = _dec(current_price)
    if u is not None and p is not None:
        return u * p
    return u * current if u is not None else current


def liability_brings_cash(kind: str | None, name: str | None) -> bool:
    """Does taking on this liability put cash in the user's hands?

    Money borrowed from a person, or a personal/business loan, is paid
    to the user — it is cash to spend. A home, car or bike loan pays the
    seller; a credit-card bill and an education loan pay someone else;
    an overdraft is a facility, not cash drawn. When in doubt, say no:
    never inflate cash on a guess.
    """
    k = (kind or "").strip().lower()
    n = (name or "").strip().lower()
    if k in ("mortgage", "credit_card"):
        return False
    if n in ("home loan", "car loan", "bike loan", "education loan",
             "credit card", "overdraft"):
        return False
    if n.startswith("loan from "):
        return True
    if n in ("personal loan", "business loan", "gold loan",
             "loan against property", "loan"):
        return True
    return False


def cash_in_hand(db: Session, workspace_id: str) -> Decimal:
    """Overall cash in hand for a workspace, all-time, never negative."""
    opening = sum(
        (_dec(a.opening_balance) for a in db.query(Account).filter(
            Account.workspace_id == workspace_id,
            Account.is_archived.is_(False)).all()),
        Decimal("0"))
    income = sum(
        (_dec(t.amount) for t in db.query(Transaction).filter(
            Transaction.workspace_id == workspace_id,
            Transaction.type == "income").all()),
        Decimal("0"))
    expense = sum(
        (_dec(t.amount) for t in db.query(Transaction).filter(
            Transaction.workspace_id == workspace_id,
            Transaction.type == "expense").all()),
        Decimal("0"))
    borrowed = sum(
        (_dec(l.outstanding_amount) for l in db.query(Liability).filter(
            Liability.workspace_id == workspace_id,
            Liability.cash_received.is_(True)).all()),
        Decimal("0"))
    assets = sum(
        (_dec(a.current_value) for a in db.query(Asset).filter(
            Asset.workspace_id == workspace_id).all()),
        Decimal("0"))
    investments = sum(
        (investment_cost(i.units, i.purchase_price, i.current_price)
         for i in db.query(Investment).filter(
            Investment.workspace_id == workspace_id).all()),
        Decimal("0"))
    raw = opening + income - expense + borrowed - assets - investments
    # Cash in hand can never be negative: old data that overspent (or a
    # bulk import that bypassed the spend rule) shows as zero, never as
    # a negative balance. Two decimal places, like every other amount
    # the API returns.
    return max(Decimal("0"), raw).quantize(Decimal("0.01"))


def spend_shortfall(db: Session, workspace_id: str, amount: Decimal) -> tuple[Decimal, Decimal]:
    """(cash in hand, shortfall) for a spend of `amount`.

    The shortfall is 0 when the spend is affordable. It is the amount
    the user would have to borrow for the spend to go through.
    """
    cash = cash_in_hand(db, workspace_id)
    shortfall = amount - cash
    return cash, (shortfall if shortfall > 0 else Decimal("0"))


def not_enough_cash_error(cash: Decimal, amount: Decimal, shortfall: Decimal):
    """The 422 for a spend that costs more than the cash in hand.

    The detail is a plain-words message the frontend shows as-is, plus
    the numbers, so the dialog box can offer to borrow the shortfall.
    Nothing is borrowed by raising this — borrowing only happens when
    the user explicitly agrees and the caller creates the liability.
    """
    from fastapi import HTTPException

    from app.services.analytics import format_inr

    return HTTPException(status_code=422, detail={
        "code": "not_enough_cash",
        "cash_in_hand": str(cash),
        "amount": str(amount),
        "shortfall": str(shortfall),
        "message": (
            f"You have {format_inr(cash)} cash in hand but this costs "
            f"{format_inr(amount)}. You are {format_inr(shortfall)} short."
        ),
    })


def create_borrow_liability(db: Session, workspace_id: str, amount: Decimal,
                            label: str) -> Liability:
    """A liability for money borrowed to cover a spend. It counts as
    cash received, because the borrowed money is what pays for the spend.
    The caller commits; this only adds the row."""
    liab = Liability(
        workspace_id=workspace_id,
        name=f"Borrowed to cover {label}",
        kind="loan",
        outstanding_amount=amount,
        cash_received=True,
    )
    db.add(liab)
    return liab
