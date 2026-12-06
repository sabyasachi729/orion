"""Analytics + advisor (v15): assets in every series, honest savings,
biggest spend over all money out, and the advisor header naming the user.

The December scenario mirrors the screenshots: salary ₹1,00,000 on the
1st, car ₹50,000 asset on the 1st, NVIDIA ₹25,000 asset + rent ₹10,000 +
groceries ₹5,000 on the 2nd, travel ₹5,000 later in the month. Dates are
built from today's month so the tests hold in any month.
"""
from datetime import date, timedelta

from tests.conftest import make_txn


def _seed_december(client, ws, acc):
    today = date.today()
    d1 = today.replace(day=1)
    d2 = d1 + timedelta(days=1)
    d5 = today
    make_txn(client, ws, acc, "income", 100000, str(d1), "salary", "Salary")
    make_txn(client, ws, acc, "expense", 10000, str(d2), "rent", "Rent")
    make_txn(client, ws, acc, "expense", 5000, str(d2), "groceries", "Groceries")
    make_txn(client, ws, acc, "expense", 5000, str(d5), "travel", "Travel")
    for name, kind, value, d in [("Car", "vehicle", 50000, d1),
                                 ("NVIDIA stocks", "investment", 25000, d2)]:
        r = client.post("/api/v1/assets",
                        json={"name": name, "kind": kind, "current_value": str(value),
                              "acquired_date": str(d)},
                        headers={"X-Workspace-Id": ws})
        assert r.status_code == 201, r.text
    return d1, d2, d5


def _advisor(client, ws):
    r = client.get("/api/v1/advisor", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    return r.json()


def _by_title(data, title):
    for ins in data["insights"]:
        if ins["title"] == title:
            return ins
    return None


# ---------------------------------------------------------------- formatting

def test_format_inr_indian_grouping():
    from app.services.analytics import format_inr
    assert format_inr(100000) == "₹1,00,000"
    assert format_inr(10000) == "₹10,000"
    assert format_inr(5000) == "₹5,000"
    assert format_inr(25000) == "₹25,000"
    assert format_inr(0) == "₹0"
    assert format_inr("100000.50") == "₹1,00,000.50"
    assert "10000.00" not in format_inr(10000)


# ---------------------------------------------------------------- analytics

def test_monthly_summary_includes_assets_and_cash_left(account):
    client, ws, acc = account
    d1, d2, d5 = _seed_december(client, ws, acc)
    today = date.today()
    r = client.get(f"/api/v1/analytics/monthly?year={today.year}&month={today.month}",
                   headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["income"] == "100000.00"
    assert m["expense"] == "20000.00"
    assert m["assets"] == "75000.00"
    assert m["money_out"] == "95000.00"
    assert m["cash_left"] == "5000.00"


def test_daily_totals_include_assets(account):
    client, ws, acc = account
    d1, d2, d5 = _seed_december(client, ws, acc)
    r = client.get(f"/api/v1/analytics/daily?start={d1}&end={d5}",
                   headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    by_date = {row["date"]: row for row in r.json()}
    assert by_date[str(d1)]["income"] == "100000.00"
    assert by_date[str(d1)]["assets"] == "50000.00"
    assert by_date[str(d2)]["expense"] == "15000.00"
    assert by_date[str(d2)]["assets"] == "25000.00"
    assert by_date[str(d5)]["expense"] == "5000.00"
    # A day with nothing has all three series at zero.
    empty = d1 + timedelta(days=3)
    if str(empty) in by_date and empty != d5:
        assert by_date[str(empty)] == {"date": str(empty), "income": "0", "expense": "0", "assets": "0"}


def test_monthly_trend_includes_assets(account):
    client, ws, acc = account
    _seed_december(client, ws, acc)
    r = client.get("/api/v1/analytics/trend?months=12", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    rows = [t for t in r.json() if float(t["income"]) > 0]
    assert len(rows) == 1
    assert rows[0]["income"] == "100000.0"
    assert rows[0]["expense"] == "20000.0"
    assert rows[0]["assets"] == "75000.0"


def test_dashboard_money_out_breakdown_covers_expenses_and_assets(account):
    client, ws, acc = account
    _seed_december(client, ws, acc)
    r = client.get("/api/v1/dashboard", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    rows = r.json()["money_out_categories"]
    by_name = {row["category"]: row for row in rows}
    assert by_name["Car"]["kind"] == "asset"
    assert by_name["Car"]["amount"] == "50000.00"
    assert by_name["NVIDIA stocks"]["kind"] == "asset"
    assert by_name["NVIDIA stocks"]["amount"] == "25000.00"
    assert by_name["Rent"]["kind"] == "expense"
    assert by_name["Rent"]["amount"] == "10000.00"
    assert by_name["Groceries"]["amount"] == "5000.00"
    assert by_name["Travel"]["amount"] == "5000.00"
    # Biggest first, shares of the combined ₹95,000 money out.
    assert [row["category"] for row in rows] == ["Car", "NVIDIA stocks", "Rent", "Groceries", "Travel"]
    assert by_name["Car"]["share_pct"] == 52.63
    assert by_name["Rent"]["share_pct"] == 10.53
    assert abs(sum(row["share_pct"] for row in rows) - 100.0) < 0.01
    assert r.json()["month"]["cash_left"] == "5000.00"


# ---------------------------------------------------------------- advisor

def test_advisor_biggest_spend_is_the_car_not_rent(account):
    client, ws, acc = account
    _seed_december(client, ws, acc)
    data = _advisor(client, ws)
    biggest = _by_title(data, "Biggest spend: Car")
    assert biggest is not None, data["insights"]
    assert "₹50,000" in biggest["detail"]
    assert "asset purchase" in biggest["detail"]
    assert "52.6% of all money out" in biggest["detail"]
    assert "10000.00" not in biggest["detail"]
    # The biggest expense gets its own line, with the right denominator.
    expense = _by_title(data, "Biggest expense: Rent")
    assert expense is not None, data["insights"]
    assert "₹10,000" in expense["detail"]
    assert "50.0% of this month's spending" in expense["detail"]


def test_advisor_savings_shows_assets_and_cash_left(account):
    client, ws, acc = account
    _seed_december(client, ws, acc)
    data = _advisor(client, ws)
    # Never the old "saved 80% of income" line that ignored the assets.
    assert _by_title(data, "Healthy saving") is None
    flow = _by_title(data, "Where your income went")
    assert flow is not None, data["insights"]
    assert "80.0%" in flow["detail"]
    assert "₹75,000" in flow["detail"]
    assert "Car ₹50,000" in flow["detail"]
    assert "NVIDIA stocks ₹25,000" in flow["detail"]
    assert "₹5,000 cash in hand" in flow["detail"]


def test_advisor_assets_insight_and_biggest_day(account):
    client, ws, acc = account
    d1, d2, d5 = _seed_december(client, ws, acc)
    data = _advisor(client, ws)
    assets = _by_title(data, "Into assets this month")
    assert assets is not None, data["insights"]
    assert "₹75,000" in assets["detail"]
    assert "Car ₹50,000" in assets["detail"]
    # Biggest day is the 1st: the ₹50,000 car alone beats the 2nd's ₹40,000.
    day = _by_title(data, f"Biggest day: {d1.day} {d1.strftime('%b')}")
    assert day is not None, data["insights"]
    assert "₹50,000 in assets" in day["detail"]


def test_advisor_biggest_day_mixes_expense_and_assets(account):
    client, ws, acc = account
    today = date.today()
    d1 = today.replace(day=1)
    make_txn(client, ws, acc, "income", 100000, str(d1), "salary", "Salary")
    make_txn(client, ws, acc, "expense", 10000, str(d1), "rent", "Rent")
    r = client.post("/api/v1/assets",
                    json={"name": "Car", "kind": "vehicle", "current_value": "50000",
                          "acquired_date": str(d1)},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    data = _advisor(client, ws)
    day = _by_title(data, f"Biggest day: {d1.day} {d1.strftime('%b')}")
    assert day is not None, data["insights"]
    assert "₹10,000 in expenses plus ₹50,000 in assets" in day["detail"]


def test_advisor_at_a_glance(account):
    client, ws, acc = account
    _seed_december(client, ws, acc)
    data = _advisor(client, ws)
    glance = _by_title(data, "This month at a glance")
    assert glance is not None, data["insights"]
    assert "₹1,00,000 in, ₹95,000 out" in glance["detail"]
    assert "₹20,000 everyday spending" in glance["detail"]
    assert "₹75,000 into assets" in glance["detail"]


def test_advisor_header_names_the_user_and_the_month(account):
    client, ws, acc = account
    _seed_december(client, ws, acc)
    data = _advisor(client, ws)
    # The fixture registers the user as "Test" — the advisor must say so,
    # and the month must be a readable label, never an object that renders
    # as "undefined" on the page.
    assert data["first_name"] == "Test"
    today = date.today()
    assert data["month"] == f"{today.year}-{today.month:02d}"
    assert data["month_label"] == f"{today.strftime('%B')} {today.year}"
    assert "undefined" not in str(data)


def test_advisor_budget_status_when_set(account):
    client, ws, acc = account
    _seed_december(client, ws, acc)
    today = date.today()
    r = client.post("/api/v1/budgets",
                    json={"limit_amount": "50000", "start_date": str(today.replace(day=1)),
                          "period": "monthly"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    data = _advisor(client, ws)
    budget = _by_title(data, "Budget: overall budget")
    assert budget is not None, data["insights"]
    assert "You're at 40.0% of your ₹50,000 monthly budget" in budget["detail"]
    assert "₹30,000 left" in budget["detail"]


def test_advisor_budget_warning_over_the_line(account):
    client, ws, acc = account
    _seed_december(client, ws, acc)
    today = date.today()
    r = client.post("/api/v1/budgets",
                    json={"limit_amount": "20000", "start_date": str(today.replace(day=1)),
                          "period": "monthly"},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    data = _advisor(client, ws)
    budget = _by_title(data, "Budget alert: overall")
    assert budget is not None, data["insights"]
    assert budget["level"] == "warning"
    assert "100.0%" in budget["detail"]
    assert "₹20,000" in budget["detail"]


def test_advisor_low_data_state(account):
    client, ws, acc = account
    make_txn(client, ws, acc, "income", 50000, str(date.today()), "salary", "Salary")
    data = _advisor(client, ws)
    early = _by_title(data, "Still early days")
    assert early is not None, data["insights"]
    assert "Only 1 entry recorded this month" in early["detail"]


def test_advisor_no_assets_keeps_plain_savings_wording(account):
    client, ws, acc = account
    make_txn(client, ws, acc, "income", 50000, str(date.today()), "salary", "Salary")
    make_txn(client, ws, acc, "expense", 10000, str(date.today()), "rent", "Rent")
    data = _advisor(client, ws)
    saving = _by_title(data, "Healthy saving")
    assert saving is not None, data["insights"]
    assert "You saved 80.0% of this month's income" in saving["detail"]
    assert _by_title(data, "Where your income went") is None


def test_advisor_nothing_yet_with_no_entries(account):
    client, ws, acc = account
    data = _advisor(client, ws)
    assert _by_title(data, "Nothing to flag yet") is not None
