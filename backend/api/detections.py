from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from backend.api.deps import get_current_user
from backend.database.connection import get_db
from backend.models.detection import Detection
from backend.models.issue import Issue
from backend.models.user import User
from backend.services.serializers import serialize_detection

router = APIRouter()

VALID_SEVERITIES = {"low", "medium", "high", "critical"}
VALID_LOCATION_STATUSES = {"gps_exact", "gps_interpolated", "manual", "unavailable"}
VALID_ISSUE_STATUSES = {"open", "assigned", "in_progress", "resolved"}


def _validate_choice(value: str | None, allowed: set[str], name: str) -> str | None:
    if value is None or value == "" or value == "all":
        return None
    if value not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid {name} '{value}'. Allowed values: {', '.join(sorted(allowed))}.",
        )
    return value


def _detection_options():
    return (
        selectinload(Detection.video),
        selectinload(Detection.issue).selectinload(Issue.department),
    )


@router.get("")
def list_detections(
    video_id: int | None = Query(None, ge=1),
    class_name: str | None = Query(None),
    severity: str | None = Query(None),
    location_status: str | None = Query(None),
    issue_status: str | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    severity = _validate_choice(severity, VALID_SEVERITIES, "severity")
    location_status = _validate_choice(location_status, VALID_LOCATION_STATUSES, "location_status")
    issue_status = _validate_choice(issue_status, VALID_ISSUE_STATUSES, "issue_status")

    query = db.query(Detection)
    if video_id is not None:
        query = query.filter(Detection.video_id == video_id)
    if class_name and class_name != "all":
        query = query.filter(Detection.class_name == class_name)
    if severity:
        query = query.filter(Detection.severity == severity)
    if location_status:
        query = query.filter(Detection.location_status == location_status)
    if issue_status:
        query = query.join(Issue, Issue.detection_id == Detection.id).filter(
            Issue.issue_status == issue_status
        )

    total = query.count()
    detections = (
        query.options(*_detection_options())
        .order_by(Detection.created_at.desc(), Detection.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return {
        "items": [serialize_detection(detection) for detection in detections],
        "total": total,
        "skip": skip,
        "limit": limit,
    }


@router.get("/{detection_id}")
def get_detection(
    detection_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    detection = (
        db.query(Detection)
        .options(*_detection_options())
        .filter(Detection.id == detection_id)
        .first()
    )
    if detection is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Detection not found.")
    return serialize_detection(detection)
