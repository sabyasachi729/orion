"""Dashboard (Stage 15), analytics (Stage 16), forecast (Stage 17) and
advisor (Stage 18) read endpoints. Every figure comes from real records.
"""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_workspace
from app.models import User, Workspace
from app.services import analytics, forecast as forecast_svc
from app.services.advisor import insights
from app.services.budgets import budget_status

router = APIRouter(tags=["dashboard", "analytics", "forecast", "advisor"])


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace),
              user: User = Depends(get_current_user)):
    today = date.today()
    summary = analytics.monthly_summary(db, workspace.id, today.year, today.month)
    start = date(today.year, today.month, 1)
    budgets = budget_status(db, workspace.id, user.id, today)
    warnings = [b for b in budgets if b["warning"]]
    from app.services.cash import cash_in_hand
    payload: dict = {
        "month": summary,
        # Overall cash in hand, all-time — the money the user actually
        # has to spend right now. This is not the month's figure: it can
        # never go below zero, and it is what the spend rule protects.
        "cash_in_hand": str(cash_in_hand(db, workspace.id)),
        "budgets": budgets,
        "budget_warnings": warnings,
        "top_expense_categories": analytics.category_breakdown(db, workspace.id, start, today, kind="expense")[:5],
        "top_income_categories": analytics.category_breakdown(db, workspace.id, start, today, kind="income")[:5],
        # Everything that left the pocket — expenses plus asset purchases —
        # so the "Where your money went" donut covers all of it.
        "money_out_categories": analytics.money_out_breakdown(db, workspace.id, start, today),
        "daily": analytics.daily_totals(db, workspace.id, start, today),
        "workspace_type": workspace.type,
        "business_kind": workspace.business_kind,
    }
    if workspace.type in ("joint", "household", "business"):
        # Who earned/spent what this month (joint), plus shared totals.
        payload["member_breakdown"] = analytics.member_breakdown(db, workspace.id, start, today)
    if workspace.type == "business":
        # Revenue, expenses, profit and the equity overview from the
        # member shares stored at onboarding.
        from decimal import Decimal
        from app.models import WorkspaceMember
        income = Decimal(str(summary["income"]))
        expense = Decimal(str(summary["expense"]))
        profit = income - expense
        equity = []
        for m in db.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == workspace.id).all():
            share = Decimal(str(m.equity_share)) if m.equity_share is not None else None
            equity.append({
                "member_id": m.id, "member_name": m.name, "relation": m.relation,
                "equity_share": str(share) if share is not None else None,
                "profit_share": str((profit * share / 100).quantize(Decimal("0.01"))) if share is not None else None,
            })
        payload["profit"] = str(profit)
        payload["equity_overview"] = equity
    return payload


@router.get("/analytics/monthly")
def analytics_monthly(year: int = Query(default=None), month: int = Query(default=None),
                      db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    today = date.today()
    year = year or today.year
    month = month or today.month
    return analytics.monthly_summary(db, workspace.id, year, month)


@router.get("/analytics/daily")
def analytics_daily(start: date, end: date, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    if end < start or (end - start).days > 370:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Give a valid range of at most 370 days")
    return analytics.daily_totals(db, workspace.id, start, end)


@router.get("/analytics/categories")
def analytics_categories(start: date, end: date, kind: str = "expense",
                         db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    return analytics.category_breakdown(db, workspace.id, start, end, kind=kind)


@router.get("/analytics/trend")
def analytics_trend(months: int = Query(default=12, ge=1, le=24),
                    db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    return analytics.monthly_trend(db, workspace.id, months=months)


@router.get("/forecast")
def forecast(months_ahead: int = Query(default=3, ge=1, le=12),
             db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    return forecast_svc.forecast_expenses(db, workspace.id, months_ahead=months_ahead)


@router.get("/advisor")
def advisor(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace),
            user: User = Depends(get_current_user)):
    return insights(db, workspace.id, user.id)
