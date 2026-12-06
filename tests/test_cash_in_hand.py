"""Cash in hand: the money the user actually has to spend.

Cash in hand = opening balances + income - expenses - asset purchases
- investment purchases + cash received from borrowing, floored at zero.
Loan repayments and EMIs are expenses, so they are counted once, in
expenses. A spend that costs more than the cash in hand is refused with
a plain-words shortfall unless the user explicitly agrees to borrow
the shortfall, in which case a liability is created for exactly that
shortfall and the spend goes through. Nothing is borrowed on its own.
"""
from decimal import Decimal


def _h(ws):
    return {"X-Workspace-Id": ws}


def _txn(client, ws, acc, type_, amount, category="Groceries", date="2026-12-01",
         borrow=False):
    body = {"type": type_, "amount": str(amount), "date": date,
            "description": category, "account_id": acc, "source": "manual",
            "category_name": category}
    if borrow:
        body["borrow_shortfall"] = True
    r = client.post("/api/v1/transactions", json=body, headers=_h(ws))
    assert r.status_code == 201, (r.status_code, r.text)
    return r


def _asset(client, ws, name, kind, amount, borrow=False):
    body = {"name": name, "kind": kind, "current_value": str(amount)}
    if borrow:
        body["borrow_shortfall"] = True
    r = client.post("/api/v1/assets", json=body, headers=_h(ws))
    assert r.status_code == 201, (r.status_code, r.text)
    return r


def _liability(client, ws, name, kind, amount):
    r = client.post("/api/v1/liabilities", json={
        "name": name, "kind": kind, "outstanding_amount": str(amount)},
        headers=_h(ws))
    assert r.status_code == 201, (r.status_code, r.text)
    return r


def _net_worth(client, ws):
    r = client.get("/api/v1/net-worth", headers=_h(ws))
    assert r.status_code == 200, r.text
    return r.json()


def _dashboard(client, ws):
    r = client.get("/api/v1/dashboard", headers=_h(ws))
    assert r.status_code == 200, r.text
    return r.json()


def _cash(client, ws):
    return Decimal(_dashboard(client, ws)["cash_in_hand"])


def test_cash_in_hand_december_scenario(account):
    """December data: salary 1,00,000, car 50,000, NVIDIA 25,000,
    rent 10,000, groceries 5,000, travel 5,000 -> cash in hand 5,000 and
    net worth 80,000 (cash 5,000 + assets 75,000 - liabilities 0). The
    20,000 of expenses is consumed, so it does not sit in net worth:
    1,00,000 earned - 20,000 spent = 80,000. (The 95,000 figure is the
    total money out — 75,000 assets + 20,000 expenses — not assets.)"""
    client, ws, acc = account
    _txn(client, ws, acc, "income", "100000", category="Salary")
    _asset(client, ws, "Car", "vehicle", "50000")
    _asset(client, ws, "NVIDIA", "investment", "25000")
    _txn(client, ws, acc, "expense", "10000", category="Rent", date="2026-12-02")
    _txn(client, ws, acc, "expense", "5000", category="Groceries", date="2026-12-02")
    _txn(client, ws, acc, "expense", "5000", category="Travel", date="2026-12-05")
    assert _cash(client, ws) == Decimal("5000")
    nw = _net_worth(client, ws)
    assert Decimal(nw["net_worth"]) == Decimal("80000")
    assert Decimal(nw["accounts"]) == Decimal("5000")
    assert Decimal(nw["assets"]) == Decimal("75000")
    assert Decimal(nw["liabilities"]) == Decimal("0")


def test_dashboard_shows_overall_cash_in_hand(account):
    client, ws, acc = account
    _txn(client, ws, acc, "income", "100000", category="Salary")
    _asset(client, ws, "Car", "vehicle", "50000")
    data = _dashboard(client, ws)
    assert "cash_in_hand" in data
    assert Decimal(data["cash_in_hand"]) == Decimal("50000")


def test_spend_beyond_cash_is_blocked(account):
    """Cash 5,000; a 10,000 grocery spend must NOT be saved as a plain
    expense — the API answers 422 with a plain-words shortfall."""
    client, ws, acc = account
    _txn(client, ws, acc, "income", "100000", category="Salary")
    _asset(client, ws, "Car", "vehicle", "50000")
    _asset(client, ws, "NVIDIA", "investment", "25000")
    _txn(client, ws, acc, "expense", "10000", category="Rent")
    _txn(client, ws, acc, "expense", "5000", category="Groceries")
    _txn(client, ws, acc, "expense", "5000", category="Travel")
    assert _cash(client, ws) == Decimal("5000")
    r = client.post("/api/v1/transactions", json={
        "type": "expense", "amount": "10000", "date": "2026-12-06",
        "description": "Groceries", "account_id": acc, "source": "manual",
        "category_name": "Groceries"}, headers=_h(ws))
    assert r.status_code == 422, (r.status_code, r.text)
    detail = r.json()["detail"]
    assert detail["code"] == "not_enough_cash"
    assert Decimal(detail["cash_in_hand"]) == Decimal("5000")
    assert Decimal(detail["amount"]) == Decimal("10000")
    assert Decimal(detail["shortfall"]) == Decimal("5000")
    assert "short" in detail["message"].lower()
    # Nothing was saved: cash and net worth are unchanged.
    assert _cash(client, ws) == Decimal("5000")
    nw = _net_worth(client, ws)
    assert Decimal(nw["net_worth"]) == Decimal("80000")


def test_borrow_to_spend_creates_liability(account):
    """Cash 5,000; a 10,000 spend with borrow_shortfall creates a 5,000
    liability, the spend is saved, cash is 0 (never negative), and the
    net worth falls by the new liability."""
    client, ws, acc = account
    _txn(client, ws, acc, "income", "100000", category="Salary")
    _asset(client, ws, "Car", "vehicle", "50000")
    _asset(client, ws, "NVIDIA", "investment", "25000")
    _txn(client, ws, acc, "expense", "10000", category="Rent")
    _txn(client, ws, acc, "expense", "5000", category="Groceries")
    _txn(client, ws, acc, "expense", "5000", category="Travel")
    assert _cash(client, ws) == Decimal("5000")
    r = client.post("/api/v1/transactions", json={
        "type": "expense", "amount": "10000", "date": "2026-12-06",
        "description": "Groceries", "account_id": acc, "source": "manual",
        "category_name": "Groceries", "borrow_shortfall": True},
        headers=_h(ws))
    assert r.status_code == 201, (r.status_code, r.text)
    assert _cash(client, ws) == Decimal("0")
    nw = _net_worth(client, ws)
    assert Decimal(nw["liabilities"]) == Decimal("5000")
    # Cash 0 + assets 75,000 - liabilities 5,000.
    assert Decimal(nw["net_worth"]) == Decimal("70000")
    # The borrow is a liability that brought cash in.
    r = client.get("/api/v1/liabilities", headers=_h(ws))
    assert r.status_code == 200, r.text
    names = [liab["name"] for liab in r.json()]
    assert any("Groceries" in n for n in names), names


def test_borrow_cash_then_spend(account):
    """Borrowing 20,000 from Dad puts cash in hand; a spend within it
    works and cash drops accordingly."""
    client, ws, acc = account
    _liability(client, ws, "Loan from Dad", "loan", "20000")
    assert _cash(client, ws) == Decimal("20000")
    _txn(client, ws, acc, "expense", "15000", category="Groceries")
    assert _cash(client, ws) == Decimal("5000")
    nw = _net_worth(client, ws)
    assert Decimal(nw["liabilities"]) == Decimal("20000")
    assert Decimal(nw["net_worth"]) == Decimal("-15000")


def test_cash_never_negative_after_many_spends(account):
    """A battery of spends that would drive cash negative must all be
    refused (or borrow-covered); the final cash is never below zero."""
    client, ws, acc = account
    _txn(client, ws, acc, "income", "10000", category="Salary")
    # Every one of these costs more than the 10,000 cash in hand.
    for amount in ("20000", "15000", "30000", "10001"):
        r = client.post("/api/v1/transactions", json={
            "type": "expense", "amount": amount, "date": "2026-12-06",
            "description": "Groceries", "account_id": acc, "source": "manual",
            "category_name": "Groceries"}, headers=_h(ws))
        assert r.status_code == 422, (amount, r.status_code, r.text)
    assert _cash(client, ws) == Decimal("10000")
    # Borrow the shortfall on one spend; cash ends at exactly zero.
    r = client.post("/api/v1/transactions", json={
        "type": "expense", "amount": "12000", "date": "2026-12-06",
        "description": "Groceries", "account_id": acc, "source": "manual",
        "category_name": "Groceries", "borrow_shortfall": True},
        headers=_h(ws))
    assert r.status_code == 201, (r.status_code, r.text)
    assert _cash(client, ws) == Decimal("0")


def test_asset_purchase_blocked_without_cash(account):
    """A car costs cash: with no income it is refused, and with the
    user's agreement it borrows the shortfall and goes through."""
    client, ws, acc = account
    r = client.post("/api/v1/assets", json={
        "name": "Car", "kind": "vehicle", "current_value": "50000"},
        headers=_h(ws))
    assert r.status_code == 422, (r.status_code, r.text)
    assert r.json()["detail"]["code"] == "not_enough_cash"
    r = client.post("/api/v1/assets", json={
        "name": "Car", "kind": "vehicle", "current_value": "50000",
        "borrow_shortfall": True}, headers=_h(ws))
    assert r.status_code == 201, (r.status_code, r.text)
    assert _cash(client, ws) == Decimal("0")
    nw = _net_worth(client, ws)
    assert Decimal(nw["assets"]) == Decimal("50000")
    assert Decimal(nw["liabilities"]) == Decimal("50000")
    assert Decimal(nw["net_worth"]) == Decimal("0")


def test_old_home_loan_does_not_inflate_cash(account):
    """A home loan recorded under the old model (the money went to the
    seller) must not retroactively put cash in hand."""
    client, ws, acc = account
    _txn(client, ws, acc, "income", "50000", category="Salary")
    _liability(client, ws, "Home loan", "mortgage", "5000000")
    assert _cash(client, ws) == Decimal("50000")
    nw = _net_worth(client, ws)
    assert Decimal(nw["net_worth"]) == Decimal("-4950000")


def test_personal_loan_brings_cash(account):
    """A personal loan is paid to the user, so it puts cash in hand."""
    client, ws, acc = account
    _liability(client, ws, "Personal loan", "loan", "20000")
    assert _cash(client, ws) == Decimal("20000")


def test_monthly_cash_left_counts_borrowing(account):
    """The month's "cash left" is income + borrowing received - money
    out. A month where the user borrowed to cover spending is not short:
    without the borrowing it would read negative, with it it is exact."""
    from datetime import date

    client, ws, acc = account
    today = str(date.today())
    _txn(client, ws, acc, "income", "50000", category="Salary", date=today)
    _txn(client, ws, acc, "expense", "40000", category="Rent", date=today)
    # The asset costs 20000 but only 10000 cash is in hand, so buying it
    # borrows the 10000 shortfall. It needs an acquired date to count in
    # the month's assets (assets without one cannot be placed in a month).
    r = client.post("/api/v1/assets", json={
        "name": "Bike", "kind": "vehicle", "current_value": "20000",
        "acquired_date": today, "borrow_shortfall": True}, headers=_h(ws))
    assert r.status_code == 201, (r.status_code, r.text)
    data = _dashboard(client, ws)
    # 50000 income + 10000 borrowed - 40000 expenses - 20000 asset = 0.
    assert Decimal(data["month"]["cash_left"]) == Decimal("0")
    assert Decimal(data["cash_in_hand"]) == Decimal("0")
    # Borrowing 20000 more puts 20000 cash in hand, this month and overall.
    _liability(client, ws, "Loan from Dad", "loan", "20000")
    data = _dashboard(client, ws)
    assert Decimal(data["month"]["cash_left"]) == Decimal("20000")
    assert Decimal(data["cash_in_hand"]) == Decimal("20000")
