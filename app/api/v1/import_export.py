"""Import/export (Stage 19) and settings/notifications (Stage 20).

Import is a two-step flow: upload → preview (parsed rows + problems, nothing
saved) → confirm (only clean rows are saved, with a job record). Duplicate
detection: an identical (date, amount, type, description) row already in the
database is flagged and skipped.
"""
import csv
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_workspace
from app.models import ImportJob, Notification, Transaction, User, UserSettings, Workspace
from app.schemas import SettingsIn
from app.services.parser import get_or_create_category

router = APIRouter(tags=["import-export", "settings"])

EXPECTED_COLUMNS = ["date", "type", "amount", "category", "description", "account"]


def _parse_rows(text: str) -> tuple[list[dict], list[str]]:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return [], ["The file has no header row."]
    missing = [c for c in ("date", "type", "amount") if c not in [h.strip().lower() for h in reader.fieldnames]]
    if missing:
        return [], [f"Missing required column(s): {', '.join(missing)}. Expected: {', '.join(EXPECTED_COLUMNS)}."]
    rows, problems = [], []
    for i, raw in enumerate(reader, start=2):
        row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
        try:
            parsed_date = datetime.strptime(row["date"], "%Y-%m-%d").date()
        except (ValueError, KeyError):
            try:
                parsed_date = datetime.strptime(row["date"], "%d/%m/%Y").date()
            except (ValueError, KeyError):
                problems.append(f"Row {i}: bad date '{row.get('date')}' — use YYYY-MM-DD.")
                continue
        if row["type"].lower() not in ("income", "expense"):
            problems.append(f"Row {i}: type must be income or expense, got '{row.get('type')}'.")
            continue
        try:
            amount = Decimal(row["amount"].replace(",", "").replace("₹", "").strip())
            if amount <= 0:
                raise InvalidOperation
        except (InvalidOperation, AttributeError):
            problems.append(f"Row {i}: bad amount '{row.get('amount')}'.")
            continue
        rows.append({
            "date": parsed_date, "type": row["type"].lower(), "amount": amount,
            "category": row.get("category") or None,
            "description": row.get("description") or "",
            "account": row.get("account") or None,
            "row": i,
        })
    return rows, problems


@router.post("/import/preview")
async def import_preview(file: UploadFile = File(...), db: Session = Depends(get_db),
                         workspace: Workspace = Depends(get_workspace)):
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are supported")
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    rows, problems = _parse_rows(text)
    duplicates = 0
    for r in rows:
        exists = db.query(Transaction).filter(
            Transaction.workspace_id == workspace.id,
            Transaction.date == r["date"], Transaction.type == r["type"],
            Transaction.amount == r["amount"], Transaction.description == r["description"],
        ).first()
        if exists:
            duplicates += 1
    preview = [{"date": r["date"].isoformat(), "type": r["type"], "amount": str(r["amount"]),
                "category": r["category"], "description": r["description"]} for r in rows[:10]]
    return {"filename": file.filename, "total_rows": len(rows) + len(problems),
            "valid_rows": len(rows), "problems": problems, "duplicates": duplicates,
            "preview": preview}


@router.post("/import/confirm")
async def import_confirm(file: UploadFile = File(...), db: Session = Depends(get_db),
                         workspace: Workspace = Depends(get_workspace), user: User = Depends(get_current_user)):
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are supported")
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    rows, problems = _parse_rows(text)
    accepted, skipped = 0, len(problems)
    for r in rows:
        exists = db.query(Transaction).filter(
            Transaction.workspace_id == workspace.id,
            Transaction.date == r["date"], Transaction.type == r["type"],
            Transaction.amount == r["amount"], Transaction.description == r["description"],
        ).first()
        if exists:
            skipped += 1
            continue
        category_id = None
        if r["category"]:
            category_id = get_or_create_category(db, workspace.id, r["type"], r["category"]).id
        db.add(Transaction(workspace_id=workspace.id, account_id=None, category_id=category_id,
                           type=r["type"], amount=r["amount"], currency="INR", date=r["date"],
                           description=r["description"], source="import"))
        accepted += 1
    db.add(ImportJob(workspace_id=workspace.id, filename=file.filename,
                     status="completed" if not problems else "partial",
                     total_rows=len(rows) + len(problems), accepted_rows=accepted, rejected_rows=skipped))
    db.commit()
    return {"ok": True, "accepted": accepted, "skipped": skipped, "problems": problems}


@router.get("/export/transactions")
def export_transactions(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    rows = (
        db.query(Transaction)
        .filter(Transaction.workspace_id == workspace.id)
        .order_by(Transaction.date)
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(EXPECTED_COLUMNS)
    for t in rows:
        from app.models import Category
        cat = db.query(Category).filter(Category.id == t.category_id).first() if t.category_id else None
        writer.writerow([t.date.isoformat(), t.type, str(t.amount), cat.name if cat else "", t.description, ""])
    buf.seek(0)
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=orion-transactions-{date.today()}.csv"},
    )


# --------------------------------------------------------------- settings
@router.get("/settings")
def get_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = db.query(UserSettings).filter(UserSettings.user_id == user.id).first()
    if not s:
        return {"currency_display": "INR", "date_format": "DD/MM/YYYY", "theme": "system",
                "number_format": "en-IN", "dashboard_layout": []}
    return {"currency_display": s.currency_display, "date_format": s.date_format, "theme": s.theme,
            "number_format": s.number_format, "dashboard_layout": s.dashboard_layout or []}


@router.put("/settings")
def update_settings(data: SettingsIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = db.query(UserSettings).filter(UserSettings.user_id == user.id).first()
    if not s:
        s = UserSettings(user_id=user.id)
        db.add(s)
    s.currency_display = data.currency_display
    s.date_format = data.date_format
    s.theme = data.theme
    s.number_format = data.number_format
    s.dashboard_layout = data.dashboard_layout
    db.commit()
    return {"ok": True}


@router.get("/notifications")
def list_notifications(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace),
                        user: User = Depends(get_current_user)):
    rows = (
        db.query(Notification)
        .filter(Notification.workspace_id == workspace.id, Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    return [{"id": n.id, "kind": n.kind, "title": n.title, "message": n.message,
             "is_read": n.is_read, "created_at": n.created_at.isoformat()} for n in rows]


@router.post("/notifications/{notif_id}/read")
def mark_read(notif_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    n = db.query(Notification).filter(Notification.id == notif_id, Notification.user_id == user.id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found")
    n.is_read = True
    db.commit()
    return {"ok": True}
