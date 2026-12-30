from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from ai_module.gps_sync import LOCATION_EXACT, LOCATION_INTERPOLATED, LOCATION_MANUAL, LOCATION_UNAVAILABLE
from backend.api.deps import get_current_user
from backend.database.connection import get_db
from backend.models.detection import Detection
from backend.models.gps_record import GpsRecord
from backend.models.issue import Issue
from backend.models.user import User
from backend.models.video import UploadedVideo
from backend.services.ai_service import get_ai_config
from backend.services.serializers import serialize_detection

router = APIRouter()

VALID_SEVERITIES = {"low", "medium", "high", "critical"}
LOCATED_STATUSES = (LOCATION_EXACT, LOCATION_INTERPOLATED, LOCATION_MANUAL)


def _located_conditions():
    """Filters shared by every map query: real, in-range, GPX-backed coordinates."""

    return (
        Detection.latitude.isnot(None),
        Detection.longitude.isnot(None),
        Detection.location_status.in_(LOCATED_STATUSES),
        Detection.latitude >= -90.0,
        Detection.latitude <= 90.0,
        Detection.longitude >= -180.0,
        Detection.longitude <= 180.0,
    )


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
    if severity and severity != "all" and severity not in VALID_SEVERITIES:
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
        .filter(*_located_conditions())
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


@router.get("/detections/{detection_id}")
def map_detection_detail(
    detection_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return one mapped detection (only if it has real, valid GPS coordinates)."""

    detection = (
        db.query(Detection)
        .options(
            selectinload(Detection.video),
            selectinload(Detection.issue).selectinload(Issue.department),
        )
        .filter(Detection.id == detection_id)
        .first()
    )
    if detection is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Detection not found.")
    if (
        detection.latitude is None
        or detection.longitude is None
        or detection.location_status not in LOCATED_STATUSES
        or not (-90.0 <= float(detection.latitude) <= 90.0)
        or not (-180.0 <= float(detection.longitude) <= 180.0)
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This detection has no GPS coordinates and is not shown on the map.",
        )
    return serialize_detection(detection)


@router.get("/statistics")
def map_statistics(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Aggregate statistics for geolocated detections and the map bounds."""

    config = get_ai_config()

    total_detections = int(db.query(func.count(Detection.id)).scalar() or 0)
    located_detections = int(
        db.query(func.count(Detection.id)).filter(*_located_conditions()).scalar() or 0
    )
    total_videos = int(db.query(func.count(UploadedVideo.id)).scalar() or 0)
    videos_with_gps = int(
        db.query(func.count(func.distinct(GpsRecord.video_id))).scalar() or 0
    )
    videos_with_located_detections = int(
        db.query(func.count(func.distinct(Detection.video_id)))
        .filter(*_located_conditions())
        .scalar()
        or 0
    )
    total_gps_records = int(db.query(func.count(GpsRecord.id)).scalar() or 0)

    by_severity = {level: 0 for level in config.severity.levels}
    by_class: dict[str, int] = {}
    by_category = {
        category: 0 for category in sorted({spec.category for spec in config.classes.values()})
    }
    rows = (
        db.query(Detection.class_name, Detection.severity, func.count(Detection.id))
        .filter(*_located_conditions())
        .group_by(Detection.class_name, Detection.severity)
        .all()
    )
    for class_name, severity, count in rows:
        count = int(count)
        by_class[str(class_name)] = by_class.get(str(class_name), 0) + count
        by_severity[str(severity)] = by_severity.get(str(severity), 0) + count
        spec = config.classes.get(str(class_name))
        if spec is not None:
            by_category[spec.category] = by_category.get(spec.category, 0) + count

    bounds_row = (
        db.query(
            func.min(Detection.latitude),
            func.max(Detection.latitude),
            func.min(Detection.longitude),
            func.max(Detection.longitude),
        )
        .filter(*_located_conditions())
        .one()
    )
    bounds = None
    if bounds_row is not None and bounds_row[0] is not None:
        bounds = {
            "min_latitude": float(bounds_row[0]),
            "max_latitude": float(bounds_row[1]),
            "min_longitude": float(bounds_row[2]),
            "max_longitude": float(bounds_row[3]),
        }

    unlocated_detections = total_detections - located_detections
    return {
        "total_detections": total_detections,
        "mapped_detections": located_detections,
        "located_detections": located_detections,
        "unlocated_detections": unlocated_detections,
        "gps_coverage_percent": round(
            (located_detections / total_detections) * 100, 1
        )
        if total_detections
        else 0.0,
        "videos_total": total_videos,
        "videos_with_gps": videos_with_gps,
        "videos_without_gps": total_videos - videos_with_gps,
        "videos_with_located_detections": videos_with_located_detections,
        "total_gps_records": total_gps_records,
        "by_severity": by_severity,
        "by_class": by_class,
        "by_category": by_category,
        "bounds": bounds,
        "location_status_excluded": LOCATION_UNAVAILABLE,
    }
