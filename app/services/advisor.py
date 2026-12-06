"""AI advisor (Stage 18) — local and rule-based, no external provider.

The prompt makes AI an optional intelligence layer: it must work with no
provider configured and must never invent balances or events. Every insight
here is computed from the user's real transactions and assets, labelled
with the numbers behind it, and written in Indian ₹ formatting.
Suggestions never change records on their own.

The one rule that matters most: a savings figure must NEVER ignore asset
purchases. Money that went into a car or stocks is not cash in hand, so
the advisor always shows the full flow — income, everyday spending,
assets, and the cash actually left.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import Asset, Transaction, User
from app.services.analytics import (
    asset_breakdown,
    category_breakdown,
    daily_totals,
    format_inr,
    monthly_summary,
    monthly_trend,
)
from app.services.budgets import budget_status

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug",
                "Sep", "Oct", "Nov", "Dec"]


def _pct(value: Decimal, total: Decimal) -> str:
    """One decimal, only where a % needs it (80.0%)."""
    if total <= 0:
        return "0.0"
    return f"{float(value / total * 100):.1f}"


def _asset_names(rows: list[dict]) -> str:
    """'Car ₹50,000, NVIDIA stocks ₹25,000' — top 3, then 'and N more'."""
    parts = [f"{r['category']} {format_inr(r['amount'])}" for r in rows[:3]]
    if len(rows) > 3:
        parts.append(f"and {len(rows) - 3} more")
    return ", ".join(parts)


def insights(db: Session, workspace_id: str, user_id: str) -> dict:
    today = date.today()
    summary = monthly_summary(db, workspace_id, today.year, today.month)
    income = Decimal(summary["income"])
    expense = Decimal(summary["expense"])
    assets = Decimal(summary["assets"])
    money_out = Decimal(summary["money_out"])
    cash_left = Decimal(summary["cash_left"])
    notes: list[dict] = []

    start = date(today.year, today.month, 1)
    entry_count = (
        db.query(Transaction).filter(
            Transaction.workspace_id == workspace_id,
            Transaction.date >= start, Transaction.date <= today,
        ).count()
        + db.query(Asset).filter(
            Asset.workspace_id == workspace_id,
            Asset.acquired_date >= start, Asset.acquired_date <= today,
        ).count()
    )

    # 0. Low-data state — say plainly what is missing instead of
    # padding with generic cards.
    if 0 < entry_count < 3:
        notes.append({"level": "info", "title": "Still early days",
                      "detail": f"Only {entry_count} {'entry' if entry_count == 1 else 'entries'} "
                                "recorded this month — add income, spending and any assets you buy, "
                                "and these insights get richer."})

    # 1. Where the income went — the honest full flow. A savings figure
    # that ignores asset purchases is never shown.
    if income > 0:
        if cash_left < 0:
            notes.append({"level": "warning", "title": "More went out than came in",
                          "detail": f"{format_inr(money_out)} went out against {format_inr(income)} income — "
                                    f"{format_inr(expense)} everyday spending and {format_inr(assets)} into assets. "
                                    f"Cash is {format_inr(-cash_left)} short."})
        elif assets > 0:
            kept = _pct(income - expense, income)
            rows = asset_breakdown(db, workspace_id, start, today)
            notes.append({"level": "good", "title": "Where your income went",
                          "detail": f"After everyday spending you kept {kept}% of your income — "
                                    f"{format_inr(assets)} of it went into assets ({_asset_names(rows)}), "
                                    f"leaving {format_inr(cash_left)} cash in hand."})
        else:
            rate = summary["savings_rate_pct"]
            if rate >= 20:
                notes.append({"level": "good", "title": "Healthy saving",
                              "detail": f"You saved {rate:.1f}% of this month's income — above the 20% rule of thumb."})
            elif rate >= 0:
                notes.append({"level": "info", "title": "Saving, but thin",
                              "detail": f"You saved {rate:.1f}% of this month's income. A 20% target leaves more room for goals."})
            else:
                notes.append({"level": "warning", "title": "Spending more than you earn",
                              "detail": f"Expenses are {format_inr(expense - income)} above income this month."})

    # 2. Biggest spend — over ALL money out (expenses + asset purchases),
    # never expenses alone. If it is an asset, say so plainly and add a
    # separate biggest-expense line.
    top_expense = category_breakdown(db, workspace_id, start, today, kind="expense")
    top_assets = asset_breakdown(db, workspace_id, start, today)
    best_exp = top_expense[0] if top_expense else None
    best_asset = top_assets[0] if top_assets else None
    if best_asset and (not best_exp or Decimal(str(best_asset["amount"])) >= Decimal(str(best_exp["amount"]))):
        notes.append({"level": "info", "title": f"Biggest spend: {best_asset['category']}",
                      "detail": f"{format_inr(best_asset['amount'])} — an asset purchase "
                                f"({_pct(Decimal(str(best_asset['amount'])), money_out)}% of all money out this month)."})
        if best_exp:
            notes.append({"level": "info", "title": f"Biggest expense: {best_exp['category']}",
                          "detail": f"{format_inr(best_exp['amount'])} "
                                    f"({best_exp['share_pct']}% of this month's spending)."})
    elif best_exp:
        notes.append({"level": "info", "title": f"Biggest spend: {best_exp['category']}",
                      "detail": f"{format_inr(best_exp['amount'])} "
                                f"({best_exp['share_pct']}% of this month's spending)."})

    # 3. Into assets this month.
    if assets > 0:
        rows = asset_breakdown(db, workspace_id, start, today)
        notes.append({"level": "info", "title": "Into assets this month",
                      "detail": f"You put {format_inr(assets)} into assets this month — {_asset_names(rows)}."})

    # 4. Biggest day — expenses plus assets together.
    days = daily_totals(db, workspace_id, start, today)
    best_day = None
    for d in days:
        total = Decimal(str(d["expense"])) + Decimal(str(d["assets"]))
        if total > 0 and (best_day is None or total > best_day[0]):
            best_day = (total, d)
    if best_day is not None:
        total, d = best_day
        day_date = date.fromisoformat(d["date"])
        label = f"{day_date.day} {MONTHS_SHORT[day_date.month - 1]}"
        exp = Decimal(str(d["expense"]))
        ast = Decimal(str(d["assets"]))
        if exp > 0 and ast > 0:
            detail = f"{format_inr(exp)} in expenses plus {format_inr(ast)} in assets."
        elif ast > 0:
            detail = f"{format_inr(ast)} in assets."
        else:
            detail = f"{format_inr(exp)} in expenses."
        notes.append({"level": "info", "title": f"Biggest day: {label}",
                      "detail": f"Your biggest day was {label} — {detail}"})

    # 5. This month at a glance — income vs everything out.
    if income > 0 and (expense > 0 or assets > 0):
        if assets > 0:
            detail = (f"{format_inr(income)} in, {format_inr(money_out)} out — "
                      f"{format_inr(expense)} everyday spending and {format_inr(assets)} into assets.")
        else:
            detail = f"{format_inr(income)} in, {format_inr(expense)} out."
        notes.append({"level": "info", "title": "This month at a glance", "detail": detail})

    # 6. Unusual spikes vs the 3-month average per category.
    trend = monthly_trend(db, workspace_id, months=4)
    if len(trend) >= 3:
        prior = [float(m["expense"]) for m in trend[:-1]]
        avg_prior = sum(prior) / len(prior)
        current = float(trend[-1]["expense"])
        if avg_prior > 0 and current > avg_prior * 1.5:
            notes.append({"level": "warning", "title": "Spending spike this month",
                          "detail": f"{format_inr(current)} vs a {format_inr(avg_prior)} average over the previous "
                                    f"{len(prior)} months — {current / avg_prior:.1f}x the usual."})

    # 7. Budget status — a warning when over the line, a plain status
    # when a budget is set but fine. (The 75% warning line is the
    # dashboard's budget warning; the advisor says where you stand.)
    for b in budget_status(db, workspace_id, user_id, today):
        if b["warning"]:
            label = b["category_name"] or "overall"
            notes.append({"level": "warning", "title": f"Budget alert: {label}",
                          "detail": f"At {b['pct_used']}% of the {format_inr(b['limit'])} limit "
                                    f"(warning level {b['threshold_pct']}%). {format_inr(b['remaining'])} left."})
        else:
            label = b["category_name"] or "overall budget"
            notes.append({"level": "info", "title": f"Budget: {label}",
                          "detail": f"You're at {b['pct_used']}% of your {format_inr(b['limit'])} monthly budget. "
                                    f"{format_inr(b['remaining'])} left."})

    # 8. Month-over-month direction.
    if len(trend) >= 2:
        prev = float(trend[-2]["expense"])
        curr = float(trend[-1]["expense"])
        if prev > 0:
            change = (curr - prev) / prev * 100
            direction = "up" if change > 0 else "down"
            notes.append({"level": "info", "title": f"Spending {direction} {abs(change):.0f}% vs last month",
                          "detail": f"{format_inr(prev)} last month → {format_inr(curr)} this month."})

    if not notes:
        notes.append({"level": "info", "title": "Nothing to flag yet",
                      "detail": "Add a few transactions and ORION will start spotting patterns here."})

    user = db.query(User).filter(User.id == user_id).first()
    first_name = user.name.split(" ")[0].strip() if user and user.name and user.name.strip() else None
    return {
        "month": f"{today.year}-{today.month:02d}",
        "month_label": f"{MONTHS[today.month - 1]} {today.year}",
        "first_name": first_name,
        "insights": notes,
    }
