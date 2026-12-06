"""ORION v5 — dataset-mined sentences + investments.

Coverage note (measured with /tmp/orion-v5-datasets/coverage.py, which is
NOT shipped — the raw datasets are not part of the app):
  Datasets used (all public, downloaded for mining only):
  * BANKING77 (PolyAI, CC-BY 4.0) — 13,083 banking queries, 77 intents.
    Questions, no amounts: used for PHRASING mining (transfer fees, ATM,
    card charges, refunds, top-ups, exchange rates). The banking
    sentences below are statement forms derived from its intents.
  * panchoaa/Organizer_finance_cat_dataset_1k — 1,068 short expense
    notes with 8 category labels. Scored whole: direction / category /
    amount.
  * razisayyed/expense-extraction-dataset — 1,568 rows with gold
    amounts/categories. Scored the English single-expense subset (200
    rows after dropping Arabic/Arabizi and multi-expense rows).
  Before (v4 parser) -> after (v5 parser), same scoring:
    Organizer 1,068 rows: direction 46.3% -> 47.2%, category 19.9% ->
      44.8% (50.9% with the coarse-label mapping below), amount 95.8% ->
      99.7%.
    Expense-extraction 200 rows: direction 50.4% -> 87.5%, category
      32.5% -> 83.5% (91.0% with the coarse-label mapping), amount
      42.7% -> 89.5%.
  Honest limits (the parser is rule-based, not an ML model):
  * Direction on terse notes ("swiggy 200") is DELIBERATELY left
    unchosen — v3's rule that direction is never silently defaulted.
    The category is guessed for the user to confirm, the direction is
    not. That is why Organizer direction stays near 47%.
  * One entry per sentence: multi-item sentences ("bought medicine 150
    and vitamins 75") and quantity x unit-price ("50 litres @ 90/lit")
    are not summed — the parser asks the user instead of guessing.
  * Buying durable electronics (laptop, tablet, phone) is an ASSET by
    design, so expense-extraction rows about buying them score as
    "misses" even though the behaviour is intended.
  * The Organizer set's 8 labels are coarse: its "Transport" covers
    Uber, bus, fuel and flights, its "Entertainment" covers Netflix
    subscriptions and its "Home" covers hotel stays. The "loose"
    numbers above accept the ORION categories that legitimately mean
    the same thing.

Coverage note, v6 (measured with /tmp/orion-v6-datasets/coverage.py,
same harness before and after — the v5 numbers below are this
harness's v5-parser baseline, not the v5 report's numbers, because
the v5 harness was not kept):
  Two NEW datasets, mined for phrasing and scored whole:
  * Sumeetgpt/indian-transaction-categorization-synthetic — 970 Indian
    bank narrations (UPI / NEFT / IMPS codes + plain sentences), 21
    categories. Scored direction + category (loose mapping). No amount
    column, so no amount score. Bank codes like "IMPS-...-Zepto" carry
    no direction word and stay honestly unchosen; "Dr"/"Cr" markers,
    ATM withdrawals and merchant names are what the parser learned.
  * infinite-dataset-hub/FiscalAnalyzeSet — 100 short descriptions
    with amounts. Sentence = description + amount + USD. Scored
    direction (from the amount's sign) + category (loose) + amount.
    Verb-less noun phrases ("Dinner at Italian restaurant") cannot
    tell direction and stay unchosen by design.
  Before (v5 parser) -> after (v6 parser), same scoring:
    Organizer 1,003 rows: direction 48.8% -> 54.0%, category 53.6% ->
      54.0%, amount 95.1% -> 95.1%.
    Expense-extraction 249 rows: direction 72.7% -> 73.1%, category
      84.7% -> 85.1%, amount 83.9% -> 83.9%.
    Indian narrations 970 rows: direction 39.1% -> 55.3%, category
      60.6% -> 67.7%.
    Fiscal 100 rows: direction 35.0% -> 46.0%, category 40.0% ->
      41.0%, amount 100.0% -> 100.0%.
  No v5 score regressed. BANKING77 (train split, 10,003 queries) was
  re-mined for direct-debit / standing-order / card-loss phrasings.

Coverage note, v7 (measured with /tmp/orion-v7-datasets/coverage.py,
rebuilt after the v6 harness was lost to a VM replacement — same four
datasets, same loose mappings, re-derived; the two differences from
the v6 numbers above are documented in that script: EE is scored on
290 rows (train + validation) instead of 249, and Fiscal on 91 rows
because 9 rows have short/ragged fields):
  v6 parser -> v7 parser (the only parser change is the date fix:
  explicit years are honoured, and ISO dates are stripped whole
  before amount extraction):
    Organizer 1,003 rows: direction 54.0% -> 54.0%, category 53.7% ->
      53.7%, amount 95.0% -> 95.0%.
    Expense-extraction 290 rows: direction 73.8% -> 73.8%, category
      85.2% -> 85.2%, amount 84.5% -> 84.5%.
    Indian narrations 970 rows: direction 55.5% -> 55.5%, category
      63.7% -> 63.7%.
    Fiscal 91 rows: direction 46.2% -> 46.2%, category 46.2% ->
      46.2%, amount 100.0% -> 100.0%.
  No score moved at all — the date fix touches no dataset sentence.

Coverage note, v9 (measured with /tmp/orion-v9-datasets/coverage.py,
same harness before and after; the v8 numbers below are this harness's
v8-parser baseline, re-run from the shipped v8 zip — the old harness
had two small flaws the v9 one fixes: FinTrack sentences kept the
dataset's underscores ("loan_repayment"), and asset/liability rows
were scored against expense categories they do not have):
  Two NEW datasets, mined for phrasing and scored whole:
  * infinite-dataset-hub/FinTrackClassify — 80 transaction rows
    (type + amount + category, no description). Sentence built as
    "<type> <amount> <category>" in terse-note form. Gave the giving
    family its only real dataset row ("donation 50 charity") plus the
    deposit / transfer / bonus / gift / rebate gaps below.
  * CLINC150 (clinc/oos-eval, data_full.json) — 23,700 crowdsourced
    assistant queries, 150 intents. Questions, no amounts: PHRASING
    MINING ONLY for the banking intents (transfer, pay_bill,
    bill_due, bill_balance, min_payment, direct_deposit, ...).
    Statement forms derived from its intents live in the tests.
  Before (v8 parser) -> after (v9 parser), same scoring:
    Organizer 1,068 rows: direction 54.4% -> 54.5%, category 56.5% ->
      56.9%, amount 95.1% -> 95.1%.
    Expense-extraction 275 rows: direction 74.5% -> 74.5%, category
      89.5% -> 89.5%, amount 84.4% -> 84.4%.
    Indian narrations 970 rows: direction 55.3% -> 56.7%, category
      60.5% -> 61.8%.
    Fiscal 100 rows: direction 46.0% -> 64.0%, category 63.2% ->
      73.2%, amount 100.0% -> 100.0%.
    FinTrack 80 rows: direction 67.5% -> 83.8%, category 77.9% ->
      93.2%, amount 100.0% -> 100.0%.
  No v8 score regressed. The parser is still rule-based — no ML model
  was trained; the datasets were mined for real phrasings and the
  parser was scored against them (see the parser module docstring).
  Two fixes the mining forced that are worth remembering:
  * "penalty charge" from a bank (late payment fee, SMS alert
    charges) is a Bank Charge, not a fine — the Indian set's gold
    labels say so, and the first v9 build got it wrong.
  * "payroll deposit" is Salary — the new word-boundary "deposit"
    income signal made those rows income, but the category fell to
    Other Income until "payroll" became a Salary keyword.

Coverage note, v14 (measured with ~/workspace/orion-work/score_parser.py
— the harness rebuilt DURABLY under orion-work after the /tmp ones were
lost twice; the v13 baseline parser is saved at
~/workspace/orion-work/parser_v13.py and scored through the same
harness, same rows, same loose mappings):
  The v13 numbers below are this rebuilt harness's v13-parser baseline,
  not the v9 report's numbers — the EE subset is 234 rows (ASCII,
  single-expense, amount present) instead of 275, and the loose
  mappings were re-derived. They land close to the v9 reference
  (FinTrack direction 83.8% and Indian direction 56.7% reproduce
  exactly; Fiscal direction 60.0% vs 64.0% and Organizer category
  53.7% vs 56.9% are the re-derivation deltas). The Fiscal CSV has two
  layouts — 91 column-shifted rows and 9 normal rows — detected per
  row; direction gold is the dataset's label (the amount's sign
  disagrees with the label on 10 sloppy rows and scores far worse).
  Before (v13 parser) -> after (v14 parser), same harness:
    Organizer 1,068 rows: direction 54.2% -> 58.4%, category 53.7% ->
      53.7%, amount 95.0% -> 95.0%.
    Expense-extraction 234 rows: direction 76.1% -> 76.5%, category
      85.9% -> 85.9%, amount 84.2% -> 84.2%.
    Indian narrations 970 rows: direction 56.7% -> 57.4%, category
      62.6% -> 62.8%.
    Fiscal 100 rows: direction 60.0% -> 64.0%, category 71.0% ->
      71.0%, amount 100.0% -> 100.0%.
    FinTrack 80 rows: direction 83.8% -> 83.8%, category 92.5% ->
      92.5%, amount 100.0% -> 100.0%.
  No score regressed. The direction gains come from the v14
  robustness rules: noun-first fragments ("groceries 500") now resolve
  instead of asking, which is what moved Organizer and Fiscal. The
  remaining misses are the honest ones by design: bank-code narrations
  with no direction word (UPI/NEFT/IMPS), terse merchant notes
  ("swiggy 200"), and buying durable electronics (an asset by design,
  so EE rows about buying them still score as misses).
  The parser is still rule-based — no ML model was trained; the
  datasets were mined for real phrasings (typos, abbreviations,
  Hinglish words, fragments) and the parser was scored against them.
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


# ------------------------------------------------------------------ v5: investments
def test_buying_stocks_is_an_asset_not_an_expense():
    """The screenshot sentence: v4 filed it as Expense / Investments.
    Buying stocks is buying an asset."""
    r = check("I bought Apple stocks for 35000",
              None, "35000", None, "medium", True,
              record_kind="asset", asset_kind="investment",
              asset_name="Apple stocks")
    assert r.type is None
    check("bought 10 shares of Tata Motors for 15000",
          None, "15000", None, "medium", True,
          record_kind="asset", asset_kind="investment",
          asset_name="Tata Motors shares")
    check("bought shares of TCS for 8000",
          None, "8000", None, "medium", True,
          record_kind="asset", asset_kind="investment",
          asset_name="TCS shares")


def test_crypto_mutual_funds_etf_bonds_are_assets():
    check("bought bitcoin worth 50000",
          None, "50000", None, "medium", True,
          record_kind="asset", asset_kind="investment", asset_name="Bitcoin")
    check("bought 0.5 ethereum for 90000",
          None, "90000", None, "medium", True,
          record_kind="asset", asset_kind="investment", asset_name="Ethereum")
    check("invested ₹20000 in SBI mutual fund",
          None, "20000", None, "high", False,
          record_kind="asset", asset_kind="investment",
          asset_name="SBI mutual fund")
    check("bought Nifty 50 ETF for 12000",
          None, "12000", None, "medium", True,
          record_kind="asset", asset_kind="investment", asset_name="ETF")
    check("bought government bonds for 25000",
          None, "25000", None, "medium", True,
          record_kind="asset", asset_kind="investment", asset_name="Bonds")


def test_fd_rd_ppf_nps_are_assets():
    check("opened a fixed deposit of ₹100000",
          None, "100000", None, "high", False,
          record_kind="asset", asset_kind="investment",
          asset_name="Fixed deposit")
    check("started an RD of ₹5000 per month",
          None, "5000", None, "high", False,
          record_kind="asset", asset_kind="investment",
          asset_name="Recurring deposit")
    check("deposited ₹150000 in PPF",
          None, "150000", None, "high", False,
          record_kind="asset", asset_kind="investment", asset_name="PPF")
    check("contributed ₹50000 to NPS",
          None, "50000", None, "high", False,
          record_kind="asset", asset_kind="investment", asset_name="NPS")
    check("bought sovereign gold bond for 60000",
          None, "60000", None, "medium", True,
          record_kind="asset", asset_kind="investment",
          asset_name="Sovereign gold bond")


def test_sip_is_an_asset_not_an_expense():
    check("paid ₹5000 SIP",
          None, "5000", None, "high", False,
          record_kind="asset", asset_kind="investment", asset_name="SIP")
    check("paid ₹10000 SIP for SBI Bluechip",
          None, "10000", None, "high", False,
          record_kind="asset", asset_kind="investment",
          asset_name="SBI Bluechip SIP")


def test_selling_investments_is_income():
    check("sold Apple stocks for 42000", "income", "42000", "Investment Income")
    check("sold my bitcoin for 80000", "income", "80000", "Investment Income")
    check("sold 10 shares of TCS for 25000", "income", "25000", "Investment Income")
    check("sold mutual fund units for 60000", "income", "60000", "Investment Income")


def test_dividends_and_interest_are_income():
    check("got ₹800 dividend", "income", "800", "Dividend")
    check("received ₹2500 as dividend from TCS", "income", "2500", "Dividend")
    check("FD interest ₹2500 credited", "income", "2500", "Interest")
    check("got ₹1200 interest on savings account", "income", "1200", "Interest")


def test_investment_costs_stay_expenses():
    """Paying for advice, tips or charges around an investment is an
    expense — only buying the investment itself is an asset."""
    check("paid ₹500 for stock tips", "expense", "500", "Investments")
    check("paid ₹200 brokerage charges", "expense", "200", "Investments")


# ------------------------------------------------------- v5: banking (banking77)
def test_banking77_phrasings():
    """Statement forms of BANKING77 intents (transfer fees, ATM, card
    charges, refunds, top-ups, exchange rates, direct debits)."""
    check("I was charged ₹250 as transfer fee", "expense", "250", "Bank Charges")
    check("paid ₹350 as card payment fee", "expense", "350", "Bank Charges")
    check("₹500 deducted as minimum balance penalty", "expense", "500", "Bank Charges")
    check("paid ₹300 as exchange charge", "expense", "300", "Bank Charges")
    check("my ₹1200 refund still hasn't come", "income", "1200", "Refund")
    check("withdrew ₹5000 from the ATM",
          "transfer", "5000", None, "high", False, record_kind="transfer")
    check("topped up my wallet with ₹1000",
          "transfer", "1000", None, "high", False, record_kind="transfer")
    check("sent ₹2000 to savings via UPI",
          "transfer", "2000", None, "high", False, record_kind="transfer")
    check("received ₹1000 via UPI from Ravi", "income", "1000", "Other Income",
          payee="Ravi")
    # "took a taxi ... paid by credit card" is a taxi ride, not a loan.
    check("I took a taxi to the airport and paid 75 shekels using my credit card",
          "expense", "75", "Travel")
    check("took ₹5000 from Dad",
          None, "5000", None, "high", False,
          record_kind="liability", liability_kind="loan",
          liability_name="Loan from Dad", payee="Dad")


# ------------------------------------------- v5: terse notes (Organizer 1k)
def test_organizer_terse_notes():
    """Real short notes from the Organizer finance dataset. Direction is
    deliberately left unchosen (v3 rule) — the category is guessed for
    the user to confirm, and the amount must be right."""
    r = check("swiggy 200", None, "200", "Food & Dining")
    assert r.type is None
    check("shopped @ mall for 3k", None, "3000", "Shopping")
    check("dentist appt 800", None, "800", "Healthcare")
    check("fuel fillup.. 1000 bucks", None, "1000", "Fuel")
    check("groceriez @ store 550", None, "550", "Groceries")
    check("amazon delivery.. total 2899", None, "2899", "Shopping")
    check("gym membership renewal 3999", None, "3999", "Healthcare")
    check("cab fare 2 am.. 350", None, "350", "Travel")
    check("booked ola 4 times.. total 720", None, "720", "Travel")
    check("UBER-45.. ride to station", None, "45", "Travel")
    check("petrol pump visit.. 1100", None, "1100", "Fuel")
    check("buyin grocery online 999", None, "999", "Groceries")
    check("doctrs fee 4 checkup 1000", "expense", "1000", "Healthcare")
    check("buyin phone case 299", None, "299", "Shopping")
    check("movie streaming subscription 799", None, "799", "Entertainment")
    check("paid driver 4 ride 2 airport 1500", "expense", "1500", "Transport")
    check("paid 4 hair cut 300", "expense", "300", "Healthcare")
    check("bougth home decor itemz 4 1200", None, "1200", "Housing")
    check("rent 4 room 4 2 monthz 18000", None, "18000", "Rent")
    check("bought ps5 @500", "expense", "500", "Entertainment")
    check("mcdonalds run - $10", None, "10", "Food & Dining")
    check("dentist visit 200$, ouch!", None, "200", "Healthcare")


def test_got_is_not_always_income():
    """Dataset find: "got medicine from the pharmacy" is a purchase."""
    r = check("got medcin from pharmacy.. 150", None, "150", "Healthcare")
    assert r.type is None
    check("got ₹5000 from Ravi", "income", "5000", "Other Income", payee="Ravi")
    check("got a lakh as bonus", "income", "100000", "Bonus")


# --------------------------------------- v5: sentences (expense-extraction)
def test_expense_extraction_sentences():
    """Real sentences from the expense-extraction dataset (English,
    single-expense rows)."""
    check("Could you please add an expense for 45 euros paid by credit card "
          "at 8:30 PM categorized under entertainment?",
          "expense", "45", "Entertainment")
    check("Hey, I paid the electricity bill to IEC yesterday at 15:30, "
          "and it was 320 ILS.", "expense", "320", "Utilities",
          date_=date(2026, 12, 3))
    check("Just paid $12.99 to Netflix using my credit card for the monthly "
          "subscription.", "expense", "12.99", "Subscriptions")
    check("Bought lunch at Aroma for 45 ILS paid with my credit card",
          "expense", "45", "Food & Dining")
    check("Hey, I bought some new headphones from TechWorld and a laptop "
          "charger from ElectroShop 3 days ago. Paid both with my credit "
          "card. Total was about 1200 ILS. Can you help me track these "
          "electronics expenses?",
          "expense", "1200", "Shopping", date_=date(2026, 12, 1))
    check("I spent 25 JOD on groceries yesterday at 3:45 PM.",
          "expense", "25", "Groceries", date_=date(2026, 12, 3))
    check("Paid 59.90 shekels to Spotify subscrption yesterday using my "
          "credit card, dont forget to update budget.",
          "expense", "59.90", "Subscriptions", date_=date(2026, 12, 3))
    check("Hey, I just paid 120 ILS to Egged Bus at 3:45 pm for my trip.",
          "expense", "120", "Transport")
    check("I bought some medicine from Seif Pharmacy and paid 150 EGP "
          "using my credit card.", "expense", "150", "Healthcare")
    check("Hi, can you please help me track an expense of 120 ILS I paid "
          "at SuperPharm around 14:30 using my credit card?",
          "expense", "120", "Healthcare")
    check("Hey, I grabbed some allergy meds from Walgreens yesterday and "
          "it cost me $25.49.", "expense", "25.49", "Healthcare",
          date_=date(2026, 12, 3))
    check("Paid 450 ILS by credit card for a new headset.",
          "expense", "450", "Shopping")
    check("Hey, I just checked my bank and saw a charge of 450 shekels "
          "for clothes, can you help me track that down?",
          "expense", "450", "Shopping")
    check("Hi, can you help me find the details of my last shopping "
          "expense at Zara? I made the purchase on 15/03/2024 and the "
          "amount was 450 ILS. Thanks!", "expense", "450", "Shopping")


def test_each_multiplier_and_dates():
    """Per-item prices ("50 each") and date forms mined from the data."""
    check("Just bought two movie tickets for 50 ILS each at 7:30 PM",
          "expense", "100", "Entertainment")
    check("bought 3 books at ₹200 each", "expense", "600", "Education")
    check("bought 10 shares for ₹500 each",
          None, "5000", None, "high", False,
          record_kind="asset", asset_kind="investment", asset_name="Shares")
    check("bought a tablet on 2024-05-10 for ₹12000",
          None, "12000", None, "high", False,
          record_kind="asset", asset_kind="other", asset_name="Tablet",
          date_=date(2024, 5, 10))
    check("paid ₹500 on April 12th for the course",
          "expense", "500", "Education", date_=date(2026, 4, 12))
    check("bought iphone 15 for 80000",
          None, "80000", None, "medium", True,
          record_kind="asset", asset_kind="other", asset_name="Phone")


# ------------------------------------------------------------------ v6: invest
def test_investing_is_an_asset_not_an_expense():
    """The v6 screenshot sentence: v5 filed it as Expense / Investments
    with HIGH confidence. Investing is buying an asset."""
    r = check("i invested 1 lakh at infosys",
              None, "100000", None, "high", False,
              record_kind="asset", asset_kind="investment",
              asset_name="Infosys", payee="Infosys")
    assert r.type is None
    check("invested ₹20000 in Tata Motors",
          None, "20000", None, "high", False,
          record_kind="asset", asset_kind="investment",
          asset_name="Tata Motors", payee="Tata Motors")
    check("invested in SBI Bluechip for 5 years",
          None, None, None, "low", True,
          record_kind="asset", asset_kind="investment",
          asset_name="SBI Bluechip")
    check("invested 2 lakhs in gold bonds",
          None, "200000", None, "high", False,
          record_kind="asset", asset_kind="investment",
          asset_name="Gold bonds")
    check("invested 1 lakh",
          None, "100000", None, "high", False,
          record_kind="asset", asset_kind="investment",
          asset_name="Investment")
    check("put ₹50,000 into mutual funds",
          None, "50000", None, "high", False,
          record_kind="asset", asset_kind="investment",
          asset_name="Mutual fund")
    check("parked 2 lakhs in FD",
          None, "200000", None, "high", False,
          record_kind="asset", asset_kind="investment",
          asset_name="Fixed deposit")
    check("bought shares of Infosys for 25000",
          None, "25000", None, "medium", True,
          record_kind="asset", asset_kind="investment",
          asset_name="Infosys shares")
    # Paying for advice about investing is an expense, not the investment.
    check("paid ₹500 for investment advice", "expense", "500", "Investments")


def test_redeem_mature_withdraw_investments_are_income():
    check("redeemed my mutual fund for ₹80,000", "income", "80000", "Investment Income")
    check("FD matured, got ₹1,10,000", "income", "110000", "Investment Income")
    check("withdrew ₹20,000 from FD", "income", "20000", "Investment Income")
    check("withdrew ₹15000 from my mutual fund", "income", "15000", "Investment Income")
    # Withdrawing from an ATM is still a transfer, not income.
    check("withdrew ₹5000 from the ATM",
          "transfer", "5000", None, "high", False, record_kind="transfer")


def test_context_pairs_same_word_different_meaning():
    """The same word means different things in different contexts — the
    sentence around it decides, never the word alone."""
    # "apple" the fruit is groceries; "Apple stocks" is an investment.
    check("bought apple for 200", "expense", "200", "Groceries", "medium", True)
    check("bought Apple stocks for 5000",
          None, "5000", None, "medium", True,
          record_kind="asset", asset_kind="investment", asset_name="Apple stocks")
    # Bank charges are an expense; depositing in the bank is a transfer.
    check("bank charges of ₹150", "expense", "150", "Bank Charges")
    check("deposited ₹5000 in bank",
          "transfer", "5000", None, "high", False, record_kind="transfer")
    check("deposited ₹150000 in PPF",
          None, "150000", None, "high", False,
          record_kind="asset", asset_kind="investment", asset_name="PPF")
    # Interest PAID is an expense; interest RECEIVED is income.
    check("paid ₹2000 interest on loan", "expense", "2000", "EMI & Loan")
    check("interest received ₹1200", "income", "1200", "Interest")
    check("paid ₹1200 interest on credit card", "expense", "1200", "EMI & Loan")
    # Gold jewellery is an asset; a gold loan is a liability.
    check("bought gold jewellery for 50000",
          None, "50000", None, "medium", True,
          record_kind="asset", asset_kind="investment", asset_name="Jewellery")
    check("took a gold loan of 5 lakhs",
          None, "500000", None, "high", False,
          record_kind="liability", liability_kind="loan", liability_name="Gold loan")
    # Repaying a loan is an expense, never a new liability.
    check("loan repayment this month via Tata Capital", "expense", None, "EMI & Loan")
    check("PERSONAL LOAN EMI Axis Bank", "expense", None, "EMI & Loan")


def test_indian_narration_contexts():
    """Bank-statement narrations (UPI / NEFT / IMPS) from the Indian
    transactions dataset: Dr is a debit, Cr is a credit, ATM withdrawals
    are transfers, merchant names still give the category."""
    check("NEFT Dr-HDFC0000342-ANJALI PILLAI-Subway", "expense", None, "Food & Dining")
    check("UPI Cr-XYZ Tech salary", "income", None, "Salary")
    check("cash withdrawn from HDFC ATM",
          "transfer", None, None, "low", True, record_kind="transfer")
    check("SBI ATM Withdrawal BANGALORE IN",
          "transfer", None, None, "low", True, record_kind="transfer")
    check("rent transfer to landlord via NEFT", "expense", None, "Rent")
    check("IMPS-2507895169-Zepto", None, None, "Groceries")
    check("grocery order from JioMart", None, None, "Groceries")
    check("UPI/School Fee Payment", "expense", None, "Education")
    check("NPS contribution of ₹50000",
          None, "50000", None, "high", False,
          record_kind="asset", asset_kind="investment", asset_name="NPS")
    check("IMPS-8562293921-NPS Contribution",
          None, None, None, "medium", True,
          record_kind="asset", asset_kind="investment", asset_name="NPS")
    check("ACH/TP ACH College Tuition NEFT", None, None, "Education")
    check("annual premium for HDFC Life Insurance", None, None, "Insurance")


def test_fiscal_description_contexts():
    """Short descriptions from the FiscalAnalyzeSet: verb-less phrases
    still get the category right, and freelance / lottery / fee-received
    phrasings now read their direction."""
    check("Freelance project", "income", None, "Freelance")
    check("Freelance website design", "income", None, "Freelance")
    check("Lottery win of ₹10000", "income", "10000", "Other Income")
    check("Consulting fee received ₹5000", "income", "5000", "Freelance")
    check("Book royalties of ₹1200", "income", "1200", "Other Income")

# ------------------------------------------------------------------ v9: giving
def test_v9_donations():
    """The screenshot bug: "donated 60000 to charity" was direction
    UNKNOWN, LOW confidence, no category. Donating is money OUT."""
    check("donated 60000 to charity", "expense", "60000", "Donations", "medium", True)
    check("donated 1000 to the temple", "expense", "1000", "Donations", "medium", True)
    check("donated ₹500 to an NGO", "expense", "500", "Donations", "high", False)
    check("gave 5000 to charity", "expense", "5000", "Donations", "medium", True)
    check("paid 5000 as tithe at church", "expense", "5000", "Donations", "medium", True)
    check("gave 1000 to the beggar", "expense", "1000", "Donations", "medium", True)
    # A donation with no money in it is not a money entry at all:
    # "donated blood" must never become a ₹0 expense.
    for text in ("donated blood", "donated clothes"):
        r = parse_text(text, DB, WS, TODAY)
        assert r.type is None and r.amount is None and r.category_name is None, text
        assert r.confidence == "low" and r.needs_confirmation, text
    # ...but with an amount it is money out, even for things.
    check("donated ₹500 worth of clothes", "expense", "500", "Donations", "high", False)
    check("received a donation of ₹5000", "income", "5000", "Gift", "high", False)


def test_v9_gifts_and_tips():
    """Same word, opposite directions: giving a gift is money out,
    receiving one is money in. A tip goes to a person, not to advice."""
    check("gifted 2000 to my sister", "expense", "2000", "Gifts", "medium", True)
    check("gifted 5000 to mom on her birthday", "expense", "5000", "Gifts",
          "medium", True, payee="Mom")
    check("bought a gift for mom", "expense", None, "Gifts", "low", True)
    check("received a gift of 2000 from dad", "income", "2000", "Gift",
          "medium", True, payee="Dad")
    check("tipped the waiter 500", "expense", "500", "Food & Dining", "medium", True)
    check("tipped the delivery guy 100", "expense", "100", "Food & Dining", "medium", True)
    check("tip the driver 50", "expense", "50", "Food & Dining", "medium", True)
    # "stock tips" is advice, not a tip to a person — must not hijack it.
    check("paid ₹500 for stock tips", "expense", "500", "Investments", "high", False)


def test_v9_lending_is_an_asset():
    """Lending money out is an ASSET (a receivable) — the mirror of
    borrowing, which is a liability. "lent ₹3000 to Ravi" is money Ravi
    owes you, not an expense."""
    check("lent 3000 to Ravi", None, "3000", None, "medium", True,
          payee="Ravi", record_kind="asset", asset_kind="loan", asset_name="Loan to Ravi")
    check("lent 5000 to my brother", None, "5000", None, "medium", True,
          payee="Brother", record_kind="asset", asset_kind="loan", asset_name="Loan to Brother")
    check("lent ₹10000 to Anjali", None, "10000", None, "high", False,
          payee="Anjali", record_kind="asset", asset_kind="loan", asset_name="Loan to Anjali")
    check("I lent Ravi 3000", None, "3000", None, "medium", True,
          payee="Ravi", record_kind="asset", asset_kind="loan", asset_name="Loan to Ravi")
    # Someone lending TO you is the mirror image: a liability.
    check("Ravi lent me 3000", None, "3000", None, "medium", True,
          payee="Ravi", record_kind="liability", liability_kind="loan",
          liability_name="Loan from Ravi")
    check("Mom lent me 5000", None, "5000", None, "medium", True,
          payee="Mom", record_kind="liability", liability_kind="loan",
          liability_name="Loan from Mom")
    # Money coming back is income (a repayment received).
    check("Ravi returned 3000 to me", "income", "3000", "Refund", "medium", True)
    check("got back the money I lent to Ravi", "income", None, "Other Income",
          "low", True, payee="Ravi")
    check("I paid Ravi back 3000", "expense", "3000", "EMI & Loan", "medium", True)
    check("I returned 3000 to Ravi", "expense", "3000", None, "medium", True, payee="Ravi")


def test_v9_fines():
    """Fines, penalties and challans are expenses in their own
    category — except a bank's own penalty, which is a bank charge."""
    check("paid 500 as fine", "expense", "500", "Fines & Fees", "medium", True)
    check("paid 2000 as challan", "expense", "2000", "Fines & Fees", "medium", True)
    check("paid ₹500 traffic fine", "expense", "500", "Fines & Fees", "high", False)
    check("paid ₹500 penalty", "expense", "500", "Fines & Fees", "high", False)
    check("got a fine of 500", "expense", "500", "Fines & Fees", "medium", True)
    # A bank's own penalty is a bank charge, not a fine.
    check("₹500 deducted as minimum balance penalty", "expense", "500",
          "Bank Charges", "high", False)
    check("penalty charge: Late Payment Fee", "expense", None, "Bank Charges", "low", True)
    check("penalty charge: SMS Alert Charges", "expense", None, "Bank Charges", "low", True)


def test_v9_dataset_gap_hunt():
    """Groups the FinTrack / Fiscal / CLINC mining found: "deposit"
    and "dividend" only count with the right context, "sale of" /
    "investment returns" / "interest from" / "money from" / "job pay"
    are income, transfers can name their destination without "to",
    and terse category words (dining, gas, clothing, bookstore, debt,
    mortgage, minimum payment, rebate) now land in the right place."""
    check("deposit 1500 bonus", "income", "1500", "Bonus", "medium", True)
    check("deposit 1000 gift", "income", "1000", "Gift", "medium", True)
    check("deposit 2500 birthday", "income", "2500", "Gift", "medium", True)
    check("Dividend payment 100 USD", "income", "100", "Dividend", "high", False)
    check("Sale of old laptop 300 USD", "income", "300", "Other Income", "medium", True)
    check("Investment returns 1500 USD", "income", "1500", "Investment Income", "high", False)
    check("Bonus from work 500 USD", "income", "500", "Bonus", "high", False)
    check("Interest from savings account 100 USD", "income", "100", "Interest", "high", False)
    check("Lottery winnings deposit 500 USD", "income", "500", "Other Income", "medium", True)
    check("transfer 1000 savings", "transfer", "1000", None, "medium", True,
          record_kind="transfer")
    check("transfer 12000 savings", "transfer", "12000", None, "medium", True,
          record_kind="transfer")
    check("deposit 1200 savings", "transfer", "1200", None, "medium", True,
          record_kind="transfer")
    check("withdrawal 100 dining", "expense", "100", "Food & Dining", "medium", True)
    check("withdrawal 20 gas", "expense", "20", "Fuel", "medium", True)
    check("withdrawal 450 clothing", "expense", "450", "Shopping", "medium", True)
    check("withdrawal 60 bookstore", "expense", "60", "Education", "medium", True)
    check("transfer 1000 to mortgage", "expense", "1000", "EMI & Loan", "medium", True)
    # The dataset writes it with an underscore; the parser still reads it.
    check("loan_repayment 500 debt", "expense", "500", "EMI & Loan", "medium", True)
    check("rebate 150 benefit", "income", "150", "Refund", "medium", True)
    # CLINC-derived statement forms (min_payment / direct_deposit).
    check("paid minimum payment of ₹2000 on my credit card", "expense", "2000",
          "EMI & Loan", "high", False)
    check("salary credited via direct deposit", "income", None, "Salary", "low", True)
    check("Birthday gift for friend 100 USD", "expense", "100", "Gifts", "high", False)
    check("Birthday money from parents 500 USD", "income", "500", "Gift", "high", False)
    # Regression guards from the same mining: a security deposit is
    # money OUT, and "Investment returns" is income — not a new
    # investment purchase (the bare noun "investment" is not buying).
    check("paid security deposit 10000 for flat", "expense", "10000", "Housing",
          "medium", True)
    r = parse_text("my investment in Tata Motors grew", DB, WS, TODAY)
    assert r.type is None and r.record_kind == "transaction", r
