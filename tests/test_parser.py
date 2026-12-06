"""Parser unit tests — the dialog box centrepiece.

Includes the six must-pass cases from the v2 brief (the first one is the
exact sentence that failed in v1: ₹2, Shopping, HIGH confidence) plus a
wide set of varied Indian-English sentences.
"""
from datetime import date
from decimal import Decimal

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
TODAY = date(2026, 12, 4)


def check(text, type_=None, amount=None, category=None, confidence=None,
          needs_confirmation=None, payee=None, record_kind=None,
          asset_kind=None, asset_name=None, liability_kind=None,
          liability_name=None, date_=None):
    r = parse_text(text, DB, WS, TODAY)
    if type_ is not None:
        assert r.type == type_, (text, r.type)
    if amount is not None:
        assert r.amount == Decimal(amount), (text, r.amount)
    if category is not None:
        assert r.category_name == category, (text, r.category_name)
    if confidence is not None:
        assert r.confidence == confidence, (text, r.confidence)
    if needs_confirmation is not None:
        assert r.needs_confirmation is needs_confirmation, (text, r.needs_confirmation)
    if payee is not None:
        assert r.payee == payee, (text, r.payee)
    if record_kind is not None:
        assert r.record_kind == record_kind, (text, r.record_kind)
    if asset_kind is not None:
        assert r.asset_kind == asset_kind, (text, r.asset_kind)
    if asset_name is not None:
        assert r.asset_name == asset_name, (text, r.asset_name)
    if liability_kind is not None:
        assert r.liability_kind == liability_kind, (text, r.liability_kind)
    if liability_name is not None:
        assert r.liability_name == liability_name, (text, r.liability_name)
    if date_ is not None:
        assert r.date == date_, (text, r.date)
    return r


# ---------------------------------------------------------------- must-pass
def test_home_two_lakhs_is_an_asset_not_shopping():
    """The v1 failure, verbatim: ₹2, Shopping, HIGH confidence.
    In v3 buying a home is a Property asset, not an expense."""
    r = check("I bought a home worth 2 lakhs in Bangalore",
              None, "200000", None, "high", False,
              record_kind="asset", asset_kind="property", asset_name="Home")
    assert r.amount == Decimal("200000")
    assert r.type is None


def test_salary_sentence():
    check("I received ₹50,000 as salary", "income", "50000", "Salary", "high", False)


def test_gift_from_dad():
    check("Dad gave ₹2000 for some work", "income", "2000", "Gift", "high", False, payee="Dad")


def test_rent_sentence():
    check("Paid ₹10,000 as rentals", "expense", "10000", "Rent", "high", False)


def test_groceries_sentence():
    check("Spent ₹850 on groceries at the supermarket", "expense", "850", "Groceries", "high", False)


def test_electricity_bill():
    check("Paid ₹1,500 electricity bill", "expense", "1500", "Utilities", "high", False)


# ---------------------------------------------------------------- amounts
def test_lakh_crore_k_and_thousand_suffixes():
    check("got 2.5 lakh from business", "income", "250000", "Business")
    check("spent 50k on shopping", "expense", "50000", "Shopping")
    check("paid 1 crore for a plot in Hyderabad", "expense", "10000000", "Housing")
    check("received 3 thousand rupees for tuition", "income", "3000", "Freelance")
    check("bought a flat for 45 lakhs", None, "4500000", None, "high", False,
          record_kind="asset", asset_kind="property", asset_name="Flat")
    check("paid 2 lacs as advance for the house", "expense", "200000", "Housing")


def test_rs_prefix_and_plain_number():
    check("paid Rs. 750 for groceries", "expense", "750", "Groceries")
    check("paid 1200 for electricity bill", "expense", "1200", "Utilities")
    check("bought a new car for ₹2,00,000", None, "200000", None, "high", False,
          record_kind="asset", asset_kind="vehicle", asset_name="Car")
    check("received INR 15000 from client", "income", "15000", "Business")
    # "Rs. 750 for groceries" has no direction verb — the amount is still
    # found, but the parser must honestly say it cannot tell the direction.
    r = parse_text("Rs. 750 for groceries", DB, WS, TODAY)
    assert r.amount == Decimal("750")
    assert r.type is None
    assert r.needs_confirmation is True


def test_word_numbers():
    check("earned five thousand rupees from freelancing", "income", "5000", "Freelance", "high")
    check("bought two lakhs worth of gold", None, "200000", None, "high", False,
          record_kind="asset", asset_kind="investment", asset_name="Gold")
    check("paid one crore for a plot", "expense", "10000000", "Housing")
    check("got a lakh as bonus", "income", "100000", "Bonus")


def test_currency_with_suffix():
    check("paid ₹2.5 lakh as home loan emi", "expense", "250000", "EMI & Loan")


# ---------------------------------------------------------------- categories
def test_groceries_and_travel_categories():
    check("bought groceries for ₹1500", "expense", "1500", "Groceries")
    check("paid ₹800 for uber", "expense", "800", "Travel")


def test_more_categories():
    check("spent ₹2000 on a movie", "expense", "2000", "Entertainment")
    check("bought medicines for ₹300", "expense", "300", "Healthcare")
    check("paid school fees of ₹15000", "expense", "15000", "Education")
    check("got a refund of ₹1200 from amazon", "income", "1200", "Refund")
    # v5: investing in a mutual fund buys an ASSET, not an expense.
    check("invested ₹10000 in mutual funds", None, "10000", None, "high", False,
          record_kind="asset", asset_kind="investment", asset_name="Mutual fund")
    check("paid ₹999 for netflix subscription", "expense", "999", "Subscriptions")
    check("spent ₹250 on petrol", "expense", "250", "Fuel")
    check("paid ₹800 for auto", "expense", "800", "Transport")
    check("paid ₹2500 for the flight to Delhi", "expense", "2500", "Travel")
    check("spent ₹600 at a restaurant for dinner", "expense", "600", "Food & Dining")
    check("paid ₹12000 as insurance premium", "expense", "12000", "Insurance")
    check("received ₹8000 as dividend", "income", "8000", "Dividend")
    check("got ₹5000 interest from fd", "income", "5000", "Interest")
    check("received ₹25000 as freelance payment", "income", "25000", "Freelance")
    check("paid ₹300 for wifi", "expense", "300", "Utilities")
    check("spent ₹450 on clothes from myntra", "expense", "450", "Shopping")
    check("paid ₹2000 to the doctor", "expense", "2000", "Healthcare")
    check("spent ₹150 on metro card recharge", "expense", "150", "Transport")
    check("received rent of ₹18000 from tenant", "income", "18000", "Rental Income")
    check("paid ₹700 for mobile recharge", "expense", "700", "Utilities")


# ---------------------------------------------------------------- honesty
def test_ambiguous_no_amount():
    r = parse_text("bought stuff", DB, WS, TODAY)
    assert r.amount is None
    assert r.needs_confirmation is True
    assert r.confidence == "low"


def test_ambiguous_two_amounts():
    r = parse_text("paid 5000 for rent and 2000 for food", DB, WS, TODAY)
    assert r.amount is None
    assert r.needs_confirmation is True


def test_bare_number_is_medium_not_high():
    """A lone number with no ₹ or unit is a weak signal — never HIGH."""
    r = check("paid 1200 for electricity bill", "expense", "1200", "Utilities")
    assert r.confidence == "medium"
    assert r.needs_confirmation is True


def test_weak_category_hint_is_medium():
    r = check("paid ₹500 for the bus", "expense", "500", "Transport")
    assert r.confidence in ("high", "medium")  # bus is a real transport word


def test_no_category_falls_back_and_asks():
    r = parse_text("spent ₹400 on something random", DB, WS, TODAY)
    assert r.category_name == "Other Expense"
    assert r.needs_confirmation is True
    assert r.confidence == "medium"


def test_both_directions_is_low():
    r = parse_text("received 5000 and paid 3000", DB, WS, TODAY)
    assert r.type is None
    assert r.confidence == "low"
    assert r.needs_confirmation is True


# ---------------------------------------------------------------- dates/payee
def test_yesterday_and_explicit_date():
    assert parse_text("paid ₹500 for food yesterday", DB, WS, TODAY).date == date(2026, 12, 3)
    assert parse_text("paid ₹500 for food on 1 Dec", DB, WS, TODAY).date == date(2026, 12, 1)


def test_payee_variants():
    assert parse_text("Mom gave ₹1000 for the trip", DB, WS, TODAY).payee == "Mom"
    assert parse_text("got ₹5000 from Ravi", DB, WS, TODAY).payee == "Ravi"


# ---------------------------------------------------------------- v3: screenshot sentences (exact words)
def test_screenshot_car_is_asset_with_october_date():
    """Screenshot 1: v2 gave Expense ₹1,00,000, Transport, 2026/11/17, HIGH.
    A car is an asset, and the date is 17 OCT 2026, not 17 Nov."""
    r = check("bought a car worth 1 lakh on 17th of oct 2026",
              None, "100000", None, "high", False,
              record_kind="asset", asset_kind="vehicle", asset_name="Car",
              date_=date(2026, 10, 17))
    assert r.type is None


def test_screenshot_spent_5000_on_20th_oct():
    """Screenshot 2: v2 gave amount 0.00 ("more than one number"), date Nov.
    The 20 in the date must not be confused with the amount."""
    check("i spent 5000 at 20th of oct 2026",
          "expense", "5000", "Other Expense", "medium", True,
          record_kind="transaction", date_=date(2026, 10, 20))


def test_screenshot_apartment_is_asset():
    """Screenshot 3: v2 gave amount 0.00, Other Expense, date Nov.
    An apartment is a Property asset worth ₹5,00,00,000."""
    r = check("bought a apartment worth 50000000 at 20th of oct 2026",
              None, "50000000", None, "medium", True,
              record_kind="asset", asset_kind="property", asset_name="Apartment",
              date_=date(2026, 10, 20))
    assert r.type is None


def test_screenshot_misspelt_received_is_income():
    """Screenshot 4: "recieved" (misspelt) — v2 could not tell the direction
    and silently defaulted to Expense. Must be income, and a direction the
    parser cannot tell must never default to expense."""
    r = check("recieved 4000 from someone",
              "income", "4000", "Other Income", "medium", True,
              record_kind="transaction", payee=None)
    assert r.type == "income"


def test_direction_unknown_is_never_expense():
    """A sentence with no direction words has type None — the form must
    make the user choose instead of silently saving it as an expense."""
    r = parse_text("Rs. 750 for groceries", DB, WS, TODAY)
    assert r.type is None
    assert r.needs_confirmation is True
    r = parse_text("4000", DB, WS, TODAY)
    assert r.type is None


# ---------------------------------------------------------------- v3: dates
def test_of_dates():
    check("paid ₹500 for food on 17th of October 2026",
          "expense", "500", "Food & Dining", "high", False, date_=date(2026, 10, 17))
    check("spent ₹300 on 1st of Jan", "expense", "300", None, "medium", True,
          date_=date(2026, 1, 1))
    check("paid ₹200 on 20th Oct", "expense", "200", None, "medium", True,
          date_=date(2026, 10, 20))
    check("paid ₹12000 rent on 5th of nov 2026", "expense", "12000", "Rent",
          "high", False, date_=date(2026, 11, 5))
    check("received ₹25000 salary on 1st of Dec 2026", "income", "25000", "Salary",
          "high", False, date_=date(2026, 12, 1))
    check("paid ₹500 on 25/12/2026", "expense", "500", None, "medium", True,
          date_=date(2026, 12, 25))


def test_last_and_this_weekday():
    # TODAY is Friday 2026-12-04; the Monday of this week is 2026-11-30.
    assert parse_text("got ₹1000 last Monday", DB, WS, TODAY).date == date(2026, 11, 30)
    assert parse_text("spent ₹700 this Monday", DB, WS, TODAY).date == date(2026, 11, 30)


# ---------------------------------------------------------------- v7: explicit years
def test_explicit_year_is_never_dropped():
    """The screenshot sentence: "received 1 lakh as salary at jan 1st
    2027" came back as 2026/01/01. An explicit year IS the date — even
    when it is in the future. TODAY is 2026-12-04."""
    # The screenshot sentence itself.
    check("received 1 lakh as salary at jan 1st 2027",
          "income", "100000", "Salary", date_=date(2027, 1, 1))
    # Month-first with year, every shape.
    check("paid rent on Jan 1 2027", "expense", None, "Rent",
          date_=date(2027, 1, 1))
    check("paid 500 on January 1st, 2027", "expense", "500", None,
          date_=date(2027, 1, 1))
    check("spent 500 on Jan 1, 2027", "expense", "500", None,
          date_=date(2027, 1, 1))
    check("spent 500 on June 5 2028", "expense", "500", None,
          date_=date(2028, 6, 5))
    check("paid 500 on March 12, 2024", "expense", "500", None,
          date_=date(2024, 3, 12))
    # Day-first with year.
    check("spent 500 on 1 January 2027", "expense", "500", None,
          date_=date(2027, 1, 1))
    check("got salary on 1st Jan 2027", "income", None, "Salary",
          date_=date(2027, 1, 1))
    check("paid rent on 20th of jan 2027", "expense", None, "Rent",
          date_=date(2027, 1, 20))
    check("paid 500 on 10th of march 2028", "expense", "500", None,
          date_=date(2028, 3, 10))
    check("spent 500 on 15 Aug 2024", "expense", "500", None,
          date_=date(2024, 8, 15))
    check("paid 500 on 3rd of feb 2025", "expense", "500", None,
          date_=date(2025, 2, 3))
    # "at" before a date, and ISO dates.
    check("paid 500 at 2nd feb 2027", "expense", "500", None,
          date_=date(2027, 2, 2))
    check("paid 500 on 2027-03-15", "expense", "500", None,
          date_=date(2027, 3, 15))
    check("spent 500 on 2025-06-30", "expense", "500", None,
          date_=date(2025, 6, 30))


def test_no_year_dates_keep_the_old_behaviour():
    """A date with NO year still defaults to this year, and still rolls
    back a year when it would otherwise land in the future."""
    check("paid 500 on 1 Dec", "expense", "500", None, date_=date(2026, 12, 1))
    check("paid 500 on Dec 1", "expense", "500", None, date_=date(2026, 12, 1))
    check("spent 500 on Jan 1", "expense", "500", None, date_=date(2026, 1, 1))
    check("spent 500 on 20th dec", "expense", "500", None, date_=date(2025, 12, 20))
    # Relative dates still work.
    check("paid 500 3 days ago", "expense", "500", None, date_=date(2026, 12, 1))


# ---------------------------------------------------------------- v3: assets
def test_more_assets():
    check("bought a bike for 80000", None, "80000", None, "medium", True,
          record_kind="asset", asset_kind="vehicle", asset_name="Bike")
    check("bought a plot for 25 lakhs", None, "2500000", None, "high", False,
          record_kind="asset", asset_kind="property", asset_name="Plot")
    check("bought gold worth 50000", None, "50000", None, "medium", True,
          record_kind="asset", asset_kind="investment", asset_name="Gold")
    check("bought a phone for 30000", None, "30000", None, "medium", True,
          record_kind="asset", asset_kind="other", asset_name="Phone")
    check("bought a laptop for 60000", None, "60000", None, "medium", True,
          record_kind="asset", asset_kind="other", asset_name="Laptop")
    check("bought a flat in Mumbai for 80 lakhs", None, "8000000", None, "high", False,
          record_kind="asset", asset_kind="property", asset_name="Flat")
    check("bought jewellery for 1 lakh", None, "100000", None, "high", False,
          record_kind="asset", asset_kind="investment", asset_name="Jewellery")
    check("bought a villa for 2 crores", None, "20000000", None, "high", False,
          record_kind="asset", asset_kind="property", asset_name="Villa")


def test_buying_vs_maintaining():
    """Buying a car is an asset; servicing, washing and insuring it are
    expenses. The parser must tell them apart."""
    check("paid ₹2,000 for car service", "expense", "2000", "Transport", "high", False)
    check("spent ₹1500 on car wash", "expense", "1500", "Transport", "high", False)
    check("paid ₹3000 for car insurance", "expense", "3000", "Insurance", "high", False)
    check("spent ₹250 on petrol", "expense", "250", "Fuel")
    r = parse_text("bought a car", DB, WS, TODAY)
    assert r.record_kind == "asset"
    assert r.amount is None
    assert r.needs_confirmation is True


# ---------------------------------------------------------------- v3: liabilities
def test_liabilities():
    check("took a loan of ₹5 lakh", None, "500000", None, "high", False,
          record_kind="liability", liability_kind="loan", liability_name="Loan")
    check("borrowed ₹10,000 from Dad", None, "10000", None, "high", False,
          record_kind="liability", liability_kind="loan", liability_name="Loan from Dad",
          payee="Dad")
    check("took a home loan of 50 lakhs", None, "5000000", None, "high", False,
          record_kind="liability", liability_kind="mortgage", liability_name="Home loan")
    check("took a car loan of 8 lakhs", None, "800000", None, "high", False,
          record_kind="liability", liability_kind="loan", liability_name="Car loan")
    check("credit card due of ₹20,000", None, "20000", None, "high", False,
          record_kind="liability", liability_kind="credit_card", liability_name="Credit card")
    check("I owe ₹5000 to Ravi", None, "5000", None, "high", False,
          record_kind="liability", liability_kind="loan", liability_name="Loan from Ravi")


def test_emi_is_expense_not_liability():
    """Paying an EMI (or repaying a loan) is an expense — only TAKING a
    loan is a liability."""
    check("paid ₹15,000 home loan EMI", "expense", "15000", "EMI & Loan", "high", False)
    check("paid credit card bill of ₹8000", "expense", "8000", "EMI & Loan", "high", False)
    check("paid ₹2.5 lakh as home loan emi", "expense", "250000", "EMI & Loan")


# ---------------------------------------------------------------- v3: transfers, refunds, bare numbers
def test_transfers():
    check("moved ₹10,000 to savings", "transfer", "10000", None, "high", False,
          record_kind="transfer")
    check("transferred ₹5000 to my other account", "transfer", "5000", None,
          "high", False, record_kind="transfer")
    check("moved 2000 to my wallet", "transfer", "2000", None, "medium", True,
          record_kind="transfer")
    # "transferred to me" is income, "transferred to Dad" is an expense —
    # neither is a transfer between your own places.
    check("transferred ₹5000 to me from Ravi", "income", "5000", None)
    check("transferred ₹5000 to Dad", "expense", "5000", None)


def test_refund_and_bare_numbers():
    check("got a refund of ₹2,000", "income", "2000", "Refund", "high", False)
    check("spent 5000", "expense", "5000", "Other Expense", "medium", True)
    check("got 4000", "income", "4000", "Other Income", "medium", True)
    check("earned two lakhs from business", "income", "200000", "Business", "high", False)
    check("paid five thousand for the course", "expense", "5000", "Education", "high", False)


def test_misspellings():
    check("I erned 20000 from freelancing", "income", "20000", "Freelance", "medium", True)
    check("spended 1000 on food", "expense", "1000", "Food & Dining", "medium", True)
    check("recived ₹5000 as salary", "income", "5000", "Salary", "high", False)


def test_two_numbers_one_is_a_date():
    """A sentence with two numbers where one belongs to the date must
    still find the amount."""
    check("i spent 5000 at 20th of oct 2026", "expense", "5000", "Other Expense",
          "medium", True, date_=date(2026, 10, 20))
    check("paid ₹12000 rent on 5th of nov 2026", "expense", "12000", "Rent",
          "high", False, date_=date(2026, 11, 5))
    check("bought a apartment worth 50000000 at 20th of oct 2026",
          None, "50000000", None, "medium", True,
          record_kind="asset", asset_kind="property", asset_name="Apartment",
          date_=date(2026, 10, 20))
