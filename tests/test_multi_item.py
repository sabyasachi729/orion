"""Multi-item parsing (v10) — one message, several entries.

The ask: "I want it to understand data based on multiple scenarios! It
can either be multiple values, objects, dates, etc!" — plus several
statements in one message, with or without punctuation, and quantities
("There could be multiple values, dates or even quantities!").

TODAY is 2026-12-05, so "yesterday" is 2026-12-04 and "1st dec" /
"5th dec" are 2026-12-01 / 2026-12-05.
"""
from datetime import date
from decimal import Decimal

from app.services.parser import parse_multi, parse_text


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
TODAY = date(2026, 12, 5)


def check_multi(text, expected):
    """expected: list of dicts with keys kind ('asset'/'liability'/
    'transaction'), type, amount, category, asset_name, date, quantity,
    quantity_unit. Only the keys given are asserted."""
    items = parse_multi(text, DB, WS, TODAY)
    assert len(items) == len(expected), (text, [(i.type, i.amount, i.category_name) for i in items])
    for got, want in zip(items, expected):
        if "kind" in want:
            assert got.record_kind == want["kind"], (text, got.record_kind)
        if "type" in want:
            assert got.type == want["type"], (text, got.type)
        if "amount" in want:
            assert got.amount == Decimal(want["amount"]), (text, got.amount)
        if "category" in want:
            assert got.category_name == want["category"], (text, got.category_name)
        if "asset_name" in want:
            assert got.asset_name == want["asset_name"], (text, got.asset_name)
        if "date" in want:
            assert got.date == want["date"], (text, got.date)
        if "quantity" in want:
            assert got.quantity == (Decimal(want["quantity"]) if want["quantity"] is not None else None), (text, got.quantity)
        if "quantity_unit" in want:
            assert got.quantity_unit == want["quantity_unit"], (text, got.quantity_unit)


# --- The five sentences from the v10 brief -------------------------------

def test_bike_and_car_yesterday():
    check_multi("i bought a bike and car for 50000 and 300000 yesterday", [
        {"kind": "asset", "amount": "50000", "asset_name": "Bike", "date": date(2026, 12, 4)},
        {"kind": "asset", "amount": "300000", "asset_name": "Car", "date": date(2026, 12, 4)},
    ])


def test_two_expenses():
    check_multi("spent 500 on groceries and 1000 on fuel", [
        {"type": "expense", "amount": "500", "category": "Groceries"},
        {"type": "expense", "amount": "1000", "category": "Fuel"},
    ])


def test_phone_and_laptop():
    check_multi("bought a phone and laptop for 30000 and 60000", [
        {"kind": "asset", "amount": "30000", "asset_name": "Phone"},
        {"kind": "asset", "amount": "60000", "asset_name": "Laptop"},
    ])


def test_two_dates():
    check_multi("paid rent 12000 on 1st dec and electricity 1500 on 5th dec", [
        {"type": "expense", "amount": "12000", "category": "Rent", "date": date(2026, 12, 1)},
        {"type": "expense", "amount": "1500", "category": "Utilities", "date": date(2026, 12, 5)},
    ])


def test_salary_and_bonus():
    check_multi("received 50000 salary and 10000 bonus", [
        {"type": "income", "amount": "50000", "category": "Salary"},
        {"type": "income", "amount": "10000", "category": "Bonus"},
    ])


# --- More multi scenarios -------------------------------------------------

def test_three_items():
    check_multi("bought a tv, fridge and washing machine for 40000, 30000 and 25000", [
        {"kind": "asset", "amount": "40000", "asset_name": "Tv"},
        {"kind": "asset", "amount": "30000", "asset_name": "Fridge"},
        {"kind": "asset", "amount": "25000", "asset_name": "Washing machine"},
    ])


def test_mixed_kinds():
    check_multi("bought a car for 3 lakhs and donated 5000 to charity", [
        {"kind": "asset", "amount": "300000", "asset_name": "Car"},
        {"type": "expense", "amount": "5000", "category": "Donations"},
    ])


def test_shared_date():
    check_multi("spent 500 on groceries yesterday and 1000 on fuel", [
        {"type": "expense", "amount": "500", "category": "Groceries", "date": date(2026, 12, 4)},
        {"type": "expense", "amount": "1000", "category": "Fuel", "date": date(2026, 12, 4)},
    ])


def test_mixed_directions():
    check_multi("received 50000 salary and spent 10000 on rent", [
        {"type": "income", "amount": "50000", "category": "Salary"},
        {"type": "expense", "amount": "10000", "category": "Rent"},
    ])


def test_fish_and_chips_is_one_item():
    # "and" inside a single item name must not split it.
    items = parse_multi("spent 200 on fish and chips", DB, WS, TODAY)
    assert len(items) == 1, [(i.type, i.amount) for i in items]
    assert items[0].type == "expense" and items[0].amount == Decimal("200")


def test_fish_and_chips_plus_another():
    check_multi("spent 200 on fish and chips and 100 on fuel", [
        {"type": "expense", "amount": "200"},
        {"type": "expense", "amount": "100", "category": "Fuel"},
    ])


def test_one_amount_two_items_falls_back():
    # Genuinely ambiguous — never invent the second amount. Falls back
    # to the single-item parse (one asset, the one amount), but forced
    # to LOW confidence with needs_confirmation and a reason naming
    # both items, so the user sees the bike is unpriced.
    items = parse_multi("bought a bike and car for 50000", DB, WS, TODAY)
    assert len(items) == 1
    assert items[0].record_kind == "asset"
    assert items[0].amount == Decimal("50000")
    assert items[0].needs_confirmation is True
    assert items[0].confidence == "low"
    assert any("bike" in r and "car" in r for r in items[0].reasons), items[0].reasons


def test_single_item_unchanged():
    # A plain single sentence still returns exactly one draft.
    items = parse_multi("bought a car for 3 lakhs", DB, WS, TODAY)
    assert len(items) == 1
    assert items[0].record_kind == "asset"
    assert items[0].amount == Decimal("300000")


# --- Multiple statements WITH punctuation ---------------------------------

def test_two_sentences_periods():
    check_multi("I bought a bike for 50000. I bought a car for 300000.", [
        {"kind": "asset", "amount": "50000", "asset_name": "Bike"},
        {"kind": "asset", "amount": "300000", "asset_name": "Car"},
    ])


def test_commas_and_semicolon():
    check_multi("spent 500 on groceries, 1000 on fuel; received 2000 refund", [
        {"type": "expense", "amount": "500", "category": "Groceries"},
        {"type": "expense", "amount": "1000", "category": "Fuel"},
        {"type": "income", "amount": "2000", "category": "Refund"},
    ])


def test_newlines():
    check_multi("bought a bike for 50000\nbought a car for 300000", [
        {"kind": "asset", "amount": "50000", "asset_name": "Bike"},
        {"kind": "asset", "amount": "300000", "asset_name": "Car"},
    ])


# --- Run-on text WITHOUT punctuation --------------------------------------

def test_run_on_verbs():
    check_multi("received 50000 salary spent 10000 on rent", [
        {"type": "income", "amount": "50000", "category": "Salary"},
        {"type": "expense", "amount": "10000", "category": "Rent"},
    ])


def test_run_on_shared_date():
    check_multi("bought a bike for 50000 bought a car for 300000 yesterday", [
        {"kind": "asset", "amount": "50000", "asset_name": "Bike", "date": date(2026, 12, 4)},
        {"kind": "asset", "amount": "300000", "asset_name": "Car", "date": date(2026, 12, 4)},
    ])


def test_run_on_positional():
    check_multi("paid rent 12000 electricity 1500", [
        {"type": "expense", "amount": "12000", "category": "Rent"},
        {"type": "expense", "amount": "1500", "category": "Utilities"},
    ])


def test_run_on_payee():
    items = parse_multi("got 5000 from dad spent 2000 on food", DB, WS, TODAY)
    assert len(items) == 2
    assert items[0].type == "income" and items[0].amount == Decimal("5000")
    assert items[0].payee == "Dad", items[0].payee
    assert items[1].type == "expense" and items[1].amount == Decimal("2000")


# --- Quantities -------------------------------------------------------------

def test_quantity_shirts():
    r = parse_text("bought 3 shirts for 1500", DB, WS, TODAY)
    assert r.type == "expense" and r.amount == Decimal("1500")
    assert r.category_name == "Shopping"
    assert r.quantity == Decimal("3") and r.quantity_unit is None


def test_quantity_each_multiplies():
    r = parse_text("bought 2 tickets for 500 each", DB, WS, TODAY)
    assert r.type == "expense" and r.amount == Decimal("1000")
    assert r.quantity == Decimal("2") and r.quantity_unit == "tickets"


def test_quantity_no_each_is_total():
    r = parse_text("bought 2 movie tickets for 500", DB, WS, TODAY)
    assert r.type == "expense" and r.amount == Decimal("500")
    assert r.quantity == Decimal("2") and r.quantity_unit is None


def test_quantity_kg():
    r = parse_text("bought 5kg apples for 400", DB, WS, TODAY)
    assert r.type == "expense" and r.amount == Decimal("400")
    assert r.category_name == "Groceries"
    assert r.quantity == Decimal("5") and r.quantity_unit == "kg"


def test_quantity_shares():
    r = parse_text("bought 10 shares of Infosys for 15000", DB, WS, TODAY)
    assert r.record_kind == "asset" and r.asset_kind == "investment"
    assert r.amount == Decimal("15000")
    assert r.quantity == Decimal("10") and r.quantity_unit == "shares"


def test_quantity_two_phones_two_amounts():
    check_multi("bought 2 phones for 30000 and 60000", [
        {"kind": "asset", "amount": "30000", "asset_name": "Phone", "quantity": "1"},
        {"kind": "asset", "amount": "60000", "asset_name": "Phone", "quantity": "1"},
    ])


def test_quantity_coffees():
    r = parse_text("spent 200 on 4 coffees", DB, WS, TODAY)
    assert r.type == "expense" and r.amount == Decimal("200")
    assert r.quantity == Decimal("4") and r.quantity_unit is None


def test_quantity_apiece_multiplies():
    r = parse_text("bought 2 tickets for 500 apiece", DB, WS, TODAY)
    assert r.type == "expense" and r.amount == Decimal("1000")
    assert r.quantity == Decimal("2") and r.quantity_unit == "tickets"


def test_quantity_multi_with_dates():
    check_multi("bought 3 shirts for 1500 on 1st dec and 2 shoes for 2000 on 5th dec", [
        {"type": "expense", "amount": "1500", "category": "Shopping",
         "quantity": "3", "date": date(2026, 12, 1)},
        {"type": "expense", "amount": "2000", "category": "Shopping",
         "quantity": "2", "date": date(2026, 12, 5)},
    ])


def test_washing_machine_is_asset():
    # The "washing" blocker must not fire when it is part of the asset
    # noun itself ("washing machine" is a thing you buy).
    r = parse_text("bought a washing machine for 25000", DB, WS, TODAY)
    assert r.record_kind == "asset" and r.asset_name == "Washing machine"
    assert r.amount == Decimal("25000")


def test_car_wash_stays_expense():
    r = parse_text("paid 500 for car wash", DB, WS, TODAY)
    assert r.record_kind == "transaction" and r.type == "expense"


# --- v12: two bugs from the screenshot ---------------------------------
# TODAY12 is 2026-12-06, the day of the screenshot. The sentence was:
# "received 1 lakh salary on 10th dec 2026, paid 10k as rent and 2k on
# groceries the next day" — v11 filed the groceries as INCOME / Other
# Income dated today, and the rent dated today instead of Dec 10.

TODAY12 = date(2026, 12, 6)


def check_multi12(text, expected):
    """Same as check_multi, but with TODAY = 2026-12-06."""
    items = parse_multi(text, DB, WS, TODAY12)
    assert len(items) == len(expected), (text, [(i.type, i.amount, i.category_name, i.date) for i in items])
    for got, want in zip(items, expected):
        if "kind" in want:
            assert got.record_kind == want["kind"], (text, got.record_kind)
        if "type" in want:
            assert got.type == want["type"], (text, got.type)
        if "amount" in want:
            assert got.amount == Decimal(want["amount"]), (text, got.amount)
        if "category" in want:
            assert got.category_name == want["category"], (text, got.category_name)
        if "asset_name" in want:
            assert got.asset_name == want["asset_name"], (text, got.asset_name)
        if "date" in want:
            assert got.date == want["date"], (text, got.date)


def test_screenshot_sentence():
    # Bug 1: "2k on groceries" must be an EXPENSE / Groceries, not
    # income — the shared 'received' must not override the segment's
    # own category noun. Bug 2: 'the next day' anchors to the
    # message's own Dec 10, not today; rent has no date of its own,
    # so it takes the message's explicit Dec 10.
    check_multi12(
        "received 1 lakh salary on 10th dec 2026, paid 10k as rent and 2k on groceries the next day",
        [
            {"type": "income", "amount": "100000", "category": "Salary", "date": date(2026, 12, 10)},
            {"type": "expense", "amount": "10000", "category": "Rent", "date": date(2026, 12, 10)},
            {"type": "expense", "amount": "2000", "category": "Groceries", "date": date(2026, 12, 11)},
        ],
    )


def test_next_day_anchors_to_explicit_date():
    check_multi12("paid 5000 on 1st jan, spent 2000 on food the next day", [
        {"type": "expense", "amount": "5000", "date": date(2026, 1, 1)},
        {"type": "expense", "amount": "2000", "category": "Food & Dining", "date": date(2026, 1, 2)},
    ])


def test_fuel_after_bonus_is_expense():
    # The shared 'got ... bonus' (income) must not make the fuel
    # segment income: fuel is money out, dated the day after Dec 5.
    check_multi12("got 20000 bonus on 5th dec, spent 3000 on fuel the next day", [
        {"type": "income", "amount": "20000", "category": "Bonus", "date": date(2026, 12, 5)},
        {"type": "expense", "amount": "3000", "category": "Fuel", "date": date(2026, 12, 6)},
    ])


def test_tomorrow_anchors_to_explicit_date():
    # 'tomorrow' after Dec 10 is Dec 11 — not the day after today.
    # (The brief's shorthand had no amounts; amounts are needed for
    # an entry to exist at all, so they are included here.)
    check_multi12("received 50000 salary on 10th dec, paid 10000 rent tomorrow", [
        {"type": "income", "amount": "50000", "category": "Salary", "date": date(2026, 12, 10)},
        {"type": "expense", "amount": "10000", "category": "Rent", "date": date(2026, 12, 11)},
    ])


def test_amountless_segments_invent_nothing():
    # The amount-less shorthand must not invent amounts: both pieces
    # ask, each with no amount — and (v14) each dated piece is kept as
    # its own draft instead of merging into one, so the user sees both
    # events and can fill in both amounts.
    items = parse_multi("received salary on 10th dec, paid rent tomorrow", DB, WS, TODAY12)
    assert len(items) == 2
    assert items[0].type == "income" and items[0].amount is None
    assert items[0].date == date(2026, 12, 10) and items[0].needs_confirmation is True
    assert items[1].type == "expense" and items[1].amount is None
    assert items[1].date == date(2026, 12, 11) and items[1].needs_confirmation is True


def test_yesterday_and_today_without_explicit_date():
    # No explicit date in the message: relative dates behave exactly
    # as before, anchored to today.
    check_multi12("spent 500 on groceries yesterday and 1000 on fuel today", [
        {"type": "expense", "amount": "500", "category": "Groceries", "date": date(2026, 12, 5)},
        {"type": "expense", "amount": "1000", "category": "Fuel", "date": date(2026, 12, 6)},
    ])


def test_category_noun_beats_shared_verb():
    # '2000 on groceries' has no verb of its own, but Groceries is a
    # direction signal by itself — the shared 'received' must not
    # turn it into income.
    check_multi12("received 50000 salary and 2000 on groceries", [
        {"type": "income", "amount": "50000", "category": "Salary"},
        {"type": "expense", "amount": "2000", "category": "Groceries"},
    ])


def test_verb_contradicting_category_flips():
    # Even with its own verb, 'received ... on groceries' contradicts
    # the category: Groceries is money out, so the direction flips.
    check_multi12("received 2000 on groceries spent 500 on food", [
        {"type": "expense", "amount": "2000", "category": "Groceries"},
        {"type": "expense", "amount": "500", "category": "Food & Dining"},
    ])


def test_v12_quantities_and_dates_unchanged():
    check_multi12("bought 2 shirts for 1500 on 1st dec and 2 shoes for 2000 on 5th dec", [
        {"type": "expense", "amount": "1500", "category": "Shopping",
         "quantity": "3", "date": date(2026, 12, 1)},
        {"type": "expense", "amount": "2000", "category": "Shopping",
         "quantity": "2", "date": date(2026, 12, 5)},
    ])


def test_v12_mixed_directions_unchanged():
    check_multi12("received 50000 salary and spent 10000 on rent", [
        {"type": "income", "amount": "50000", "category": "Salary"},
        {"type": "expense", "amount": "10000", "category": "Rent"},
    ])


def test_v12_bike_and_car_yesterday_unchanged():
    check_multi12("i bought a bike and car for 50000 and 300000 yesterday", [
        {"kind": "asset", "amount": "50000", "asset_name": "Bike", "date": date(2026, 12, 5)},
        {"kind": "asset", "amount": "300000", "asset_name": "Car", "date": date(2026, 12, 5)},
    ])


def test_v12_single_items_unchanged():
    r = parse_text("spent 200 on groceries", DB, WS, TODAY12)
    assert r.type == "expense" and r.category_name == "Groceries"
    r = parse_text("received 5000", DB, WS, TODAY12)
    assert r.type == "income"
    # And a terse note with no direction word still asks instead of
    # guessing (pinned v3/v9 behaviour — the category-direction rule
    # applies to multi-item segments only, never to a lone sentence).
    r = parse_text("swiggy 200", DB, WS, TODAY12)
    assert r.type is None and r.category_name == "Food & Dining"


# --- v13: percentages of a remainder + the bike misparse --------------
# TODAY12 is 2026-12-06, the day of the screenshot. The sentence was:
# "Received salary of 1 lakh on Dec 1st 2026, bought a bike worth 50k
# the next day! Of the remaining amount, spent 20% on rent, 10% on
# groceries and invested half on NVIDIA stocks!" — v12 filed the
# bike's ₹50,000 as an Investments expense (the later "invested" verb
# leaked backwards) and dropped the three percentage items entirely.


def test_v13_screenshot_sentence():
    # Salary 1,00,000 in; bike 50,000 out; remaining 50,000 — rent 20%
    # = 10,000, groceries 10% = 5,000, NVIDIA half = 25,000. All three
    # percentages share the SAME base (the remainder when the clause
    # began); the percentage entries take the latest date, Dec 2.
    items = parse_multi(
        "Received salary of 1 lakh on Dec 1st 2026, bought a bike worth 50k "
        "the next day! Of the remaining amount, spent 20% on rent, 10% on "
        "groceries and invested half on NVIDIA stocks!",
        DB, WS, TODAY12)
    assert len(items) == 5, [(i.type, i.amount, i.category_name) for i in items]
    assert items[0].type == "income" and items[0].amount == Decimal("100000")
    assert items[0].category_name == "Salary" and items[0].date == date(2026, 12, 1)
    assert items[1].record_kind == "asset" and items[1].asset_name == "Bike"
    assert items[1].amount == Decimal("50000") and items[1].date == date(2026, 12, 2)
    assert items[2].type == "expense" and items[2].amount == Decimal("10000")
    assert items[2].category_name == "Rent" and items[2].date == date(2026, 12, 2)
    assert items[3].type == "expense" and items[3].amount == Decimal("5000")
    assert items[3].category_name == "Groceries" and items[3].date == date(2026, 12, 2)
    assert items[4].record_kind == "asset" and items[4].asset_name == "NVIDIA stocks"
    assert items[4].amount == Decimal("25000") and items[4].date == date(2026, 12, 2)
    # The dialog shows the maths plainly, not just the answer.
    assert any("20% of the remaining ₹50,000" in r for r in items[2].reasons), items[2].reasons
    assert any("10% of the remaining ₹50,000" in r for r in items[3].reasons), items[3].reasons
    assert any("Half of the remaining ₹50,000" in r for r in items[4].reasons), items[4].reasons


# --- Normal statements: one level, one base ---------------------------


def test_v13_percent_of_salary():
    check_multi12("got 50000 salary, spent 20% on rent", [
        {"type": "income", "amount": "50000", "category": "Salary"},
        {"type": "expense", "amount": "10000", "category": "Rent"},
    ])


def test_v13_half_of_stated_amount():
    # An explicit base in the same sentence needs no earlier entry.
    items = parse_multi("invested half of 50000 in gold", DB, WS, TODAY12)
    assert len(items) == 1
    assert items[0].record_kind == "asset" and items[0].asset_name == "Gold"
    assert items[0].amount == Decimal("25000")


def test_v13_percent_of_round_amount():
    check_multi12("got 100000, spent 10% on food", [
        {"type": "income", "amount": "100000"},
        {"type": "expense", "amount": "10000", "category": "Food & Dining"},
    ])


def test_v13_percent_of_explicit_amount():
    r = parse_text("paid 25% of 40000 as rent", DB, WS, TODAY12)
    assert r.type == "expense" and r.amount == Decimal("10000")
    assert r.category_name == "Rent"


def test_v13_twice_as_much():
    # "twice as much" is 2x the previous entry's amount.
    check_multi12("spent 5000 on food and twice as much on rent", [
        {"type": "expense", "amount": "5000", "category": "Food & Dining"},
        {"type": "expense", "amount": "10000", "category": "Rent"},
    ])


def test_v13_percent_of_salary_named_twice():
    # Both percentages point back at the SAME salary — they do not chain.
    check_multi12(
        "received 50000 salary, spent 20% of my salary on rent and 10% of the salary on food",
        [
            {"type": "income", "amount": "50000", "category": "Salary"},
            {"type": "expense", "amount": "10000", "category": "Rent"},
            {"type": "expense", "amount": "5000", "category": "Food & Dining"},
        ],
    )


def test_v13_quarter_of_salary():
    check_multi12("Received 80000 salary, invested a quarter of my salary on gold", [
        {"type": "income", "amount": "80000", "category": "Salary"},
        {"kind": "asset", "amount": "20000", "asset_name": "Gold"},
    ])


# --- Nested statements: an operation inside another --------------------


def test_v13_chained_remainder():
    # "20% of the rest" chains: the base is the remainder AFTER the rent.
    check_multi12("got 1 lakh, spent half on rent and 20% of the rest on food", [
        {"type": "income", "amount": "100000"},
        {"type": "expense", "amount": "50000", "category": "Rent"},
        {"type": "expense", "amount": "10000", "category": "Food & Dining"},
    ])


def test_v13_chained_remaining_after_percent():
    # Rent takes 10% of 80,000; the remaining is 72,000, so food is 20%
    # of 72,000 — not 20% of 80,000.
    check_multi12("got 80000, spent 10% on rent, then 20% of the remaining on food", [
        {"type": "income", "amount": "80000"},
        {"type": "expense", "amount": "8000", "category": "Rent"},
        {"type": "expense", "amount": "14400", "category": "Food & Dining"},
    ])


def test_v13_whats_left_chains_inside_clause():
    # The clause opens on the 50,000 left after salary and bike: rent is
    # 20% of 50,000, and "half of what's left" is half of the 40,000
    # left after the rent — not half of 50,000.
    check_multi12(
        "Received salary of 1 lakh, bought a bike for 50k, of the remaining "
        "amount, spent 20% on rent and half of what's left on groceries",
        [
            {"type": "income", "amount": "100000", "category": "Salary"},
            {"kind": "asset", "amount": "50000", "asset_name": "Bike"},
            {"type": "expense", "amount": "10000", "category": "Rent"},
            {"type": "expense", "amount": "20000", "category": "Groceries"},
        ],
    )


def test_v13_percent_of_percent():
    # "10% of that" is 10% of the stocks amount just invested (50,000),
    # not 10% of the bonus — and buying gold is an asset, not an expense.
    check_multi12(
        "received 1 lakh bonus, invested 50% in stocks and 10% of that in gold",
        [
            {"type": "income", "amount": "100000", "category": "Bonus"},
            {"kind": "asset", "amount": "50000", "asset_name": "Stocks"},
            {"kind": "asset", "amount": "5000", "asset_name": "Gold"},
        ],
    )


def test_v13_half_of_remaining_after_purchase():
    # Half of (60,000 - 20,000 phone) = half of 40,000.
    check_multi12(
        "got 60000, bought a phone for 20000, spent half of the remaining on travel",
        [
            {"type": "income", "amount": "60000"},
            {"kind": "asset", "amount": "20000", "asset_name": "Phone"},
            {"type": "expense", "amount": "20000", "category": "Travel"},
        ],
    )


def test_v13_of_that_is_previous_amount():
    # "of that" points at the previous entry's amount, not the remainder.
    check_multi12("got 50000, spent 10% of that on rent", [
        {"type": "income", "amount": "50000"},
        {"type": "expense", "amount": "5000", "category": "Rent"},
    ])


# --- No base: ask, never invent -----------------------------------------


def test_v13_percent_with_no_base_asks():
    items = parse_multi("spent 20% on rent", DB, WS, TODAY12)
    assert len(items) == 1
    assert items[0].amount is None
    assert items[0].needs_confirmation is True
    assert items[0].confidence == "low"


def test_v13_fraction_with_no_base_asks():
    items = parse_multi("invested half on NVIDIA stocks", DB, WS, TODAY12)
    assert len(items) == 1
    assert items[0].record_kind == "asset"
    assert items[0].amount is None
    assert items[0].needs_confirmation is True


def test_v13_percent_is_not_a_bare_amount():
    # "20% on rent" must never be filed as a ₹20 expense.
    r = parse_text("spent 20% on rent", DB, WS, TODAY12)
    assert r.amount is None


def test_v13_discount_is_not_a_percent_amount():
    # "20% off" is a discount, not the amount: the ₹500 stands.
    r = parse_text("spent 500 on shoes with 20% off", DB, WS, TODAY12)
    assert r.amount == Decimal("500") and r.type == "expense"


# --- v13 regressions: v10 / v12 behaviour unchanged ----------------------


def test_v13_v12_screenshot_unchanged():
    check_multi12(
        "received 1 lakh salary on 10th dec 2026, paid 10k as rent and 2k on groceries the next day",
        [
            {"type": "income", "amount": "100000", "category": "Salary", "date": date(2026, 12, 10)},
            {"type": "expense", "amount": "10000", "category": "Rent", "date": date(2026, 12, 10)},
            {"type": "expense", "amount": "2000", "category": "Groceries", "date": date(2026, 12, 11)},
        ],
    )


def test_v13_bike_and_car_unchanged():
    check_multi12("i bought a bike and car for 50000 and 300000 yesterday", [
        {"kind": "asset", "amount": "50000", "asset_name": "Bike", "date": date(2026, 12, 5)},
        {"kind": "asset", "amount": "300000", "asset_name": "Car", "date": date(2026, 12, 5)},
    ])


def test_v13_quantities_unchanged():
    check_multi12("bought 3 shirts for 1500 on 1st dec and 2 shoes for 2000 on 5th dec", [
        {"type": "expense", "amount": "1500", "category": "Shopping",
         "quantity": "3", "date": date(2026, 12, 1)},
        {"type": "expense", "amount": "2000", "category": "Shopping",
         "quantity": "2", "date": date(2026, 12, 5)},
    ])


def test_v13_mixed_directions_unchanged():
    check_multi12("received 50000 salary and spent 10000 on rent", [
        {"type": "income", "amount": "50000", "category": "Salary"},
        {"type": "expense", "amount": "10000", "category": "Rent"},
    ])


def test_v13_single_items_unchanged():
    r = parse_text("spent 200 on groceries", DB, WS, TODAY12)
    assert r.type == "expense" and r.category_name == "Groceries"
    r = parse_text("swiggy 200", DB, WS, TODAY12)
    assert r.type is None and r.category_name == "Food & Dining"

# --- v14: the multi-item collapse + "the same day" + "yesterday" -------


def test_v14_screenshot_sentence_six_entries():
    """The exact screenshot sentence (TODAY = 2026-12-06). Before v14
    the whole message collapsed to ONE fallback entry (₹25,000,
    Investments, 2026-11-30, LOW) because the percentages were never
    resolved into amounts during pairing."""
    check_multi12(
        "received salary of 1 lakh on dec 1st 2026, bought a car on half of the money "
        "the same day, invested 25% on NVIDIA stocks the next day and from the rest "
        "of it spent 40% on rent and 20% on groceries, spent 5000 on travel yesterday",
        [
            {"type": "income", "amount": "100000", "category": "Salary", "date": date(2026, 12, 1)},
            {"kind": "asset", "amount": "50000", "asset_name": "Car", "date": date(2026, 12, 1)},
            {"kind": "asset", "amount": "25000", "asset_name": "NVIDIA stocks", "date": date(2026, 12, 2)},
            {"type": "expense", "amount": "10000", "category": "Rent", "date": date(2026, 12, 2)},
            {"type": "expense", "amount": "5000", "category": "Groceries", "date": date(2026, 12, 2)},
            {"type": "expense", "amount": "5000", "category": "Travel", "date": date(2026, 12, 5)},
        ],
    )


def test_v14_bare_percentage_uses_main_amount():
    # "invested 25%" with no "of X" is 25% of the message's main amount
    # (the first income, ₹60,000) — NOT of the running remainder.
    check_multi12("received 60000 bonus, invested 25% in gold", [
        {"type": "income", "amount": "60000", "category": "Bonus"},
        {"kind": "asset", "amount": "15000", "asset_name": "Gold"},
    ])


def test_v14_same_day_is_the_anchor_date():
    # "the same day" = the latest explicit date in the message.
    check_multi12("got 50000 salary on 5th dec, bought a phone for 30000 the same day", [
        {"type": "income", "amount": "50000", "category": "Salary", "date": date(2026, 12, 5)},
        {"kind": "asset", "amount": "30000", "asset_name": "Phone", "date": date(2026, 12, 5)},
    ])
    # With no amounts at all, both dated pieces ask on their own — the
    # salary (Dec 5) and the phone (Dec 5) — and nothing is invented.
    items = parse_multi("got salary on 5th dec, bought a phone the same day", DB, WS, TODAY12)
    assert len(items) == 2
    assert items[0].type == "income" and items[0].amount is None
    assert items[0].date == date(2026, 12, 5) and items[0].needs_confirmation is True
    assert items[1].record_kind == "asset" and items[1].asset_name == "Phone"
    assert items[1].date == date(2026, 12, 5) and items[1].amount is None


def test_v14_yesterday_is_always_today_minus_one():
    # "yesterday" means the day before TODAY — even when the message
    # mentions an earlier date (v12 anchoring would have given Nov 30).
    # The salary piece has no amount, so it asks; the food entry still
    # lands on Dec 5.
    items = parse_multi("got salary on 1st dec, spent 2000 on food yesterday",
                        DB, WS, TODAY12)
    assert len(items) == 2
    assert items[0].type == "income" and items[0].amount is None
    assert items[0].date == date(2026, 12, 1) and items[0].needs_confirmation is True
    assert items[1].type == "expense" and items[1].amount == Decimal("2000")
    assert items[1].category_name == "Food & Dining"
    assert items[1].date == date(2026, 12, 5)


def test_v14_today_is_today():
    check_multi12("got 1 lakh on 1st dec, spent 5000 on travel today", [
        {"type": "income", "amount": "100000", "date": date(2026, 12, 1)},
        {"type": "expense", "amount": "5000", "category": "Travel", "date": date(2026, 12, 6)},
    ])


def test_v14_tomorrow_still_follows_the_story():
    # Forward-looking relatives still anchor to the latest explicit date
    # (v12 behaviour, deliberately kept — the asymmetry with "yesterday"
    # is intentional: forward words continue the narrative, backward
    # words mean the speaker's actual yesterday/today). Neither piece
    # here has an amount, so both ask — but the dates must be right.
    items = parse_multi("received salary on 10th dec, paid rent tomorrow",
                        DB, WS, TODAY12)
    assert len(items) == 2
    assert items[0].type == "income" and items[0].amount is None
    assert items[0].date == date(2026, 12, 10)
    assert items[1].type == "expense" and items[1].category_name == "Rent"
    assert items[1].date == date(2026, 12, 11) and items[1].amount is None
    check_multi12("paid 5000 on 1st jan, spent 2000 on food the next day", [
        {"type": "expense", "amount": "5000", "date": date(2026, 1, 1)},
        {"type": "expense", "amount": "2000", "category": "Food & Dining", "date": date(2026, 1, 2)},
    ])


def test_v14_yesterday_and_today_together():
    check_multi12("spent 500 on groceries yesterday and 1000 on fuel today", [
        {"type": "expense", "amount": "500", "category": "Groceries", "date": date(2026, 12, 5)},
        {"type": "expense", "amount": "1000", "category": "Fuel", "date": date(2026, 12, 6)},
    ])


def test_v14_bare_percent_then_remaining_percent():
    # Bare 10% = main amount (₹80,000); "of the remaining" = remainder.
    check_multi12("got 80000, spent 10% on rent, then 20% of the remaining on food", [
        {"type": "income", "amount": "80000"},
        {"type": "expense", "amount": "8000", "category": "Rent"},
        {"type": "expense", "amount": "14400", "category": "Food & Dining"},
    ])


def test_v14_percentage_pieces_never_collapse_the_message():
    # Bare percentages resolve against the main amount, so all three
    # entries parse. And a percentage with NO base at all asks on its
    # own — it must never collapse the whole message into a single
    # fallback draft.
    items = parse_multi("got 50000 salary, spent 20% on rent, invested 30% on stocks",
                        DB, WS, TODAY12)
    assert len(items) == 3
    assert items[0].type == "income" and items[0].amount == Decimal("50000")
    assert items[1].type == "expense" and items[1].amount == Decimal("10000")
    assert items[2].record_kind == "asset" and items[2].amount == Decimal("15000")
    items = parse_multi("spent 20% on rent and 500 on groceries", DB, WS, TODAY12)
    assert len(items) == 2
    assert items[0].amount is None and items[0].needs_confirmation is True
    assert items[1].type == "expense" and items[1].amount == Decimal("500")


def test_v14_v13_screenshot_unchanged():
    check_multi12(
        "Received salary of 1 lakh on Dec 1st 2026, bought a bike worth 50k the next day! "
        "Of the remaining amount, spent 20% on rent, 10% on groceries and invested half on NVIDIA stocks!",
        [
            {"type": "income", "amount": "100000", "category": "Salary", "date": date(2026, 12, 1)},
            {"kind": "asset", "amount": "50000", "asset_name": "Bike", "date": date(2026, 12, 2)},
            {"type": "expense", "amount": "10000", "category": "Rent", "date": date(2026, 12, 2)},
            {"type": "expense", "amount": "5000", "category": "Groceries", "date": date(2026, 12, 2)},
            {"kind": "asset", "amount": "25000", "asset_name": "NVIDIA stocks", "date": date(2026, 12, 2)},
        ],
    )


# --- v14 robustness: messy, inconsistent human writing -------------------
# The parser is rule-based (no ML model is trained): these are phrasing
# rules mined from real datasets plus a broad hand-built corpus, scored
# against the datasets in ~/workspace/orion-work/score_parser.py.


def check_single(text, type_=None, amount=None, category=None, kind=None,
                 date_=None, needs_confirmation=None, today=TODAY12):
    r = parse_text(text, DB, WS, today)
    assert r.type == type_, (text, r.type, r.reasons)
    if amount is not None:
        assert r.amount == Decimal(amount), (text, r.amount)
    if category is not None:
        assert r.category_name == category, (text, r.category_name)
    if kind is not None:
        assert r.record_kind == kind, (text, r.record_kind)
    if date_ is not None:
        assert r.date == date_, (text, r.date)
    if needs_confirmation is not None:
        assert r.needs_confirmation is needs_confirmation, (text, r.needs_confirmation)
    return r


def test_v14_typos():
    check_single("recieved 4000 from someone", "income", "4000", "Other Income")
    check_single("sallery 50000 received", "income", "50000", "Salary")
    check_single("spent 500 on grocerys", "expense", "500", "Groceries")
    check_single("spent 200 on restuarant", "expense", "200", "Food & Dining")
    check_single("paid 1500 electrisity bill", "expense", "1500", "Utilities")
    check_single("bought a byke for 50000", None, "50000", kind="asset")


def test_v14_abbreviations():
    check_single("got 50k sal", "income", "50000", "Salary")
    check_single("paid 1500 elec bill", "expense", "1500", "Utilities")
    check_single("spent 300 on med", "expense", "300", "Healthcare")
    check_single("got 50k frm dad", "income", "50000")
    check_single("gave 1000 2 mom", "expense", "1000", "Gifts")


def test_v14_hinglish():
    check_single("paid 10000 kiraya", "expense", "10000", "Rent")
    check_single("spent 500 on bijli bill", "expense", "500", "Utilities")
    check_single("spent 500 rupay on food", "expense", "500", "Food & Dining")
    check_single("got 50000 vetan", "income", "50000", "Salary")


def test_v14_number_formats():
    check_single("received 1,00,000 salary", "income", "100000", "Salary")
    check_single("got 1 lac salary", "income", "100000", "Salary")
    check_single("spent 50000/- on groceries", "expense", "50000", "Groceries")
    check_single("spent 500 bucks on food", "expense", "500", "Food & Dining")
    check_single("spent five hundred on groceries", "expense", "500", "Groceries")


def test_v14_date_formats():
    check_single("paid rent on 01/12/2026", "expense", date_=date(2026, 12, 1))
    check_single("paid rent on 1-12-2026", "expense", date_=date(2026, 12, 1))
    check_single("received salary on Dec 1st", "income", date_=date(2026, 12, 1))


def test_v14_word_order_and_fragments():
    check_single("500 spent on groceries", "expense", "500", "Groceries")
    check_single("groceries 500", "expense", "500", "Groceries")
    check_single("rent 12000", "expense", "12000", "Rent")
    check_single("salary 50000", "income", "50000", "Salary")
    check_single("fuel 1000", "expense", "1000", "Fuel")
    check_single("50000 salary received", "income", "50000", "Salary")
    check_single("rent paid 12000", "expense", "12000", "Rent")
    # But an amount-first bare statement stays asking (v3 pin) and a
    # merchant name alone never gives a direction.
    r = check_single("Rs. 750 for groceries", None, "750", "Groceries",
                     needs_confirmation=True)
    r = check_single("swiggy 200", None, "200", "Food & Dining",
                     needs_confirmation=True)


def test_v14_filler_casing_emoji():
    check_single("umm spent 500 on groceries yaar", "expense", "500", "Groceries")
    check_single("so I got 50000 salary today", "income", "50000", "Salary")
    check_single("please add 500 for food", "expense", "500", "Food & Dining")
    check_single("bro spent 200 on chai", "expense", "200", "Food & Dining")
    check_single("SPENT 500 ON GROCERIES", "expense", "500", "Groceries")
    check_single("spent 500 on groceries!!!", "expense", "500", "Groceries")
    check_single("spent 500 on groceries 🛒", "expense", "500", "Groceries")


def test_v14_approximate_and_range():
    check_single("spent around 500 on groceries", "expense", "500", "Groceries")
    # A range is never guessed: amount blank, asking.
    r = check_single("spent 500-600 on groceries", "expense", None, "Groceries",
                     needs_confirmation=True)
    assert r.amount is None
    assert r.confidence == "low"


def test_v14_negation_never_creates_an_entry():
    # "did not spend" must never become an expense; "didn't receive"
    # must never become income. Both ask, with no amount and no type.
    r = check_single("i did not spend 500 on groceries", None, None, None,
                     needs_confirmation=True)
    assert r.amount is None and r.type is None
    r = check_single("didn't receive 5000 salary", None, None, None,
                     needs_confirmation=True)
    assert r.amount is None and r.type is None
    # But a negated part in a multi-item message only removes THAT part.
    items = parse_multi("got 50000 salary, did not spend 500 on groceries",
                        DB, WS, TODAY12)
    assert len(items) == 1
    assert items[0].type == "income" and items[0].amount == Decimal("50000")


def test_v14_mixed_styles_one_message():
    check_multi12("got salary 50000. spent 500 on grocerys, rent 12000", [
        {"type": "income", "amount": "50000", "category": "Salary"},
        {"type": "expense", "amount": "500", "category": "Groceries"},
        {"type": "expense", "amount": "12000", "category": "Rent"},
    ])
