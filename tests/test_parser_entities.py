"""Parser entity tests — real-world entities across all five categories.

The parser is rule-based (no ML model): "training" here means the
entity knowledge base in app/services/parser.py — companies and their
stocks, banks, brokers, mutual funds, crypto, government schemes,
insurers, merchants, telecom, airlines, and tax. The same entity
changes meaning with the verb and the context, and these tests pin
those disambiguations down so a new entity never regresses an old one.

Every case here is also in ~/workspace/orion-work/entity_probe.py,
which is the quick probe; this file is the durable pytest record.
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
TODAY = date(2026, 12, 6)


def check(text, record_kind=None, type_=None, amount=None, category=None,
          asset_name=None, liability_name=None):
    r = parse_text(text, DB, WS, TODAY)
    if record_kind is not None:
        assert r.record_kind == record_kind, (text, r.record_kind)
    if type_ is not None:
        assert r.type == type_, (text, r.type)
    if amount is not None:
        assert r.amount == Decimal(amount), (text, r.amount)
    if category is not None:
        assert r.category_name == category, (text, r.category_name)
    if asset_name is not None:
        assert r.asset_name == asset_name, (text, r.asset_name)
    if liability_name is not None:
        assert r.liability_name == liability_name, (text, r.liability_name)
    return r


# ------------------------------------------------------------------ income
def test_salary_from_a_company_is_income():
    check("received salary of 80000 from TCS", "transaction", "income", 80000, "Salary")
    check("got salary from Infosys 75000", "transaction", "income", 75000, "Salary")
    check("salary from TCS 90000", "transaction", "income", 90000, "Salary")


def test_freelance_platforms_are_income():
    check("got 20000 as freelance payment from Upwork", "transaction", "income", 20000, "Freelance")


def test_dividends_rent_interest_and_pension_are_income():
    check("received dividend of 5000 from ITC", "transaction", "income", 5000, "Dividend")
    check("received 3000 dividend from Reliance", "transaction", "income", 3000, "Dividend")
    check("received rent of 15000 from tenant", "transaction", "income", 15000, "Rental Income")
    check("received rent 15000", "transaction", "income", 15000, "Rental Income")
    check("interest credited by SBI 2500", "transaction", "income", 2500, "Interest")
    check("interest received 2000 from bank", "transaction", "income", 2000, "Interest")
    check("got pension of 30000", "transaction", "income", 30000, "Pension")


def test_tax_refunds_are_income_not_tax():
    check("received tax refund of 8000", "transaction", "income", 8000, "Refund")
    check("received GST refund 3000", "transaction", "income", 3000, "Refund")
    check("received 5000 as refund from Amazon", "transaction", "income", 5000, "Refund")


def test_investment_exits_are_income():
    check("FD matured, got 120000", "transaction", "income", 120000, "Investment Income")
    check("withdrew 20000 from FD", "transaction", "income", 20000, "Investment Income")
    check("withdrew 5000 from Zerodha", "transaction", "income", 5000, "Investment Income")
    check("sold shares on Zerodha for 20000", "transaction", "income", 20000, "Investment Income")
    check("paid 5000 as EPF withdrawal", "transaction", "income", 5000, "Investment Income")


# ----------------------------------------------------------------- expense
def test_telecom_recharge_is_utilities():
    check("paid 299 for Jio recharge", "transaction", "expense", 299, "Utilities")
    check("paid Airtel broadband bill 999", "transaction", "expense", 999, "Utilities")
    check("recharged DTH 300", "transaction", "expense", 300, "Utilities")
    check("paid Tata Power bill 1500", "transaction", "expense", 1500, "Utilities")


def test_insurance_by_company_name():
    check("paid LIC premium 12000", "transaction", "expense", 12000, "Insurance")
    check("paid HDFC Life insurance premium 8000", "transaction", "expense", 8000, "Insurance")


def test_tax_is_an_expense_category():
    check("paid income tax 15000", "transaction", "expense", 15000, "Tax")
    check("paid GST 2000", "transaction", "expense", 2000, "Tax")


def test_travel_merchants_and_platforms():
    check("paid 500 for Rapido ride", "transaction", "expense", 500, "Transport")
    check("booked flight on IndiGo for 4500", "transaction", "expense", 4500, "Travel")
    check("booked IndiGo 4500", "transaction", "expense", 4500, "Travel")
    check("booked IRCTC train ticket 1200", "transaction", "expense", 1200, "Travel")
    check("paid 200 to Ola", "transaction", "expense", 200, "Travel")
    check("paid 1500 for FASTag recharge", "transaction", "expense", 1500, "Transport")


def test_shopping_health_and_education_merchants():
    check("ordered from Meesho for 999", "transaction", "expense", 999, "Shopping")
    check("bought medicines from 1mg for 600", "transaction", "expense", 600, "Healthcare")
    check("bought medicines from Apollo Pharmacy for 700", "transaction", "expense", 700, "Healthcare")
    check("paid 2000 for Vedantu course", "transaction", "expense", 2000, "Education")
    check("paid 499 to Cult.fit", "transaction", "expense", 499, "Healthcare")
    check("paid 800 to Urban Company for cleaning", "transaction", "expense", 800, "Housing")


def test_subscriptions_fines_and_bank_charges():
    check("paid Netflix subscription 649", "transaction", "expense", 649, "Subscriptions")
    check("paid 1200 for JioHotstar subscription", "transaction", "expense", 1200, "Subscriptions")
    check("paid 500 as fine for traffic challan", "transaction", "expense", 500, "Fines & Fees")
    check("paid 300 as bank charges to HDFC", "transaction", "expense", 300, "Bank Charges")
    check("paid HDFC bank charges 500", "transaction", "expense", 500, "Bank Charges")
    check("GST on bank charges 200", "transaction", "expense", 200, "Bank Charges")


def test_emi_payments_stay_expenses():
    check("paid HDFC home loan EMI 25000", "transaction", "expense", 25000, "EMI & Loan")
    check("paid 5000 as EMI for car loan", "transaction", "expense", 5000, "EMI & Loan")
    check("paid 5000 to HDFC for home loan EMI", "transaction", "expense", 5000, "EMI & Loan")
    check("transferred 5000 to HDFC for home loan EMI", "transaction", "expense", 5000, "EMI & Loan")
    check("paid 5000 to Bajaj Finserv", "transaction", "expense", 5000, "EMI & Loan")
    check("interest paid 2000 on loan", "transaction", "expense", 2000, "EMI & Loan")


# ------------------------------------------------------- asset / investment
def test_company_stocks_are_investment_assets():
    check("bought Apple stocks for 15000", "asset", None, 15000, None, "Apple stocks")
    check("bought TCS shares for 30000", "asset", None, 30000, None, "TCS shares")
    check("bought Tata Motors shares for 25000", "asset", None, 25000, None, "Tata Motors shares")
    # Lowercase company names must still be named, not just "Shares".
    check("bought reliance shares for 10000", "asset", None, 10000, None, "Reliance shares")
    check("bought Amazon stocks for 5000", "asset", None, 5000, None, "Amazon stocks")


def test_brokers_and_funds_are_investment_assets():
    check("invested 20000 in Zerodha", "asset", None, 20000, None, "Zerodha")
    check("invested 10000 in Groww mutual fund", "asset", None, 10000, None, "Groww mutual fund")
    check("invested 5000 in SBI Bluechip", "asset", None, 5000, None, "SBI Bluechip")
    check("invested 5000 in sbi bluechip", "asset", None, 5000, None, "SBI Bluechip")
    check("invested 10000 in LIC mutual fund", "asset", None, 10000, None, "LIC mutual fund")
    check("added 5000 to Zerodha", "asset", None, 5000, None, "Zerodha")
    check("transferred 5000 to Groww", "asset", None, 5000, None, "Groww")
    check("moved 10000 to Upstox", "asset", None, 10000, None, "Upstox")


def test_crypto_and_gold_etf_are_investment_assets():
    check("bought bitcoin for 50000", "asset", None, 50000, None, "Bitcoin")
    check("bought ripple for 5000", "asset", None, 5000, None, "Ripple")
    check("bought cardano for 3000", "asset", None, 3000, None, "Cardano")
    check("bought gold ETF for 20000", "asset", None, 20000, None, "Gold ETF")
    check("bought nifty ETF for 10000", "asset", None, 10000, None, "Nifty ETF")
    check("bought gold jewellery for 50000", "asset", None, 50000, None, "Jewellery")
    check("bought 2 grams of gold for 15000", "asset", None, 15000, None, "Gold")


def test_government_schemes_are_investment_assets():
    check("invested 50000 in PPF", "asset", None, 50000, None, "PPF")
    check("deposited 50000 in Sukanya Samriddhi", "asset", None, 50000, None, "Sukanya Samriddhi")
    check("invested 25000 in NSC", "asset", None, 25000, None, "NSC")
    check("contributed 10000 to EPF", "asset", None, 10000, None, "EPF")
    check("contributed 10000 to pension", "asset", None, 10000, None, "Pension")


def test_buying_a_phone_is_an_asset():
    check("bought an iPhone for 80000", "asset", None, 80000, None, "Phone")


def test_brokerage_is_an_expense_not_the_investment():
    check("paid Zerodha brokerage 500", "transaction", "expense", 500, "Investments")
    check("paid 500 for stock tips", "transaction", "expense", 500, "Investments")


# --------------------------------------------------------------- liability
def test_loans_are_liabilities():
    check("took a home loan of 20 lakhs from HDFC", "liability", None, 2000000, None, None, "Home loan")
    check("took a gold loan of 50000", "liability", None, 50000, None, None, "Gold loan")
    check("took gold loan of 1 lakh", "liability", None, 100000, None, None, "Gold loan")
    check("borrowed 10000 from Kotak", "liability", None, 10000, None, None, "Loan from Kotak")
    check("took a personal loan of 2 lakhs from SBI", "liability", None, 200000, None, None, "Personal loan")
    check("credit card due 15000", "liability", None, 15000, None, None, "Credit card")
    check("took education loan of 5 lakhs", "liability", None, 500000, None, None, "Education loan")
    check("took car loan for 8 lakhs", "liability", None, 800000, None, None, "Car loan")
    check("took bike loan of 80000", "liability", None, 80000, None, None, "Bike loan")
    check("took loan against property of 10 lakhs", "liability", None, 1000000, None, None,
          "Loan against property")


# ------------------------------------------------------------ disambiguation
def test_same_entity_different_meaning():
    # Apple the fruit is groceries; Apple the company is an investment.
    check("bought an apple for 200", "transaction", "expense", 200, "Groceries")
    check("bought Apple stocks for 20000", "asset", None, 20000, None, "Apple stocks")
    # Amazon the shop is an expense; Amazon the stock is an investment.
    check("ordered from Amazon for 1200", "transaction", "expense", 1200, "Shopping")
    check("bought Amazon stocks for 5000", "asset", None, 5000, None, "Amazon stocks")
    # HDFC the bank: a loan is a liability, an EMI is an expense,
    # moving money there is a transfer, bank charges are an expense.
    check("took a home loan of 20 lakhs from HDFC", "liability", None, 2000000, None, None, "Home loan")
    check("paid HDFC home loan EMI 25000", "transaction", "expense", 25000, "EMI & Loan")
    check("moved 10000 to HDFC", "transfer", "transfer", 10000)
    check("deposited 10000 in HDFC bank", "transfer", "transfer", 10000)
    check("transferred 5000 to my SBI account", "transfer", "transfer", 5000)
    check("paid HDFC bank charges 500", "transaction", "expense", 500, "Bank Charges")
    # Gold the metal is an asset; a gold loan is a liability.
    check("bought gold jewellery for 50000", "asset", None, 50000, None, "Jewellery")
    check("took gold loan of 1 lakh", "liability", None, 100000, None, None, "Gold loan")


def test_pension_word_never_fires_inside_suspension():
    # "suspension" contains "pension" — a car suspension repair is an
    # expense, never pension income.
    check("paid 2000 for car suspension repair", "transaction", "expense", 2000, "Transport")
