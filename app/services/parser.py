"""ORION dialog-box parser (the centrepiece feature).

Pure rule-based, local, no network and no AI service: the user types plain
words and the parser detects the amount, the record kind (income/expense
transaction, asset, liability or transfer), the category, the person it
belongs to and the date, then files the entry in the right place.

Golden rules:
1. Money is never guessed. When the text is ambiguous the parser returns
   ``needs_confirmation=True`` with its best guess and plain-language
   questions, and the frontend shows the guess for the user to correct
   before anything is saved. A direction the parser cannot tell is never
   silently defaulted to expense — the form makes the user choose.
2. Confidence is honest. HIGH confidence needs an explicit amount (a
   currency mark or an Indian unit such as lakh/crore), an unambiguous
   direction verb, and a category matched on a real noun or phrase — never
   on a bare generic verb such as "bought" or "paid" alone.
3. Amounts follow Indian usage: lakh = 100,000, crore = 10,000,000,
   k/thousand = 1,000 — including plurals ("2 lakhs"), word numbers
   ("two lakhs") and Indian comma grouping ("₹2,00,000").
4. Buying a durable thing is an asset, not an expense ("bought a car" is a
   Vehicle asset, "bought a flat" is Property); taking on debt is a
   liability ("took a loan", "borrowed from Dad"); paying an EMI is an
   expense. Buying vs maintaining is distinguished: "bought a car" is an
   asset, "paid for car service" is an expense.
5. Buying an investment is buying an ASSET, not an expense: stocks,
   shares, crypto, mutual funds, SIPs, ETFs, bonds, FDs, RDs, PPF/NPS.
   Selling one is income; dividends and interest received are income.
6. The keyword lists were mined from real public datasets, not just
   hand-written: BANKING77 (13,083 banking queries, 77 intents),
   the Organizer finance notes set (1,068 short expense notes), an
   expense-extraction set (1,568 sentences with gold amounts/categories),
   an Indian bank-narration set (970 UPI/NEFT/IMPS narrations, 21
   categories), a 100-row fiscal description set, FinTrackClassify
   (80 transactions) and CLINC150 banking intents (23,700 queries).
   Context decides the meaning: "bought apple" is groceries but "bought
   Apple stocks" is an investment asset; "interest paid" is an expense
   but "interest received" is income; "gold jewellery" is an asset but
   "gold loan" is a liability; "bank charges" is an expense but
   "deposited in bank" is a transfer. See tests/test_dataset_sentences.py
   for the coverage note.
7. Real-world entities are first-class: Indian and global companies and
   their stocks, banks (HDFC, SBI, ICICI, Kotak, Axis, ...), brokers
   (Zerodha, Groww, Upstox, ...), mutual funds and AMCs, crypto,
   government schemes (PPF, NPS, EPF, Sukanya, NSC), insurers (LIC,
   HDFC Life, ...), merchants (Amazon, Swiggy, Meesho, ...), telecom
   (Jio, Airtel, Vi, BSNL), airlines and travel sites, and tax
   (income tax, GST, TDS). The same entity changes meaning with the
   verb and the context: "bought TCS shares" is an investment, "salary
   from TCS" is income; "HDFC home loan" is a liability, "HDFC EMI"
   is an expense, "moved ₹10,000 to HDFC" is a transfer; "Amazon
   stocks" is an investment, "ordered from Amazon" is an expense.
   See tests/test_parser_entities.py for the must-pass sentences.
8. Giving money away is an expense (donations, gifts, tips, fines);
   lending money out is an ASSET (a receivable — "lent ₹3000 to Ravi"
   is money Ravi owes you), while someone lending TO you is a liability.
   A donation with no money in it ("donated blood") is not a money
   entry at all — the parser leaves it unchosen and asks.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.orm import Session

from app.models import Category

# ---------------------------------------------------------------------------
# Keyword maps: (phrase, weight). Multi-word phrases score 3, specific nouns
# score 2, weaker hints score 1. Generic verbs such as "bought" or "paid"
# are direction signals only — they are deliberately NOT category keywords,
# because "I bought a home" is Housing, not Shopping.
# ---------------------------------------------------------------------------

INCOME_KEYWORDS: dict[str, list[tuple[str, int]]] = {
    "Salary": [("salary", 3), ("paycheck", 3), ("pay day", 3), ("wages", 2),
               ("payroll", 3), ("monthly salary", 3),
               ("stipend", 3), ("monthly pay", 3), ("salary credited", 3), ("pay", 1),
               ("bonus", 2), ("sal", 2)],
    # "sal" is chat shorthand for salary ("got 50k sal") — the stem
    # matcher needs a word boundary, so "sales" and "salon" never match.
    # A bonus is its own kind of income ("received 10000 bonus") — it
    # out-scores Salary's "bonus" hint (2) so bonus money is filed as
    # Bonus, not as Salary.
    "Bonus": [("bonus", 3)],
    "Business": [("business", 2), ("shop", 2), ("store sale", 3), ("sales", 2),
                 ("client payment", 3), ("invoice", 3), ("revenue", 2),
                 ("business income", 3), ("from business", 3), ("shop income", 3),
                 ("client", 2)],
    "Gift": [("gift", 2), ("gave me", 3), ("dad gave", 3), ("mom gave", 3),
             ("father gave", 3), ("mother gave", 3), ("birthday gift", 3),
             ("pocket money", 3), ("gave", 1), ("donation", 2), ("birthday", 2)],
    "Freelance": [("freelance", 3), ("freelancing", 3), ("consulting", 3), ("consultancy", 3), ("gig", 2),
                  ("project payment", 3), ("contract work", 3), ("freelance work", 3),
                  ("tuition", 2), ("tutoring", 3), ("upwork", 3), ("fiverr", 3)],
    "Interest": [("interest", 2), ("fd interest", 3), ("bank interest", 3),
                 ("savings interest", 3), ("interest received", 3),
                 ("interest credited", 3), ("interest from", 3)],
    "Dividend": [("dividend", 3)],
    "Rental Income": [("rent received", 3), ("received rent", 3), ("tenant", 2),
                      ("house rent received", 3), ("rental income", 3),
                      ("rent from", 2), ("house rent income", 3)],
    # Pension is its own kind of income ("got pension of 30000") — not
    # salary, and not an investment: the money is paid TO you. Paying
    # INTO a pension ("contributed to pension") is an investment asset
    # instead, handled by the asset check before direction is decided.
    "Pension": [("pension", 3), ("monthly pension", 3), ("retirement pension", 3),
                ("epf pension", 3)],
    "Refund": [("refund", 3), ("cashback", 3), ("money back", 3), ("returned", 2),
               ("rebate", 3)],
    "Investment Income": [("sold shares", 3), ("stock profit", 3), ("profit from", 2),
                          ("capital gain", 3), ("sold gold", 3), ("sold stocks", 3),
                          ("sold crypto", 3), ("sold bitcoin", 3),
                          ("sold mutual fund", 3), ("sold etf", 3),
                          ("sold bonds", 3), ("shares", 2), ("stocks", 2),
                          ("stock", 2), ("share", 2),
                          ("crypto", 2), ("bitcoin", 2), ("mutual fund", 2),
                          ("redeemed", 3), ("redemption", 3), ("matured", 3),
                          ("maturity", 3), ("fd", 2), ("fixed deposit", 2),
                          ("redeemed mutual fund", 3), ("fd matured", 3),
                          ("investment returns", 3),
                          # Money coming back out of a broker or a
                          # scheme ("withdrew ₹5000 from Zerodha",
                          # "EPF withdrawal") is investment income.
                          ("zerodha", 2), ("groww", 2), ("upstox", 2),
                          ("angel one", 2), ("paytm money", 2),
                          ("epf", 2), ("nsc", 2), ("sukanya", 2)],
}

EXPENSE_KEYWORDS: dict[str, list[tuple[str, int]]] = {
    "Housing": [("home", 2), ("house", 2), ("property", 2), ("flat", 2),
                ("plot", 2), ("land", 2), ("villa", 3), ("bungalow", 3),
                ("apartment", 2), ("apartment worth", 3),
                ("bought an apartment", 3), ("bought a apartment", 3),
                ("real estate", 3), ("house purchase", 3), ("bought a home", 3),
                ("bought a house", 3), ("new home", 3), ("new house", 3),
                ("home worth", 3), ("house worth", 3), ("buying a home", 3),
                ("buying a house", 3), ("down payment", 3),
                ("apartment maintenance", 3), ("flat maintenance", 3),
                ("plumber", 3), ("electrician", 3), ("decor", 2),
                ("water purifier", 3), ("urban company", 3)],
    "Rent": [("rent", 2), ("rental", 2), ("house rent", 3), ("landlord", 3),
             ("apartment rent", 3), ("room rent", 3), ("monthly rent", 3),
             ("hostel", 2), (" pg ", 3), ("rentals", 3),
             ("kiraya", 2)],
    # "kiraya" is Hinglish for rent ("paid 10000 kiraya").
    "Groceries": [("grocery", 3), ("groceries", 3), ("vegetables", 2), ("kirana", 3),
                  ("supermarket", 3), ("bigbasket", 3), ("blinkit", 3), ("zepto", 3),
                  ("dmart", 3), ("grocery shopping", 3), ("ration", 2),
                  ("atta", 2), ("rice", 1), ("dal", 1), ("milk", 1),
                  ("jiomart", 3), ("24seven", 3), ("nature's basket", 3),
                  ("reliance fresh", 3),
                  # A bare fruit is groceries ("bought apple for 200") —
                  # weight 1 only, so "Apple stocks" (an asset, checked
                  # first) and "Apple Pay" never win on this alone.
                  ("apple", 1)],
    "Food & Dining": [("restaurant", 3), ("dinner", 2), ("lunch", 2), ("breakfast", 2),
                      ("zomato", 3), ("swiggy", 3), ("cafe", 2), ("coffee", 2),
                      ("food", 2), ("pizza", 2), ("burger", 2), ("eating out", 3),
                      ("food delivery", 3), ("snacks", 1), ("tea", 1),
                      ("dominos", 3), ("mcdonalds", 3), ("uber eats", 3),
                      ("shawarma", 3), ("subway", 3),
                      ("chai", 2), ("kfc", 3), ("burger king", 3),
                      ("pizza hut", 3), ("barbeque nation", 3), ("faasos", 3),
                      ("behrouz", 3), ("cafe coffee day", 3), ("haldirams", 3),
                      # Tipping is money out ("tipped the waiter 500").
                      # Bare "tip" is deliberately NOT a keyword — "stock
                      # tips" is investment advice, not a tip to a waiter.
                      ("dining", 3), ("dining out", 3), ("tipped", 3),
                      ("tip the", 3), ("tip to", 3), ("waiter", 3)],
    "Travel": [("travel", 3), ("flight", 3), ("train ticket", 3), ("bus ticket", 3),
               ("taxi", 2), ("cab", 2), ("uber", 3), ("ola", 3), ("metro", 2),
               ("airfare", 3), ("hotel stay", 3), ("trip", 2), ("holiday", 2),
               ("vacation", 2), ("flight ticket", 3), ("railway", 2),
               ("train fare", 3), ("bus fare", 2), ("hotel", 2),
               ("makemytrip", 3), ("airbnb", 3), ("indigo", 3),
               ("air india", 3), ("akasa", 3), ("spicejet", 3),
               ("vistara", 3), ("irctc", 3), ("goibibo", 3), ("yatra", 3),
               ("cleartrip", 3), ("redbus", 3), ("air asia", 3)],
    "Fuel": [("petrol", 3), ("fuel", 3), ("diesel", 3), ("cng", 3), ("gas refill", 3),
             ("gas", 2)],
    "Utilities": [("electricity", 3), ("electricity bill", 3), ("electric bill", 3),
                  ("water bill", 3), ("internet", 2), ("wifi", 2), ("broadband", 3),
                  ("gas bill", 3), ("mobile recharge", 3), ("phone bill", 3),
                  ("dth", 2), ("cylinder", 2), ("bill", 1), ("utilities", 3),
                  ("bijli", 3), ("bijli bill", 3),
                  # Telecom brands and power suppliers, mined from the
                  # Indian narration set (Airtel Postpaid, Tata Power,
                  # Adani Electricity, ACT Fibernet). "vi" and "jio"
                  # only match as whole words, so "video" and
                  # "jiomart" never match them.
                  ("jio", 3), ("airtel", 3), ("vi", 3), ("bsnl", 3),
                  ("recharge", 2), ("tata power", 3),
                  ("adani electricity", 3), ("act fibernet", 3),
                  ("fibernet", 2)],
    # "bijli" is Hinglish for electricity ("spent 500 on bijli bill").
    "Shopping": [("shopping", 2), ("clothes", 2), ("shoes", 2), ("amazon", 3),
                 ("flipkart", 3), ("myntra", 3), ("dress", 2), ("t-shirt", 2),
                 ("shirt", 1), ("watch", 1), ("online shopping", 3),
                 ("mobile phone", 2), ("phone", 1), ("laptop", 2),
                 ("electronics", 3), ("headphones", 2), ("headset", 2),
                 ("ssd", 2), ("charger", 2), ("zara", 3), ("nike", 2),
                 ("adidas", 2), ("ikea", 2), ("smartphone", 2),
                 ("shopped", 2), ("mall", 2), ("bag", 2), ("accessories", 2),
                 ("phone case", 3), ("reliance trends", 3),
                 ("retail", 2), ("clothing", 3), ("meesho", 3), ("ajio", 3),
                 ("snapdeal", 3), ("nykaa", 3), ("westside", 3),
                 ("lifestyle", 3), ("decathlon", 3)],
    "Entertainment": [("movie", 2), ("movie ticket", 3), ("netflix", 3), ("spotify", 3),
                      ("prime video", 3), ("game", 1), ("concert", 3), ("cinema", 3),
                      ("ott", 2), ("streaming", 2), ("itunes", 2), ("entertainment", 3),
                      ("ps5", 3), ("ps4", 3), ("playstation", 3), ("xbox", 3),
                      ("sony liv", 3), ("sonyliv", 3), ("pvr", 3),
                      ("bookmyshow", 3), ("apple music", 3),
                      # A party is entertainment ("spent 1 lac 20k on
                      # party"), as are a celebration, a get-together
                      # and a bash. See the "third party" guard in
                      # _score_categories: paying a third party is not
                      # entertainment.
                      ("party", 3), ("parties", 3), ("celebration", 3),
                      ("get-together", 2), ("get together", 2), ("bash", 2)],
    "Healthcare": [("doctor", 3), ("hospital", 3), ("medicine", 3), ("pharmacy", 3),
                   ("dentist", 3), ("clinic", 3), ("medical", 2), ("health checkup", 3),
                   ("blood test", 3), ("fever", 1), ("meds", 3), ("walgreens", 3),
                   ("painkiller", 3), ("painkillers", 3), ("vitamins", 2),
                   ("gym", 3), ("hair cut", 3), ("haircut", 3), ("salon", 3),
                   ("pharmeasy", 3), ("practo", 3), ("med", 2),
                   ("1mg", 3), ("netmeds", 3), ("medplus", 3),
                   ("apollo pharmacy", 3), ("apollo hospitals", 3),
                   ("fortis", 3), ("cult.fit", 3), ("cultfit", 3)],
    # "med" is chat shorthand for medicine ("spent 300 on med") — the
    # stem matcher needs a word boundary, so "medical" never matches it.
    "Education": [("course", 2), ("tuition", 3), ("school fee", 3), ("college fee", 3),
                  ("exam fee", 3), ("udemy", 3), ("coursera", 3), ("school fees", 3),
                  ("college fees", 3), ("tuition fee", 3), ("coaching", 2),
                  ("books", 2), ("book", 1), ("novel", 2), ("novels", 2),
                  ("textbook", 2), ("textbooks", 2), ("bookstore", 3),
                  ("college tuition", 3), ("academy", 2), ("vedantu", 3),
                  ("byju", 3), ("byjus", 3), ("cuemath", 3), ("unacademy", 3),
                  ("physics wallah", 3), ("kidzee", 3), ("eurokids", 3)],
    "Subscriptions": [("subscription", 3), ("membership", 2), ("hotstar", 3),
                      ("youtube premium", 3), ("prime membership", 3),
                      ("netflix subscription", 4), ("spotify premium", 4),
                      ("netflix", 2), ("spotify", 2)],
    "Insurance": [("insurance", 3), ("insurance premium", 3),
                  ("allianz", 3), ("bajaj allianz", 3), ("prudential", 3),
                  # Insurers by name, mined from the Indian narration
                  # set (LIC Premium, HDFC Life, ICICI Prudential).
                  # "lic" only matches as a whole word, so "policy"
                  # and "public" never match it.
                  ("lic", 3), ("hdfc life", 3), ("sbi life", 3),
                  ("life insurance", 3), ("health insurance", 3),
                  ("term insurance", 3), ("car insurance", 3),
                  ("bike insurance", 3), ("max life", 3), ("tata aig", 3)],
    "EMI & Loan": [("emi", 3), ("loan payment", 3), ("credit card bill", 3),
                   ("card bill", 3), ("loan emi", 3), ("home loan", 3),
                   ("home loan emi", 3), ("car loan", 3), ("bajaj finserv", 3),
                   # Interest PAID is an expense ("interest received" is
                   # income — the direction words decide which table wins).
                   ("interest paid", 3), ("interest", 2),
                   ("loan repayment", 3), ("repayment", 2),
                   ("debt", 2), ("mortgage", 3), ("minimum payment", 3),
                   ("paid back", 2)],
    "Transport": [("auto", 2), ("rickshaw", 3), ("metro card", 3), ("parking", 2),
                  ("toll", 2), ("bus", 3), ("car", 2), ("driver", 2), ("ride", 2),
                  ("taxi fare", 3), ("ticket", 2), ("fastag", 3), ("rapido", 3)],
    # Fines come BEFORE Bank Charges in this table on purpose: a bare
    # "penalty" is a fine, while "minimum balance penalty" still lands
    # in Bank Charges because "minimum balance" (3) out-scores it there.
    "Fines & Fees": [("fine", 3), ("fined", 3), ("penalty", 3),
                     ("challan", 3), ("traffic fine", 3), ("parking fine", 3),
                     ("late fee", 3), ("court fee", 3)],
    # Money paid to the government: income tax, GST, TDS, property
    # tax. "tax" only matches as a whole word, so "taxi" never matches
    # it. A tax REFUND is income, not this — the direction check
    # handles "tax refund" before the category is scored.
    "Tax": [("income tax", 3), ("gst", 3), ("tds", 3), ("property tax", 3),
            ("professional tax", 3), ("road tax", 3),
            ("capital gains tax", 3), ("service tax", 3), ("tax", 2)],
    "Bank Charges": [("bank charges", 3), ("transfer fee", 3), ("card payment fee", 3),
                     ("atm fee", 3), ("annual fee", 3), ("late fee", 3),
                     ("exchange charge", 3), ("transaction fee", 3),
                     ("service charge", 3), ("processing fee", 3),
                     ("penalty", 2), ("exchange rate", 2), ("minimum balance", 3),
                     # A bank's own "penalty charge" (late payment fee,
                     # SMS alert charges) is a bank charge, not a fine.
                     ("penalty charge", 3), ("gst on bank charges", 3)],
    "Investments": [("invested", 3), ("investment", 2), ("stocks", 2), ("shares", 2),
                    ("stock", 2), ("share", 2), ("crypto", 2), ("bitcoin", 2),
                    ("mutual fund", 3), ("sip", 3), ("fixed deposit", 3), ("gold", 2),
                    ("bought gold", 3), ("fd", 1), ("brokerage", 2), ("demat", 2)],
    # Giving money away is an expense, never income: donations to a
    # charity/temple/church, gifts to people, tips to a waiter/driver.
    # The verb forms are listed separately because the stem matcher only
    # adds a small set of suffixes ("donate" + "ed" is not "donated").
    "Donations": [("donate", 3), ("donated", 3), ("donating", 3),
                  ("donation", 3), ("charity", 3), ("temple", 3),
                  ("church", 3), ("mosque", 3), ("gurudwara", 3),
                  ("gurdwara", 3), ("ngo", 3), ("fundraiser", 3),
                  ("tithe", 3), ("offering", 2), ("zakat", 3), ("alms", 3),
                  ("beggar", 2), ("orphanage", 3), ("old age home", 3)],
    "Gifts": [("gifted", 3), ("gifting", 3), ("birthday gift", 3),
              ("gift for", 3), ("gift", 2)],
}

INCOME_SIGNALS = [
    # NOTE: bare "got" is deliberately NOT here — "got medicine from the
    # pharmacy" is a purchase, not income. "got" only counts as income
    # when it is followed by an amount or a person (see _detect_direction).
    # NOTE: "deposit" and "dividend" are NOT here either — they need
    # context ("security deposit" is money out, "dividend tax" is money
    # out). They are matched by word-boundary checks in _detect_direction.
    # NOTE: "gift" is NOT here — giving a gift is an expense and
    # receiving one is income, so gifts are decided by the gift block in
    # _detect_direction, never by a bare substring.
    "received", "salary", "credited", "earned", "income", "refund",
    "gave me", "paid me", "sent me", "transferred to me", "won", "deposited",
    "got paid", "received from", "sold", "freelance", "royalt",
    "redeem", "matured", "maturity", "bonus", "rebate", "winning",
]
EXPENSE_SIGNALS = [
    "paid", "spent", "spend", "bought", "purchased", "purchase", "bill", "fee", "debited",
    "gave to", "sent to", "transferred to", "ordered", "cost", "invested",
    "withdrew", "withdraw", "charged", "deducted", "charge",
    "repay", "ticket", "membership", "direct debit", "standing order",
    # Booking something is money out ("booked a flight", "booked a cab").
    "booked", "booking",
    # Giving money away: "donated", "donation", "tithe", "zakat".
    # "fine"/"tip" are matched by word-boundary checks in
    # _detect_direction instead — "fine" hides inside "I'm fine" and
    # "tip" hides inside "multiple".
    "donat", "tithe", "zakat",
]

# Substring stems: matched anywhere in the sentence, for words that hide
# inside longer ones ("pharm" catches "SuperPharm" as well as "pharmacy").
_SUBSTRING_KEYWORDS: dict[str, list[tuple[str, int]]] = {
    "Healthcare": [("pharm", 3)],
}

# ---------------------------------------------------------------------------
# Assets, liabilities, transfers — the dialog box understands three kinds of
# records, not just income/expense. Buying a durable thing is an ASSET
# (a car is a Vehicle, a flat is Property, gold is an Investment); taking
# on debt is a LIABILITY; moving money between your own places is a TRANSFER.
# Buying vs maintaining is distinguished: "bought a car" is an asset,
# "paid for car service" is an expense.
# ---------------------------------------------------------------------------

_PURCHASE_VERBS = ("bought", "buy", "buying", "purchased", "purchase", "purchasing",
                   "invest", "invested", "investing")

# kind -> [(noun, weight)]. Nouns are matched on word boundaries.
_ASSET_NOUNS: dict[str, list[tuple[str, int]]] = {
    "vehicle": [("car", 3), ("bike", 3), ("motorcycle", 3), ("scooter", 3),
                ("scooty", 3), ("bicycle", 2), ("cycle", 2), ("truck", 3)],
    "property": [("home", 3), ("house", 3), ("flat", 3), ("apartment", 3),
                 ("plot", 3), ("land", 3), ("villa", 3), ("bungalow", 3),
                 ("property", 3), ("site", 2), ("shop", 2)],
    # Buying an investment is buying an ASSET, not an expense: stocks,
    # shares, crypto, mutual funds, SIPs, ETFs, bonds, FDs, RDs, PPF/NPS.
    "investment": [("gold", 3), ("jewellery", 3), ("jewelry", 3), ("silver", 3),
                   ("shares", 3), ("share", 2), ("stocks", 3), ("stock", 3),
                   ("equity", 3), ("crypto", 3), ("cryptocurrency", 3),
                   ("bitcoin", 3), ("ethereum", 3), ("dogecoin", 2),
                   ("solana", 2), ("mutual fund", 3), ("mf", 2), ("sip", 3),
                   ("etf", 3), ("index fund", 3), ("bonds", 3), ("bond", 3),
                   ("debentures", 3), ("debenture", 3),
                   ("fixed deposit", 3), ("fd", 2), ("recurring deposit", 3),
                   ("rd", 2), ("ppf", 3), ("nps", 3), ("ulip", 3),
                   ("sovereign gold bond", 3),
                   # More crypto, mined from real usage: ripple and
                   # litecoin were named by the extractor but never
                   # matched as nouns, so "bought ripple" fell through
                   # to an expense.
                   ("ripple", 3), ("litecoin", 3), ("cardano", 3),
                   ("polygon", 3), ("chainlink", 3), ("avalanche", 3),
                   ("usdt", 3), ("tether", 3), ("shiba inu", 3),
                   ("gold etf", 3), ("silver etf", 3),
                   # Government savings schemes: putting money into one
                   # is buying an investment, not spending it.
                   ("sukanya samriddhi", 3), ("sukanya", 3), ("nsc", 3),
                   ("national savings certificate", 3), ("epf", 3),
                   ("ssy", 2), ("scss", 2),
                   ("senior citizen savings scheme", 3),
                   ("kisan vikas patra", 3), ("kvp", 2),
                   ("reit", 3), ("invit", 3), ("nifty", 2), ("sensex", 2),
                   # A pension contribution is money put aside for later
                   # ("contributed to pension") — an investment asset.
                   # Money coming IN as pension is income instead; the
                   # asset check only fires on a buying/contributing
                   # verb, so "got pension" still reads as income.
                   ("pension", 2)],
    "other": [("phone", 3), ("mobile", 2), ("laptop", 3), ("computer", 3),
              ("tv", 3), ("television", 3), ("fridge", 3), ("refrigerator", 3),
              ("washing machine", 3), ("furniture", 3), ("sofa", 3), ("camera", 3),
              ("smartphone", 3), ("tablet", 3), ("iphone", 3), ("ipad", 3),
              ("galaxy", 2)],
}

# If any of these appear, the sentence is about using/maintaining/paying
# for something — not buying it — so it is NOT an asset purchase.
_ASSET_BLOCKERS = (
    "service", "repair", "servicing", "wash", "washing", "fuel", "petrol",
    "diesel", "insurance", "emi", "rent", "rental", "recharge", "bill",
    "decor", "decoration",
)

# Extra blockers that apply only to investment assets: paying for advice,
# tips or charges around an investment is an expense, not the investment
# itself ("paid ₹500 for stock tips", "₹200 brokerage charges", "paid
# ₹1000 for investment advice", "paid Zerodha brokerage").
_INVESTMENT_BLOCKERS = (
    "subscription", "advisory", "advice", "tips", "charges", "fee", "tax", "premium",
    "brokerage",
)

# Liability triggers: taking on debt. An EMI *payment* is an expense, never
# a liability — so any sentence with "emi" or a "paid ... loan" repayment
# is excluded from liability detection (see _detect_liability).
_TRANSFER_DESTINATIONS = (
    "savings", "my account", "my other account", "wallet", "bank account",
    "fixed deposit", "fd",
)

# Real banks, for moving money to your own account at one of them:
# "moved ₹10,000 to HDFC", "transferred ₹5000 to my SBI account".
# Only the move/transfer verbs use these — "paid ₹5000 to HDFC" stays
# an expense (an EMI or a bill), and a sentence that also says emi,
# loan, bill, payment or premium is never treated as a transfer.
_BANK_NAMES = (
    "hdfc", "sbi", "icici", "kotak", "axis", "pnb", "bob",
    "bank of baroda", "canara", "union bank", "yes bank", "idfc",
    "indusind", "federal bank", "rbl", "bandhan", "standard chartered",
    "citi", "hsbc", "bank of india", "central bank", "uco", "iob",
    "indian overseas bank", "karur vysya", "south indian bank",
    "tamilnad mercantile", "dbs", "punjab national bank",
)

# Investment platforms (brokers): putting money INTO one is buying an
# investment ("added ₹5000 to Zerodha", "transferred ₹5000 to Groww"),
# and taking money OUT of one is income ("withdrew ₹5000 from Zerodha").
_BROKERS = (
    "zerodha", "groww", "upstox", "angel one", "angel broking",
    "icici direct", "hdfc securities", "kotak securities",
    "paytm money", "etmoney", "motilal oswal", "sharekhan", "5paisa",
    "dhan", "fyers",
)

# Words that are never a payee (common nouns / verbs the "from/to/at" patterns
# would otherwise swallow).
_PAYEE_STOPWORDS = {
    "business", "work", "salary", "home", "bank", "office", "shop", "store",
    "supermarket", "school", "college", "hospital", "the", "a", "an", "my",
    "our", "me", "us", "it", "this", "that",
}
_RELATION_WORDS = {
    "dad", "mom", "mum", "father", "mother", "brother", "sister", "friend",
    "boss", "landlord", "wife", "husband", "son", "daughter", "uncle", "aunt",
    "cousin", "colleague", "neighbour", "neighbor",
}

_AMOUNT_CURRENCY = re.compile(r"[₹$€£₪]\s*(\d[\d,]*(?:\.\d{1,2})?)")
_AMOUNT_WORD = re.compile(
    r"(?:rs\.?|inr|rupees?|euros?|euro|ils|jod|egp|aed|gbp|usd|shekels?)\s*(\d[\d,]*(\.\d{1,2})?)|(\d[\d,]*(\.\d{1,2})?)\s*(?:rupees?|rs\.?|euros?|euro|ils|jod|egp|aed|gbp|usd|shekels?|[$€£₹₪])",
    re.IGNORECASE,
)
# Number + Indian unit, plurals included ("2 lakhs", "1.5 crores", "50k").
_AMOUNT_SUFFIX = re.compile(
    r"([\d]+(?:\.\d+)?)\s*(crores|crore|lakhs|lakh|lacs|lac|thousands|thousand|cr|k)\b",
    re.IGNORECASE,
)
_AMOUNT_BARE = re.compile(r"(\d[\d,]*\.?\d*)")

_SUFFIX_MULTIPLIER = {
    "k": 1_000, "thousand": 1_000, "thousands": 1_000,
    "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000,
    "crore": 10_000_000, "crores": 10_000_000, "cr": 10_000_000,
}

_ONES = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
_WORD_UNITS = {"hundred": 100, "thousand": 1_000, "lakh": 100_000, "lac": 100_000,
               "crore": 10_000_000, "cr": 10_000_000}

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_MONTHS.update({"january": 1, "february": 2, "march": 3, "april": 4, "june": 6,
                "july": 7, "august": 8, "september": 9, "october": 10,
                "november": 11, "december": 12})

_DATE_PATTERNS = [
    re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})"),
    # Day + month name, with an optional "of" in between: "17th of oct 2026",
    # "20th Oct", "1 Dec". Group 1 = day, group 2 = month word, group 3 = year.
    re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]+)(?:\s+(\d{4}))?"),
]

_WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
             "friday": 4, "saturday": 5, "sunday": 6}

# Common misspellings, normalised before any signal matching so a typo
# never hides the direction ("recieved" is "received").
_MISSPELLINGS = {
    "recieved": "received", "recive": "receive", "recieve": "receive",
    "receved": "received", "recived": "received", "reciept": "receipt",
    "erned": "earned", "earnt": "earned", "eraned": "earned",
    "spended": "spent", "paied": "paid", "payed": "paid",
    "byed": "bought", "broght": "brought", "bouth": "bought",
    "gived": "gave", "gaven": "gave",
    "borowed": "borrowed", "borrowd": "borrowed", "borow": "borrow",
    "apratment": "apartment", "appartment": "apartment",
    "restraunt": "restaurant", "grocries": "groceries",
    "elctricity": "electricity", "salery": "salary", "sallery": "salary",
    "mony": "money", "amout": "amount", "yestarday": "yesterday",
    "febuary": "february", "jewlery": "jewellery", "jewellry": "jewellery",
    "tranfered": "transferred", "transfered": "transferred",
    "cradit": "credit", "intrest": "interest",
    # Misspellings / chat spellings mined from real notes and
    # screenshots: a typo never hides the meaning.
    "grocerys": "groceries", "restuarant": "restaurant",
    "electrisity": "electricity", "byke": "bike",
    # Hinglish words, normalised to their English meaning: "vetan" is
    # salary, "rupay" is rupees, "frm" is "from". Only unambiguous words
    # are normalised — anything that could mean two things is left alone
    # so the parser asks instead of guessing.
    "vetan": "salary", "rupay": "rupees", "frm": "from",
    # Terse-note spellings mined from the Organizer finance dataset
    # (panchoaa/Organizer_finance_cat_dataset_1k).
    "bougth": "bought", "buyin": "buying", "groceriez": "groceries",
    "medcin": "medicine", "doctrs": "doctor", "shoppin": "shopping",
    "watchin": "watching", "ticketz": "tickets", "appt": "appointment",
    "consulatation": "consultation", "elec": "electricity",
    "monthz": "months", "fixin": "fixing", "bookz": "books",
    "accesories": "accessories", "itemz": "items", "cleanin": "cleaning",
    "dominoz": "dominos", "subscrption": "subscription",
}

# Direction words worth fuzzy-matching when nothing matched exactly
# (edit distance <= 2, words of 5+ letters only, so "said" never
# becomes "paid" and "learned" never becomes "earned").
_FUZZY_DIRECTION_WORDS = {
    "received": "income", "earned": "income", "salary": "income",
    "refund": "income", "borrowed": "income",
    "spent": "expense", "bought": "expense", "payment": "expense",
}


@dataclass
class ParseResult:
    type: str | None = None               # income | expense | transfer | None
    amount: Decimal | None = None
    currency: str = "INR"
    category_name: str | None = None
    category_kind: str | None = None      # income | expense
    payee: str | None = None
    member_id: str | None = None
    member_name: str | None = None
    description: str = ""
    date: date | None = None
    confidence: str = "low"               # high | medium | low
    needs_confirmation: bool = True
    reasons: list[str] = field(default_factory=list)
    raw_text: str = ""
    # How many of the thing ("bought 3 shirts", "5kg apples", "10
    # shares"). A quantity is a count, never the amount — see
    # _extract_quantity. Shown in the dialog box ("3 × Shirts").
    quantity: Decimal | None = None
    quantity_unit: str | None = None      # kg | g | l | ml | pieces | packets | dozen | shares | tickets | ...
    # What kind of record the dialog box will create. "transaction" is the
    # default (income/expense); "asset" / "liability" / "transfer" are the
    # other kinds the parser understands.
    record_kind: str = "transaction"      # transaction | asset | liability | transfer
    asset_kind: str | None = None         # vehicle | property | investment | loan | other
    asset_name: str | None = None
    liability_kind: str | None = None     # loan | credit_card | mortgage | other
    liability_name: str | None = None

    def to_dict(self) -> dict:
        return {
            "type": self.type,
            "amount": str(self.amount) if self.amount is not None else None,
            "currency": self.currency,
            "category_name": self.category_name,
            "category_kind": self.category_kind,
            "payee": self.payee,
            "member_id": self.member_id,
            "member_name": self.member_name,
            "description": self.description,
            "date": self.date.isoformat() if self.date else None,
            "confidence": self.confidence,
            "needs_confirmation": self.needs_confirmation,
            "reasons": self.reasons,
            "raw_text": self.raw_text,
            "quantity": str(self.quantity) if self.quantity is not None else None,
            "quantity_unit": self.quantity_unit,
            "record_kind": self.record_kind,
            "asset_kind": self.asset_kind,
            "asset_name": self.asset_name,
            "liability_kind": self.liability_kind,
            "liability_name": self.liability_name,
        }


def _clean_number(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


def _parse_word_number(words: list[str]) -> Decimal | None:
    """Parse a short run of English number words ("two", "fifty five",
    "two point five") into a Decimal. Returns None if not a number."""
    if not words:
        return None
    if words == ["a"] or words == ["an"]:
        return Decimal("1")
    total = Decimal("0")
    current = Decimal("0")
    seen_point = False
    frac = Decimal("0")
    frac_place = Decimal("0.1")
    for w in words:
        if w == "point" and not seen_point:
            seen_point = True
            continue
        if seen_point:
            if w in _ONES:
                frac += Decimal(_ONES[w]) * frac_place
                frac_place /= 10
                continue
            return None
        if w in _ONES:
            current += Decimal(_ONES[w])
        elif w in _TENS:
            current += Decimal(_TENS[w])
        elif w == "hundred":
            current = (current or Decimal("1")) * 100
        else:
            return None
    total = current + frac
    return total if total > 0 else None


def _extract_word_amount(text: str) -> Decimal | None:
    """Amounts written in words: "two lakhs", "five thousand rupees",
    "one crore", "a lakh"."""
    low = text.lower()
    tokens = re.findall(r"[a-z]+", low)
    for i, tok in enumerate(tokens):
        unit = None
        if tok in ("lakh", "lakhs", "lac", "lacs"):
            unit = 100_000
        elif tok in ("crore", "crores", "cr"):
            unit = 10_000_000
        elif tok in ("thousand", "thousands"):
            unit = 1_000
        elif tok == "hundred":
            unit = 100
        if unit is None:
            continue
        # Look backwards for the number words (up to 4 tokens).
        start = max(0, i - 4)
        for j in range(start, i):
            candidate = tokens[j:i]
            if all(w in _ONES or w in _TENS or w in ("point", "a", "an", "hundred") for w in candidate):
                value = _parse_word_number(candidate)
                if value is not None:
                    return value * unit
        # "a lakh" / "an crore" with no number words right before it.
        if i > 0 and tokens[i - 1] in ("a", "an"):
            return Decimal(unit)
    return None


def _normalize(low: str) -> str:
    """Fix common misspellings so a typo never hides the meaning
    ("recieved" is "received", "apratment" is "apartment")."""
    if not _MISSPELLINGS:
        return low
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, _MISSPELLINGS)) + r")\b")
    return pattern.sub(lambda m: _MISSPELLINGS[m.group(1)], low)


def _edit_distance(a: str, b: str, limit: int = 2) -> int:
    """Small Levenshtein distance, capped early at limit + 1."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        best = limit + 1
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            best = min(best, cur[j])
        if best > limit:
            return limit + 1
        prev = cur
    return prev[len(b)]


def _fuzzy_direction(low: str) -> tuple[str | None, str | None]:
    """Last-resort direction detection: a word within edit distance 2 of a
    key direction word ("recived" ~ "received"). Only used when no exact
    signal matched, so a stray near-miss can never override a real signal.
    Short words need a closer match — "salam" (5 letters) is not "salary"."""
    for word in re.findall(r"[a-z]{5,}", low):
        for target, direction in _FUZZY_DIRECTION_WORDS.items():
            limit = 1 if len(word) <= 5 else 2
            if _edit_distance(word, target, limit) <= limit:
                return direction, f"'{word}' looks like '{target}'"
    return None, None


# Words that can never follow a "2"/"4" standing for "to"/"for" — when the
# word after the digit is one of these, the digit is a real number.
_NOISE_FOLLOW_STOPWORDS = {
    "for", "to", "on", "at", "in", "of", "and", "with", "a", "an", "the",
    "rupees", "rupee", "rs", "inr", "dollars", "dollar", "eur", "euros",
    "euro", "ils", "jod", "egp", "aed", "gbp", "usd", "shekel", "shekels",
    "bucks", "buck", "k", "lakh", "lakhs", "crore", "crores", "thousand",
    "thousands", "hundred",
}
_COUNT_WORDS = (
    "times", "months", "monthz", "nights", "days", "weeks", "years",
    "tickets", "tix", "rooms", "people", "items", "hours", "hrs",
    "minutes", "mins",
)


def _strip_dates(text: str, strip_counts: bool = True) -> str:
    """Remove date/time/count expressions so their numbers are never
    mistaken for the amount (e.g. the "20" in "20th of oct 2026", the "3"
    in "3 days ago", the "2" in "cab fare 2 am", or the "4" in
    "paid 4 hair cut 300" where 4 means "for"). A "12 Dec"-style match is
    only stripped when the word really is a month — "00 for" in
    "1200 for ..." is not a date and must stay. Model numbers are
    stripped too ("ps5", "iphone 15", "5g") so they never look like
    amounts. With strip_counts=False the count phrases are kept — the
    "each" multiplier needs them to find how many items there were."""
    # ISO dates FIRST: "2027-03-15" must be removed whole. The numeric
    # d/m/y pattern below would otherwise eat "27-03-15" out of it and
    # leave a stray "20" behind, which then looks like a second amount.
    out = re.sub(r"\b\d{4}-\d{1,2}-\d{1,2}\b", " ", text)
    out = _DATE_PATTERNS[0].sub(" ", out)

    def _month_repl(m: re.Match) -> str:
        return " " if m.group(2).lower() in _MONTHS else m.group(0)

    out = _DATE_PATTERNS[1].sub(_month_repl, out)
    # "April 12th" / "March 12, 2024" — month name before the day. The
    # day must be a real day (1–31) and not the start of a longer number,
    # so "may 5000" is never mistaken for a date.
    def _month_first_repl(m: re.Match) -> str:
        if m.group(1).lower() in _MONTHS and int(m.group(2)) <= 31:
            return " "
        return m.group(0)

    out = re.sub(
        r"\b([a-z]+)\s+(\d{1,2})(?!\d)(?:st|nd|rd|th)?(?:\s*,?\s*\d{4})?",
        _month_first_repl, out, flags=re.IGNORECASE)
    # Times: "8:30 PM", "15:30", "2 am", "3:45 pm".
    out = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\s*(?:am|pm)?\b", " ", out, flags=re.IGNORECASE)
    out = re.sub(r"\b\d{1,2}\s*(?:am|pm)\b", " ", out, flags=re.IGNORECASE)
    # Model numbers: "ps5", "iphone 15", "galaxy s23", "5g", "4g".
    out = re.sub(
        r"\b(ps\d+|iphone\s*\d+|ipad\s*\d*|galaxy\s*s\d+|pixel\s*\d+|xbox\s*\d*|[45]g)\b",
        " ", out, flags=re.IGNORECASE)
    if not strip_counts:
        out = re.sub(r"\b(yesterday|today|day before yesterday)\b", " ", out, flags=re.IGNORECASE)
        out = re.sub(
            r"\b(last|this)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
            " ", out, flags=re.IGNORECASE)
        return out
    # Counts and durations: "4 times", "2 months", "3 days ago", "4 nights".
    out = re.sub(
        r"\b\d+\s*(?:" + "|".join(_COUNT_WORDS) + r")\b(?:\s+ago)?", " ", out,
        flags=re.IGNORECASE)
    # A lone small digit standing for "to"/"for" in terse notes ("paid 4
    # hair cut 300", "paid driver 4 ride 2 airport 1500", "bought phone
    # accesories 4 400"): strip the digit only when another number (the
    # real amount) follows it, and the word after it is not a preposition
    # or a currency word — "spent 2 on bus and 500 on food" keeps both
    # numbers and stays honestly ambiguous.
    numbers = _AMOUNT_BARE.findall(out)
    if len(numbers) > 1:
        def _noise_digit(m: re.Match) -> str:
            nxt = m.group(2).lower()
            return " " if nxt not in _NOISE_FOLLOW_STOPWORDS else m.group(0)

        # (?<!\.) keeps the fractional part of a decimal ("0.5 ethereum"
        # is half a coin, not the digit 5 standing for "for").
        out = re.sub(r"(?<!\.)\b([1-9])\s+([a-z]+)", _noise_digit, out, flags=re.IGNORECASE)
        out = re.sub(r"\b[1-9]\s+(?=\d)", " ", out)
    out = re.sub(r"\b(yesterday|today|day before yesterday)\b", " ", out, flags=re.IGNORECASE)
    out = re.sub(
        r"\b(last|this)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        " ", out, flags=re.IGNORECASE)
    return out


_WORD_COUNTS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "couple": 2,
}


def _apply_each_multiplier(text: str, value: Decimal | None) -> Decimal | None:
    """"Two movie tickets for 50 ILS each" is ₹100, not ₹50; "bought 3
    books at ₹200 each" is ₹600. When the sentence says "each", look for
    exactly one count (a digit or a number word) BEFORE the amount and
    multiply by it. Dates and times before the amount are ignored, and
    two different counts means genuinely ambiguous — no multiplying."""
    # "each" / "apiece" / "per piece" / "per unit" multiplies the unit
    # price by the count ("bought 2 tickets for 500 each" is 1000).
    # Without it the stated amount IS the total ("bought 2 movie
    # tickets for 500" is 500, not 1000).
    if value is None or not re.search(
            r"\b(each|apiece|per\s+piece|per\s+unit)\b", text.lower()):
        return value
    # Locate the amount's digits in the text (commas stripped, so
    # "₹1,200" matches 1200). If it cannot be found — e.g. the value came
    # from "2.5 lakh" — do not multiply.
    clean = text.replace(",", "")
    amt_str = format(value, "f")
    pos = clean.find(amt_str)
    if pos <= 0:
        return value
    prefix = _strip_dates(clean[:pos], strip_counts=False)
    counts: list[int] = [int(n) for n in re.findall(r"\d+", prefix)]
    for w in re.findall(r"[a-z]+", prefix.lower()):
        if w in _WORD_COUNTS:
            counts.append(_WORD_COUNTS[w])
    if len(counts) == 1 and counts[0] > 1:
        return value * counts[0]
    return value


# --- Quantities: "3 shirts", "5kg apples", "10 shares" -----------------
# A quantity is a count of things — never the amount, never a date, never
# a year. The guards are strict: a number is a quantity only when it
# sits next to a unit or a plural item noun, and a number followed by a
# preposition ("500 on groceries", "500 for rent") is always the amount.

_QUANTITY_UNITS = {
    "kg": "kg", "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
    "kilo": "kg", "kilos": "kg", "g": "g", "gm": "g", "gms": "g",
    "gram": "g", "grams": "g", "mg": "mg", "l": "l", "litre": "l",
    "litres": "l", "liter": "l", "liters": "l", "ml": "ml",
    "piece": "pieces", "pieces": "pieces", "packet": "packets",
    "packets": "packets", "dozen": "dozen", "share": "shares",
    "shares": "shares", "ticket": "tickets", "tickets": "tickets",
    "bottle": "bottles", "bottles": "bottles", "box": "boxes",
    "boxes": "boxes", "pack": "packs", "packs": "packs", "book": "books",
    "books": "books", "unit": "units", "units": "units",
    "person": "people", "people": "people", "guest": "guests",
    "guests": "guests",
}

# Nouns that follow a count ("10 shares", "2 tickets", "500 g gold").
_COUNT_FOLLOW_NOUNS = frozenset(
    list(_QUANTITY_UNITS.keys()) + [
        "ethereum", "bitcoin", "btc", "eth", "dogecoin", "solana", "crypto",
        "gold", "silver", "etf", "etfs", "bond", "bonds", "debenture",
        "debentures", "fund", "funds",
    ])

# A word right after a number that means the number is the money, not a
# count: "500 on groceries", "500 for rent", "500 and 1000".
_AMOUNT_FOLLOW_WORDS = frozenset({
    "on", "for", "at", "to", "of", "in", "from", "and", "or", "then", "per",
    "each", "rs", "rupees", "inr", "by", "with",
})


def _singular_stem(word: str) -> str | None:
    """Singular of a plural word ('shirts' -> 'shirt', 'groceries' ->
    'grocery', 'buses' -> 'bus', 'shoes' -> 'shoe'). The 'es' strip
    only applies when the singular ends in s/x/z/ch/sh ('buses' ->
    'bus'); 'shoes' and 'coffees' just lose the 's'. Returns None when
    the word is not plural-shaped."""
    if word.endswith("ies") and len(word) > 3:
        return word[:-3] + "y"
    if word.endswith(("ses", "xes", "zes", "ches", "shes")) and len(word) > 4:
        return word[:-2]
    if word.endswith("s") and len(word) > 2:
        return word[:-1]
    return None


def _build_item_noun_stems() -> set[str]:
    """Every known item word in singular form — income/expense keywords
    plus asset nouns. Used to tell a count ('3 shirts' -> 'shirt' is
    known) from a money number. Both the phrase as written and its
    singular are kept ('shoes' and 'shoe'), so a count is recognised
    next to whichever form the sentence uses."""
    stems: set[str] = set()
    for table in (INCOME_KEYWORDS, EXPENSE_KEYWORDS):
        for _name, kws in table.items():
            for phrase, _w in kws:
                stems.add(phrase.strip())
                singular = _singular_stem(phrase.strip().split()[-1])
                if singular is not None:
                    stems.add(" ".join(phrase.strip().split()[:-1] + [singular]))
    for _kind, nouns in _ASSET_NOUNS.items():
        for noun, _w in nouns:
            stems.add(noun)
            singular = _singular_stem(noun.split()[-1])
            if singular is not None:
                stems.add(" ".join(noun.split()[:-1] + [singular]))
    return stems


_ITEM_NOUN_STEMS = _build_item_noun_stems()


def _is_count_number(low: str, start: int, end: int) -> bool:
    """Is the number at low[start:end] a count of things, not money?
    True when it is attached to a unit ('5kg', '2 l', '500 g'), followed
    by a count noun ('10 shares', '2 tickets'), or followed (within one
    adjective) by a plural noun whose singular is a known item word
    ('3 shirts', '2 movie tickets', '4 coffees'). A number followed by
    a preposition is the amount, never a count."""
    after = low[end:]
    # Attached unit, with or without a space: "5kg", "2 l", "500 g".
    if re.match(r"\s*(kg|g|mg|l|ml)\b", after):
        return True
    words = re.findall(r"[a-z]+", after)
    if not words:
        return False
    first = words[0]
    if first in _AMOUNT_FOLLOW_WORDS:
        return False
    if first in _COUNT_FOLLOW_NOUNS:
        return True
    # Plural noun whose singular is a known item word, optionally after
    # one adjective ("2 movie tickets", "3 red shirts"). The word
    # itself counts too ("2 clothes" — 'clothes' is the keyword) — but
    # only when it is plural-shaped: a singular noun after the number
    # ("12000 electricity", "50000 salary") is the thing the money is
    # for, not a count.
    for w in words[:2]:
        if w in _ITEM_NOUN_STEMS and _singular_stem(w) is not None:
            return True
        stem = _singular_stem(w)
        if stem is not None and stem in _ITEM_NOUN_STEMS:
            return True
    return False


def _extract_quantity(low: str, amount: Decimal | None) -> tuple[Decimal | None, str | None]:
    """How many of the thing ('3 shirts', '5kg apples', '10 shares',
    '2 movie tickets'). A quantity is a count, never the amount: the
    number next to the item noun is the count, the money number is the
    amount. Dates ('1st dec', '2027') and the amount itself are never
    quantities. Returns (quantity, unit) or (None, None)."""
    # 1. number + unit, attached or spaced: "5kg", "2 l", "10 shares".
    for m in re.finditer(
            r"\b(\d+(?:\.\d+)?)\s*(kg|g|mg|l|ml|litres?|liters?|pieces?|"
            r"packets?|dozens?|shares?|tickets?|bottles?|boxes?|packs?|"
            r"books?|units?|people|guests?)\b", low):
        value = Decimal(m.group(1))
        if amount is not None and value == amount:
            continue
        return value, _QUANTITY_UNITS.get(m.group(2).lower(), m.group(2).lower())
    # 2. number + plural item noun, optionally after one adjective:
    #    "3 shirts", "2 movie tickets", "4 coffees".
    for m in re.finditer(r"\b(\d+(?:\.\d+)?)\b", low):
        value = Decimal(m.group(1))
        if amount is not None and value == amount:
            continue
        # A date's day ("1st") or a year ("2027") is never a quantity.
        if re.match(r"\s*(st|nd|rd|th)\b", low[m.end():]):
            continue
        if len(m.group(1)) == 4 and 1900 <= value <= 2100:
            continue
        after = low[m.end():]
        words = re.findall(r"[a-z]+", after)
        if not words:
            continue
        if words[0] in _AMOUNT_FOLLOW_WORDS:
            continue
        for w in words[:2]:
            if w in _ITEM_NOUN_STEMS and _singular_stem(w) is not None:
                return value, None
            stem = _singular_stem(w)
            if stem is not None and stem in _ITEM_NOUN_STEMS:
                return value, None
    return None, None


def _additive_tail(low: str, pos: int, last_mult: int) -> tuple[Decimal, int]:
    """Additive Indian amounts: the smaller unit parts right after a
    large one belong to the same amount ("1 lac 20k" is 1,20,000, not
    1,00,000; "2 crore 30 lakh" is 2,30,00,000; "1 lakh 50 thousand"
    is 1,50,000). Consume number+unit parts that follow immediately
    (only whitespace between them) while each unit is strictly smaller
    than the one before it, and return (added value, new end position).
    A bigger or equal unit, or anything that is not a number+unit, ends
    the chain — so a second amount in the same sentence is never
    swallowed, and a count ("2 tickets") is never added in.
    """
    total = Decimal(0)
    while True:
        m = re.match(
            r"\s*([\d]+(?:\.\d+)?)\s*(crores|crore|lakhs|lakh|lacs|lac|thousands|thousand|cr|k)\b",
            low[pos:], re.IGNORECASE)
        if not m:
            break
        mult = _SUFFIX_MULTIPLIER[m.group(2).lower()]
        if mult >= last_mult:
            break
        total += Decimal(m.group(1)) * mult
        last_mult = mult
        pos += m.end()
    return total, pos


def _extract_amount(text: str) -> tuple[Decimal | None, list[str], str]:
    """Return (amount, problems, strength) where strength is one of
    "explicit" (currency mark or Indian unit), "bare" (a lone number) or
    "none". Prefers currency-marked amounts, then unit amounts, then words."""
    low = text.lower()
    # 1. Currency-marked amount, with an optional unit right after it
    #    ("₹2.5 lakh" is 2,50,000, not 2.5).
    m = _AMOUNT_CURRENCY.search(text)
    if m:
        value = _clean_number(m.group(1))
        rest = text[m.end():]
        sm = re.match(r"\s*(crores|crore|lakhs|lakh|lacs|lac|thousands|thousand|cr|k)\b",
                      rest, re.IGNORECASE)
        if sm:
            mult = _SUFFIX_MULTIPLIER[sm.group(1).lower()]
            value = value * mult
            extra, _end = _additive_tail(low, m.end() + sm.end(), mult)
            value = value + extra
        return _apply_each_multiplier(text, value), [], "explicit"
    # 2. "Rs. 750" / "50000 rupees" / "200$" / "45 euros".
    m = _AMOUNT_WORD.search(text)
    if m:
        num = m.group(1) or m.group(3)
        value = _clean_number(num)
        # A unit may follow ("Rs. 2 lakh").
        after = text[m.end():]
        sm = re.match(r"\s*(crores|crore|lakhs|lakh|lacs|lac|thousands|thousand|cr|k)\b",
                      after, re.IGNORECASE)
        if sm:
            mult = _SUFFIX_MULTIPLIER[sm.group(1).lower()]
            value = value * mult
            extra, _end = _additive_tail(low, m.end() + sm.end(), mult)
            value = value + extra
        return _apply_each_multiplier(text, value), [], "explicit"
    # 3. Number + unit ("2 lakhs", "1.5 crore", "50k").
    m = _AMOUNT_SUFFIX.search(low)
    if m:
        mult = _SUFFIX_MULTIPLIER[m.group(2).lower()]
        value = Decimal(m.group(1)) * mult
        extra, _end = _additive_tail(low, m.end(), mult)
        value = value + extra
        return _apply_each_multiplier(text, value), [], "explicit"
    # 4. Amount written in words ("two lakhs", "five thousand").
    word_amount = _extract_word_amount(text)
    if word_amount is not None:
        return _apply_each_multiplier(text, word_amount), [], "explicit"
    # 5. A single bare number is a weak signal — take it, but say so.
    stripped = _strip_dates(text)
    numbers = _AMOUNT_BARE.findall(stripped)
    numbers = [n for n in numbers if not re.search(rf"{re.escape(n)}\s*(st|nd|rd|th)\b", low)]
    if len(numbers) > 1:
        # A number that is a count of things ("10 shares", "3 shirts",
        # "5kg apples") is not the amount — drop it and keep the money
        # number. See _is_count_number for the guards. Checked per
        # occurrence (not by string search) so an attached unit ("5kg")
        # is recognised — a bare \b5\b would never match inside "5kg".
        kept = []
        for m in _AMOUNT_BARE.finditer(stripped):
            if re.match(r"\s*(st|nd|rd|th)\b", stripped[m.end():]):
                continue
            if _is_count_number(stripped, m.start(), m.end()):
                continue
            kept.append(m.group(1))
        if len(kept) == 1:
            numbers = kept
    if len(numbers) == 1:
        return _apply_each_multiplier(text, _clean_number(numbers[0])), [], "bare"
    if len(numbers) > 1:
        return None, ["I found more than one number and I am not sure which one is the amount."], "none"
    if len(numbers) == 1:
        return _apply_each_multiplier(text, _clean_number(numbers[0])), [], "bare"
    if len(numbers) > 1:
        # A range ("500-600") is not an amount at all — say so plainly
        # instead of guessing one end of it (dates were already stripped
        # above, so a remaining "N-M" is a range, not a date).
        if re.search(r"\d[\d,]*\s*-\s*\d", stripped):
            return None, ["That looks like a range (for example, '500-600') — "
                          "I cannot tell which amount you mean, so please pick one."], "none"
        return None, ["I found more than one number and I am not sure which one is the amount."], "none"
    return None, ["I could not find an amount in that sentence."], "none"


def _resolve_yearless(d: int, mo: int, reference: date, allow_future: bool = False) -> date:
    """A day + month with no year written down: the occurrence in the
    reference year — rolling back a year when it would otherwise land
    in the future, because entries are usually for days that already
    happened. A forward-looking message ('tomorrow', 'the next day')
    is about days ahead, so it keeps the current-year occurrence."""
    try:
        parsed = date(reference.year, mo, d)
    except ValueError:
        return reference
    if allow_future or parsed <= reference:
        return parsed
    try:
        return date(reference.year - 1, mo, d)
    except ValueError:
        return reference


def _extract_date(text: str, today: date, anchor: date | None = None) -> date:
    """The date a sentence is about. ANCHOR is the message's own date
    context — the latest explicit date in the same message when one
    exists, otherwise today. Relative dates resolve against it: 'the
    next day' means the day after the date the message itself mentions,
    not the day after today. A sentence with no date at all returns the
    anchor, so a segment without its own date falls back to the
    message's explicit date instead of today. EXCEPTION — words that
    point at the day of speaking are deictic and ALWAYS anchor to
    today, even when the message mentions other dates: 'yesterday' in
    everyday speech means the day before today, never the day before
    a mentioned date ('spent 5000 on travel yesterday' after a Dec 1
    salary is Dec 5, not Nov 30). 'tomorrow' / 'the next day' are the
    opposite: they continue the narrative, so they still anchor to
    the message's explicit date. 'the same day' is the anchor date
    itself."""
    anchor = anchor or today
    low = text.lower()
    # Deictic — always relative to TODAY, never to the anchor.
    if "day before yesterday" in low:
        return today - timedelta(days=2)
    if "yesterday" in low:
        return today - timedelta(days=1)
    if "last night" in low:
        return today - timedelta(days=1)
    # "tomorrow" / "the next day" — the day after the anchor.
    if "tomorrow" in low or re.search(r"\b(?:the\s+)?next\s+day\b", low):
        return anchor + timedelta(days=1)
    # "3 days ago" / "5 days ago" — days before TODAY, not before the
    # anchor, for the same deictic reason as "yesterday".
    m = re.search(r"\b(\d+)\s+days?\s+ago\b", low)
    if m:
        return today - timedelta(days=int(m.group(1)))
    # "next week" — a week after the anchor.
    if re.search(r"\bnext\s+week\b", low):
        return anchor + timedelta(days=7)
    # "the same day" — the anchor date itself: "bought a phone the
    # same day" after a Dec 5 salary is Dec 5.
    if re.search(r"\bthe\s+same\s+day\b", low):
        return anchor
    # ISO dates: "2024-05-10".
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return anchor
    m = re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})", text)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        try:
            return date(y, mo, d)
        except ValueError:
            return anchor
    # "last Monday" / "this Monday" / "next Monday" — relative to the
    # anchor, not to today: 'last Monday' is the most recent such day
    # strictly before the anchor, 'this Monday' is the anchor week's,
    # 'next Monday' is the first one strictly after the anchor.
    m = re.search(r"\b(last|this|next)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", low)
    if m:
        wd = _WEEKDAYS[m.group(2)]
        if m.group(1) == "last":
            delta = (anchor.weekday() - wd) % 7 or 7  # strictly before anchor
            return anchor - timedelta(days=delta)
        if m.group(1) == "next":
            delta = (wd - anchor.weekday()) % 7 or 7  # strictly after anchor
            return anchor + timedelta(days=delta)
        # "this <weekday>": the weekday of the anchor's week, never
        # after the anchor — entries are recorded for days that
        # already happened.
        return anchor - timedelta(days=(anchor.weekday() - wd) % 7)
    # Day + month name, with an optional "of": "17th of oct 2026",
    # "20th Oct", "on 1 Dec". An EXPLICIT year is always honoured, even
    # when it is in the future ("jan 1st 2027" is 2027-01-01, not
    # 2026-01-01 — the year was written down, so it is the date). Only a
    # date with NO year rolls back a year when it would otherwise land
    # after the anchor ("20th dec" said on 5 Dec is last year's 20 Dec —
    # entries are for days that already happened).
    for m in re.finditer(r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]+)(?:\s+(\d{4}))?", low):
        if m.group(2) not in _MONTHS:
            continue  # e.g. "500 for" — the word after the number is not a month
        d, mo = int(m.group(1)), _MONTHS[m.group(2)]
        if m.group(3) is not None:
            try:
                return date(int(m.group(3)), mo, d)
            except ValueError:
                return anchor
        return _resolve_yearless(d, mo, anchor)
    # Month name before the day: "April 12th", "March 12, 2024", "Jan 1
    # 2027", "jan 1st 2027", "January 1st, 2027". Same rule: an explicit
    # year is honoured as written; only a year-less date rolls back.
    for m in re.finditer(r"\b([a-z]+)\s+(\d{1,2})(?!\d)(?:st|nd|rd|th)?(?:\s*,?\s*(\d{4}))?", low):
        if m.group(1) not in _MONTHS or int(m.group(2)) > 31:
            continue
        d, mo = int(m.group(2)), _MONTHS[m.group(1)]
        if m.group(3) is not None:
            try:
                return date(int(m.group(3)), mo, d)
            except ValueError:
                return anchor
        return _resolve_yearless(d, mo, anchor)
    m = re.search(r"\b(?:on\s+)?(\d{1,2})(?:st|nd|rd|th)\b", low)
    if m:
        d = int(m.group(1))
        try:
            parsed = date(anchor.year, anchor.month, d)
        except ValueError:
            return anchor
        if parsed <= anchor:
            return parsed
        prev_month = anchor.month - 1 if anchor.month > 1 else 12
        prev_year = anchor.year if anchor.month > 1 else anchor.year - 1
        try:
            return date(prev_year, prev_month, d)
        except ValueError:
            return anchor
    # "today" is the day of speaking, not the anchor — it never moves
    # to the message's explicit date.
    if re.search(r"\btoday\b", low):
        return today
    return anchor


def _is_forward_looking(low: str) -> bool:
    """Does the message talk about days ahead ('tomorrow', 'the next
    day', 'next week', 'next Monday')? A forward-looking message's
    year-less dates are the current-year occurrence — the narrative is
    about days to come, so '10th dec' said on 6 Dec is this year's
    10 Dec, not last year's."""
    return bool(
        re.search(r"\btomorrow\b", low)
        or re.search(r"\b(?:the\s+)?next\s+day\b", low)
        or re.search(r"\bnext\s+week\b", low)
        or re.search(r"\bnext\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", low)
    )


def _explicit_dates(low: str, today: date, forward_looking: bool = False) -> list[date]:
    """Every absolute (non-relative) date written in the text, so a
    message's own dates can anchor its relative ones. 'Yesterday' and
    'tomorrow' are not explicit dates — they are resolved against the
    anchor this returns. A year-less date normally rolls back a year
    when it would land in the future (the same rule as _extract_date),
    unless the message is forward-looking (see _is_forward_looking)."""
    out: list[date] = []
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", low)
    if m:
        try:
            out.append(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})", low)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        try:
            out.append(date(y, mo, d))
        except ValueError:
            pass
    for m in re.finditer(r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]+)(?:\s+(\d{4}))?", low):
        if m.group(2) not in _MONTHS or int(m.group(1)) > 31:
            continue
        d, mo = int(m.group(1)), _MONTHS[m.group(2)]
        if m.group(3) is not None:
            try:
                out.append(date(int(m.group(3)), mo, d))
            except ValueError:
                pass
        else:
            out.append(_resolve_yearless(d, mo, today, allow_future=forward_looking))
    for m in re.finditer(r"\b([a-z]+)\s+(\d{1,2})(?!\d)(?:st|nd|rd|th)?(?:\s*,?\s*(\d{4}))?", low):
        if m.group(1) not in _MONTHS or int(m.group(2)) > 31:
            continue
        d, mo = int(m.group(2)), _MONTHS[m.group(1)]
        if m.group(3) is not None:
            try:
                out.append(date(int(m.group(3)), mo, d))
            except ValueError:
                pass
        else:
            out.append(_resolve_yearless(d, mo, today, allow_future=forward_looking))
    # A bare day ("on 1st") is an explicit date too — but only when no
    # month follows it; "20th dec" is already covered by the day+month
    # loop above, and must not also count as a bare "20th" in the
    # current month.
    m = re.search(r"\b(?:on\s+)?(\d{1,2})(?:st|nd|rd|th)\b", low)
    following = re.match(r"\s+(?:of\s+)?([a-z]+)\b", low[m.end():]) if m else None
    if m and (following is None or following.group(1) not in _MONTHS):
        d = int(m.group(1))
        try:
            parsed = date(today.year, today.month, d)
        except ValueError:
            parsed = None
        if parsed is not None:
            if forward_looking or parsed <= today:
                out.append(parsed)
            else:
                prev_month = today.month - 1 if today.month > 1 else 12
                prev_year = today.year if today.month > 1 else today.year - 1
                try:
                    out.append(date(prev_year, prev_month, d))
                except ValueError:
                    pass
    return out


def _extract_payee(text: str) -> str | None:
    """Who the money was with: a name, or a relation word (Dad, Mom…)."""
    low = text.lower()
    # "<Name> gave" / "<Name> lent" / "<relation> gave" — who the money
    # was with. "I" is never a payee ("I gave ₹5000 to charity" is not
    # money with "I").
    m = re.search(r"\b([A-Za-z]+)\s+(gave|lent|loaned)\b", text, re.IGNORECASE)
    if m:
        word = m.group(1)
        if word.lower() == "i":
            pass
        elif word.lower() in _RELATION_WORDS or word[0].isupper():
            return word.capitalize() if word.lower() in _RELATION_WORDS else word
    for prep in ("from", "to", "at"):
        # The name stops at "for"/"as"/"on"/"in" — "to mom on her
        # birthday" is money with Mom, not with "Mom On Her".
        m = re.search(rf"\b{prep}\s+([A-Za-z][A-Za-z ]{{1,30}}?)(?:\s+for|\s+as|\s+on\b|\s+in\b|\s*,|\s*$)", text, re.IGNORECASE)
        if not m:
            continue
        candidate = m.group(1).strip()
        first = candidate.split()[0]
        if first.lower() in _PAYEE_STOPWORDS:
            continue
        # Accept a capitalised name, a relation word, or a short proper name.
        if first[0].isupper() or first.lower() in _RELATION_WORDS:
            return " ".join(w.capitalize() for w in candidate.split()[:3])
    return None


def _stem_pattern(phrase: str) -> str:
    """Regex for a keyword phrase. Multi-word phrases match whole words.
    Single words match the stem plus only a small set of real suffixes
    ("s", "es", "ing", "ed", "al", "als", "er", "ers") — so "car" never
    matches "card" (a credit card is not a car) and "bus" never matches
    "business", while "rent" still matches "rentals" and "freelanc"
    still matches "freelancing"."""
    if " " in phrase:
        # Allow a trailing plural "s" on the last word ("mutual funds",
        # "school fees", "credit card bills").
        return r"(?<!\w)" + re.escape(phrase) + r"s?(?!\w)"
    return r"(?<!\w)" + re.escape(phrase) + r"(?:s|es|ing|ed|al|als|er|ers)?(?!\w)"


def _detect_direction(low: str, payee: str | None = None) -> tuple[str | None, str]:
    """Direction of the money. Bare "got" is NOT an income signal on its
    own — "got medicine from the pharmacy" is a purchase. It counts only
    when followed by an amount ("got ₹5000", "got 4000") or when the money
    came from a person ("got money from Dad")."""
    income_hits = [s for s in INCOME_SIGNALS if s in low]
    expense_hits = [s for s in EXPENSE_SIGNALS if s in low]
    # "win" only counts as a whole word ("Lottery win") — never inside
    # "window" or "winter". "emi" the same ("premium" is not an EMI).
    if re.search(r"\bwin\b", low):
        income_hits.append("win")
    if re.search(r"\bemi\b", low):
        expense_hits.append("emi")
    # "pension" as a whole word only — it hides inside "suspension",
    # and a car suspension repair is an expense, not income.
    if re.search(r"\bpension\b", low):
        income_hits.append("pension")
    # Word-boundary signals that must never match inside another word:
    # "deposit" (but a security deposit is money OUT), "dividend" (but
    # dividend tax is money OUT), "tip" (but "stock tips" is advice and
    # "multiple" is not a tip at all), "fine"/"challan"/"penalty"
    # (but "I'm fine" is not a fine at all).
    if re.search(r"\bdeposit\w*\b", low) and "security deposit" not in low:
        income_hits.append("deposit")
    if re.search(r"\bdividend\w*\b", low) and "dividend tax" not in low:
        income_hits.append("dividend")
    if re.search(r"\b(tip|tipped|tipping)\b", low):
        expense_hits.append("tip")
    if re.search(r"\bchallan\b", low) or re.search(r"\bpenalty\b", low):
        expense_hits.append("fine")
    elif re.search(r"\bfine\b", low) and re.search(
            r"\b(paid|pay|got|charged|deducted|imposed)\b", low):
        expense_hits.append("fine")
    # Tax: "income tax" is money out even though it contains the word
    # "income" (an income signal), and GST is money out too — but a
    # tax or GST refund is money back in, so refunds are checked first.
    if re.search(r"\b(tax|gst)\b.{0,20}\brefund\b", low) or re.search(
            r"\brefund\b.{0,20}\b(tax|gst)\b", low):
        return "income", "a tax refund was received"
    if "income tax" in low or re.search(r"\bgst\b", low):
        return "expense", "tax was paid"
    if "got" in low:
        # "got" counts as income when the money itself follows it — a
        # currency mark, a digit, or an amount in words ("got a lakh",
        # "got two lakhs") — or when it came from a person ("got money
        # from Dad"). "got medicine from the pharmacy" is a purchase.
        if ("got paid" in low
                or re.search(r"\bgot\s*(₹|\$|€|£|₪|rs\.?|inr|[\d])", low)
                or re.search(
                    r"\bgot\s+(a|an|one|two|three|four|five|six|seven|eight|nine|ten)"
                    r"\s+(lakh|lakhs|crore|crores|thousand|thousands|hundred)\b", low)
                or (payee and "from" in low)):
            income_hits.append("got")
    # "X gave" (someone gave to me) is income; "I gave" is an expense.
    if re.search(r"\bgave\b", low):
        if re.search(r"\bi\s+gave\b", low):
            if "gave me" not in low:
                return "expense", "you gave the money to someone"
        if "gave me" in low:
            return "income", "someone gave the money to you"
        if re.search(r"\b\w+\s+gave\b", low):
            return "income", "someone gave the money to you"
        # "gave 1000 to mom" / "gave 1000 mom" / "gave 1000 2 mom" —
        # giving to a person is money out. (A person BEFORE "gave" —
        # "dad gave" — is income, handled by the check above.)
        if re.search(
                r"\bgave\b.{0,30}?\b(mom|mum|dad|father|mother|sister|brother|"
                r"friend|wife|husband|uncle|aunt|cousin|son|daughter)\b", low):
            return "expense", "you gave the money to someone"
    # Giving vs receiving a gift — the same word, opposite directions.
    # "gifted 2000 to my sister" and "bought a gift for mom" are money
    # out; "received a gift" and "deposit 1000 gift" are money in.
    # "gift" is deliberately NOT an income substring signal, so a bare
    # "bought a gift from the mall" still reads as an expense.
    if "gift" in low:
        if re.search(r"\b(gifted|gifting)\b", low) and "received" not in low:
            return "expense", "you gave a gift to someone"
        if re.search(r"\bgift\s+for\b", low):
            return "expense", "you gave a gift to someone"
        if "gift card" in low:
            if "received" in low:
                return "income", "a gift card was received"
            return "expense", "you bought a gift card"
        if re.search(r"\b(received|deposit\w*|credited|got)\b", low):
            return "income", "a gift was received"
    if "birthday" in low and re.search(r"\b(received|deposit\w*|credited|got)\b", low):
        return "income", "birthday money was received"
    # A donation coming IN ("received a donation") is income — the
    # "donat" expense signal must not win over it.
    if re.search(r"\bdonat\w*\s+received\b", low) or re.search(
            r"\breceived\b.{0,30}\bdonat\w*\b", low):
        return "income", "a donation was received"
    # Money coming back: a loan repaid to you, a sale, investment
    # returns, interest from an account, money from someone, job pay.
    if re.search(r"\breturn\w*\b.{0,40}\bto me\b", low):
        return "income", "money was returned to you"
    if re.search(r"\b(got back|paid me back|gave me back|paid back to me)\b", low):
        return "income", "money was paid back to you"
    if re.search(r"\b(repaid|repay)\b.{0,25}\bto me\b", low):
        return "income", "a loan was repaid to you"
    if re.search(r"\bsale of\b", low):
        return "income", "something was sold"
    if re.search(r"\binvestment returns?\b", low):
        return "income", "investment returns"
    if re.search(r"\binterest (from|received|credited)\b", low):
        return "income", "interest was received"
    _money_from = re.search(r"\bmoney from\s+([a-z]+)", low)
    if _money_from and _money_from.group(1) not in {
            "savings", "bank", "account", "atm", "wallet", "fd",
            "deposit", "salary", "business", "work", "shop", "store"}:
        return "income", "money came from someone"
    if re.search(r"\b(job|work)\s+pay\b", low):
        return "income", "pay from a job"
    # Money going back out: returning money you owed someone.
    if re.search(r"\breturn\w*\b.{0,20}?\d.{0,20}\bto\s+(?!me\b)[a-z]", low):
        return "expense", "money returned to someone"
    if re.search(r"\bi\s+(paid|gave)\b.{0,20}\bback\b", low):
        return "expense", "you paid money back to someone"
    # The amount often sits between the verb and the destination
    # ("transferred ₹5000 to me"), so these are patterns, not substrings.
    if re.search(r"\b(transferred|transfer|sent|moved|move)\b.{0,40}\bto me\b", low):
        return "income", "it sounds like money coming in (transferred to me)"
    if re.search(r"\b(transferred|transfer|sent|gave|moved|move)\b.{0,40}\bto\s+(?!me\b)[a-z]", low):
        return "expense", "it sounds like money going out (sent to someone)"
    # Taking money OUT of an investment is income, not an expense:
    # "withdrew ₹20,000 from FD", "withdrew from my mutual fund".
    # (Withdrawing from an ATM is a transfer, and the transfer check runs
    # before this; a bare "withdrew ₹5000" stays an expense.)
    if re.search(r"\b(withdrew|withdraw\w*)\b", low) and re.search(
            r"\b(fd|rd|ppf|nps|epf|nsc|sukanya|mutual fund|sip|etf|bond|gold|"
            r"shares?|stocks?|crypto|bitcoin|investment|zerodha|groww|"
            r"upstox|angel one|paytm money|etmoney)\b", low):
        return "income", "it sounds like money coming back from an investment"
    # "Consulting fee received" / "payment received" is money coming in —
    # even though "fee" alone is an expense word. A bare "bill received"
    # is not covered: a bill that arrived is still a bill to pay.
    if re.search(r"\b(fee|payment|salary|refund|amount)\s+received\b", low):
        return "income", "a fee/payment was received"
    # Bank-narration markers: "NEFT Dr-..." is a debit (money out),
    # "UPI Cr-..." is a credit (money in). "cr" after a number is a
    # crore, not a credit — "2 cr" must never read as income.
    if re.search(r"\bdr\b", low) and not re.search(r"\bcr\b", low):
        return "expense", "debit (Dr) in the bank narration"
    if re.search(r"(?<!\d\s)\bcr\b", low):
        return "income", "credit (Cr) in the bank narration"
    if income_hits and not expense_hits:
        return "income", f"it sounds like money coming in ({income_hits[0]})"
    if expense_hits and not income_hits:
        return "expense", f"it sounds like money going out ({expense_hits[0]})"
    if income_hits and expense_hits:
        return None, "the sentence has both income and expense words"
    # Last resort: a near-miss of a key direction word ("recived" ~ "received").
    fuzzy_direction, fuzzy_note = _fuzzy_direction(low)
    if fuzzy_direction:
        return fuzzy_direction, f"it sounds like money {'coming in' if fuzzy_direction == 'income' else 'going out'} ({fuzzy_note})"
    return None, "I could not tell whether this is money in or money out"


def _detect_liability(low: str, payee: str | None) -> tuple[str | None, str | None]:
    """Taking on debt: "took a loan", "borrowed from Dad", "home loan",
    "credit card due". An EMI *payment* is an expense, never a liability,
    and repaying a loan ("paid the home loan", "loan repayment this month")
    is an expense too — so any sentence with "emi" or "repay", or "paid"
    without a taking verb, is excluded.
    "Took" on its own is not enough: "took a taxi ... paid by credit
    card" is a taxi ride, not a loan — there must be a loan word, a
    "credit card due/bill", or a person the money was taken from."""
    # Someone lent money TO me — I owe them ("Ravi lent me 3000",
    # "Mom lent me 5000"). That is a liability, the mirror of lending
    # money out (which is an asset — see _detect_lent).
    if re.search(r"\b(lend|lent|loaned)\b.{0,25}\bme\b", low):
        if payee:
            return "loan", f"Loan from {payee}"
        return "loan", "Loan"
    if "emi" in low or "repay" in low:
        return None, None
    # Word-boundary match: "owe" must not fire inside "power", "took"
    # must not fire inside "mistook".
    taking = re.search(r"\b(took|borrowed|borrow|owe|owed|owing)\b", low) is not None
    loan_word = (
        "loan" in low or "borrow" in low or "owe" in low or "owed" in low
        or "owing" in low
        or re.search(r"\bcredit\s+card\s+(due|outstanding|bill)\b", low) is not None
    )
    if not (loan_word or (taking and payee)):
        return None, None
    if "paid" in low and not taking:
        return None, None
    if "home loan" in low or "house loan" in low or "mortgage" in low:
        return "mortgage", "Home loan"
    if "car loan" in low:
        return "loan", "Car loan"
    if "bike loan" in low or "two wheeler loan" in low or "two-wheeler loan" in low:
        return "loan", "Bike loan"
    if "gold loan" in low:
        return "loan", "Gold loan"
    if "loan against property" in low:
        return "loan", "Loan against property"
    if "loan against" in low:
        return "loan", "Loan"
    if "overdraft" in low:
        return "loan", "Overdraft"
    if "personal loan" in low:
        return "loan", "Personal loan"
    if "education loan" in low:
        return "loan", "Education loan"
    if "business loan" in low:
        return "loan", "Business loan"
    if "credit card" in low:
        return "credit_card", "Credit card"
    if payee:
        return "loan", f"Loan from {payee}"
    return "loan", "Loan"


_CRYPTO_NAMES = {"btc": "Bitcoin", "eth": "Ethereum", "usdt": "USDT",
                 "shiba inu": "Shiba Inu"}

# Words that can never be part of a company/scheme name after "at"/"in"
# ("invested 1 lakh at Infosys" -> Infosys; "invested in gold" is caught
# by the noun patterns before this runs).
_COMPANY_STOPWORDS = {
    "lakh", "lakhs", "crore", "crores", "thousand", "thousands", "hundred",
    "rupees", "rupee", "rs", "inr", "month", "months", "year", "years",
    "for", "the", "a", "an", "my", "this", "that", "and", "per",
    "fund", "funds", "stocks", "shares", "stock", "share", "gold", "silver",
    "bonds", "bond", "fd", "rd", "sip", "etf", "mutual", "index",
}
_COMPANY_ACRONYMS = {
    "sbi", "hdfc", "icici", "nse", "bse", "nifty", "sensex", "tcs", "ppf",
    "nps", "fd", "rd", "mf", "sip", "etf", "ulip", "upi", "neft", "imps",
    "itc", "lt", "sbi", "rbi", "lic", "hcl", "wipro", "epf", "nsc", "ssy",
    "uti", "idfc", "kotak", "axis", "pnb", "bob",
}


def _extract_investment_company(low: str) -> str | None:
    """The company or scheme an investment went into: "invested 1 lakh at
    infosys" -> Infosys, "invested in Tata Motors" -> Tata Motors,
    "invested in SBI Bluechip" -> SBI Bluechip. Words after "at"/"in"
    following an invest verb, with amount words and investment nouns
    filtered out. Title-cased, with known acronyms upper-cased."""
    m = re.search(
        r"\b(?:invest(?:ed|ing|ment)?|put|parked?)\b.{0,40}?\b(?:at|in)\s+"
        r"([a-z][a-z0-9&]+(?:\s+[a-z][a-z0-9&]+){0,2})", low)
    if not m:
        return None
    words = [w for w in m.group(1).split() if w not in _COMPANY_STOPWORDS
             and not w.isdigit()]
    if not words:
        return None
    return " ".join(
        w.upper() if w in _COMPANY_ACRONYMS else w.capitalize() for w in words)


# Words that are never part of a company name at the START of the
# words before an investment noun ("bought reliance shares" is
# Reliance, not "Bought Reliance"; "bought 10 shares" has no company).
_COMPANY_LEAD_STOP = {
    "bought", "buy", "buying", "purchased", "purchase", "purchasing",
    "invested", "invest", "investing", "got", "paid", "pay", "sold", "sell",
    "the", "a", "an", "my", "some", "few", "all", "more", "of", "in", "at",
    "for", "and", "to", "on", "with", "from", "by", "per",
}


def _company_before(low: str, noun_start: int) -> str | None:
    """Company words right before an investment noun, typed in lowercase:
    "bought reliance shares" -> "Reliance", "bought tata motors shares"
    -> "Tata Motors". A leading verb or filler is never part of the
    company, and a number never is ("bought 10 shares" has no company
    at all). At most two words — a company name, not the whole sentence."""
    words: list[str] = []
    for w in reversed(low[:noun_start].strip().split()):
        if w in _COMPANY_LEAD_STOP or w.isdigit():
            break
        words.append(w)
        if len(words) == 2:
            break
    words.reverse()
    if not words:
        return None
    return " ".join(
        w.upper() if w in _COMPANY_ACRONYMS else w.capitalize() for w in words)


def _extract_investment_name(raw: str, low: str) -> str | None:
    """The security that was bought, for the asset's name: "Apple stocks",
    "Bitcoin", "SBI mutual fund", "Fixed deposit", "SIP". Falls back to
    None (the caller then uses the plain noun)."""
    m = re.search(r"\b(bitcoin|ethereum|dogecoin|solana|ripple|litecoin|btc|eth|"
                  r"cardano|polygon|chainlink|avalanche|usdt|tether|shiba inu)\b", low)
    if m:
        return _CRYPTO_NAMES.get(m.group(1), m.group(1).capitalize())
    m = re.search(
        r"\b(\d+)\s+shares?\s+of\s+([A-Z][A-Za-z0-9&]+(?:\s+[A-Z][A-Za-z0-9&]+)?)",
        raw)
    if m:
        return f"{m.group(2)} shares"
    m = re.search(
        r"\bshares?\s+of\s+([A-Z][A-Za-z0-9&]+(?:\s+[A-Z][A-Za-z0-9&]+)?)", raw)
    if m:
        return f"{m.group(1)} shares"
    # The same, typed in lowercase ("bought shares of reliance").
    m = re.search(
        r"\bshares?\s+of\s+([a-z]{2,}(?:\s+[a-z]{2,})?)\b", low)
    if m:
        words = m.group(1).split()
        while words and words[0] in _COMPANY_LEAD_STOP:
            words = words[1:]
        if words:
            company = " ".join(
                w.upper() if w in _COMPANY_ACRONYMS else w.capitalize()
                for w in words)
            return f"{company} shares"
    m = re.search(
        r"\b([A-Z][A-Za-z0-9&]+(?:\s+[A-Z][A-Za-z0-9&]+)?)\s+(stocks|shares|stock|share|equity)\b",
        raw)
    if m:
        return f"{m.group(1)} {m.group(2).lower()}"
    # The same company name, typed in lowercase ("bought reliance
    # shares", "bought tata motors shares") — the Title Case patterns
    # above cannot see it, so take the words right before the noun.
    m = re.search(r"\b(shares|stocks|stock|share|equity)\b", low)
    if m:
        company = _company_before(low, m.start())
        if company:
            return f"{company} {m.group(1).lower()}"
    m = re.search(
        r"\b([A-Z][A-Za-z0-9&]+(?:\s+[A-Z][A-Za-z0-9&]+)?)\s+(mutual fund|index fund)\b",
        raw)
    if m:
        return f"{m.group(1)} {m.group(2).lower()}"
    m = re.search(r"\b(mutual fund|index fund)\b", low)
    if m:
        company = _company_before(low, m.start())
        if company:
            return f"{company} {m.group(1)}"
    m = re.search(
        r"\bsip\s+(?:for|in|of)\s+([A-Z][A-Za-z0-9&]+(?:\s+[A-Z][A-Za-z0-9&]+)?)",
        raw, re.IGNORECASE)
    if m:
        return f"{m.group(1)} SIP"
    m = re.search(
        r"\b([A-Z][A-Za-z0-9&]+(?:\s+[A-Z][A-Za-z0-9&]+)?)\s+sip\b", raw, re.IGNORECASE)
    if m and m.group(1).lower() not in ("monthly", "my", "a", "the", "paid", "started"):
        return f"{m.group(1)} SIP"
    if "sovereign gold bond" in low:
        return "Sovereign gold bond"
    if "gold bond" in low:
        return "Gold bonds"
    if "jewellery" in low or "jewelry" in low:
        return "Jewellery"
    # A company or scheme after "at"/"in": "invested 1 lakh at infosys"
    # -> Infosys, "invested in Tata Motors" -> Tata Motors.
    company = _extract_investment_company(low)
    if company:
        return company
    # Government savings schemes, by name.
    if "sukanya" in low:
        return "Sukanya Samriddhi"
    if re.search(r"\bnsc\b", low):
        return "NSC"
    if re.search(r"\bepf\b", low):
        return "EPF"
    if re.search(r"\bssy\b", low):
        return "Sukanya Samriddhi"
    if re.search(r"\bscss\b", low):
        return "Senior Citizen Savings Scheme"
    if "kisan vikas patra" in low or re.search(r"\bkvp\b", low):
        return "Kisan Vikas Patra"
    if re.search(r"\breit\b", low):
        return "REIT"
    if re.search(r"\binvit\b", low):
        return "InvIT"
    if "fixed deposit" in low or re.search(r"\bfd\b", low):
        return "Fixed deposit"
    if "recurring deposit" in low or re.search(r"\brd\b", low):
        return "Recurring deposit"
    if re.search(r"\bppf\b", low):
        return "PPF"
    if re.search(r"\bnps\b", low):
        return "NPS"
    if re.search(r"\bulip\b", low):
        return "ULIP"
    if "sip" in low:
        return "SIP"
    if "mutual fund" in low or re.search(r"\bmf\b", low):
        return "Mutual fund"
    if "index fund" in low:
        return "Index fund"
    # A named ETF keeps its name ("Gold ETF", "Nifty ETF") — a bare
    # "ETF" is the only case that stays generic.
    m = re.search(r"\b(gold|silver|nifty|sensex)\s+etf\b", low)
    if m:
        return f"{m.group(1).capitalize()} ETF"
    m = re.search(r"\b([a-z]{2,})\s+etf\b", low)
    if m and m.group(1) not in ("an", "the", "my", "a", "one"):
        return f"{m.group(1).capitalize()} ETF"
    if re.search(r"\betf\b", low):
        return "ETF"
    if "gold" in low:
        return "Gold"
    if "silver" in low:
        return "Silver"
    return None


def _detect_lent(low: str, raw: str, payee: str | None) -> tuple[str | None, str | None, str | None]:
    """Lending money to someone: "lent ₹3000 to Ravi", "lent 5000 to my
    brother", "I lent Ravi 3000". The money is now owed TO you, so it is
    an ASSET (a receivable) — the mirror of "borrowed from Dad", which
    is a liability. Someone lending TO me ("Ravi lent me 3000") is a
    liability instead, and _detect_liability handles that first, so this
    returns nothing for it. Returns (kind, name, person)."""
    if not re.search(r"\b(lent|lend|lending|loaned)\b", low):
        return None, None, None
    if re.search(r"\b(lend|lent|loaned)\b.{0,25}\bme\b", low):
        return None, None, None
    # Getting lent money BACK is income, not a new loan out ("got back
    # the money I lent to Ravi", "Ravi paid me back").
    if re.search(r"\b(got back|paid me back|gave me back|paid back to me)\b", low):
        return None, None, None
    if re.search(r"\breturn\w*\b.{0,40}\bto me\b", low):
        return None, None, None
    if re.search(r"\b(repaid|repay)\b.{0,25}\bto me\b", low):
        return None, None, None
    person = payee
    if not person:
        m = re.search(
            r"\bto\s+my\s+(dad|mom|mum|father|mother|brother|sister|friend|wife|husband|"
            r"son|daughter|uncle|aunt|cousin|colleague|boss|neighbour|neighbor)\b", low)
        if m:
            person = m.group(1).capitalize()
        else:
            m = re.search(r"\b(?:lent|loaned)\s+(?:to\s+)?([A-Z][a-z]+)\b", raw)
            if m:
                person = m.group(1)
            else:
                m = re.search(r"\bto\s+([A-Z][a-z]+)\b", raw)
                if m:
                    person = m.group(1)
    return "loan", f"Loan to {person}" if person else "Loan given", person


def _detect_asset(low: str, raw: str) -> tuple[str | None, str | None]:
    """Buying a durable thing: "bought a car", "bought a flat", "bought
    gold" — and buying an investment: "bought Apple stocks", "paid ₹5000
    SIP", "invested in mutual funds", "invested 1 lakh at Infosys"
    (an invest verb with a company/scheme is an investment asset even
    when no investment noun is named). Maintenance and running costs
    ("car service", "car wash", "car insurance", "petrol") are expenses,
    not assets — any blocker word in the sentence disables asset
    detection. Selling ("sold my bitcoin") is income, never an asset.
    The blocker check runs AFTER the noun match, on the sentence with
    the matched noun phrase removed — so "washing machine" (an asset)
    does not trip on the "washing" blocker, while "car wash" still does
    ("car" removed, "wash" remains)."""
    best: tuple[str, str, int] | None = None
    for kind, nouns in _ASSET_NOUNS.items():
        for noun, weight in nouns:
            m = re.search(_stem_pattern(noun), low)
            if not m:
                continue
            # An accessory is not the device: "laptop charger", "phone
            # case" and "tablet stand" are expenses, not assets.
            if noun in ("laptop", "phone", "computer", "tv", "tablet", "smartphone"):
                after = low[m.end():].strip()
                nxt = after.split()[0].strip(",") if after else ""
                if nxt in ("charger", "case", "cover", "stand", "cable",
                           "adapter", "protector", "guard", "screen"):
                    continue
            if best is None or weight > best[2]:
                best = (kind, noun, weight)
    if best is None:
        # No investment noun was named, but the verb is investing:
        # "invested 1 lakh at Infosys", "invested ₹20000 in Tata Motors".
        # The company/scheme after "at"/"in" is the asset's name. The
        # bare NOUN "investment" is not enough on its own — "Investment
        # returns 1500 USD" is income (money the investment paid out),
        # not a new purchase. Only the verb forms (or "investment of",
        # as in "made an investment of ₹50000") count as buying.
        if any(re.search(rf"(?<!\w){re.escape(b)}(?!\w)", low) for b in _ASSET_BLOCKERS):
            return None, None
        if re.search(r"\b(invest|invested|investing)\b", low) or re.search(
                r"\binvestment of\b", low):
            if any(re.search(rf"(?<!\w){re.escape(b)}(?!\w)", low)
                   for b in _INVESTMENT_BLOCKERS):
                return None, None
            company = _extract_investment_company(low)
            return "investment", company or "Investment"
        # Putting money into a broker is buying an investment, not
        # spending it ("added ₹5000 to Zerodha", "transferred ₹5000
        # to Groww", "moved ₹10000 to Upstox"). Taking money OUT of a
        # broker ("from Zerodha") is not a purchase — the direction
        # check reads it as money coming back. Paying a broker for
        # advice or charges ("Zerodha brokerage") is an expense, not
        # the investment itself.
        for broker in _BROKERS:
            if re.search(rf"(?<!\w){re.escape(broker)}(?!\w)", low):
                if re.search(rf"\bfrom\s+{re.escape(broker)}\b", low):
                    return None, None
                if any(re.search(rf"(?<!\w){re.escape(b)}(?!\w)", low)
                       for b in _INVESTMENT_BLOCKERS):
                    return None, None
                if re.search(
                        r"\b(add\w*|transfer\w*|mov\w*|deposit\w*|put|"
                        r"park\w*|invest\w*|paid|pay)\b", low):
                    return "investment", " ".join(
                        w.upper() if w in _COMPANY_ACRONYMS else w.capitalize()
                        for w in broker.split())
        return None, None
    kind, noun, _weight = best
    nounless = re.sub(_stem_pattern(noun), " ", low, count=1)
    if any(re.search(rf"(?<!\w){re.escape(b)}(?!\w)", nounless) for b in _ASSET_BLOCKERS):
        return None, None
    has_purchase_verb = any(
        re.search(rf"(?<!\w){re.escape(v)}\w*", low) for v in _PURCHASE_VERBS)
    if not has_purchase_verb:
        # A SIP payment or a paid-for investment is still buying the
        # investment ("paid ₹5000 SIP", "paid ₹2000 for mutual fund",
        # "put ₹50000 into mutual funds", "parked 2 lakhs in FD") — but
        # only for investment nouns, never for cars or flats. Same for
        # opening / starting / depositing into one ("opened a fixed
        # deposit", "started an RD", "deposited ₹150000 in PPF",
        # "contributed ₹50000 to NPS", "NPS contribution").
        if kind != "investment" or not re.search(
                r"\b(paid|sip|open\w*|start\w*|deposit\w*|contribut\w*|"
                r"put|park\w*|invest\w*)\b", low):
            return None, None
        # Taking money OUT of an investment is not buying it ("paid
        # ₹5000 as EPF withdrawal", "withdrew from my mutual fund") —
        # the direction check reads it as income instead.
        if re.search(r"\bwithdraw\w*\b", low):
            return None, None
    if kind == "investment":
        if any(re.search(rf"(?<!\w){re.escape(b)}(?!\w)", low)
               for b in _INVESTMENT_BLOCKERS):
            return None, None
        return kind, _extract_investment_name(raw, low) or noun.capitalize()
    # Brand names show as the plain device ("bought an iPhone" -> Phone).
    _DEVICE_NAMES = {"iphone": "Phone", "ipad": "Tablet", "galaxy": "Phone"}
    return kind, _DEVICE_NAMES.get(noun, noun.capitalize())


def _detect_transfer(low: str) -> bool:
    """Moving money between your own places: "moved ₹10,000 to savings",
    "transferred to my other account", "topped up my wallet", "withdrew
    ₹5000 from the ATM" (bank to cash in hand), "deposited ₹5000 in the
    bank" (cash into the bank). "Transferred to me" is income and
    "transferred to Dad" is an expense — those are not transfers."""
    if "to me" in low:
        return False
    if re.search(r"\b(top up|topped up)\b", low):
        return any(d in low for d in _TRANSFER_DESTINATIONS)
    if re.search(r"\b(withdrew|withdraw\w*|withdrawal)\b", low):
        return any(d in low for d in ("atm", "cash"))
    # Putting cash into the bank is moving money between your own places.
    # (Depositing into an investment — PPF, FD — is an asset, and the
    # asset check runs before this, so it never reaches here.)
    if re.search(r"\b(deposit\w*)\b", low):
        return any(d in low for d in ("bank", "savings", "savings account", "my account"))
    m = re.search(r"\b(moved|transferred|transfer|shifted|move|sent)\b", low)
    if not m:
        return False
    # The destination can follow the amount with no "to"/"into" at all —
    # terse notes say "transfer 1000 savings", not "transfer 1000 to
    # savings". A destination after the verb is enough — but "from
    # savings" is the SOURCE, not the destination ("transferred ₹5000 to
    # Dad from my savings account" is money to Dad, not a transfer).
    rest = low[m.end():]
    rest = re.sub(
        r"\bfrom\s+(savings|my account|my other account|wallet|bank account|"
        r"fixed deposit|fd)\b", " ", rest)
    if any(d in rest for d in _TRANSFER_DESTINATIONS):
        return True
    # Moving money to your own account at a named bank ("moved ₹10000
    # to HDFC", "transferred ₹5000 to my SBI account") is a transfer
    # too — but only when nothing says it is a payment: an EMI, a loan,
    # a bill or a premium going to a bank is money out, not a transfer.
    if not re.search(r"\b(emi|loan|bill|payment|premium|due|repay)\b", low):
        if any(re.search(rf"(?<!\w){re.escape(b)}(?!\w)", rest)
               for b in _BANK_NAMES):
            return True
    return False


def _score_categories(low: str, kind: str, db: Session, workspace_id: str) -> list[tuple[str, int]]:
    """Score every category by its keyword hits. Workspace categories
    (their stored keywords) are scored too, so categories the user already
    has win over these defaults. Returns [(category, score)] best first."""
    scores: dict[str, int] = {}
    if db is not None:
        for cat in db.query(Category).filter(
            Category.workspace_id == workspace_id, Category.kind == kind
        ).all():
            for kw in cat.keywords or []:
                if kw.lower() in low:
                    scores[cat.name] = scores.get(cat.name, 0) + 2
    table = INCOME_KEYWORDS if kind == "income" else EXPENSE_KEYWORDS
    for name, keywords in table.items():
        for phrase, weight in keywords:
            # "party" is a celebration — but "third party" is a person
            # or a company being paid, not entertainment.
            if phrase in ("party", "parties") and "third party" in low:
                continue
            if re.search(_stem_pattern(phrase), low):
                scores[name] = scores.get(name, 0) + weight
    for name, keywords in _SUBSTRING_KEYWORDS.items():
        if (kind == "income" and name in INCOME_KEYWORDS) or (
                kind == "expense" and name in EXPENSE_KEYWORDS):
            for stem, weight in keywords:
                if stem in low:
                    scores[name] = scores.get(name, 0) + weight
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)


def _match_member(low: str, db: Session, workspace_id: str) -> tuple[str | None, str | None]:
    """If a workspace member's name appears in the sentence, the entry
    belongs to them (joint/business workspaces)."""
    if db is None:
        return None, None
    try:
        from app.models import WorkspaceMember
        members = db.query(WorkspaceMember).filter(
            WorkspaceMember.workspace_id == workspace_id
        ).all()
    except Exception:
        return None, None
    for m in members:
        name = (m.name or "").strip()
        if not name:
            continue
        first = name.split()[0].lower()
        if len(first) >= 3 and re.search(rf"(?<!\w){re.escape(first)}(?!\w)", low):
            return m.id, name
    return None, None


# Things that can be donated without money changing hands — a donation
# of one of these with no amount is not a money entry ("donated blood").
_NON_MONEY_DONATION_WORDS = (
    "blood", "clothes", "clothing", "books", "food", "hair", "organ",
    "organs", "plasma", "toys", "furniture", "blanket", "blankets",
    "shoes", "kidney", "platelets",
)


# --- Percentages, fractions and multipliers: "20% of the remaining
# amount", "half of 50000", "twice as much" ---------------------------
# A percentage is an amount only once its base is known. The base can
# be written in the same piece ("25% of 40000"), named ("20% of my
# salary"), the running remainder ("20% of the rest"), the previous
# entry ("10% of that"), or the frozen base of an "of the remaining
# amount" clause (plain percentages in ONE such list share the base
# the remainder had when the clause began). A percentage with no
# resolvable base is never guessed — the parser asks instead.


def _fmt_inr(amount: Decimal) -> str:
    """Indian grouping, no currency mark: 50000 -> '50,000',
    100000 -> '1,00,000'."""
    n = int(amount)
    s = str(abs(n))
    if len(s) <= 3:
        out = s
    else:
        last3 = s[-3:]
        rest = s[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        out = ",".join(reversed(parts)) + "," + last3
    return ("-" if n < 0 else "") + out


def _round_rupees(value: Decimal) -> Decimal:
    """Money is whole rupees: a third of ₹50,000 is ₹16,667."""
    return value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")

# Fraction words -> percent value. Multi-word forms first.
_FRACTION_PCTS: list[tuple[str, Decimal]] = [
    ("three-quarters", Decimal("75")),
    ("three quarters", Decimal("75")),
    ("two-thirds", Decimal("200") / Decimal("3")),
    ("two thirds", Decimal("200") / Decimal("3")),
    ("a third", Decimal("100") / Decimal("3")),
    ("one-third", Decimal("100") / Decimal("3")),
    ("one third", Decimal("100") / Decimal("3")),
    ("half", Decimal("50")),
    ("quarter", Decimal("25")),
]

# Words after which a fraction word is a quantity or a description,
# not a share of money ("half a kg", "half price", "a quarter day").
_FRACTION_NOT_MONEY = {
    "kg", "g", "gram", "grams", "litre", "litres", "liter", "liters",
    "l", "ml", "dozen", "packet", "packets", "piece", "pieces",
    "price", "off", "day", "days", "hour", "hours", "year", "years",
    "month", "months",
}


def _extract_percent(low: str) -> tuple[Decimal, str, tuple[int, int]] | None:
    """A percentage or fraction in the text: (value 0-100, label,
    span). '20%' -> (20, '20%', span); 'half' -> (50, 'half', span).
    A bare '%' number is never an amount on its own — '20% on rent'
    is not ₹20 rent. Returns None when there is no percentage or
    fraction."""
    m = _PERCENT_RE.search(low)
    if m:
        return Decimal(m.group(1)), f"{m.group(1)}%", (m.start(), m.end())
    for phrase, value in _FRACTION_PCTS:
        m = re.search(rf"\b{re.escape(phrase)}\b", low)
        if not m:
            continue
        after = low[m.end():].strip().split()
        if after and after[0] in _FRACTION_NOT_MONEY:
            continue
        if (after and after[0] in ("a", "an") and len(after) > 1
                and after[1] in _FRACTION_NOT_MONEY):
            continue
        return value, phrase, (m.start(), m.end())
    return None


_MULTIPLIER_RES = [
    (re.compile(r"\btwice\b(?:\s+as\s+much)?"), "twice"),
    (re.compile(r"\bdouble\b(?:\s+as\s+much)?"), "double"),
    (re.compile(r"\bdouble\s+the\s+amount\b"), "double"),
]


def _extract_multiplier(low: str) -> tuple[Decimal, str, tuple[int, int]] | None:
    """'twice as much' / 'double' -> (2, 'twice', span). The base is
    always the previous entry's amount — 'spent 5000 on food and
    twice as much on rent' is ₹10,000 rent."""
    for pat, label in _MULTIPLIER_RES:
        m = pat.search(low)
        if m:
            return Decimal("2"), label, (m.start(), m.end())
    return None


_EXPLICIT_BASE_RE = re.compile(
    r"\bof\s+(?:the\s+)?(?:₹\s*)?(\d[\d,]*(?:\.\d+)?)\s*"
    r"(lakh|lakhs|crore|crores|k|thousand)?\b")


def _extract_explicit_base(low: str) -> tuple[Decimal, str] | None:
    """A base amount written in the same piece: '25% of 40000' ->
    (40000, '₹40,000'); 'half of one lakh' -> (100000, '₹1,00,000').
    Returns None when the base is a name or a remainder phrase
    instead of a number."""
    m = _EXPLICIT_BASE_RE.search(low)
    if m:
        value = Decimal(m.group(1).replace(",", ""))
        if m.group(2):
            value = value * _SUFFIX_MULTIPLIER[m.group(2).lower()]
        return value, f"₹{_fmt_inr(value)}"
    m = re.search(r"\bof\b", low)
    if m:
        word = _extract_word_amount(low[m.end():])
        if word is not None:
            return word, f"₹{_fmt_inr(word)}"
    return None


# Base phrases: what a percentage is a percentage OF.
_BASE_CHAINING_RE = re.compile(
    r"\bof\s+(?:the\s+)?(?:rest|remaining|remainder)\b"
    r"|\bfrom\s+(?:the\s+)?(?:rest|remaining|remainder)\b"
    r"|\b(?:the\s+)?(?:rest|remaining|remainder)\s+of\b"
    r"|\bof\s+what'?s\s+left\b")
_BASE_THAT_RE = re.compile(r"\bof\s+(?:that|this)\b")
_BASE_NAMED_RE = re.compile(
    r"\bof\s+(?:my|the)\s+(salary|pay|income|amount|money)\b"
    r"|\bof\s+it\b")
_BASE_PHRASE_RE = re.compile(
    r"\s*of\s+(?:the\s+)?(?:rest|remaining|remainder|that|this)\b"
    r"|\s*of\s+what'?s\s+left\b"
    r"|\s*of\s+(?:my|the)\s+(?:salary|pay|income|amount|money)\b"
    r"|\s*of\s+it\b")


def _base_phrase_kind(low: str) -> str | None:
    """'chaining' (of the rest / of what's left — the NEW remainder),
    'that' (of that — the previous entry's amount), 'named' (of my
    salary / of it — the named amount), or None (a plain percentage)."""
    if _BASE_CHAINING_RE.search(low):
        return "chaining"
    if _BASE_THAT_RE.search(low):
        return "that"
    if _BASE_NAMED_RE.search(low):
        return "named"
    return None


# Phrases that open an 'of the remaining amount' clause: the plain
# percentages that follow share one base — the remainder when the
# clause began. "From the rest of it" is the same opener with the
# words in a different order ("from the rest of it spent 40% on
# rent") — the "rest" is what matters, not the preposition.
_REMAINDER_OPENER_RE = re.compile(
    r"\bof\s+the\s+remaining\s+amount\b"
    r"|\bof\s+the\s+remaining\b"
    r"|\bof\s+the\s+rest\b"
    r"|\bfrom\s+the\s+(?:rest|remaining|remainder)\b"
    r"|\b(?:the\s+)?(?:rest|remaining|remainder)\s+of\b"
    r"|\bof\s+what'?s\s+left\b"
    r"|\bof\s+the\s+remainder\b")


def _has_remainder_opener(low: str) -> bool:
    return _REMAINDER_OPENER_RE.search(low) is not None


def _is_opener_only_piece(low: str) -> bool:
    """A piece that is only a remainder opener ('of the remaining
    amount') — it opens a clause, it is not an entry of its own."""
    rest = _REMAINDER_OPENER_RE.sub(" ", low)
    rest = re.sub(r"[^a-z0-9]+", " ", rest).strip()
    return not rest


# Clause verbs that unambiguously start a new entry when they appear
# after a number. Noun-ish forms ("gift", "tip", "book") are left out
# on purpose — "paid 500 for a gift" is one entry, not two.
_LATER_CLAUSE_VERBS = (
    "bought", "purchased", "paid", "spent", "received", "recieved",
    "got", "earned", "donated", "gave", "lent", "borrowed", "sold",
    "invested", "transferred", "moved", "deposited", "withdrew",
    "ordered", "booked", "gifted", "tipped", "won",
)
_LATER_CLAUSE_VERB_RE = r"\b(" + "|".join(_LATER_CLAUSE_VERBS) + r")\b"


def _has_later_clause(low: str) -> bool:
    """Does the text hold a second clause — a clause verb that comes
    after a number (dates masked, so '10th dec' never counts)? A text
    like that is several entries, never one: a single parse of it
    would mix the first clause's amount with a later clause's
    category ('bought a bike ... invested ...' becoming an
    Investments expense of the bike's amount)."""
    masked = _mask_spans(low, _date_spans(low))
    for m in re.finditer(_LATER_CLAUSE_VERB_RE, masked):
        if m.start() == 0:
            continue
        if re.search(r"\d", masked[:m.start()]):
            return True
    return False


def _is_frankenstein_risk(low: str) -> bool:
    """A multi-clause text with two or more money amounts: a single
    parse of it cannot be trusted — the amount and the category most
    likely belong to different clauses."""
    return _has_later_clause(low) and len(_extract_amounts_in_order(low)) >= 2


def _has_asset_noun(low: str) -> bool:
    """Does the text name something you buy (a car, gold, stocks...)?
    Used when a percentage piece has no verb of its own: '10% of that
    in gold' is buying gold, not an expense."""
    for _kind, nouns in _ASSET_NOUNS.items():
        for noun, _w in nouns:
            if re.search(_stem_pattern(noun), low):
                return True
    return False


class _PctState:
    """Running money state while parsing ONE message, in order.
    - remainder: incomes add, expenses and asset purchases subtract.
      None until the first amount is seen.
    - salary_amount / last_income / first_amount: what 'of my salary'
      / 'of it' / 'of the amount' point back to.
    - prev_amount / prev_desc: the previous entry, for 'of that' and
      'twice as much'.
    - clause_base: the remainder frozen when an 'of the remaining
      amount' clause begins — plain percentages in that one list share
      it, even as later items spend from the remainder.
    - current_date: the latest date any entry so far resolved to — a
      piece with no date of its own falls back to this, not just to
      the message's anchor."""

    def __init__(self, anchor: date):
        self.remainder: Decimal | None = None
        self.salary_amount: Decimal | None = None
        self.last_income: Decimal | None = None
        self.first_income: Decimal | None = None
        self.first_amount: Decimal | None = None
        self.prev_amount: Decimal | None = None
        self.prev_desc: str | None = None
        self.clause_base: Decimal | None = None
        self.current_date: date = anchor

    def snapshot(self) -> tuple:
        return (self.remainder, self.salary_amount, self.last_income,
                self.first_income, self.first_amount, self.prev_amount,
                self.prev_desc, self.clause_base, self.current_date)

    def restore(self, snap: tuple) -> None:
        (self.remainder, self.salary_amount, self.last_income,
         self.first_income, self.first_amount, self.prev_amount,
         self.prev_desc, self.clause_base, self.current_date) = snap

    def commit(self, result: ParseResult) -> None:
        """Fold a successfully parsed entry into the running state."""
        amt = result.amount
        if result.date is not None and result.date > self.current_date:
            self.current_date = result.date
        if amt is None:
            return
        if self.first_amount is None:
            self.first_amount = amt
        self.prev_amount = amt
        if result.record_kind == "asset":
            self.prev_desc = f"the {result.asset_name or 'asset'}"
            self.remainder = (self.remainder or Decimal("0")) - amt
        elif result.record_kind == "liability":
            self.prev_desc = f"the {result.liability_name or 'loan'}"
            self.remainder = (self.remainder or Decimal("0")) + amt
        elif result.record_kind == "transaction":
            if result.type == "income":
                self.prev_desc = f"the {result.category_name or 'income'}"
                self.remainder = (self.remainder or Decimal("0")) + amt
                self.last_income = amt
                if self.first_income is None:
                    self.first_income = amt
                if result.category_name == "Salary":
                    self.salary_amount = amt
            elif result.type == "expense":
                self.prev_desc = f"the {result.category_name or 'expense'}"
                self.remainder = (self.remainder or Decimal("0")) - amt
        # Transfers move money between your own places: no change.

    def freeze_clause(self) -> None:
        """An 'of the remaining amount' clause begins here: freeze
        the base at the remainder as it stands right now."""
        if self.remainder is not None and self.remainder > 0:
            self.clause_base = self.remainder

    def _main_amount(self) -> tuple[Decimal | None, str | None]:
        """The message's MAIN amount: the first income in the message,
        else the first amount stated. A bare percentage ('invested 25%',
        'spent 20% on rent') with no 'of X' phrase is a share of THIS
        — not of the running remainder, which may already have had
        things spent from it."""
        if self.first_income is not None:
            if (self.salary_amount is not None
                    and self.first_income == self.salary_amount):
                return self.first_income, "your salary"
            return self.first_income, "the income"
        if self.first_amount is not None:
            return self.first_amount, "the amount"
        return None, None

    def _named_base(self, low: str) -> tuple[Decimal | None, str | None]:
        """What 'of my salary' / 'of it' / 'of the amount' means: the
        salary amount when the phrase says salary, else the most
        recent income, else the first amount in the message."""
        if re.search(r"\bof\s+(?:my|the)\s+salary\b", low):
            base = self.salary_amount or self.last_income or self.first_amount
            return base, "your salary"
        base = self.last_income or self.first_amount
        return base, "the amount"

    def resolve_piece(self, piece: str) -> tuple[str | None, str | None, bool]:
        """Resolve a percentage / fraction / multiplier piece against
        the running state. Returns (rewritten piece, explanation,
        is_percentage_piece). The rewritten piece has the computed
        absolute amount in place of the percentage, so the normal
        parser sees an ordinary sentence. (None, None, True) means
        the piece IS a percentage piece but no base can be computed
        — the caller must not invent one."""
        low = piece.lower()
        pct = _extract_percent(low)
        mult = _extract_multiplier(low) if pct is None else None
        if pct is None and mult is None:
            return piece, None, False
        # An explicit number base in the same piece ("25% of 40000",
        # "half of 50000") is resolved by parse_text itself — the
        # state must not override it.
        if _extract_explicit_base(low) is not None:
            return piece, None, False
        if mult is not None:
            _value, label, span = mult
            base = self.prev_amount
            if base is None or base <= 0:
                return None, None, True
            computed = _round_rupees(base * _value)
            note = (f"{label.capitalize()} as much as the last entry "
                    f"(₹{_fmt_inr(base)}) = ₹{_fmt_inr(computed)}.")
            rewritten = piece[:span[0]] + str(computed) + piece[span[1]:]
            return rewritten, note, True
        value, label, span = pct
        kind = _base_phrase_kind(low)
        if kind == "chaining":
            base, desc = self.remainder, "the remaining"
        elif kind == "that":
            base, desc = self.prev_amount, "that"
        elif kind == "named":
            base, desc = self._named_base(low)
        else:
            # No 'of X' phrase: a bare percentage is a share of the
            # message's MAIN amount (first income, else first amount) —
            # not of the running remainder. A frozen clause base (an
            # 'of the remaining amount' list) still wins: plain
            # percentages in one such list share it.
            if self.clause_base is not None:
                base, desc = self.clause_base, "the remaining"
            else:
                base, desc = self._main_amount()
        if base is None or base <= 0:
            return None, None, True
        computed = _round_rupees(base * value / Decimal("100"))
        end = span[1]
        m = _BASE_PHRASE_RE.search(low, span[1])
        if m and m.start() <= span[1] + 1:
            end = m.end()
        note = f"{label.capitalize()} of {desc} ₹{_fmt_inr(base)} = ₹{_fmt_inr(computed)}."
        rewritten = piece[:span[0]] + str(computed) + piece[end:]
        return rewritten, note, True


def _piece_anchor(piece_low: str, state: "_PctState | None", anchor: date) -> date:
    """The date anchor for one piece. A piece with its own date
    expression keeps the message anchor (relative dates resolve
    against the message's explicit date, v12 rule). A piece with no
    date at all falls back to the latest date any entry so far
    resolved to — so the entries after 'bought a bike ... the next
    day' land on that next day, not on the earlier explicit date."""
    if state is not None and not _date_spans(piece_low):
        return state.current_date
    return anchor


# --- Multi-item parsing: one message, several entries -----------------
# "I want it to understand data based on multiple scenarios! It can
# either be multiple values, objects, dates, etc!" — and, later: "An
# user may not type every single time for a single object!" plus
# "There could be multiple values, dates or even quantities!" So one
# dialog-box message may hold several statements, with punctuation
# ("bought a bike for 50000. I bought a car for 300000."), without it
# ("received 50000 salary spent 10000 on rent"), or several items in
# one sentence ("spent 500 on groceries and 1000 on fuel"). The
# strategy: split the message into segments, parse each with the
# existing single-item parser, and share context across segments (a
# leading verb and a shared date apply to every segment; a date inside
# one segment belongs to that segment only). Where amounts and items
# do not line up one-to-one, pair them positionally in order. When the
# text does not split cleanly, parse_multi returns the single-item
# parse — never inventing amounts or dropping items silently.

_DATE_SPAN_PATTERNS = [
    r"\b\d{4}-\d{1,2}-\d{1,2}\b",                        # ISO 2027-03-15
    r"\b\d{1,2}\s*/\s*\d{1,2}(?:\s*/\s*\d{2,4})?\b",     # 12/01/2026
    r"\b\d+\s+days?\s+ago\b",                            # 3 days ago
    r"\b(?:day before yesterday|yesterday|today|tomorrow|last night)\b",
    r"\b(?:the\s+)?next\s+day\b",                        # the next day
    r"\bthe\s+same\s+day\b",                             # the same day
    r"\bnext\s+week\b",                                  # next week
    r"\bnext\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    r"\b(?:last|this)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    r"\b\d{1,2}:\d{2}(?:\s*(?:am|pm))?\b",                # 8:30 PM
    r"\b(?:on\s+)?\d{1,2}(?:st|nd|rd|th)\b",             # on 1st (bare day)
]


def _date_spans(low: str) -> list[tuple[int, int]]:
    """Spans of date expressions in the text — so a date's numbers
    ('1st dec', '2027', 'yesterday') are never read as amounts, and a
    date is never split apart when segmenting. A day/month match only
    counts when the word really is a month ('20 apples' is not a date)."""
    spans: list[tuple[int, int]] = []
    for pat in _DATE_SPAN_PATTERNS:
        for m in re.finditer(pat, low):
            spans.append((m.start(), m.end()))
    for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]+)(?:\s+\d{4})?", low):
        if m.group(2) in _MONTHS and int(m.group(1)) <= 31:
            spans.append((m.start(), m.end()))
    for m in re.finditer(r"\b([a-z]+)\s+(\d{1,2})(?!\d)(?:st|nd|rd|th)?(?:\s*,?\s*\d{4})?", low):
        if m.group(1) in _MONTHS and int(m.group(2)) <= 31:
            spans.append((m.start(), m.end()))
    return spans


def _overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _mask_spans(text: str, spans: list[tuple[int, int]]) -> str:
    """Replace the given spans with spaces of the SAME length, so
    positions in the masked text still line up with the original."""
    chars = list(text)
    for start, end in spans:
        for i in range(start, min(end, len(chars))):
            chars[i] = " "
    return "".join(chars)


def _split_hard(raw: str) -> list[str]:
    """Split on sentence terminators: periods (not decimals or 'Rs.'),
    semicolons, newlines, 'and then'."""
    protected = re.sub(r"\brs\.", "rs", raw, flags=re.IGNORECASE)
    parts = re.split(
        r"(?:(?<!\d)\.(?!\d)\s*|;\s*|\n+\s*|\s+and then\s+)",
        protected, flags=re.IGNORECASE)
    return [p.strip() for p in parts if p.strip()]


# Phrases whose "and" is part of ONE item, never a separator:
# "fish and chips" is one food item, not two.
_COMPOUND_PHRASES = (
    "fish and chips", "bread and butter", "salt and pepper",
    "mac and cheese", "peanut butter and jelly", "ham and cheese",
    "bacon and eggs", "rice and dal", "fish & chips", "bread & butter",
    "peanut butter", "ice cream",
)


def _split_soft(raw: str) -> list[str]:
    """Split on commas / ' and ' / ' plus ' / '&' — but never inside a
    date, an amount ('₹2,00,000', 'March 12, 2024'), a compound food
    phrase ('fish and chips') or a name."""
    low = raw.lower()
    masked = _mask_spans(low, _date_spans(low))
    for m in _AMOUNT_CURRENCY.finditer(low):
        masked = _mask_spans(masked, [(m.start(), m.end())])
    for m in re.finditer(r"\b\d[\d,]*\b", masked):
        if "," in m.group(0):
            masked = _mask_spans(masked, [(m.start(), m.end())])
    for phrase in _COMPOUND_PHRASES:
        start = 0
        while True:
            i = masked.find(phrase, start)
            if i < 0:
                break
            masked = _mask_spans(masked, [(i, i + len(phrase))])
            start = i + len(phrase)
    seps = list(re.finditer(r",|\band\b|\bplus\b|&", masked, re.IGNORECASE))
    if not seps:
        return [raw] if raw.strip() else []
    parts: list[str] = []
    prev = 0
    for m in seps:
        parts.append(raw[prev:m.start()].strip())
        prev = m.end()
    parts.append(raw[prev:].strip())
    return [p for p in parts if p]


# Verbs that start a new clause in run-on text ("received 50000 salary
# spent 10000 on rent" — 'spent' starts the second entry).
_CLAUSE_VERBS = (
    "bought", "buy", "purchased", "paid", "pay", "spent", "spend",
    "received", "receive", "recieved", "got", "get", "earned", "earn",
    "donated", "donate", "gave", "give", "lent", "lend", "borrowed",
    "borrow", "sold", "sell", "invested", "invest", "transferred",
    "transfer", "moved", "move", "deposited", "deposit", "withdrew",
    "withdraw", "ordered", "order", "booked", "book", "gifted", "gift",
    "tipped", "tip", "won", "win",
)
_CLAUSE_VERB_RE = r"\b(" + "|".join(_CLAUSE_VERBS) + r")\b"


def _first_verb(low: str) -> str | None:
    m = re.search(_CLAUSE_VERB_RE, low)
    return m.group(1) if m else None


def _has_clause_verb(low: str) -> bool:
    return _first_verb(low) is not None


def _verb_split_points(low: str) -> list[int]:
    """Positions where a new clause verb starts a new entry — a verb
    that is not at the very start and comes after a number (the first
    clause already has its amount). The parse itself validates each
    split, so this only proposes candidates."""
    points: list[int] = []
    for m in re.finditer(_CLAUSE_VERB_RE, low):
        if m.start() == 0:
            continue
        if re.search(r"\d", low[:m.start()]):
            points.append(m.start())
    return points


def _item_noun_variants(phrase: str) -> list[str]:
    """Singular and plural surface forms of an item phrase ('shirt' ->
    'shirt', 'shirts'; 'washing machine' -> 'washing machine',
    'washing machines'; 'grocery' -> 'grocery', 'groceries')."""
    parts = phrase.split()
    last = parts[-1]
    if last.endswith("y"):
        forms = [last, last + "s", last[:-1] + "ies"]
    else:
        forms = [last, last + "s", last + "es"]
    if len(parts) > 1:
        return [" ".join(parts[:-1] + [f]) for f in forms]
    return forms


def _build_item_noun_variants() -> list[tuple[str, str]]:
    """(surface form, canonical phrase) for every known item word,
    longest first so multi-word phrases win over their parts."""
    variants: list[tuple[str, str]] = []
    seen: set[str] = set()
    for table in (INCOME_KEYWORDS, EXPENSE_KEYWORDS):
        for _name, kws in table.items():
            for phrase, _w in kws:
                for form in _item_noun_variants(phrase.strip()):
                    if form not in seen:
                        seen.add(form)
                        variants.append((form, phrase.strip()))
    for _kind, nouns in _ASSET_NOUNS.items():
        for noun, _w in nouns:
            for form in _item_noun_variants(noun):
                if form not in seen:
                    seen.add(form)
                    variants.append((form, noun))
    variants.sort(key=lambda v: -len(v[0]))
    return variants


_ITEM_NOUN_VARIANTS = _build_item_noun_variants()


def _extract_item_nouns(low: str) -> list[str]:
    """Item words in order of appearance ('bike and car' -> ['bike',
    'car']; 'groceries and fuel' -> ['groceries', 'fuel']). Multi-word
    phrases win over their parts ('washing machine', not 'machine')."""
    found: list[tuple[int, int, str]] = []
    for variant, _phrase in _ITEM_NOUN_VARIANTS:
        for m in re.finditer(rf"(?<!\w){re.escape(variant)}(?!\w)", low):
            found.append((m.start(), -len(variant), variant))
    found.sort()
    out: list[str] = []
    last_end = -1
    for start, _neglen, variant in found:
        if start < last_end:
            continue  # inside a longer phrase already taken
        out.append(variant)
        last_end = start + len(variant)
    return out


def _word_amount_at(low: str, unit_match: re.Match) -> Decimal | None:
    """Value of a word amount at a unit word ('two lakhs' -> 200000,
    'five hundred' -> 500, 'two hundred fifty' -> 250)."""
    unit_word = unit_match.group(1).lower()
    before = list(re.finditer(r"[a-z]+|\d+(?:\.\d+)?", low[:unit_match.start()]))
    if unit_word == "hundred":
        after = list(re.finditer(r"[a-z]+|\d+(?:\.\d+)?", low[unit_match.end():unit_match.end() + 20]))
        after_words = [t.group(0) for t in after[:2]
                       if t.group(0) in _ONES or t.group(0) in _TENS]
        # Try every window of the words before the unit, shortest last —
        # "bought a bike for two hundred" must find ["two"], not choke
        # on "bike" / "for".
        for j in range(max(0, len(before) - 4), len(before)):
            words = [t.group(0) for t in before[j:]] + ["hundred"] + after_words
            if all(w in _ONES or w in _TENS or w in ("point", "a", "an", "hundred")
                   for w in words):
                num = _parse_word_number(words)
                if num is not None:
                    return num
        return None
    mult = _SUFFIX_MULTIPLIER.get(unit_word)
    if mult is None:
        mult = _WORD_UNITS.get(unit_word)
    if mult is None:
        return None
    for j in range(max(0, len(before) - 4), len(before)):
        cand = [t.group(0) for t in before[j:]]
        if all(w in _ONES or w in _TENS or w in ("point", "a", "an")
               or re.fullmatch(r"\d+(?:\.\d+)?", w) for w in cand):
            if len(cand) == 1 and re.fullmatch(r"\d+(?:\.\d+)?", cand[0]):
                num = Decimal(cand[0])
            elif all(w in _ONES or w in _TENS or w in ("point", "a", "an") for w in cand):
                num = _parse_word_number(cand)
            else:
                continue
            if num is not None:
                return num * mult
    return None


def _extract_amounts_in_order(low: str) -> list[Decimal]:
    """Every money amount in the text, in order, with counts, dates and
    years excluded ('3 shirts' -> no amount; '1st dec' -> no amount;
    '2 tickets for 500 each' -> [1000]). Used to pair amounts with
    items positionally when a sentence lists them separately."""
    found: list[tuple[int, int, Decimal]] = []
    for m in _AMOUNT_CURRENCY.finditer(low):
        value = _clean_number(m.group(1))
        end = m.end()
        sm = re.match(r"\s*(crores|crore|lakhs|lakh|lacs|lac|thousands|thousand|cr|k)\b",
                      low[m.end():])
        if sm:
            mult = _SUFFIX_MULTIPLIER[sm.group(1)]
            value = value * mult
            extra, end = _additive_tail(low, m.end() + sm.end(), mult)
            value = value + extra
        found.append((m.start(), end, value))
    for m in _AMOUNT_WORD.finditer(low):
        if any(_overlaps((m.start(), m.end()), (a, b)) for a, b, _v in found):
            continue
        num = m.group(1) or m.group(3)
        value = _clean_number(num)
        end = m.end()
        sm = re.match(r"\s*(crores|crore|lakhs|lakh|lacs|lac|thousands|thousand|cr|k)\b",
                      low[m.end():])
        if sm:
            mult = _SUFFIX_MULTIPLIER[sm.group(1)]
            value = value * mult
            extra, end = _additive_tail(low, m.end() + sm.end(), mult)
            value = value + extra
        found.append((m.start(), end, value))
    for m in _AMOUNT_SUFFIX.finditer(low):
        if any(_overlaps((m.start(), m.end()), (a, b)) for a, b, _v in found):
            continue
        mult = _SUFFIX_MULTIPLIER[m.group(2)]
        value = Decimal(m.group(1)) * mult
        extra, end = _additive_tail(low, m.end(), mult)
        found.append((m.start(), end, value + extra))
    for m in re.finditer(r"\b(lakh|lakhs|lac|lacs|crore|crores|cr|thousand|thousands|hundred)\b", low):
        if any(_overlaps((m.start(), m.end()), (a, b)) for a, b, _v in found):
            continue
        value = _word_amount_at(low, m)
        if value is not None:
            found.append((m.start(), m.end(), value))
    date_spans = _date_spans(low)
    for m in _AMOUNT_BARE.finditer(low):
        if re.match(r"\s*%", low[m.end():]):
            continue  # "25%" is a percentage, not ₹25
        if any(_overlaps((m.start(), m.end()), s) for s in date_spans):
            continue
        if re.match(r"\s*(st|nd|rd|th)\b", low[m.end():]):
            continue
        if any(_overlaps((m.start(), m.end()), (a, b)) for a, b, _v in found):
            continue
        if _is_count_number(low, m.start(), m.end()):
            continue
        found.append((m.start(), m.end(), _clean_number(m.group(1))))
    found.sort()
    if len(found) == 1 and re.search(r"\b(each|apiece|per\s+piece|per\s+unit)\b", low):
        value = _apply_each_multiplier(low, found[0][2])
        found[0] = (found[0][0], found[0][1], value)
    return [v for _a, _b, v in found]


def _is_valid_item(result: ParseResult) -> bool:
    """A draft is only an entry when it has an amount and a kind that
    can be saved (an asset needs its name, a liability needs its name)."""
    if result.amount is None:
        return False
    if result.record_kind == "asset":
        return bool(result.asset_name)
    if result.record_kind == "liability":
        return bool(result.liability_name)
    if result.record_kind == "transfer":
        return True
    return result.type in ("income", "expense")


def _has_content_words(piece_low: str) -> bool:
    """Does the piece say anything besides a verb and an amount?
    'bought 60000' is just a verb + a number (the second amount of the
    first item); 'spent 200 on fish and chips' has real content even
    though 'fish' is not a keyword. A piece with no content words is
    not an entry of its own."""
    text = re.sub(r"\b(" + "|".join(_CLAUSE_VERBS) + r")\b", " ", piece_low)
    text = re.sub(
        r"[₹$€£₪]?\s*\d[\d,]*(?:\.\d+)?\s*"
        r"(?:lakh|lakhs|lac|lacs|crore|crores|cr|thousand|thousands|k)?",
        " ", text)
    words = [w for w in re.findall(r"[a-z]+", text)
             if w not in {"on", "for", "at", "to", "in", "from", "and", "of",
                          "a", "an", "the", "my", "rs", "rupees", "each"}]
    return bool(words)


# Nouns that ARE their category and belong to exactly one direction —
# a bare fragment with one of these ("groceries 500", "rent 12000",
# "fuel 1000", "please add 500 for food") gets its direction from the
# noun. Merchant/platform names are deliberately NOT here: "swiggy 200"
# stays asking, because a merchant name is not a direction signal.
_FRAGMENT_DIRECTION: dict[str, str] = {
    "groceries": "expense", "grocery": "expense",
    "fuel": "expense", "petrol": "expense", "diesel": "expense",
    "rent": "expense", "electricity": "expense",
    "food": "expense", "dining": "expense",
    "salary": "income", "bonus": "income", "stipend": "income",
    "refund": "income", "cashback": "income",
}


def _fragment_direction(low: str) -> str | None:
    """The direction a bare fragment's noun forces, if any — the
    direction of the earliest such noun in the text."""
    best: tuple[int, str] | None = None
    for word, direction in _FRAGMENT_DIRECTION.items():
        m = re.search(rf"(?<!\w){re.escape(word)}(?!\w)", low)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), direction)
    return best[1] if best else None


def _fragment_is_lead(low: str) -> bool:
    """Is the fragment noun-first ('groceries 500', 'rent 12000') or an
    imperative to record ('please add 500 for food')? An amount-first
    bare statement ('Rs. 750 for groceries') stays asking — the v3 rule
    that a sentence with no direction words must not silently become an
    expense. The noun-first order is the tell: the user led with WHAT
    it was, then the number."""
    if re.search(r"\b(add|record|enter|log)\b", low):
        return True
    m = re.search(r"\d", low)
    if not m:
        return False
    for word in _FRAGMENT_DIRECTION:
        nm = re.search(rf"(?<!\w){re.escape(word)}(?!\w)", low)
        if nm and nm.start() < m.start():
            return True
    return False


def _own_direction(piece_low: str, db, ws) -> str | None:
    """The direction a segment carries in its OWN words: its own
    direction words ('paid', 'received', 'spent'...), or a strong
    category noun that belongs to exactly one direction ('groceries',
    'fuel', 'rent' are money out; 'salary', 'bonus' are money in).
    A category counts only when it scores >= 2 and beats the other
    direction by >= 2 — a weak or shared hint ('interest' is both) is
    not a direction signal. Returns 'income' / 'expense' / None."""
    direction, _note = _detect_direction(piece_low)
    if direction is not None:
        return direction
    ranked_inc = _score_categories(piece_low, "income", db, ws)
    ranked_exp = _score_categories(piece_low, "expense", db, ws)
    best_inc = ranked_inc[0] if ranked_inc else (None, 0)
    best_exp = ranked_exp[0] if ranked_exp else (None, 0)
    if best_exp[1] >= 2 and best_exp[1] - best_inc[1] >= 2:
        return "expense"
    if best_inc[1] >= 2 and best_inc[1] - best_exp[1] >= 2:
        return "income"
    return None


def _fix_direction_mismatch(result: ParseResult, piece_low: str, db, ws) -> ParseResult:
    """A direction that contradicts a strong category is a
    contradiction, not a decision. If an entry landed in 'Other
    Income' / 'Other Expense' — no category matched in its own
    direction — while the opposite direction has a strong category
    (score >= 2, winning by >= 2), re-derive the direction from that
    category: a groceries/fuel/rent item is money out even when the
    verb said 'received', and a salary/bonus item is money in even
    when the verb said 'paid'. Only plain transactions are touched;
    assets, liabilities and transfers keep their own logic."""
    if result.record_kind != "transaction" or result.type not in ("income", "expense"):
        return result
    if result.category_name not in ("Other Income", "Other Expense"):
        return result
    ranked_inc = _score_categories(piece_low, "income", db, ws)
    ranked_exp = _score_categories(piece_low, "expense", db, ws)
    best_inc = ranked_inc[0] if ranked_inc else (None, 0)
    best_exp = ranked_exp[0] if ranked_exp else (None, 0)
    opposite = "expense" if result.type == "income" else "income"
    opp_best = best_exp if opposite == "expense" else best_inc
    own_best = best_inc if result.type == "income" else best_exp
    if opp_best[1] >= 2 and opp_best[1] - own_best[1] >= 2:
        old = result.type
        result.type = opposite
        result.category_name = opp_best[0]
        result.category_kind = opposite
        result.confidence = "medium"
        result.needs_confirmation = True
        result.reasons.append(
            f"The direction word said money {'in' if old == 'income' else 'out'}, but "
            f"{opp_best[0]} only ever means money "
            f"{'out' if opposite == 'expense' else 'in'} — so I went with the category. "
            "Please check when you confirm.")
    return result


def _parse_piece(piece: str, verb: str | None, db, ws, today, anchor=None,
               state: "_PctState | None" = None) -> ParseResult | None:
    """Parse one segment. The shared (leading) verb applies ONLY when
    the segment has no direction signal of its own: a segment with its
    own verb keeps it, and a segment whose own category noun belongs
    to exactly one direction ('2k on groceries' is money out) keeps
    that — the shared 'received' must never turn groceries into
    income. A segment with truly no signal still inherits the verb.
    A percentage / fraction piece ('20% on rent', 'half on NVIDIA
    stocks') is first resolved against the running state — the
    computed absolute amount replaces the percentage, so the normal
    parser sees an ordinary sentence. When no base can be computed
    the piece is not an entry at all (never invent one). Returns None
    when the piece is not a valid entry. A bare amount with no
    content words ('60000' on its own) is not an entry — it is the
    second amount of the first item ('2 phones for 30000 and 60000'),
    and the positional pairing below must handle it instead of filing
    it as a lone expense."""
    low = piece.lower()
    pct_note = None
    if state is not None:
        rewritten, pct_note, is_pct = state.resolve_piece(piece)
        if is_pct:
            if rewritten is None:
                return None
            if (not _has_clause_verb(rewritten.lower())
                    and _has_asset_noun(rewritten.lower())
                    and not re.search(r"\b(loan|emi)\b", rewritten.lower())):
                # The action is a purchase: "10% of that in gold" is
                # buying gold, not an expense — so the piece gets a
                # purchase verb for the asset check to see. Debt words
                # ("gold loan", "emi") are never a purchase.
                rewritten = f"bought {rewritten}"
            piece = rewritten
            low = piece.lower()
    piece_anchor = _piece_anchor(low, state, anchor)
    if verb and not _has_clause_verb(low):
        own = _own_direction(low, db, ws)
        if own is None:
            piece = f"{verb} {piece}"
            result = parse_text(piece, db, ws, today, anchor=piece_anchor)
            result = _fix_direction_mismatch(result, low, db, ws)
        else:
            result = parse_text(piece, db, ws, today, anchor=piece_anchor)
            if result.type is None and result.category_kind in ("income", "expense"):
                # No direction word of its own, but the category noun
                # decided it: '2k on groceries' is money out, '10000
                # bonus' is money in. Medium confidence, still asking
                # the user to check — the category is a signal, not
                # proof.
                result.type = result.category_kind
                result.confidence = "medium"
                result.needs_confirmation = True
                result.reasons.append(
                    f"No direction word of its own — but {result.category_name} only ever "
                    f"means money {'in' if result.type == 'income' else 'out'}, so I treated "
                    "it as such. Please check when you confirm.")
            result = _fix_direction_mismatch(result, low, db, ws)
    else:
        result = parse_text(piece, db, ws, today, anchor=piece_anchor)
        result = _fix_direction_mismatch(result, low, db, ws)
    if pct_note is not None:
        result.reasons.append(pct_note)
    if not _is_valid_item(result):
        return None
    if result.record_kind == "transaction" and not _has_content_words(piece.lower()):
        return None
    return result


def _positional_pair(segment_low: str, verb: str | None, db, ws, today, anchor=None,
                   state: "_PctState | None" = None) -> list[ParseResult] | None:
    """Items and amounts listed separately ('a bike and car for 50000
    and 300000', 'rent 12000 electricity 1500'): pair them in order
    and parse one mini-sentence each. One noun with a matching count
    ('2 phones for 30000 and 60000') expands to one entry per amount."""
    items = _extract_item_nouns(segment_low)
    amounts = _extract_amounts_in_order(segment_low)
    if not items or len(amounts) < 2:
        return None
    expanded = False
    if len(items) == 1 and len(amounts) >= 2:
        qty, _unit = _extract_quantity(segment_low, None)
        if qty is not None and qty == int(qty) and int(qty) == len(amounts):
            items = items * int(qty)
            expanded = True
    if len(items) != len(amounts):
        return None
    verb = verb or _first_verb(segment_low) or ""
    out: list[ParseResult] = []
    for item, amount in zip(items, amounts):
        mini = f"{verb} {item} for {format(amount, 'f')}".strip()
        mini_anchor = state.current_date if state is not None else anchor
        result = parse_text(mini, db, ws, today, anchor=mini_anchor)
        result = _fix_direction_mismatch(result, mini.lower(), db, ws)
        if not _is_valid_item(result):
            return None
        if expanded:
            # The count was split across the amounts — one of each.
            result.quantity = Decimal(1)
            result.quantity_unit = None
        if state is not None:
            state.commit(result)
        out.append(result)
    return out


_NEGATION_VERBS = (
    "spent", "spend", "paid", "pay", "received", "receive", "recieved",
    "got", "earned", "earn", "bought", "buy", "gave", "give", "donated",
    "donate", "invested", "invest", "transferred", "transfer", "lent",
    "lend", "borrowed", "borrow", "sold", "sell", "withdrew", "withdraw",
)
_NEGATION_RE = re.compile(
    r"\b(?:did\s+not|didn'?t|do\s+not|don'?t|never|not)\b"
    r"(?:\s+\w+){0,2}?\s+"
    r"(?:" + "|".join(_NEGATION_VERBS) + r")\b")


def _is_negated(low: str) -> bool:
    """Did the money NOT change hands? 'i did not spend 500 on
    groceries', "didn't receive 5000 salary" — a negated sentence must
    never become an entry. The negation must sit right before the money
    verb (at most two small words between), so 'paid 500 for food, not
    travel' (a correction, not a negation) does not trigger."""
    return _NEGATION_RE.search(low) is not None


def _ask_pct_draft(piece: str, db, ws, today, anchor=None) -> ParseResult | None:
    """An asking draft for a percentage piece with no computable base
    ('20% on groceries' with no earlier amount): the entry asks the
    user for the amount instead of collapsing the whole message into
    one fallback draft. Returns None when the piece is not such a
    piece (no percentage, or it has an absolute amount of its own)."""
    low = piece.lower()
    if _extract_percent(low) is None and _extract_multiplier(low) is None:
        return None
    if _extract_amounts_in_order(low):
        return None
    result = parse_text(piece, db, ws, today, anchor=anchor)
    result.amount = None
    result.needs_confirmation = True
    result.confidence = "low"
    result.reasons.append(
        "I could not work out this percentage of what — please add the amount.")
    return result


def _ask_dated_draft(piece: str, db, ws, today, anchor=None) -> ParseResult | None:
    """An asking draft for a piece that names a real dated event but no
    amount ('got salary on 1st dec'): the piece asks the user for its
    amount instead of collapsing the whole message. Only fires when the
    piece carries an EXPLICIT date phrase (a dateless no-amount piece
    stays a failure — 'i bought a bike' in 'bought a bike and car for
    50000' could take the one amount, so that message must stay
    ambiguous and fall back)."""
    low = piece.lower()
    if _extract_amounts_in_order(low):
        return None
    if _extract_percent(low) is not None or _extract_multiplier(low) is not None:
        return None  # percentage pieces are handled by _ask_pct_draft
    if not _date_spans(low):
        return None
    result = parse_text(piece, db, ws, today, anchor=anchor)
    if result.amount is not None:
        return None
    if result.category_name is None and result.record_kind == "transaction":
        return None
    result.needs_confirmation = True
    result.confidence = "low"
    result.reasons.append(
        "I could not find the amount for this one — please add it.")
    return result


def _segment_items(raw: str, db, ws, today, anchor=None,
                   state: "_PctState | None" = None) -> list[ParseResult] | None:
    """Split one message into entry drafts. Returns None when the text
    does not split cleanly into 2+ valid entries (the caller then falls
    back to the single-item parse). STATE is the running money state
    (remainder, named amounts, clause base, latest date): it is
    committed as each entry parses, in order, and restored whenever a
    strategy fails, so a failed attempt never pollutes the next one."""
    raw = (raw or "").strip()
    if not raw:
        return None
    low = raw.lower()
    snap = state.snapshot() if state is not None else None
    # 1. hard separators: periods, semicolons, newlines, "and then"
    hard = _split_hard(raw)
    if len(hard) > 1:
        all_items: list[ParseResult] = []
        skipped_negated = 0
        for part in hard:
            if _is_negated(part.lower()):
                # A part that says money did NOT change hands is not an
                # entry — skip it, but never fail the other parts.
                skipped_negated += 1
                continue
            sub = _segment_items(part, db, ws, today, anchor=anchor, state=state)
            if sub is None:
                single = _parse_piece(part, None, db, ws, today, anchor=anchor, state=state)
                if single is None:
                    single = parse_text(part, db, ws, today, anchor=anchor)
                    single = _fix_direction_mismatch(single, part.lower(), db, ws)
                if not _is_valid_item(single):
                    draft = _ask_pct_draft(part, db, ws, today, anchor=anchor)
                    if draft is None:
                        draft = _ask_dated_draft(part, db, ws, today, anchor=anchor)
                    if draft is None:
                        return None
                    sub = [draft]
                else:
                    if state is not None:
                        state.commit(single)
                    sub = [single]
            all_items.extend(sub)
        if len(all_items) >= 2 or (all_items and skipped_negated):
            return all_items
        return None
    # 2. soft separators: commas / " and " / " plus "
    pieces = _split_soft(raw)
    if len(pieces) > 1:
        verb = _first_verb(low)
        parsed: list[ParseResult] = []
        ok = True
        skipped_negated = 0
        for piece in pieces:
            plow = piece.lower()
            if _is_negated(plow):
                # A piece that says money did NOT change hands is not an
                # entry — skip it, but never fail the other pieces.
                skipped_negated += 1
                continue
            if _is_opener_only_piece(plow):
                # 'of the remaining amount' on its own opens a clause
                # — freeze the base here; it is not an entry.
                if state is not None:
                    state.freeze_clause()
                continue
            pre_froze = False
            if state is not None and _has_remainder_opener(plow):
                pct_here = (_extract_percent(plow) is not None
                            or _extract_multiplier(plow) is not None)
                if pct_here:
                    # The opener belongs to THIS percentage piece: the
                    # clause starts from the remainder as it stands
                    # before this piece.
                    state.freeze_clause()
                    pre_froze = True
            r = _parse_piece(piece, verb, db, ws, today, anchor=anchor, state=state)
            if r is None:
                # A percentage piece with no computable base asks on
                # its own — it must never collapse the whole message
                # into one fallback draft. So does a dated piece with
                # no amount ("got salary on 1st dec"): it asks for its
                # amount while the other pieces still parse.
                draft = _ask_pct_draft(piece, db, ws, today, anchor=anchor)
                if draft is None:
                    draft = _ask_dated_draft(piece, db, ws, today, anchor=anchor)
                if draft is not None:
                    parsed.append(draft)
                    continue
                ok = False
                break
            parsed.append(r)
            if state is not None:
                state.commit(r)
                if _has_remainder_opener(plow) and not pre_froze:
                    # The opener trailed a plain entry (the bike): the
                    # clause starts AFTER this entry, on the new
                    # remainder. When the opener was already frozen
                    # before this piece, re-freezing would move the
                    # base to the remainder AFTER this piece — wrong
                    # for the rest of the list.
                    state.freeze_clause()
        if ok:
            return parsed
        if state is not None and snap is not None:
            state.restore(snap)
        paired = _positional_pair(low, verb, db, ws, today, anchor=anchor, state=state)
        if paired is not None:
            return paired
        if state is not None and snap is not None:
            state.restore(snap)
    # 3. run-on clauses: a new verb phrase starts a new entry
    for pos in _verb_split_points(low):
        if state is not None and snap is not None:
            state.restore(snap)
        left, right = raw[:pos].strip(), raw[pos:].strip()
        if not left or not right:
            continue
        if _is_frankenstein_risk(left.lower()):
            # The left side is itself several entries — this split
            # point is wrong; a single parse of it would mix the
            # first clause's amount with a later clause's category.
            continue
        left_r = parse_text(left, db, ws, today, anchor=anchor)
        left_r = _fix_direction_mismatch(left_r, left.lower(), db, ws)
        if not _is_valid_item(left_r):
            continue
        if state is not None:
            state.commit(left_r)
        sub = _segment_items(right, db, ws, today, anchor=anchor, state=state)
        if sub is None:
            if _is_frankenstein_risk(right.lower()):
                # The right side is clearly several entries, not one
                # — do not collapse it into a single parse.
                continue
            right_r = _parse_piece(right, None, db, ws, today, anchor=anchor, state=state)
            if right_r is None:
                right_r = parse_text(right, db, ws, today, anchor=anchor)
                right_r = _fix_direction_mismatch(right_r, right.lower(), db, ws)
            if not _is_valid_item(right_r):
                continue
            if state is not None:
                state.commit(right_r)
            sub = [right_r]
        return [left_r] + sub
    # 4. positional pairing on the whole segment (no separators/verbs)
    if state is not None and snap is not None:
        state.restore(snap)
    paired = _positional_pair(low, _first_verb(low), db, ws, today, anchor=anchor, state=state)
    if paired is not None:
        return paired
    return None


def _apply_shared_date(items: list[ParseResult], shared_date: date | None) -> list[ParseResult]:
    """One date expression in the whole message ('... yesterday', '...
    on 1st dec') applies to every entry whose own part had no date."""
    if shared_date is None:
        return items
    for r in items:
        if not _date_spans(_normalize(r.raw_text.lower())):
            r.date = shared_date
    return items


def parse_multi(text: str, db: Session, workspace_id: str, today: date | None = None) -> list[ParseResult]:
    """Parse one message into one or more entry drafts. A message may
    hold several statements ('bought a bike for 50000. I bought a car
    for 300000.'), several items in one sentence ('spent 500 on
    groceries and 1000 on fuel'), or run-on text with no punctuation at
    all ('received 50000 salary spent 10000 on rent'). Quantities ride
    along per item ('3 shirts for 1500 on 1st dec and 2 shoes for 2000
    on 5th dec'). When the text does not split cleanly, this returns
    the single-item parse exactly as parse_text would — never inventing
    amounts or dropping items silently."""
    today = today or date.today()
    raw = (text or "").strip()
    if not raw:
        return [parse_text(text, db, workspace_id, today)]
    low = _normalize(raw.lower())
    # The message's own dates anchor its relative ones. The anchor is
    # the LATEST explicit date written in the message ('10th dec 2026'
    # in '... on 10th dec 2026 ... the next day'), so 'the next day'
    # means the day after Dec 10, not the day after today. A segment
    # with no date of its own falls back to the anchor, not today.
    # With no explicit date at all, the anchor is today and nothing
    # changes ('yesterday' is still today - 1).
    forward = _is_forward_looking(low)
    explicit = _explicit_dates(low, today, forward_looking=forward)
    anchor = max(explicit) if explicit else today
    spans = _date_spans(low)
    shared_date = _extract_date(low, today, anchor) if len(spans) == 1 else None
    # One running money state for the whole message, in order: the
    # remainder, the named amounts, the frozen clause base and the
    # latest date resolved so far (see _PctState).
    state = _PctState(anchor)
    items = _segment_items(raw, db, workspace_id, today, anchor=anchor, state=state)
    if items and len(items) >= 2:
        return _apply_shared_date(items, shared_date)
    if items and len(items) == 1 and _is_negated(low):
        # The other parts were negated on purpose ("did not spend ..."),
        # not parse failures — the one real entry stands on its own.
        return _apply_shared_date(items, shared_date)
    single = parse_text(text, db, workspace_id, today, anchor=anchor)
    if _is_frankenstein_risk(low):
        # The message holds several clauses but would not split: the
        # single parse mixes the first clause's amount with a later
        # clause's category. Say so honestly instead of looking sure.
        single.needs_confirmation = True
        single.confidence = "low"
        single.reasons.append(
            "I could not split this into separate entries — the amount "
            "and the category may belong to different parts, so please "
            "check each entry and add any missing ones.")
    # Genuinely ambiguous: several things but the amounts do not pair
    # up ("bought a bike and car for 50000", "spent 500 on groceries
    # and fuel"). Say so honestly — LOW confidence, ask the user —
    # instead of letting the single-item parse look sure of itself.
    # Compound phrases are masked first, so "fish and chips" (one item)
    # never triggers this.
    masked = low
    for phrase in _COMPOUND_PHRASES:
        masked = re.sub(re.escape(phrase), " ", masked)
    # A verb is not a thing: "invested" in "invested 50000 in gold"
    # is the action, not a second item — counting it would wrongly
    # claim the amounts do not pair up.
    nouns = [n for n in _extract_item_nouns(masked) if n not in _CLAUSE_VERBS]
    amounts = _extract_amounts_in_order(low)
    if len(nouns) >= 2 and len(amounts) != len(nouns):
        single.needs_confirmation = True
        single.confidence = "low"
        single.reasons.append(
            f"I found {len(nouns)} things ({', '.join(nouns)}) but "
            f"{len(amounts)} amount(s) — I could not pair them up, so "
            "please check the amount and add the missing entries.")
    return [single]


def parse_text(text: str, db: Session, workspace_id: str, today: date | None = None,
               anchor: date | None = None) -> ParseResult:
    """Parse one sentence of plain English into a record draft — a
    transaction (income/expense), an asset, a liability or a transfer.
    ANCHOR is the message's date context (see _extract_date); a lone
    sentence has no context, so it defaults to today."""
    today = today or date.today()
    raw = (text or "").strip()
    # Normalised copy for matching: common misspellings fixed, so a typo
    # never hides the meaning. The raw sentence is kept for display.
    low = _normalize(raw.lower())
    result = ParseResult(raw_text=raw, description=raw, date=_extract_date(low, today, anchor))

    if not raw:
        result.reasons.append("Type something first — for example, 'Paid ₹10,000 as rent'.")
        return result

    # Negation: the money did NOT change hands ("i did not spend 500 on
    # groceries", "didn't receive 5000 salary"). This must never become
    # an entry — return an asking draft that says so plainly, with no
    # amount and no direction, so the user can discard it or rephrase.
    if _is_negated(low):
        result.amount = None
        result.type = None
        result.needs_confirmation = True
        result.confidence = "low"
        result.reasons.append(
            "That sounds like something that did not happen — I will not "
            "record it. If money did change hands, say it without the "
            "'not' (for example, 'spent 500 on groceries').")
        return result

    # --- Percentages / fractions / multipliers as the amount: "25% of
    # 40000", "half of 50000", "twice as much". A percent number is
    # never the amount itself ("20% on rent" is not ₹20 rent), and a
    # percentage with no base in this sentence is never guessed — the
    # parser asks what it is a percentage of. (In a multi-item
    # message, _parse_piece resolves the base from the running state
    # first, so this only fires for standalone sentences.)
    pct = _extract_percent(low)
    mult = _extract_multiplier(low) if pct is None else None
    if pct is not None and re.search(r"\d+(?:\.\d+)?\s*%\s*(off|discount)", low):
        # A discount, not an amount: "500 on shoes with 20% off" is a
        # ₹500 entry — drop the percent and parse normally.
        cleaned = _PERCENT_RE.sub(" ", low, count=1)
        amount, amount_problems, amount_strength = _extract_amount(cleaned)
    elif pct is not None:
        _value, label, span = pct
        base, base_desc = _extract_explicit_base(low) or (None, None)
        if base is not None:
            amount = _round_rupees(base * _value / Decimal("100"))
            amount_problems = []
            amount_strength = "computed"
            result.reasons.append(
                f"That's {label} of {base_desc} = ₹{_fmt_inr(amount)}.")
        else:
            # No base written here. If the amount itself is written
            # down and this is clearly ONE entry ("paid half the rent,
            # 5000"), use it; otherwise ask — the percent may belong
            # to another entry ("20% on rent, 500 on food").
            rest = low[:span[0]] + " " + low[span[1]:]
            other, other_problems, other_strength = _extract_amount(rest)
            if (other is not None and " and " not in rest
                    and not _has_later_clause(rest)
                    and len(_extract_item_nouns(rest)) <= 1):
                amount, amount_problems, amount_strength = (
                    other, other_problems, other_strength)
            else:
                amount, amount_problems, amount_strength = None, [], "none"
                result.reasons.append(
                    f"This is {label} of something, but I could not tell "
                    "what it is a percentage of — add the amount (for "
                    "example, '20% of 50000') or say it after an earlier "
                    "amount.")
    elif mult is not None:
        amount, amount_problems, amount_strength = None, [], "none"
        result.reasons.append(
            f"This is {mult[1]} as much as something, but I could not tell "
            "as much as what — add the amount it doubles (for example, "
            "'spent 5000 on food and twice as much on rent').")
    else:
        amount, amount_problems, amount_strength = _extract_amount(low)
    result.amount = amount
    result.reasons.extend(amount_problems)
    # How many of the thing ("3 shirts", "5kg apples", "10 shares") —
    # a count, never the amount (see _extract_quantity).
    result.quantity, result.quantity_unit = _extract_quantity(low, amount)

    result.payee = _extract_payee(raw)
    result.member_id, result.member_name = _match_member(low, db, workspace_id)
    if result.member_name:
        result.reasons.append(f"This looks like {result.member_name}'s entry.")

    # --- Record kind: liability, asset and transfer are checked before
    # plain income/expense, because "bought a car" is an asset, not an
    # expense, and "took a loan" is a liability, not an expense.
    liability_kind, liability_name = _detect_liability(low, result.payee)
    if liability_kind:
        result.record_kind = "liability"
        result.liability_kind = liability_kind
        result.liability_name = liability_name
        result.reasons.append(
            f"This looks like taking on a {liability_name.lower()} — a liability, not an expense.")
        _finish_kind_result(result, amount_strength)
        return result

    # Lending money out is an asset (a receivable), not an expense:
    # "lent ₹3000 to Ravi" is money Ravi owes you.
    lent_kind, lent_name, lent_person = _detect_lent(low, raw, result.payee)
    if lent_kind:
        result.record_kind = "asset"
        result.asset_kind = lent_kind
        result.asset_name = lent_name
        if lent_person and not result.payee:
            result.payee = lent_person
        result.reasons.append(
            "This looks like money you lent out — it is owed back to you, "
            "so it is an asset, not an expense.")
        _finish_kind_result(result, amount_strength)
        return result

    asset_kind, asset_name = _detect_asset(low, raw)
    if asset_kind:
        result.record_kind = "asset"
        result.asset_kind = asset_kind
        result.asset_name = asset_name
        # An investment went to a company or scheme — that is who the
        # money went to ("invested 1 lakh at Infosys" -> payee Infosys).
        if asset_kind == "investment" and not result.payee:
            company = _extract_investment_company(low)
            if company:
                result.payee = company
        result.reasons.append(
            f"This looks like buying {asset_name} — an asset, not an expense.")
        _finish_kind_result(result, amount_strength)
        return result

    if _detect_transfer(low):
        result.record_kind = "transfer"
        result.type = "transfer"
        result.reasons.append("This looks like moving money between your own places.")
        _finish_kind_result(result, amount_strength)
        return result

    # A donation with no money in it is not a money entry at all:
    # "donated blood" / "donated clothes" must never become a ₹0
    # expense. Leave the direction and category unset and ask the user
    # instead of guessing.
    if amount is None and re.search(r"\b(donat\w*|tithe|zakat)\b", low) and any(
            w in low for w in _NON_MONEY_DONATION_WORDS):
        result.reasons.append(
            "That sounds like donating something rather than money — add an "
            "amount if money changed hands (for example, 'donated ₹500 to charity').")
        result.needs_confirmation = True
        result.confidence = "low"
        return result

    # --- Plain transaction: income or expense.
    direction, direction_note = _detect_direction(low, result.payee)
    result.type = direction
    if direction is None:
        # Never silently default: the form must make the user choose.
        result.reasons.append(
            direction_note + " — please choose income or expense before saving.")
        # But a strong category hint is still a useful GUESS for the user
        # to confirm — terse notes ("swiggy 200") have no direction word,
        # yet the category is obvious. The direction stays unchosen.
        ranked_inc = _score_categories(low, "income", db, workspace_id)
        ranked_exp = _score_categories(low, "expense", db, workspace_id)
        best_inc = ranked_inc[0] if ranked_inc else (None, 0)
        best_exp = ranked_exp[0] if ranked_exp else (None, 0)
        if best_exp[1] >= 2 and best_exp[1] - best_inc[1] >= 2:
            result.category_name = best_exp[0]
            result.category_kind = "expense"
            result.reasons.append(
                f"Category looks like {best_exp[0]} — please double-check it "
                "when you choose income or expense.")
        elif best_inc[1] >= 2 and best_inc[1] - best_exp[1] >= 2:
            result.category_name = best_inc[0]
            result.category_kind = "income"
            result.reasons.append(
                f"Category looks like {best_inc[0]} — please double-check it "
                "when you choose income or expense.")
        # A bare fragment whose category noun IS the category ("groceries
        # 500", "rent 12000", "fuel 1000", "please add 500 for food") —
        # the noun belongs to exactly one direction, so the direction is
        # the category's direction. The confidence block below still
        # marks it low (the direction was inferred, not said), and the
        # user still confirms. Merchant names ("swiggy 200") are not
        # direction-defining and stay unchosen; neither are sentences
        # with a verb in them — this is for bare fragments only. And an
        # amount-first bare statement ("Rs. 750 for groceries") stays
        # asking (v3 pin): only a noun-first fragment or a recording
        # imperative leads with the WHAT before the number.
        if (result.category_name is not None
                and result.category_kind in ("income", "expense")
                and not _has_clause_verb(low)
                and _fragment_is_lead(low)):
            frag = _fragment_direction(low)
            if frag is not None and frag == result.category_kind:
                result.type = frag
                result.reasons.append(
                    f"No direction word, but {result.category_name} only ever means money "
                    f"{'in' if frag == 'income' else 'out'} — please check when you confirm.")
    else:
        result.reasons.append("Direction: " + direction_note + ".")

    category_score = 0
    category_tie = False
    if direction:
        ranked = _score_categories(low, direction, db, workspace_id)
        if ranked and ranked[0][1] >= 2:
            # A tie between two strong matches is genuinely ambiguous —
            # say so honestly instead of picking one with high confidence.
            if len(ranked) > 1 and ranked[0][1] == ranked[1][1] and ranked[0][1] >= 3:
                result.category_name = ranked[0][0]
                result.category_kind = direction
                category_score = ranked[0][1]
                category_tie = True
                result.reasons.append(
                    f"Category looks like {ranked[0][0]} — but {ranked[1][0]} also fits, "
                    "so please double-check."
                )
            else:
                result.category_name = ranked[0][0]
                result.category_kind = direction
                category_score = ranked[0][1]
                result.reasons.append(f"Category looks like {ranked[0][0]}.")
        elif ranked and ranked[0][1] == 1:
            result.category_name = ranked[0][0]
            result.category_kind = direction
            category_score = 1
            result.reasons.append(
                f"Category is probably {ranked[0][0]}, but only a weak hint matched — please check."
            )
        else:
            # Fall back to a generic bucket so nothing is lost; the user can
            # rename it when confirming.
            result.category_name = "Other Income" if direction == "income" else "Other Expense"
            result.category_kind = direction
            result.reasons.append(
                "No familiar category matched, so I used "
                f"{result.category_name} — you can change it when you confirm."
            )

    # "I paid Ravi back ₹3000" is repaying a loan even though "paid" and
    # "back" are not next to each other ("paid back" as one phrase is
    # already an EMI & Loan keyword — this covers the split form).
    if (direction == "expense" and result.category_name == "Other Expense"
            and re.search(r"\b(paid|gave|pay)\b.{0,25}\bback\b", low)):
        result.category_name = "EMI & Loan"
        result.category_kind = "expense"
        category_score = 2
        result.reasons.append("Category looks like EMI & Loan (money paid back).")

    # Giving money to a person is a gift ("gave 1000 to mom", "gave 1000
    # 2 mom" — the "2" is chat shorthand for "to") — the category is
    # Gifts, not a generic bucket.
    if (direction == "expense" and result.category_name == "Other Expense"
            and re.search(
                r"\bgave\b.{0,40}?\b(?:to\s+|2\s+)?(mom|mum|dad|mother|father|sister|"
                r"brother|friend|wife|husband|uncle|aunt|cousin|son|daughter)\b", low)):
        result.category_name = "Gifts"
        result.category_kind = "expense"
        category_score = 2
        result.reasons.append("Category looks like Gifts (money given to family/friend).")

    # Confidence and confirmation decision — honest by construction.
    # HIGH needs all three: an explicit amount, a clear direction, and a
    # category matched on a real noun/phrase (score >= 2).
    if amount is None or direction is None:
        result.needs_confirmation = True
        result.confidence = "low"
    elif amount_strength == "bare":
        result.needs_confirmation = True
        result.confidence = "medium"
        result.reasons.append("The amount had no ₹ or unit next to it, so please double-check it.")
    elif amount_strength == "computed":
        result.needs_confirmation = True
        result.confidence = "medium"
        result.reasons.append("The amount was worked out from a percentage, so please double-check it.")
    elif result.category_name in ("Other Income", "Other Expense") or category_score < 2:
        result.needs_confirmation = True
        result.confidence = "medium"
    elif category_tie:
        result.needs_confirmation = True
        result.confidence = "medium"
    else:
        result.needs_confirmation = False
        result.confidence = "high"
    return result


def _finish_kind_result(result: ParseResult, amount_strength: str) -> None:
    """Confidence for an asset / liability / transfer draft: HIGH needs an
    explicit amount and a clear kind; a bare number or a missing amount
    always asks the user to check."""
    if result.amount is None:
        result.needs_confirmation = True
        result.confidence = "low"
    elif amount_strength == "bare":
        result.needs_confirmation = True
        result.confidence = "medium"
        result.reasons.append("The amount had no ₹ or unit next to it, so please double-check it.")
    elif amount_strength == "computed":
        result.needs_confirmation = True
        result.confidence = "medium"
        result.reasons.append("The amount was worked out from a percentage, so please double-check it.")
    else:
        result.needs_confirmation = False
        result.confidence = "high"


def get_or_create_category(db: Session, workspace_id: str, kind: str, name: str) -> Category:
    """Create the category on demand — sections build themselves from the
    words the user types, exactly as requested."""
    cat = (
        db.query(Category)
        .filter(Category.workspace_id == workspace_id, Category.kind == kind, Category.name == name)
        .first()
    )
    if cat:
        return cat
    palette = {
        "Salary": "#22c55e", "Business": "#0ea5e9", "Gift": "#f472b6", "Freelance": "#a78bfa",
        "Interest": "#34d399", "Dividend": "#2dd4bf", "Rental Income": "#38bdf8",
        "Refund": "#4ade80", "Investment Income": "#a3e635", "Other Income": "#86efac",
        "Rent": "#f97316", "Groceries": "#84cc16", "Food & Dining": "#fb923c",
        "Travel": "#38bdf8", "Fuel": "#facc15", "Utilities": "#eab308",
        "Shopping": "#ec4899", "Entertainment": "#c084fc", "Healthcare": "#f87171",
        "Education": "#60a5fa", "Subscriptions": "#818cf8", "Insurance": "#94a3b8",
        "EMI & Loan": "#fb7185", "Transport": "#2dd4bf", "Other Expense": "#fca5a5",
        "Housing": "#b45309", "Investments": "#f59e0b",
        "Donations": "#ea580c", "Gifts": "#f472b6", "Fines & Fees": "#dc2626",
        "Tax": "#991b1b", "Pension": "#15803d",
    }
    cat = Category(
        workspace_id=workspace_id,
        kind=kind,
        name=name,
        color=palette.get(name, "#6366f1"),
        keywords=[],
    )
    db.add(cat)
    db.flush()
    return cat
