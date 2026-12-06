"""Budget service (Stage 11): status computation and the 75% warning.

A budget warning is created once per budget per month when spending crosses
the configured threshold (default 75% of the limit). The warning is a real
notification row and a flag on the status response — never a guess.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Budget, Category, Notification, Transaction
from app.services.analytics import _month_bounds


def spent_for_budget(db: Session, workspace_id: str, budget: Budget, ref: date | None = None) -> Decimal:
    ref = ref or date.today()
    if budget.period == "weekly":
        start = ref - timedelta(days=ref.weekday())
        end = start + timedelta(days=6)
    elif budget.period == "annual":
        start, end = date(ref.year, 1, 1), date(ref.year, 12, 31)
    elif budget.period == "custom" and budget.start_date and budget.end_date:
        start, end = budget.start_date, budget.end_date
    else:  # monthly
        start, end = _month_bounds(ref.year, ref.month)
    q = db.query(func.coalesce(func.sum(Transaction.amount), 0)).filter(
        Transaction.workspace_id == workspace_id,
        Transaction.type == "expense",
        Transaction.date >= start,
        Transaction.date <= end,
    )
    if budget.category_id:
        q = q.filter(Transaction.category_id == budget.category_id)
    return Decimal(str(q.scalar() or 0))


def budget_status(db: Session, workspace_id: str, user_id: str, ref: date | None = None) -> list[dict]:
    ref = ref or date.today()
    out = []
    for budget in db.query(Budget).filter(Budget.workspace_id == workspace_id).all():
        spent = spent_for_budget(db, workspace_id, budget, ref)
        limit = Decimal(str(budget.limit_amount))
        pct = float(spent / limit * 100) if limit > 0 else 0.0
        warning = pct >= settings.budget_warning_threshold * 100
        if warning:
            _maybe_notify(db, workspace_id, user_id, budget, pct, ref)
        cat_name = None
        if budget.category_id:
            cat = db.query(Category).filter(Category.id == budget.category_id).first()
            cat_name = cat.name if cat else None
        out.append({
            "id": budget.id,
            "category_id": budget.category_id,
            "category_name": cat_name,
            "period": budget.period,
            "limit": str(limit),
            "spent": str(spent),
            "remaining": str(limit - spent),
            "pct_used": round(pct, 2),
            "warning": warning,
            "threshold_pct": int(settings.budget_warning_threshold * 100),
            "start_date": budget.start_date.isoformat(),
            "end_date": budget.end_date.isoformat() if budget.end_date else None,
        })
    return out


def _maybe_notify(db: Session, workspace_id: str, user_id: str, budget: Budget, pct: float, ref: date) -> None:
    """One warning notification per budget per calendar month."""
    month_key = f"{ref.year}-{ref.month:02d}"
    title = "Budget warning"
    existing = (
        db.query(Notification)
        .filter(
            Notification.workspace_id == workspace_id,
            Notification.kind == "budget_warning",
            Notification.title == title,
            func.to_char(Notification.created_at, "YYYY-MM") == month_key,
            Notification.message.like(f"%{budget.id}%"),
        )
        .first()
    )
    if existing:
        return
    cat_name = "overall spending"
    if budget.category_id:
        cat = db.query(Category).filter(Category.id == budget.category_id).first()
        cat_name = cat.name if cat else cat_name
    db.add(Notification(
        workspace_id=workspace_id,
        user_id=user_id,
        kind="budget_warning",
        title=title,
        message=(
            f"Your {cat_name} budget is at {pct:.0f}% of its ₹{budget.limit_amount} limit "
            f"this month (budget id {budget.id})."
        ),
    ))
    db.commit()
