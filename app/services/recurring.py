"""Recurring transactions (Stage 13): generate due occurrences.

Generation is explicit (POST /recurring/run-due) and idempotent: for each
active schedule it creates one transaction per missed occurrence, then
advances next_due_date. A scheduled payment is never created for a future
date, and an occurrence is never generated twice.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.models import Recurring, Transaction


def _advance(d: date, frequency: str, interval: int) -> date:
    if frequency == "daily":
        return d + relativedelta(days=interval)
    if frequency == "weekly":
        return d + relativedelta(weeks=interval)
    if frequency == "quarterly":
        return d + relativedelta(months=3 * interval)
    if frequency == "annual":
        return d + relativedelta(years=interval)
    return d + relativedelta(months=interval)  # monthly


def run_due(db: Session, workspace_id: str, today: date | None = None) -> list[dict]:
    today = today or date.today()
    created: list[dict] = []
    schedules = (
        db.query(Recurring)
        .filter(Recurring.workspace_id == workspace_id, Recurring.is_active.is_(True))
        .all()
    )
    for sched in schedules:
        while sched.next_due_date <= today and (not sched.end_date or sched.next_due_date <= sched.end_date):
            txn = Transaction(
                workspace_id=workspace_id,
                account_id=sched.account_id,
                category_id=sched.category_id,
                type=sched.type,
                amount=Decimal(str(sched.amount)),
                currency=sched.currency,
                date=sched.next_due_date,
                description=sched.description,
                source="recurring",
            )
            db.add(txn)
            created.append({
                "recurring_id": sched.id,
                "transaction_id": txn.id,
                "date": sched.next_due_date.isoformat(),
                "amount": str(sched.amount),
                "description": sched.description,
            })
            sched.next_due_date = _advance(sched.next_due_date, sched.frequency, sched.interval)
        sched.last_generated_at = today
    db.commit()
    return created
