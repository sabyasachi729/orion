"""End-to-end API tests: auth, dialog-box flow, budgets, delete-everywhere,
analytics, forecasting honesty and the dashboard."""
from datetime import date, timedelta

from tests.conftest import make_txn, register_verified


def test_auth_and_workspace_flow(client):
    register_verified(client, "A", "flow@example.com")
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 200
    assert r.json()["email"] == "flow@example.com"
    r = client.post("/api/v1/auth/login", json={"email": "flow@example.com", "password": "wrongpass"})
    assert r.status_code == 401
    r = client.post("/api/v1/workspaces", json={"name": "Home", "type": "personal"})
    assert r.status_code == 201
    ws = r.json()["id"]
    r = client.get("/api/v1/workspaces/current", headers={"X-Workspace-Id": ws})
    assert r.json()["name"] == "Home"


def test_personal_onboarding_auto_creates_one_account(client):
    register_verified(client, "Priya", "personal@example.com")
    r = client.post("/api/v1/workspaces", json={"name": "My Money", "type": "personal",
                                                "members": [{"name": "Priya"}]})
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["type"] == "personal"
    assert len(data["members"]) == 1
    assert data["members"][0]["name"] == "Priya"
    assert data["account"]["name"] == "My Account"
    # Exactly one account, and it is the auto-created one.
    ws = data["id"]
    r = client.get("/api/v1/accounts", headers={"X-Workspace-Id": ws})
    assert len(r.json()) == 1
    assert r.json()[0]["id"] == data["account"]["id"]
    # No manual account creation any more.
    r = client.post("/api/v1/accounts", json={"name": "Second", "type": "bank"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 405


def test_joint_onboarding_needs_two_members(client):
    register_verified(client, "Asha", "joint@example.com")
    # One member only → rejected.
    r = client.post("/api/v1/workspaces", json={"name": "Home", "type": "joint",
                                                "members": [{"name": "Asha"}]})
    assert r.status_code == 400
    # Two members → created, with the joint account.
    r = client.post("/api/v1/workspaces", json={"name": "Home", "type": "joint",
                                                "members": [{"name": "Asha", "relation": "self"},
                                                            {"name": "Ravi", "relation": "spouse"}]})
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["account"]["name"] == "Joint Account"
    names = {m["name"] for m in data["members"]}
    assert names == {"Asha", "Ravi"}
    assert [m for m in data["members"] if m["name"] == "Ravi"][0]["relation"] == "spouse"


def test_business_single_and_group_onboarding(client):
    register_verified(client, "Kiran", "biz@example.com")
    # Business without saying single or group → rejected.
    r = client.post("/api/v1/workspaces", json={"name": "Shop", "type": "business"})
    assert r.status_code == 400
    # Single person → created.
    r = client.post("/api/v1/workspaces", json={"name": "Shop", "type": "business",
                                                "business_kind": "single",
                                                "members": [{"name": "Kiran"}]})
    assert r.status_code == 201, r.text
    assert r.json()["business_kind"] == "single"
    assert r.json()["account"]["name"] == "Business Account"
    # Group with shares that do not add to 100 → rejected.
    r = client.post("/api/v1/workspaces", json={"name": "Startup", "type": "business",
                                                "business_kind": "group",
                                                "members": [{"name": "Kiran", "equity_share": "60"},
                                                            {"name": "Meera", "equity_share": "30"}]})
    assert r.status_code == 400
    # Group with shares adding to 100 → created, shares stored.
    r = client.post("/api/v1/workspaces", json={"name": "Startup", "type": "business",
                                                "business_kind": "group",
                                                "members": [{"name": "Kiran", "role": "owner", "equity_share": "60"},
                                                            {"name": "Meera", "role": "partner", "equity_share": "40"}]})
    assert r.status_code == 201, r.text
    data = r.json()
    shares = {m["name"]: m["equity_share"] for m in data["members"]}
    assert shares == {"Kiran": "60.00", "Meera": "40.00"}
    # One account per workspace even for the group.
    r = client.get("/api/v1/accounts", headers={"X-Workspace-Id": data["id"]})
    assert len(r.json()) == 1


def test_multiple_workspaces_each_get_their_own_account(client):
    register_verified(client, "Zed", "multi@example.com")
    r1 = client.post("/api/v1/workspaces", json={"name": "Personal", "type": "personal"})
    r2 = client.post("/api/v1/workspaces", json={"name": "Side Biz", "type": "business",
                                                 "business_kind": "single"})
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["account"]["id"] != r2.json()["account"]["id"]
    assert r1.json()["account"]["name"] == "My Account"
    assert r2.json()["account"]["name"] == "Business Account"


def test_joint_dashboard_shows_per_member_breakdown(client):
    register_verified(client, "Asha", "jointdash@example.com")
    r = client.post("/api/v1/workspaces", json={"name": "Home", "type": "joint",
                                                "members": [{"name": "Asha"}, {"name": "Ravi", "relation": "spouse"}]})
    ws = r.json()["id"]
    members = {m["name"]: m["id"] for m in r.json()["members"]}
    acc = client.get("/api/v1/accounts", headers={"X-Workspace-Id": ws}).json()[0]["id"]
    today = str(date.today())
    make_txn(client, ws, acc, "income", 50000, today, "Asha salary", "Salary")
    # Attribute one expense to Ravi via member_id.
    body = {"type": "expense", "amount": "3000", "date": today, "description": "Ravi groceries",
            "account_id": acc, "category_name": "Groceries", "member_id": members["Ravi"], "source": "dialog"}
    r = client.post("/api/v1/transactions", json=body, headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    assert r.json()["member_name"] == "Ravi"
    r = client.get("/api/v1/dashboard", headers={"X-Workspace-Id": ws})
    d = r.json()
    assert d["workspace_type"] == "joint"
    by_name = {m["member_name"]: m for m in d["member_breakdown"]}
    assert by_name["Ravi"]["expense"] == "3000.00"
    assert by_name["Shared"]["income"] == "50000.00"


def test_business_dashboard_shows_profit_and_equity(client):
    register_verified(client, "Kiran", "bizdash@example.com")
    r = client.post("/api/v1/workspaces", json={"name": "Startup", "type": "business",
                                                "business_kind": "group",
                                                "members": [{"name": "Kiran", "equity_share": "60"},
                                                            {"name": "Meera", "equity_share": "40"}]})
    ws = r.json()["id"]
    acc = client.get("/api/v1/accounts", headers={"X-Workspace-Id": ws}).json()[0]["id"]
    today = str(date.today())
    make_txn(client, ws, acc, "income", 100000, today, "client payment", "Business")
    make_txn(client, ws, acc, "expense", 40000, today, "office rent", "Rent")
    r = client.get("/api/v1/dashboard", headers={"X-Workspace-Id": ws})
    d = r.json()
    assert d["workspace_type"] == "business"
    assert d["profit"] == "60000.00"
    eq = {e["member_name"]: e for e in d["equity_overview"]}
    assert eq["Kiran"]["equity_share"] == "60.00"
    assert eq["Kiran"]["profit_share"] == "36000.00"
    assert eq["Meera"]["profit_share"] == "24000.00"


def test_dialog_box_flow_creates_transaction(account):
    client, ws, acc = account
    # 1. Parse the sentence (nothing saved yet).
    r = client.post("/api/v1/transactions/parse", json={"text": "I received ₹50,000 as salary"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 200
    parsed = r.json()
    assert parsed["type"] == "income" and parsed["amount"] == "50000"
    assert parsed["needs_confirmation"] is False
    # 2. Confirm → create.
    body = {"type": parsed["type"], "amount": parsed["amount"], "date": parsed["date"],
            "description": parsed["description"], "account_id": acc,
            "category_name": parsed["category_name"], "raw_text": parsed["raw_text"], "source": "dialog"}
    r = client.post("/api/v1/transactions", json=body, headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    assert r.json()["category_name"] == "Salary"
    # 3. It appears in the list and in the account balance.
    r = client.get("/api/v1/transactions", headers={"X-Workspace-Id": ws})
    assert len(r.json()) == 1
    r = client.get("/api/v1/accounts", headers={"X-Workspace-Id": ws})
    assert r.json()[0]["balance"] == "50000.00"


def test_budget_warning_at_75_percent(account):
    client, ws, acc = account
    r = client.post("/api/v1/budgets", json={"category_id": None, "period": "monthly",
                                             "limit_amount": "10000", "start_date": str(date.today().replace(day=1))},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    # The expenses below need cash in hand first.
    make_txn(client, ws, acc, "income", 10000, str(date.today()), "salary", "Salary")
    make_txn(client, ws, acc, "expense", 7000, str(date.today()), "rent", "Rent")
    r = client.get("/api/v1/budgets/status", headers={"X-Workspace-Id": ws})
    status = r.json()[0]
    assert status["spent"] == "7000.00"
    assert status["pct_used"] == 70.0
    assert status["warning"] is False
    make_txn(client, ws, acc, "expense", 1000, str(date.today()), "groceries", "Groceries")
    r = client.get("/api/v1/budgets/status", headers={"X-Workspace-Id": ws})
    status = r.json()[0]
    assert status["pct_used"] == 80.0
    assert status["warning"] is True
    # A warning notification was created.
    r = client.get("/api/v1/notifications", headers={"X-Workspace-Id": ws})
    assert any(n["kind"] == "budget_warning" for n in r.json())


def test_delete_removes_from_database(account):
    client, ws, acc = account
    # The expense needs cash in hand first; the income is removed
    # again at the end so the balance returns to zero.
    income_txn = make_txn(client, ws, acc, "income", 2500, str(date.today()), "salary", "Salary")
    txn = make_txn(client, ws, acc, "expense", 2500, str(date.today()), "wrong entry", "Shopping")
    txn_id = txn["id"]
    r = client.delete(f"/api/v1/transactions/{txn_id}", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200
    # Gone from the list…
    r = client.get("/api/v1/transactions", headers={"X-Workspace-Id": ws})
    assert all(t["id"] != txn_id for t in r.json())
    # …and gone from the database itself (GET 404s).
    r = client.get(f"/api/v1/transactions/{txn_id}", headers={"X-Workspace-Id": ws})
    assert r.status_code == 404
    # Balance is back to zero.
    r = client.delete(f"/api/v1/transactions/{income_txn['id']}", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200
    r = client.get("/api/v1/accounts", headers={"X-Workspace-Id": ws})
    assert r.json()[0]["balance"] == "0.00"


def test_day_and_month_tracking(account):
    client, ws, acc = account
    today = date.today()
    make_txn(client, ws, acc, "income", 50000, str(today), "salary", "Salary")
    make_txn(client, ws, acc, "expense", 10000, str(today), "rent", "Rent")
    make_txn(client, ws, acc, "expense", 1500, str(today), "groceries", "Groceries")
    r = client.get(f"/api/v1/analytics/monthly?year={today.year}&month={today.month}",
                   headers={"X-Workspace-Id": ws})
    assert r.json()["income"] == "50000.00"
    assert r.json()["expense"] == "11500.00"
    assert r.json()["net"] == "38500.00"
    r = client.get(f"/api/v1/analytics/daily?start={today}&end={today}", headers={"X-Workspace-Id": ws})
    assert r.json()[0]["expense"] == "11500.00"
    r = client.get(f"/api/v1/analytics/categories?start={today.replace(day=1)}&end={today}&kind=expense",
                   headers={"X-Workspace-Id": ws})
    cats = {c["category"]: c["amount"] for c in r.json()}
    assert cats["Rent"] == "10000.00"


def test_forecast_is_honest_with_little_history(account):
    client, ws, acc = account
    r = client.get("/api/v1/forecast", headers={"X-Workspace-Id": ws})
    body = r.json()
    assert body["ready"] is False
    assert "at least 3 months" in body["reason"]
    # Regression: the Forecast page renders data.history unconditionally,
    # so the not-ready response must always carry a history list
    # (missing key crashed the page blank). See 2026-12-04 report.
    assert isinstance(body.get("history"), list)
    assert isinstance(body.get("projections"), list)


def test_goals_and_recurring(account):
    client, ws, acc = account
    r = client.post("/api/v1/goals", json={"name": "New laptop", "target_amount": "60000"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201
    goal_id = r.json()["id"]
    r = client.post(f"/api/v1/goals/{goal_id}/contribute",
                    json={"amount": "15000", "date": str(date.today())}, headers={"X-Workspace-Id": ws})
    assert r.json()["saved"] == "15000.00"
    assert r.json()["pct"] == 25.0
    r = client.post("/api/v1/recurring", json={"type": "expense", "amount": "10000", "description": "Rent",
                                               "frequency": "monthly", "next_due_date": str(date.today())},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201
    r = client.post("/api/v1/recurring/run-due", headers={"X-Workspace-Id": ws})
    assert r.json()["created"] == 1
    r = client.get("/api/v1/transactions", headers={"X-Workspace-Id": ws})
    assert any(t["source"] == "recurring" for t in r.json())


def test_net_worth_and_advisor(account):
    client, ws, acc = account
    make_txn(client, ws, acc, "income", 50000, str(date.today()), "salary", "Salary")
    # A personal loan is paid to the user, so it puts cash in hand.
    r = client.post("/api/v1/liabilities", json={"name": "Personal loan", "kind": "loan", "outstanding_amount": "20000"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201
    # The bike costs 80000 but only 70000 cash is in hand (50000 income
    # + 20000 personal loan), so buying it borrows the 10000 shortfall.
    r = client.post("/api/v1/assets", json={"name": "Bike", "kind": "vehicle", "current_value": "80000",
                                            "borrow_shortfall": True},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201
    r = client.get("/api/v1/net-worth", headers={"X-Workspace-Id": ws})
    # cash 0 (50000 + 20000 + 10000 − 80000) + assets 80000 − liabilities 30000
    assert r.json()["net_worth"] == "50000.00"
    r = client.get("/api/v1/advisor", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200
    assert len(r.json()["insights"]) > 0
    r = client.get("/api/v1/dashboard", headers={"X-Workspace-Id": ws})
    assert r.json()["month"]["income"] == "50000.00"


def test_import_preview_and_export(account):
    client, ws, acc = account
    csv_text = "date,type,amount,category,description\n2026-12-01,income,50000,Salary,monthly salary\n2026-12-02,expense,1200,Groceries,weekly shop\n"
    r = client.post("/api/v1/import/preview", files={"file": ("test.csv", csv_text, "text/csv")},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 200
    assert r.json()["valid_rows"] == 2
    r = client.post("/api/v1/import/confirm", files={"file": ("test.csv", csv_text, "text/csv")},
                    headers={"X-Workspace-Id": ws})
    assert r.json()["accepted"] == 2
    r = client.get("/api/v1/export/transactions", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200
    assert "monthly salary" in r.text


# ---------------------------------------------------------------- v3: dialog-box assets & liabilities
def test_dialog_asset_flow_creates_asset_and_net_worth(account):
    """Screenshot 1 through the real API: the car sentence parses as an
    asset, confirming it creates an Asset row (not an expense), and net
    worth reflects it."""
    client, ws, acc = account
    # The car costs cash, so the user must have it first: a salary of
    # 1 lakh makes the 1-lakh car exactly affordable (cash ends at 0).
    make_txn(client, ws, acc, "income", 100000, "2026-10-17", "salary", "Salary")
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "bought a car worth 1 lakh on 17th of oct 2026"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    parsed = r.json()
    assert parsed["record_kind"] == "asset"
    assert parsed["asset_kind"] == "vehicle"
    assert parsed["asset_name"] == "Car"
    assert parsed["amount"] == "100000"
    assert parsed["date"] == "2026-10-17"
    # Nothing is saved by parsing alone.
    assert client.get("/api/v1/assets", headers={"X-Workspace-Id": ws}).json() == []
    # Confirm → create the asset (the dialog box posts here).
    r = client.post("/api/v1/assets",
                    json={"name": parsed["asset_name"], "kind": parsed["asset_kind"],
                          "current_value": parsed["amount"], "acquired_date": parsed["date"],
                          "notes": "From dialog box: bought a car worth 1 lakh on 17th of oct 2026"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    # It is an asset, not an expense: the only transaction is the salary.
    txns = client.get("/api/v1/transactions", headers={"X-Workspace-Id": ws}).json()
    assert all(t["type"] == "income" for t in txns), txns
    assert not any(t["type"] == "expense" for t in txns), txns
    # Net worth reflects the new asset.
    r = client.get("/api/v1/net-worth", headers={"X-Workspace-Id": ws})
    assert r.json()["assets"] == "100000.00"
    assert r.json()["net_worth"] == "100000.00"


def test_dialog_liability_flow_creates_liability_and_net_worth(account):
    """A home loan taken through the dialog box becomes a liability
    (mortgage), and net worth drops by the amount owed."""
    client, ws, acc = account
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "took a home loan of 50 lakhs"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    parsed = r.json()
    assert parsed["record_kind"] == "liability"
    assert parsed["liability_kind"] == "mortgage"
    assert parsed["liability_name"] == "Home loan"
    assert parsed["amount"] == "5000000"
    r = client.post("/api/v1/liabilities",
                    json={"name": parsed["liability_name"], "kind": parsed["liability_kind"],
                          "outstanding_amount": parsed["amount"]},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    assert client.get("/api/v1/transactions", headers={"X-Workspace-Id": ws}).json() == []
    r = client.get("/api/v1/net-worth", headers={"X-Workspace-Id": ws})
    assert r.json()["liabilities"] == "5000000.00"
    assert r.json()["net_worth"] == "-5000000.00"


def test_dialog_apartment_and_misspelt_income(account):
    """Screenshots 3 and 4 through the real API."""
    client, ws, acc = account
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "bought a apartment worth 50000000 at 20th of oct 2026"},
                    headers={"X-Workspace-Id": ws})
    parsed = r.json()
    assert parsed["record_kind"] == "asset"
    assert parsed["asset_kind"] == "property"
    assert parsed["amount"] == "50000000"
    assert parsed["date"] == "2026-10-20"
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "recieved 4000 from someone"},
                    headers={"X-Workspace-Id": ws})
    parsed = r.json()
    assert parsed["record_kind"] == "transaction"
    assert parsed["type"] == "income"
    assert parsed["amount"] == "4000"


def test_parse_direction_unknown_returns_no_type(account):
    """The parser must never silently default an unknown direction to
    expense — the API returns type None and the form must make the user
    choose."""
    client, ws, acc = account
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "Rs. 750 for groceries"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 200
    assert r.json()["type"] is None
    assert r.json()["needs_confirmation"] is True


# ---------------------------------------------------------------- v3: forecast
def test_forecast_twelve_months_works(account):
    """Screenshot 5: the "Next 12 months" option used to hit the backend
    cap (le=6) and show raw validation JSON. It must return 200 now."""
    client, ws, acc = account
    r = client.get("/api/v1/forecast?months_ahead=12", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    assert r.json()["ready"] is False  # not enough history yet
    # With 3+ months of history, 12 projections come back.
    today = date.today()
    # The expenses below need cash in hand first.
    make_txn(client, ws, acc, "income", 50000, str(today), "salary", "Salary")
    for months_back, amount in ((3, 9000), (2, 10000), (1, 11000)):
        d = today.replace(day=1) - timedelta(days=30 * months_back)
        make_txn(client, ws, acc, "expense", amount, str(d), "monthly spend", "Groceries")
    r = client.get("/api/v1/forecast?months_ahead=12", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ready"] is True
    assert len(body["projections"]) == 12
    assert body["months_used"] >= 3
    # The old cap is gone: 13 is still rejected, but with a plain message.
    r = client.get("/api/v1/forecast?months_ahead=13", headers={"X-Workspace-Id": ws})
    assert r.status_code == 422


# ---------------------------------------------------------------- v10: multi-item
def test_parse_multi_returns_items_list(account):
    """The v10 screenshot sentence through the real /parse: two asset
    drafts in ``items``, the first repeated at the top level so a
    single entry behaves exactly as before."""
    client, ws, acc = account
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "i bought a bike and car for 50000 and 300000 yesterday"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["items"]) == 2
    assert body["record_kind"] == "asset" and body["amount"] == "50000"  # top level = first
    first, second = body["items"]
    assert first["asset_name"] == "Bike" and first["amount"] == "50000"
    assert second["asset_name"] == "Car" and second["amount"] == "300000"
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    assert first["date"] == second["date"] == yesterday  # shared "yesterday"


def test_parse_multi_saves_all_items_and_history(account):
    """Parse → confirm each item (the dialog box's sequential saves) →
    both appear in the unified history with their own dates/amounts."""
    from decimal import Decimal

    client, ws, acc = account
    # The bike and car cost cash, so the user needs it first.
    make_txn(client, ws, acc, "income", 500000, str(date.today()), "salary", "Salary")
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "i bought a bike and car for 50000 and 300000 yesterday"},
                    headers={"X-Workspace-Id": ws})
    items = r.json()["items"]
    for it in items:
        r = client.post("/api/v1/assets",
                        json={"name": it["asset_name"], "kind": it["asset_kind"],
                              "current_value": it["amount"], "acquired_date": it["date"]},
                        headers={"X-Workspace-Id": ws})
        assert r.status_code == 201, r.text
    r = client.get("/api/v1/activity", headers={"X-Workspace-Id": ws})
    rows = [row for row in r.json() if row["kind"] == "asset"]
    assert len(rows) == 2, r.text
    by_name = {row["name"]: row for row in rows}
    assert Decimal(by_name["Bike"]["amount"]) == Decimal("50000")
    assert Decimal(by_name["Car"]["amount"]) == Decimal("300000")
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    assert by_name["Bike"]["date"] == by_name["Car"]["date"] == yesterday
    # Multi-expense sentence, same flow, with per-item dates.
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "paid rent 12000 on 1st dec and electricity 1500 on 5th dec"},
                    headers={"X-Workspace-Id": ws})
    for it in r.json()["items"]:
        r = client.post("/api/v1/transactions",
                        json={"type": it["type"], "amount": it["amount"], "date": it["date"],
                              "category_name": it["category_name"],
                              "description": it["category_name"]},
                        headers={"X-Workspace-Id": ws})
        assert r.status_code == 201, r.text
    r = client.get("/api/v1/activity", headers={"X-Workspace-Id": ws})
    expenses = [row for row in r.json() if row["kind"] == "expense"]
    assert len(expenses) == 2, r.text
    by_amount = {row["amount"]: row for row in expenses}
    assert by_amount["12000.00"]["date"] == "2026-12-01"
    assert by_amount["1500.00"]["date"] == "2026-12-05"


def test_quantity_persists_on_transaction_asset_and_history(account):
    """'bought 3 shirts for 1500' → the quantity rides from the parse
    through the save into the transaction and the history row; same
    for '10 shares of Infosys' as an asset."""
    from decimal import Decimal

    client, ws, acc = account
    # The shirts and the shares cost cash, so the user needs it first.
    make_txn(client, ws, acc, "income", 50000, str(date.today()), "salary", "Salary")
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "bought 3 shirts for 1500"},
                    headers={"X-Workspace-Id": ws})
    parsed = r.json()
    assert parsed["quantity"] == "3" and parsed["quantity_unit"] is None
    r = client.post("/api/v1/transactions",
                    json={"type": parsed["type"], "amount": parsed["amount"], "date": parsed["date"],
                          "category_name": parsed["category_name"], "description": "Shirts",
                          "quantity": parsed["quantity"], "quantity_unit": parsed["quantity_unit"]},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    assert Decimal(str(r.json()["quantity"])) == Decimal("3")
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "bought 10 shares of Infosys for 15000"},
                    headers={"X-Workspace-Id": ws})
    parsed = r.json()
    assert parsed["record_kind"] == "asset"
    assert parsed["quantity"] == "10" and parsed["quantity_unit"] == "shares"
    r = client.post("/api/v1/assets",
                    json={"name": parsed["asset_name"], "kind": parsed["asset_kind"],
                          "current_value": parsed["amount"], "acquired_date": parsed["date"],
                          "quantity": parsed["quantity"], "quantity_unit": parsed["quantity_unit"]},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    r = client.get("/api/v1/activity", headers={"X-Workspace-Id": ws})
    asset_row = [row for row in r.json() if row["kind"] == "asset"][0]
    assert Decimal(str(asset_row["quantity"])) == Decimal("10")
    assert asset_row["quantity_unit"] == "shares"


# ---------------------------------------------------------------- v13: percentages
def test_parse_percentages_of_remaining_and_save(account):
    """The v13 screenshot sentence through the real /parse: five drafts
    — salary, bike asset, and three percentage entries computed from
    the ₹50,000 remaining — then the dialog box's sequential saves
    land all five in history."""
    from decimal import Decimal

    client, ws, acc = account
    r = client.post(
        "/api/v1/transactions/parse",
        json={"text": "Received salary of 1 lakh on Dec 1st 2026, bought a bike worth 50k "
                      "the next day! Of the remaining amount, spent 20% on rent, 10% on "
                      "groceries and invested half on NVIDIA stocks!"},
        headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 5, items
    salary, bike, rent, groceries, nvidia = items
    assert (salary["type"], salary["amount"], salary["category_name"], salary["date"]) == (
        "income", "100000", "Salary", "2026-12-01")
    assert (bike["record_kind"], bike["asset_name"], bike["amount"], bike["date"]) == (
        "asset", "Bike", "50000", "2026-12-02")
    assert (rent["type"], rent["amount"], rent["category_name"], rent["date"]) == (
        "expense", "10000", "Rent", "2026-12-02")
    assert (groceries["type"], groceries["amount"], groceries["category_name"], groceries["date"]) == (
        "expense", "5000", "Groceries", "2026-12-02")
    assert (nvidia["record_kind"], nvidia["asset_name"], nvidia["amount"], nvidia["date"]) == (
        "asset", "NVIDIA stocks", "25000", "2026-12-02")
    assert any("20% of the remaining" in reason for reason in rent["reasons"])
    for it in items:
        if it["record_kind"] == "asset":
            r = client.post("/api/v1/assets",
                            json={"name": it["asset_name"], "kind": it["asset_kind"],
                                  "current_value": it["amount"], "acquired_date": it["date"]},
                            headers={"X-Workspace-Id": ws})
        else:
            r = client.post("/api/v1/transactions",
                            json={"type": it["type"], "amount": it["amount"], "date": it["date"],
                                  "category_name": it["category_name"], "description": it["category_name"]},
                            headers={"X-Workspace-Id": ws})
        assert r.status_code == 201, r.text
    r = client.get("/api/v1/activity", headers={"X-Workspace-Id": ws})
    rows = r.json()
    assert len([row for row in rows if row["kind"] == "asset"]) == 2, r.text
    assert len([row for row in rows if row["kind"] == "expense"]) == 2, r.text
    assert len([row for row in rows if row["kind"] == "income"]) == 1, r.text
    by_amount = {row["amount"]: row for row in rows}
    assert Decimal(by_amount["10000.00"]["amount"]) == Decimal("10000")
    assert by_amount["10000.00"]["date"] == "2026-12-02"
    assert by_amount["5000.00"]["date"] == "2026-12-02"


def test_parse_percent_with_no_base_asks(account):
    """'spent 20% on rent' with no base anywhere: one asking draft,
    amount None — never a ₹20 expense, never an invented base."""
    client, ws, acc = account
    r = client.post("/api/v1/transactions/parse",
                    json={"text": "spent 20% on rent"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["amount"] is None
    assert body["needs_confirmation"] is True
    assert body["confidence"] == "low"


# ---------------------------------------------------------------- v14: collapse fix
def test_parse_v14_screenshot_sentence_six_entries(account):
    """The v14 screenshot sentence through the real /parse: six drafts —
    salary, car asset, NVIDIA asset, rent and groceries computed from
    the ₹25,000 rest, and travel yesterday (Dec 5, not Nov 30). Before
    v14 the whole message collapsed to one ₹25,000 Investments draft.
    Then the dialog box's sequential saves land all six in history."""
    from decimal import Decimal

    client, ws, acc = account
    r = client.post(
        "/api/v1/transactions/parse",
        json={"text": "received salary of 1 lakh on dec 1st 2026, bought a car on half of the money "
                      "the same day, invested 25% on NVIDIA stocks the next day and from the rest "
                      "of it spent 40% on rent and 20% on groceries, spent 5000 on travel yesterday"},
        headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 6, items
    salary, car, nvidia, rent, groceries, travel = items
    assert (salary["type"], salary["amount"], salary["category_name"], salary["date"]) == (
        "income", "100000", "Salary", "2026-12-01")
    assert (car["record_kind"], car["asset_name"], car["amount"], car["date"]) == (
        "asset", "Car", "50000", "2026-12-01")
    assert (nvidia["record_kind"], nvidia["asset_name"], nvidia["amount"], nvidia["date"]) == (
        "asset", "NVIDIA stocks", "25000", "2026-12-02")
    assert (rent["type"], rent["amount"], rent["category_name"], rent["date"]) == (
        "expense", "10000", "Rent", "2026-12-02")
    assert any("40% of the remaining" in reason for reason in rent["reasons"])
    assert (groceries["type"], groceries["amount"], groceries["category_name"], groceries["date"]) == (
        "expense", "5000", "Groceries", "2026-12-02")
    assert (travel["type"], travel["amount"], travel["category_name"], travel["date"]) == (
        "expense", "5000", "Travel", "2026-12-05")
    for it in items:
        if it["record_kind"] == "asset":
            r = client.post("/api/v1/assets",
                            json={"name": it["asset_name"], "kind": it["asset_kind"],
                                  "current_value": it["amount"], "acquired_date": it["date"]},
                            headers={"X-Workspace-Id": ws})
        else:
            r = client.post("/api/v1/transactions",
                            json={"type": it["type"], "amount": it["amount"], "date": it["date"],
                                  "category_name": it["category_name"], "description": it["category_name"]},
                            headers={"X-Workspace-Id": ws})
        assert r.status_code == 201, r.text
    r = client.get("/api/v1/activity", headers={"X-Workspace-Id": ws})
    rows = r.json()
    assert len([row for row in rows if row["kind"] == "asset"]) == 2, r.text
    assert len([row for row in rows if row["kind"] == "expense"]) == 3, r.text
    assert len([row for row in rows if row["kind"] == "income"]) == 1, r.text
    by_amount = {row["amount"]: row for row in rows}
    five_k = sorted(row["date"] for row in rows if row["amount"] == "5000.00")
    assert five_k == ["2026-12-02", "2026-12-05"], five_k
    assert by_amount["100000.00"]["date"] == "2026-12-01"


def test_parse_v14_messy_multi_item_saves(account):
    """A messy multi-item message (typo + fragment + mixed styles)
    through the real /parse: three drafts, then saved to history."""
    from decimal import Decimal

    client, ws, acc = account
    r = client.post(
        "/api/v1/transactions/parse",
        json={"text": "got salary 50000. spent 500 on grocerys, rent 12000"},
        headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 3, items
    assert (items[0]["type"], items[0]["amount"], items[0]["category_name"]) == (
        "income", "50000", "Salary")
    assert (items[1]["type"], items[1]["amount"], items[1]["category_name"]) == (
        "expense", "500", "Groceries")
    assert (items[2]["type"], items[2]["amount"], items[2]["category_name"]) == (
        "expense", "12000", "Rent")
    for it in items:
        r = client.post("/api/v1/transactions",
                        json={"type": it["type"], "amount": it["amount"], "date": it["date"],
                              "category_name": it["category_name"], "description": it["category_name"]},
                        headers={"X-Workspace-Id": ws})
        assert r.status_code == 201, r.text
    r = client.get("/api/v1/activity", headers={"X-Workspace-Id": ws})
    assert len(r.json()) == 3, r.text
