"""Analytics service (Stage 16): daily and monthly aggregates, category
breakdowns, savings rate and month-over-month comparisons — all computed
from real transactions only. Uses SQL aggregation; pandas is used for the
monthly trend table because the prompt asks for pandas where it fits."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Asset, Category, Liability, Transaction

# Distinct colours for asset slices, by asset kind. Kept away from the
# green (income) and red (expense) used elsewhere so a chart never mixes
# an asset up with spending.
ASSET_COLORS = {
    "vehicle": "#38BDF8",
    "investment": "#F59E0B",
    "property": "#34D399",
    "deposit": "#FBBF24",
    "other": "#94A3B8",
}
# The colour of the "Assets" series in daily/trend charts.
ASSET_SERIES_COLOR = "#38BDF8"


def format_inr(value) -> str:
    """₹ with Indian grouping (₹1,00,000 — never ₹100000.00).

    Whole rupees show no decimals; paise show two. Used by the advisor
    and anywhere the backend writes a money amount into plain words.
    """
    d = Decimal(str(value))
    sign = "-" if d < 0 else ""
    d = abs(d)
    whole = int(d)
    frac = d - whole
    s = str(whole)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        parts.reverse()
        grouped = ",".join(parts) + "," + last3
    else:
        grouped = s
    if frac:
        paise = int((frac * 100).quantize(Decimal("1")))
        return f"₹{sign}{grouped}.{paise:02d}"
    return f"₹{sign}{grouped}"


def _assets_total(db: Session, workspace_id: str, start: date, end: date) -> Decimal:
    """Money that went into asset purchases in the range (by acquired
    date). Assets with no acquired date cannot be placed in a month or
    on a day, so they are not counted here."""
    total = db.query(func.coalesce(func.sum(Asset.current_value), 0)).filter(
        Asset.workspace_id == workspace_id,
        Asset.acquired_date >= start,
        Asset.acquired_date <= end,
    ).scalar()
    return Decimal(str(total or 0))


def _borrowed_total(db: Session, workspace_id: str, start: date, end: date) -> Decimal:
    """Cash received from borrowing in the range (by the date the loan
    was recorded). Only borrowing that actually put cash in the user's
    hands counts — a home loan never does, so it is never here."""
    from datetime import timedelta

    total = db.query(func.coalesce(func.sum(Liability.outstanding_amount), 0)).filter(
        Liability.workspace_id == workspace_id,
        Liability.cash_received.is_(True),
        Liability.created_at >= start,
        Liability.created_at < (end + timedelta(days=1)),
    ).scalar()
    return Decimal(str(total or 0))


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(year, month + 1, 1) - timedelta(days=1)
    return start, end


def monthly_summary(db: Session, workspace_id: str, year: int, month: int) -> dict:
    start, end = _month_bounds(year, month)
    rows = (
        db.query(Transaction.type, func.coalesce(func.sum(Transaction.amount), 0))
        .filter(Transaction.workspace_id == workspace_id, Transaction.date >= start, Transaction.date <= end)
        .group_by(Transaction.type)
        .all()
    )
    totals = {t: Decimal(str(v)) for t, v in rows}
    income = totals.get("income", Decimal("0"))
    expense = totals.get("expense", Decimal("0"))
    assets = _assets_total(db, workspace_id, start, end)
    borrowed = _borrowed_total(db, workspace_id, start, end)
    money_out = expense + assets
    net = income - expense
    # Cash actually left in hand after everyday spending AND asset
    # purchases — the honest number. Borrowing that put cash in the
    # user's hands counts here too: a month where the user borrowed to
    # cover spending is not short, and the advisor must not say it is.
    # This is the month's flow (it can be negative when the month dipped
    # into earlier savings); the all-time cash in hand, which can never
    # be negative, is the separate cash_in_hand figure.
    cash_left = income + borrowed - money_out
    savings_rate = float((net / income * 100)) if income > 0 else 0.0
    return {
        "year": year, "month": month,
        "start": start.isoformat(), "end": end.isoformat(),
        "income": str(income), "expense": str(expense), "net": str(net),
        "assets": str(assets), "money_out": str(money_out), "cash_left": str(cash_left),
        "borrowed": str(borrowed),
        "savings_rate_pct": round(savings_rate, 2),
    }


def daily_totals(db: Session, workspace_id: str, start: date, end: date) -> list[dict]:
    """Per-day income, expense AND asset purchases — the full daily
    picture, so a day's assets are never invisible in the charts."""
    rows = (
        db.query(Transaction.date, Transaction.type, func.coalesce(func.sum(Transaction.amount), 0))
        .filter(Transaction.workspace_id == workspace_id, Transaction.date >= start, Transaction.date <= end)
        .group_by(Transaction.date, Transaction.type)
        .order_by(Transaction.date)
        .all()
    )
    asset_rows = (
        db.query(Asset.acquired_date, func.coalesce(func.sum(Asset.current_value), 0))
        .filter(Asset.workspace_id == workspace_id, Asset.acquired_date >= start, Asset.acquired_date <= end)
        .group_by(Asset.acquired_date)
        .all()
    )
    by_day: dict[str, dict] = {}
    current = start
    while current <= end:
        by_day[current.isoformat()] = {"date": current.isoformat(), "income": "0", "expense": "0", "assets": "0"}
        current += timedelta(days=1)
    for d, t, total in rows:
        by_day[d.isoformat()][t] = str(Decimal(str(total)))
    for d, total in asset_rows:
        if d is not None:
            by_day[d.isoformat()]["assets"] = str(Decimal(str(total)))
    return list(by_day.values())


def asset_breakdown(db: Session, workspace_id: str, start: date, end: date) -> list[dict]:
    """One row per asset bought in the range (by acquired date), biggest
    first. The row's ``category`` is the asset's name, so a donut can
    show "Car" and "NVIDIA stocks" as slices of their own."""
    rows = (
        db.query(Asset.name, Asset.kind, func.coalesce(func.sum(Asset.current_value), 0))
        .filter(
            Asset.workspace_id == workspace_id,
            Asset.acquired_date >= start,
            Asset.acquired_date <= end,
        )
        .group_by(Asset.name, Asset.kind)
        .order_by(func.sum(Asset.current_value).desc())
        .all()
    )
    total = sum((Decimal(str(v)) for _, _, v in rows), Decimal("0"))
    out = []
    for name, kind, value in rows:
        value = Decimal(str(value))
        out.append({
            "category": name, "kind": "asset", "asset_kind": kind,
            "color": ASSET_COLORS.get(kind, ASSET_COLORS["other"]),
            "amount": str(value),
            "share_pct": round(float(value / total * 100), 2) if total > 0 else 0.0,
        })
    return out


def money_out_breakdown(db: Session, workspace_id: str, start: date, end: date) -> list[dict]:
    """EVERYTHING that left the pocket in the range — expense categories
    plus asset purchases, biggest first. Shares are of the combined
    money-out total, so the dashboard donut's "Where your money went"
    finally covers all of it. Each row carries ``kind`` ("expense" or
    "asset") so the UI can say which is which."""
    exp = category_breakdown(db, workspace_id, start, end, kind="expense")
    assets = asset_breakdown(db, workspace_id, start, end)
    total = sum((Decimal(str(r["amount"])) for r in exp + assets), Decimal("0"))
    out = []
    for r in exp:
        out.append({
            "category": r["category"], "kind": "expense", "color": r["color"],
            "amount": r["amount"],
            "share_pct": round(float(Decimal(str(r["amount"])) / total * 100), 2) if total > 0 else 0.0,
        })
    for r in assets:
        out.append({
            "category": r["category"], "kind": "asset", "asset_kind": r["asset_kind"],
            "color": r["color"], "amount": r["amount"],
            "share_pct": round(float(Decimal(str(r["amount"])) / total * 100), 2) if total > 0 else 0.0,
        })
    out.sort(key=lambda r: Decimal(str(r["amount"])), reverse=True)
    return out


def category_breakdown(db: Session, workspace_id: str, start: date, end: date, kind: str = "expense") -> list[dict]:
    rows = (
        db.query(Category.name, Category.color, func.coalesce(func.sum(Transaction.amount), 0))
        .join(Transaction, Transaction.category_id == Category.id)
        .filter(
            Transaction.workspace_id == workspace_id,
            Transaction.type == kind,
            Transaction.date >= start,
            Transaction.date <= end,
        )
        .group_by(Category.name, Category.color)
        .order_by(func.sum(Transaction.amount).desc())
        .all()
    )
    total = sum((Decimal(str(v)) for _, _, v in rows), Decimal("0"))
    out = []
    for name, color, value in rows:
        value = Decimal(str(value))
        out.append({
            "category": name, "color": color, "amount": str(value),
            "share_pct": round(float(value / total * 100), 2) if total > 0 else 0.0,
        })
    return out


def member_breakdown(db: Session, workspace_id: str, start: date, end: date) -> list[dict]:
    """Per-member income/expense for a joint/business workspace, plus the
    shared (unassigned) totals. Every member appears, even with zero totals."""
    from app.models import Transaction, WorkspaceMember

    rows = (
        db.query(Transaction.member_id, Transaction.type, func.coalesce(func.sum(Transaction.amount), 0))
        .filter(Transaction.workspace_id == workspace_id, Transaction.date >= start, Transaction.date <= end)
        .group_by(Transaction.member_id, Transaction.type)
        .all()
    )
    by_member: dict[str | None, dict] = {}
    for member_id, t, total in rows:
        slot = by_member.setdefault(member_id, {"income": Decimal("0"), "expense": Decimal("0")})
        slot[t] = Decimal(str(total))
    members = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.created_at)
        .all()
    )
    out = []
    for m in members:
        totals = by_member.get(m.id, {"income": Decimal("0"), "expense": Decimal("0")})
        out.append({
            "member_id": m.id, "member_name": m.name, "relation": m.relation,
            "equity_share": str(m.equity_share) if m.equity_share is not None else None,
            "income": str(totals["income"]), "expense": str(totals["expense"]),
            "net": str(totals["income"] - totals["expense"]),
        })
    shared = by_member.get(None)
    if shared is not None:
        out.append({
            "member_id": None, "member_name": "Shared", "relation": None,
            "equity_share": None,
            "income": str(shared["income"]), "expense": str(shared["expense"]),
            "net": str(shared["income"] - shared["expense"]),
        })
    return out


def monthly_trend(db: Session, workspace_id: str, months: int = 12) -> list[dict]:
    """Last N months of income/expense/assets, via pandas for the trend
    table because the prompt asks for pandas where it fits. A month that
    held only asset purchases still appears (with income/expense 0)."""
    end = date.today().replace(day=1)
    start = date(end.year - (months - 1) // 12, ((end.month - 1 - (months - 1)) % 12) + 1, 1)
    rows = (
        db.query(Transaction.date, Transaction.type, Transaction.amount)
        .filter(Transaction.workspace_id == workspace_id, Transaction.date >= start)
        .all()
    )
    asset_rows = (
        db.query(Asset.acquired_date, Asset.current_value)
        .filter(Asset.workspace_id == workspace_id, Asset.acquired_date >= start)
        .all()
    )
    if not rows and not asset_rows:
        return []
    df = pd.DataFrame(
        [{"date": r.date, "type": r.type, "amount": float(r.amount)} for r in rows]
        + [{"date": d, "type": "assets", "amount": float(v)} for d, v in asset_rows if d is not None]
    )
    df["month"] = pd.to_datetime(df["date"]).dt.to_period("M")
    piv = df.pivot_table(index="month", columns="type", values="amount", aggfunc="sum", fill_value=0)
    out = []
    for period in sorted(piv.index):
        row = piv.loc[period]
        out.append({
            "month": str(period),
            "income": str(round(float(row.get("income", 0)), 2)),
            "expense": str(round(float(row.get("expense", 0)), 2)),
            "assets": str(round(float(row.get("assets", 0)), 2)),
        })
    return out
