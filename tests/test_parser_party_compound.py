"""Parser fixes: "party" is Entertainment, and compound Indian amounts add up.

- "Spent 1 lac 20k on party" is Expense / Entertainment / 120000 / HIGH.
- "1 lac 20k" is 120000, "1 lakh 50 thousand" is 150000, "2 crore 30 lakh"
  is 23000000 — a large unit followed by a smaller unit adds up.
- "third party" is a person being paid, not entertainment.
"""
from datetime import date

from app.services.parser import parse_text


class FakeDB:
    """Stand-in for a session with no workspace categories."""

    def query(self, *args, **kwargs):
        class Q:
            def filter(self, *a, **k):
                return self

            def all(self):
                return []

            def first(self):
                return None

        return Q()


DB = FakeDB()
WS = "workspace-id"
TODAY = date(2026, 12, 6)


def check(text, record_kind=None, type_=None, amount=None, category=None,
          confidence=None, asset_name=None):
    r = parse_text(text, DB, WS, TODAY)
    if record_kind is not None:
        assert r.record_kind == record_kind, (text, r.record_kind)
    if type_ is not None:
        assert r.type == type_, (text, r.type)
    if amount is not None:
        assert r.amount is not None and int(r.amount) == amount, (text, r.amount)
    if category is not None:
        assert r.category_name == category, (text, r.category_name)
    if confidence is not None:
        assert r.confidence == confidence, (text, r.confidence)
    if asset_name is not None:
        assert r.asset_name == asset_name, (text, r.asset_name)
    return r


def test_party_is_entertainment_high_confidence():
    check("Spent 1 lac 20k on party", type_="expense", amount=120000,
          category="Entertainment", confidence="high")
    check("Spent 1 lac 20k on entertainment", type_="expense", amount=120000,
          category="Entertainment", confidence="high")


def test_party_relatives_are_entertainment():
    check("spent 5000 on a birthday party", type_="expense",
          category="Entertainment")
    check("spent 8000 on a celebration", type_="expense",
          category="Entertainment")
    check("spent 3000 on a get-together", type_="expense",
          category="Entertainment")
    check("spent 4000 on a bash", type_="expense", category="Entertainment")


def test_third_party_is_not_entertainment():
    # Paying a third party is a payment to a person, not a celebration.
    r = check("paid third party 5000", type_="expense", amount=5000)
    assert r.category_name != "Entertainment", (r.category_name,)


def test_compound_indian_amounts_add_up():
    check("Spent 1 lac 20k on entertainment", type_="expense", amount=120000,
          category="Entertainment", confidence="high")
    check("spent 1 lakh 50 thousand on shopping", type_="expense",
          amount=150000, category="Shopping", confidence="high")
    check("paid 2 crore 30 lakh for a flat", type_="expense",
          amount=23000000, category="Housing", confidence="high")
    check("spent 1 lac 20 thousand on party", type_="expense", amount=120000,
          category="Entertainment", confidence="high")


def test_single_amounts_unchanged():
    # The additive chain must not disturb ordinary single amounts.
    check("spent 1 lac on party", type_="expense", amount=100000,
          category="Entertainment")
    check("spent 50k on groceries", type_="expense", amount=50000,
          category="Groceries")
    check("received 2 lakh as salary", type_="income", amount=200000,
          category="Salary")
    check("bought a car worth 1 lakh", record_kind="asset", amount=100000,
          asset_name="Car")
