"""Budgets API (Stage 11) and Goals API (Stage 12)."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_workspace
from app.models import Budget, Category, Goal, GoalContribution, User, Workspace
from app.schemas import BudgetIn, BudgetOut, ContributionIn, GoalIn, GoalOut
from app.services.budgets import budget_status
from app.services.forecast import goal_eta

router = APIRouter(tags=["budgets", "goals"])


# --------------------------------------------------------------- budgets
@router.get("/budgets/status", response_model=list[BudgetOut])
def get_budget_status(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace),
                      user: User = Depends(get_current_user)):
    return budget_status(db, workspace.id, user.id)


@router.get("/budgets", response_model=list[BudgetOut])
def list_budgets(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace),
                 user: User = Depends(get_current_user)):
    return budget_status(db, workspace.id, user.id)


@router.post("/budgets", status_code=201)
def create_budget(data: BudgetIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    if data.category_id:
        cat = db.query(Category).filter(Category.id == data.category_id, Category.workspace_id == workspace.id).first()
        if not cat:
            raise HTTPException(status_code=400, detail="Category not found in this workspace")
    budget = Budget(workspace_id=workspace.id, category_id=data.category_id, period=data.period,
                    limit_amount=data.limit_amount, start_date=data.start_date,
                    end_date=data.end_date, rollover=data.rollover)
    db.add(budget)
    db.commit()
    return {"ok": True, "id": budget.id}


@router.delete("/budgets/{budget_id}")
def delete_budget(budget_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    budget = db.query(Budget).filter(Budget.id == budget_id, Budget.workspace_id == workspace.id).first()
    if not budget:
        raise HTTPException(status_code=404, detail="Budget not found")
    db.delete(budget)
    db.commit()
    return {"ok": True, "deleted": budget_id}


# --------------------------------------------------------------- goals
def _goal_out(db: Session, goal: Goal) -> GoalOut:
    saved = sum((Decimal(str(c.amount)) for c in
                 db.query(GoalContribution).filter(GoalContribution.goal_id == goal.id).all()), Decimal("0"))
    target = Decimal(str(goal.target_amount))
    remaining = max(Decimal("0"), target - saved)
    return GoalOut(id=goal.id, name=goal.name, target_amount=target, saved=saved,
                   remaining=remaining, pct=round(float(saved / target * 100), 2) if target > 0 else 0.0,
                   target_date=goal.target_date, priority=goal.priority, status=goal.status)


@router.get("/goals", response_model=list[GoalOut])
def list_goals(db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    return [_goal_out(db, g) for g in db.query(Goal).filter(Goal.workspace_id == workspace.id).order_by(Goal.created_at).all()]


@router.post("/goals", response_model=GoalOut, status_code=201)
def create_goal(data: GoalIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    goal = Goal(workspace_id=workspace.id, name=data.name.strip(), target_amount=data.target_amount,
                target_date=data.target_date, priority=data.priority, notes=data.notes,
                linked_account_id=data.linked_account_id)
    db.add(goal)
    db.commit()
    return _goal_out(db, goal)


@router.post("/goals/{goal_id}/contribute", response_model=GoalOut)
def contribute(goal_id: str, data: ContributionIn, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    goal = db.query(Goal).filter(Goal.id == goal_id, Goal.workspace_id == workspace.id).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")
    db.add(GoalContribution(goal_id=goal_id, amount=data.amount, date=data.date, note=data.note))
    db.commit()
    return _goal_out(db, goal)


@router.get("/goals/{goal_id}/eta")
def goal_estimate(goal_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    return goal_eta(db, workspace.id, goal_id)


@router.put("/goals/{goal_id}/status")
def set_goal_status(goal_id: str, status: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    if status not in ("active", "paused", "completed", "archived"):
        raise HTTPException(status_code=400, detail="Unknown status")
    goal = db.query(Goal).filter(Goal.id == goal_id, Goal.workspace_id == workspace.id).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")
    goal.status = status
    db.commit()
    return {"ok": True, "status": status}


@router.delete("/goals/{goal_id}")
def delete_goal(goal_id: str, db: Session = Depends(get_db), workspace: Workspace = Depends(get_workspace)):
    goal = db.query(Goal).filter(Goal.id == goal_id, Goal.workspace_id == workspace.id).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")
    db.delete(goal)
    db.commit()
    return {"ok": True, "deleted": goal_id}
