"""Pydantic schemas for the ORION API (v1)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator


# ---------------------------------------------------------------- auth
class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: str
    name: str
    email: str


class RegisterOut(BaseModel):
    """What sign-up returns (v17). The account is created but NOT
    signed in — the user must verify their email first. ``code`` is
    only present when no verification email was sent (SMTP not
    configured, or sending failed); the frontend then shows the code
    on the verify screen."""
    id: str
    name: str
    email: str
    email_verified: bool = False
    email_sent: bool = False
    code: str | None = None
    message: str = "Account created. Please verify your email to sign in."


class VerifyEmailIn(BaseModel):
    # The 6-digit code (email is required with a code, so the code is
    # matched to the right account) or the long token from the email
    # link (which identifies the account on its own).
    email: EmailStr | None = None
    token: str = Field(min_length=6, max_length=128)


class ResendVerificationIn(BaseModel):
    email: EmailStr


class VerifyEmailOut(BaseModel):
    """The reply is deliberately the same whether or not the email is
    registered or already verified, so nobody can probe which emails
    have an account. ``code`` is only present when no email was sent
    (SMTP not configured, or sending failed) AND the account exists
    and is still unverified — the frontend then shows the code."""
    message: str
    email_sent: bool = False
    code: str | None = None


class ForgotPasswordIn(BaseModel):
    email: EmailStr


class ForgotPasswordOut(BaseModel):
    """The reply is deliberately the same whether or not the email is
    registered, so nobody can probe which emails have an account.
    ``code`` is only present when no email was sent (SMTP not
    configured, or sending failed) AND the account exists — the
    frontend then shows the code on screen."""
    message: str
    email_sent: bool = False
    code: str | None = None


class ResetPasswordIn(BaseModel):
    # Either the long token from the email link or the 6-digit code.
    token: str = Field(min_length=6, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


# ---------------------------------------------------------------- workspaces
class MemberIn(BaseModel):
    """One person in a joint/business workspace, as typed at onboarding."""
    name: str = Field(min_length=1, max_length=120)
    relation: str | None = Field(default=None, max_length=60)  # spouse, partner, co-founder…
    role: str = "member"
    # Business groups only: this person's share of the business, in percent.
    equity_share: Decimal | None = Field(default=None, ge=0, le=100)


class MemberOut(BaseModel):
    id: str
    name: str | None
    relation: str | None
    role: str
    equity_share: Decimal | None
    user_id: str | None = None


class WorkspaceCreateIn(BaseModel):
    """Typed onboarding payload. The members list is the FULL list of people
    in the workspace, including the signed-in user (matched by name)."""
    name: str = Field(min_length=1, max_length=120)
    type: Literal["personal", "joint", "household", "freelance", "business", "custom"] = "personal"
    description: str | None = None
    # Business only: "single" (one person) or "group" (several people).
    business_kind: Literal["single", "group"] | None = None
    members: list[MemberIn] = []


# ---------------------------------------------------------------- accounts
class AccountOut(BaseModel):
    id: str
    name: str
    type: str
    currency: str
    opening_balance: Decimal
    balance: Decimal
    is_archived: bool


class WorkspaceOut(BaseModel):
    """Defined after AccountOut so the auto-created account can be included."""
    id: str
    name: str
    type: str
    description: str | None
    business_kind: str | None = None
    created_at: datetime
    members: list[MemberOut] = []
    account: AccountOut | None = None


# ---------------------------------------------------------------- categories
class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["income", "expense"]
    color: str = "#6366f1"
    icon: str = "tag"
    keywords: list[str] = []


class CategoryOut(BaseModel):
    id: str
    name: str
    kind: str
    color: str
    icon: str
    keywords: list[str]


# ---------------------------------------------------------------- transactions
class TransactionIn(BaseModel):
    type: Literal["income", "expense", "transfer"]
    amount: Decimal = Field(gt=0)
    date: date
    account_id: str | None = None
    category_id: str | None = None
    category_name: str | None = None  # auto-create the category if given
    # Which member this entry belongs to (joint/business). None = shared.
    member_id: str | None = None
    # How many of the thing ("3 shirts", "5kg apples"). A count, never
    # the amount. None = no quantity.
    quantity: Decimal | None = None
    quantity_unit: str | None = None
    description: str = ""
    merchant: str | None = None
    notes: str | None = None
    tags: list[str] = []
    raw_text: str | None = None
    source: str = "manual"
    # The user agreed to borrow the shortfall: when this expense costs
    # more than the cash in hand, create a liability for the shortfall
    # and let the spend go through. Never set by the parser on its own —
    # only by an explicit user choice in the dialog box or a form.
    borrow_shortfall: bool = False

    @field_validator("amount")
    @classmethod
    def _two_places(cls, v: Decimal) -> Decimal:
        return v.quantize(Decimal("0.01"))


class TransactionOut(BaseModel):
    id: str
    type: str
    amount: Decimal
    currency: str
    date: date
    account_id: str | None
    account_name: str | None = None
    category_id: str | None
    category_name: str | None = None
    category_color: str | None = None
    member_id: str | None = None
    member_name: str | None = None
    quantity: Decimal | None = None
    quantity_unit: str | None = None
    description: str
    merchant: str | None
    notes: str | None
    tags: list[str]
    source: str
    raw_text: str | None
    created_at: datetime


class ParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


# ------------------------------------------------------- unified activity feed
class ActivityItem(BaseModel):
    """One row of the unified history: an income/expense/transfer
    transaction, an asset operation (bought/added) or a liability
    operation (taken on). ``id`` is prefixed (txn:/asset:/liability:)
    so the frontend can delete the underlying record through one
    endpoint; ``entity`` + ``entity_id`` name that record."""
    id: str
    kind: str  # income | expense | transfer | asset | liability
    entity: str  # transaction | asset | liability
    entity_id: str
    name: str
    detail: str | None = None
    amount: Decimal
    currency: str = "INR"
    date: date
    created_at: datetime
    quantity: Decimal | None = None
    quantity_unit: str | None = None


# ---------------------------------------------------------------- budgets
class BudgetIn(BaseModel):
    category_id: str | None = None  # null = overall monthly budget
    period: Literal["weekly", "monthly", "annual", "custom"] = "monthly"
    limit_amount: Decimal = Field(gt=0)
    start_date: date
    end_date: date | None = None
    rollover: bool = False


class BudgetOut(BaseModel):
    id: str
    category_id: str | None
    category_name: str | None
    period: str
    limit: Decimal
    spent: Decimal
    remaining: Decimal
    pct_used: float
    warning: bool
    threshold_pct: int
    start_date: date
    end_date: date | None


# ---------------------------------------------------------------- goals
class GoalIn(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    target_amount: Decimal = Field(gt=0)
    target_date: date | None = None
    priority: Literal["low", "medium", "high"] = "medium"
    notes: str | None = None
    linked_account_id: str | None = None


class ContributionIn(BaseModel):
    amount: Decimal = Field(gt=0)
    date: date
    note: str | None = None


class GoalOut(BaseModel):
    id: str
    name: str
    target_amount: Decimal
    saved: Decimal
    remaining: Decimal
    pct: float
    target_date: date | None
    priority: str
    status: str


# ---------------------------------------------------------------- recurring
class RecurringIn(BaseModel):
    type: Literal["income", "expense"]
    amount: Decimal = Field(gt=0)
    description: str = ""
    account_id: str | None = None
    category_id: str | None = None
    frequency: Literal["daily", "weekly", "monthly", "quarterly", "annual"] = "monthly"
    interval: int = Field(default=1, ge=1, le=12)
    next_due_date: date
    end_date: date | None = None


class RecurringOut(BaseModel):
    id: str
    type: str
    amount: Decimal
    description: str
    frequency: str
    interval: int
    next_due_date: date
    end_date: date | None
    is_active: bool


# ---------------------------------------------------------------- assets / liabilities / investments
class AssetIn(BaseModel):
    name: str
    kind: Literal["deposit", "property", "vehicle", "investment", "loan", "other"] = "other"
    current_value: Decimal = Field(ge=0)
    acquired_date: date | None = None
    notes: str | None = None
    # How many of the thing ("10 shares of Infosys", "2 phones").
    quantity: Decimal | None = None
    quantity_unit: str | None = None
    # The user agreed to borrow the shortfall: when this purchase costs
    # more than the cash in hand, create a liability for the shortfall
    # and let the purchase go through. Only by explicit user choice.
    borrow_shortfall: bool = False


class LiabilityIn(BaseModel):
    name: str
    kind: Literal["loan", "credit_card", "mortgage", "other"] = "loan"
    outstanding_amount: Decimal = Field(ge=0)
    interest_rate: Decimal | None = None
    due_date: date | None = None
    notes: str | None = None


class InvestmentIn(BaseModel):
    name: str
    asset_type: Literal["stock", "mutual_fund", "fd", "gold", "other"] = "other"
    units: Decimal | None = None
    purchase_price: Decimal | None = None
    current_price: Decimal = Field(ge=0)
    purchase_date: date | None = None
    notes: str | None = None
    # The user agreed to borrow the shortfall: when this purchase costs
    # more than the cash in hand, create a liability for the shortfall
    # and let the purchase go through. Only by explicit user choice.
    borrow_shortfall: bool = False


class ValuationIn(BaseModel):
    value_date: date
    value: Decimal = Field(ge=0)


# ---------------------------------------------------------------- settings
class SettingsIn(BaseModel):
    currency_display: str = "INR"
    date_format: str = "DD/MM/YYYY"
    theme: Literal["light", "dark", "system"] = "system"
    number_format: str = "en-IN"
    dashboard_layout: list[str] = []
