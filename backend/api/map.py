from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from ai_module.gps_sync import LOCATION_EXACT, LOCATION_INTERPOLATED, LOCATION_UNAVAILABLE
from backend.api.deps import get_current_user
from backend.database.connection import get_db
from backend.models.detection import Detection
from backend.models.issue import Issue
from backend.models.user import User
from backend.services.ai_service import get_ai_config
from backend.services.serializers import serialize_detection

router = APIRouter()


@router.get("/detections")
def map_detections(
    class_name: str | None = Query(None),
    category: str | None = Query(None),
    severity: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return ONLY detections with real GPS coordinates derived from a GPX track."""

    config = get_ai_config()
    if severity and severity not in {"low", "medium", "high", "critical"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid severity filter.",
        )

    query = (
        db.query(Detection)
        .options(
            selectinload(Detection.video),
            selectinload(Detection.issue).selectinload(Issue.department),
        )
        .filter(
            Detection.latitude.isnot(None),
            Detection.longitude.isnot(None),
            Detection.location_status.in_([LOCATION_EXACT, LOCATION_INTERPOLATED]),
            Detection.latitude >= -90.0,
            Detection.latitude <= 90.0,
            Detection.longitude >= -180.0,
            Detection.longitude <= 180.0,
        )
    )
    if class_name and class_name != "all":
        query = query.filter(Detection.class_name == class_name)
    if category and category != "all":
        matching = [name for name, spec in config.classes.items() if spec.category == category]
        if not matching:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unknown detection category '{category}'.",
            )
        query = query.filter(Detection.class_name.in_(matching))
    if severity and severity != "all":
        query = query.filter(Detection.severity == severity)

    detections = query.order_by(Detection.created_at.desc(), Detection.id.desc()).all()
    return {
        "items": [serialize_detection(detection) for detection in detections],
        "total": len(detections),
        "filters": {
            "class_name": class_name if class_name != "all" else None,
            "category": category if category != "all" else None,
            "severity": severity if severity != "all" else None,
        },
        "location_status_excluded": LOCATION_UNAVAILABLE,
    }
