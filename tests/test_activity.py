"""ORION v6 — unified activity feed: transactions, assets and liabilities
in ONE chronological history, with the same rows, filters and delete.
"""
from tests.conftest import make_txn


def _asset(client, ws, name, kind, value, acquired_date):
    r = client.post("/api/v1/assets",
                    json={"name": name, "kind": kind, "current_value": str(value),
                          "acquired_date": acquired_date},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _liability(client, ws, name, kind, amount):
    r = client.post("/api/v1/liabilities",
                    json={"name": name, "kind": kind, "outstanding_amount": str(amount)},
                    headers={"X-Workspace-Id": ws})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _feed(client, ws, **params):
    r = client.get("/api/v1/activity", params=params, headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    return r.json()


def test_feed_mixes_transactions_assets_liabilities(authed):
    client, ws = authed
    acc = client.get("/api/v1/accounts", headers={"X-Workspace-Id": ws}).json()[0]["id"]
    make_txn(client, ws, acc, "income", 50000, "2026-12-01", "Salary December", "Salary")
    make_txn(client, ws, acc, "expense", 850, "2026-12-02", "Groceries at supermarket", "Groceries")
    asset_id = _asset(client, ws, "Apple stocks", "investment", 35000, "2026-12-03")
    liab_id = _liability(client, ws, "Home loan", "mortgage", 5000000)

    rows = _feed(client, ws)
    kinds = [(r["kind"], r["name"]) for r in rows]
    assert ("income", "Salary December") in kinds
    assert ("expense", "Groceries at supermarket") in kinds
    assert ("asset", "Apple stocks") in kinds
    assert ("liability", "Home loan") in kinds
    # Chronological: newest first (the liability was created last).
    assert rows[0]["kind"] == "liability"
    # Asset row carries its kind label and the acquired date.
    asset_row = next(r for r in rows if r["kind"] == "asset")
    assert asset_row["detail"] == "Investment · Asset"
    assert asset_row["amount"] == "35000.00"
    assert asset_row["date"] == "2026-12-03"
    assert asset_row["id"] == f"asset:{asset_id}"
    liab_row = next(r for r in rows if r["kind"] == "liability")
    assert liab_row["detail"] == "Mortgage · Liability"
    assert liab_row["amount"] == "5000000.00"
    assert liab_row["id"] == f"liability:{liab_id}"
    # Selling an asset / paying an EMI are ordinary transactions, so they
    # already appear in the same feed.
    make_txn(client, ws, acc, "income", 42000, "2026-12-04", "Sold Apple stocks", "Investment Income")
    make_txn(client, ws, acc, "expense", 15000, "2026-12-05", "Home loan EMI", "EMI & Loan")
    rows = _feed(client, ws)
    assert ("income", "Sold Apple stocks") in [(r["kind"], r["name"]) for r in rows]
    assert ("expense", "Home loan EMI") in [(r["kind"], r["name"]) for r in rows]


def test_feed_kind_filter_and_search(authed):
    client, ws = authed
    acc = client.get("/api/v1/accounts", headers={"X-Workspace-Id": ws}).json()[0]["id"]
    make_txn(client, ws, acc, "income", 50000, "2026-12-01", "Salary December", "Salary")
    make_txn(client, ws, acc, "expense", 850, "2026-12-02", "Groceries", "Groceries")
    _asset(client, ws, "Apple stocks", "investment", 35000, "2026-12-03")
    _liability(client, ws, "Car loan", "loan", 800000)

    assert [r["kind"] for r in _feed(client, ws, kind="asset")] == ["asset"]
    assert [r["kind"] for r in _feed(client, ws, kind="liability")] == ["liability"]
    assert {r["kind"] for r in _feed(client, ws, kind="income")} == {"income"}
    assert {r["kind"] for r in _feed(client, ws, kind="expense")} == {"expense"}
    assert len(_feed(client, ws, search="apple")) == 1
    assert _feed(client, ws, search="apple")[0]["kind"] == "asset"
    assert len(_feed(client, ws, search="loan")) == 1
    assert _feed(client, ws, search="loan")[0]["kind"] == "liability"
    # Date range applies to assets too (by acquired date).
    rows = _feed(client, ws, start="2026-12-03", end="2026-12-03")
    assert [r["kind"] for r in rows] == ["asset"]
    # Bad kind is rejected, not silently ignored.
    r = client.get("/api/v1/activity", params={"kind": "nope"}, headers={"X-Workspace-Id": ws})
    assert r.status_code == 400


def test_feed_delete_removes_underlying_record(authed):
    client, ws = authed
    acc = client.get("/api/v1/accounts", headers={"X-Workspace-Id": ws}).json()[0]["id"]
    # The spends below need cash in hand first (the expense and the
    # asset both cost money); the income is removed again at the end.
    income_txn = make_txn(client, ws, acc, "income", 50000, "2026-12-01", "Salary", "Salary")
    txn = make_txn(client, ws, acc, "expense", 850, "2026-12-02", "Groceries", "Groceries")
    asset_id = _asset(client, ws, "Apple stocks", "investment", 35000, "2026-12-03")
    liab_id = _liability(client, ws, "Home loan", "mortgage", 5000000)
    assert len(_feed(client, ws)) == 4

    r = client.delete(f"/api/v1/activity/asset:{asset_id}", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/assets", headers={"X-Workspace-Id": ws}).json() == []
    assert len(_feed(client, ws)) == 3

    r = client.delete(f"/api/v1/activity/liability:{liab_id}", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/liabilities", headers={"X-Workspace-Id": ws}).json() == []
    assert len(_feed(client, ws)) == 2

    r = client.delete(f"/api/v1/activity/txn:{txn['id']}", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    r = client.delete(f"/api/v1/activity/txn:{income_txn['id']}", headers={"X-Workspace-Id": ws})
    assert r.status_code == 200, r.text
    assert _feed(client, ws) == []

    r = client.delete("/api/v1/activity/txn:does-not-exist", headers={"X-Workspace-Id": ws})
    assert r.status_code == 404
    r = client.delete("/api/v1/activity/bogus", headers={"X-Workspace-Id": ws})
    assert r.status_code == 400
