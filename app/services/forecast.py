"""Forecasting service (Stage 17): project the future from relevant past
data, with honest uncertainty.

Method: ordinary least squares (numpy) on monthly expense totals, plus a
plain historical-average projection for comparison. The response always
carries the method used, how many months of history it used, and a range —
never a single number presented as fact. With fewer than 3 months of
history the service says so plainly and refuses to invent a forecast.
A forecast is never 100% accurate, and ORION never pretends
otherwise.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Transaction


def monthly_expense_history(db: Session, workspace_id: str, months: int = 12) -> list[dict]:
    rows = (
        db.query(
            func.date_trunc("month", Transaction.date).label("month"),
            func.coalesce(func.sum(Transaction.amount), 0).label("total"),
        )
        .filter(Transaction.workspace_id == workspace_id, Transaction.type == "expense")
        .group_by("month")
        .order_by("month")
        .all()
    )
    history = [{"month": r.month.strftime("%Y-%m"), "expense": float(r.total)} for r in rows]
    return history[-months:]


def forecast_expenses(db: Session, workspace_id: str, months_ahead: int = 3) -> dict:
    history = monthly_expense_history(db, workspace_id, months=12)
    n = len(history)
    if n < 3:
        return {
            "ready": False,
            "months_used": n,
            "reason": (
                f"Only {n} month(s) of expense history so far. "
                "ORION needs at least 3 months before it can project the future — "
                "keep recording and check back."
            ),
            "method": None,
            "history": history,
            "projections": [],
        }

    df = pd.DataFrame(history)
    x = np.arange(n, dtype=float)
    y = df["expense"].to_numpy(dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    fitted = slope * x + intercept
    residuals = y - fitted
    std = float(np.std(residuals, ddof=1)) if n > 2 else 0.0
    avg = float(np.mean(y))

    last_month = pd.Period(history[-1]["month"], freq="M")
    projections = []
    for i in range(1, months_ahead + 1):
        xi = n - 1 + i
        trend_value = max(0.0, float(slope * xi + intercept))
        period = str(last_month + i)
        projections.append({
            "month": period,
            "trend_estimate": round(trend_value, 2),
            "average_estimate": round(avg, 2),
            "low": round(max(0.0, trend_value - std), 2),
            "high": round(trend_value + std, 2),
        })

    direction = "rising" if slope > 0 else ("falling" if slope < 0 else "flat")
    return {
        "ready": True,
        "months_used": n,
        "method": "Linear trend on monthly expenses (least squares) with a historical-average comparison",
        "monthly_change": round(float(slope), 2),
        "trend_direction": direction,
        "uncertainty_std": round(std, 2),
        "history": history,
        "projections": projections,
        "note": (
            "These are estimates from your past spending, not facts. "
            "The range shows one standard deviation of past variation — "
            "real months can land outside it."
        ),
    }


def goal_eta(db: Session, workspace_id: str, goal_id: str) -> dict:
    """Rough completion estimate for a goal from its contribution history."""
    from app.models import Goal, GoalContribution

    goal = db.query(Goal).filter(Goal.id == goal_id, Goal.workspace_id == workspace_id).first()
    if not goal:
        return {"ready": False, "reason": "Goal not found."}
    contributions = (
        db.query(GoalContribution)
        .filter(GoalContribution.goal_id == goal_id)
        .order_by(GoalContribution.date)
        .all()
    )
    saved = sum((Decimal(str(c.amount)) for c in contributions), Decimal("0"))
    remaining = Decimal(str(goal.target_amount)) - saved
    if remaining <= 0:
        return {"ready": True, "saved": str(saved), "remaining": "0",
                "message": "Target reached."}
    if len(contributions) < 2:
        return {
            "ready": False, "saved": str(saved), "remaining": str(remaining),
            "reason": "Add at least two contributions and ORION can estimate a finish date.",
        }
    first = contributions[0].date
    last = contributions[-1].date
    days = max(1, (last - first).days)
    per_day = float(saved) / days
    if per_day <= 0:
        return {"ready": False, "saved": str(saved), "remaining": str(remaining),
                "reason": "No steady contribution pattern yet."}
    eta_days = float(remaining) / per_day
    eta = date.today() + timedelta(days=round(eta_days))
    return {
        "ready": True, "saved": str(saved), "remaining": str(remaining),
        "per_month_estimate": str(round(per_day * 30, 2)),
        "estimated_completion": eta.isoformat(),
        "note": "Estimate only — it assumes you keep contributing at the same pace.",
    }
