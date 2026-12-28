from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from backend.api.deps import get_current_user
from backend.database.connection import get_db, utcnow
from backend.models.department import Department
from backend.models.detection import Detection
from backend.models.issue import Issue
from backend.models.user import User
from backend.schemas.issues import IssueAssignRequest, IssueStatusUpdate
from backend.services.serializers import serialize_issue

router = APIRouter()

VALID_ISSUE_STATUSES = ("open", "assigned", "in_progress", "resolved")


def _issue_options():
    return (
        selectinload(Issue.department),
        selectinload(Issue.detection)
        .selectinload(Detection.video),
        selectinload(Issue.detection)
        .selectinload(Detection.issue)
        .selectinload(Issue.department),
    )


def _get_issue_or_404(db: Session, issue_id: int) -> Issue:
    issue = (
        db.query(Issue)
        .options(*_issue_options())
        .filter(Issue.id == issue_id)
        .first()
    )
    if issue is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found.")
    return issue


@router.get("")
def list_issues(
    issue_status: str | None = Query(None),
    department_id: int | None = Query(None, ge=1),
    severity: str | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Issue)
    if issue_status and issue_status != "all":
        if issue_status not in VALID_ISSUE_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid issue_status filter.",
            )
        query = query.filter(Issue.issue_status == issue_status)
    if department_id is not None:
        query = query.filter(Issue.department_id == department_id)
    if severity and severity != "all":
        if severity not in {"low", "medium", "high", "critical"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid severity filter.",
            )
        query = query.join(Detection, Detection.id == Issue.detection_id).filter(
            Detection.severity == severity
        )

    total = query.count()
    issues = (
        query.options(*_issue_options())
        .order_by(Issue.updated_at.desc(), Issue.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return {
        "items": [serialize_issue(issue) for issue in issues],
        "total": total,
        "skip": skip,
        "limit": limit,
    }


@router.get("/{issue_id}")
def get_issue(
    issue_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return serialize_issue(_get_issue_or_404(db, issue_id))


@router.put("/{issue_id}/status")
def update_issue_status(
    issue_id: int,
    payload: IssueStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    issue = _get_issue_or_404(db, issue_id)
    issue.issue_status = payload.issue_status
    issue.updated_at = utcnow()
    db.commit()
    db.refresh(issue)
    return serialize_issue(_get_issue_or_404(db, issue_id))


@router.put("/{issue_id}/assign")
def assign_issue(
    issue_id: int,
    payload: IssueAssignRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    issue = _get_issue_or_404(db, issue_id)
    department = db.get(Department, payload.department_id)
    if department is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Department not found.",
        )
    issue.department_id = department.id
    # Keep the already-loaded relationship in sync so serialization does not
    # read a stale cached ``None`` from the session identity map.
    issue.department = department
    # Assigning an untouched issue advances it to "assigned"; later workflow
    # states (in_progress / resolved) are preserved.
    if issue.issue_status == "open":
        issue.issue_status = "assigned"
    issue.updated_at = utcnow()
    db.commit()
    return serialize_issue(issue)
