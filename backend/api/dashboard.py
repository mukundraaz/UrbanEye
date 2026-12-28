from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ai_module.gps_sync import LOCATION_EXACT, LOCATION_INTERPOLATED
from backend.api.deps import get_current_user
from backend.database.connection import get_db
from backend.models.detection import Detection
from backend.models.gps_record import GpsRecord
from backend.models.issue import Issue
from backend.models.user import User
from backend.models.video import UploadedVideo
from backend.services.ai_service import get_ai_config

router = APIRouter()

# API keys for requested dashboard cards. Unsupported classes return null,
# never a misleading zero.
UNSUPPORTED_CARD_KEYS = {
    "waterlogging": "total_waterlogging",
    "missing_zebra_crossing": "total_missing_zebra_crossings",
    "road_obstruction": "total_road_obstructions",
}


@router.get("/stats")
def dashboard_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    config = get_ai_config()

    total_detections = db.query(func.count(Detection.id)).scalar() or 0
    total_videos = db.query(func.count(UploadedVideo.id)).scalar() or 0
    completed_videos = (
        db.query(func.count(UploadedVideo.id))
        .filter(UploadedVideo.processing_status == "completed")
        .scalar()
        or 0
    )
    total_issues = db.query(func.count(Issue.id)).scalar() or 0
    resolved_issues = (
        db.query(func.count(Issue.id)).filter(Issue.issue_status == "resolved").scalar() or 0
    )
    high_severity = (
        db.query(func.count(Detection.id))
        .filter(Detection.severity.in_(["high", "critical"]))
        .scalar()
        or 0
    )
    critical_issues = (
        db.query(func.count(Detection.id)).filter(Detection.severity == "critical").scalar() or 0
    )
    located = (
        db.query(func.count(Detection.id))
        .filter(Detection.location_status.in_([LOCATION_EXACT, LOCATION_INTERPOLATED]))
        .scalar()
        or 0
    )
    total_gps_records = db.query(func.count(GpsRecord.id)).scalar() or 0

    class_rows = (
        db.query(Detection.class_name, func.count(Detection.id))
        .group_by(Detection.class_name)
        .all()
    )
    by_class = {name: int(count) for name, count in class_rows}

    severity_rows = (
        db.query(Detection.severity, func.count(Detection.id)).group_by(Detection.severity).all()
    )
    by_severity = {level: 0 for level in config.severity.levels}
    for level, count in severity_rows:
        by_severity[str(level)] = int(count)

    issue_rows = db.query(Issue.issue_status, func.count(Issue.id)).group_by(Issue.issue_status).all()
    by_issue_status = {status_name: int(count) for status_name, count in issue_rows}

    pothole_classes = [
        name for name, spec in config.classes.items() if spec.category == "pothole"
    ]
    road_damage_classes = [
        name for name, spec in config.classes.items() if spec.category == "road_damage"
    ]
    total_potholes = sum(by_class.get(name, 0) for name in pothole_classes)
    road_damage = sum(by_class.get(name, 0) for name in road_damage_classes)

    unsupported_set = {item.key for item in config.unsupported_categories}
    stats = {
        "total_detections": int(total_detections),
        "total_videos": int(total_videos),
        "completed_videos": int(completed_videos),
        "total_potholes": int(total_potholes),
        "total_road_damage": int(road_damage),
        "road_damage_definition": "Crack detections (longitudinal, transverse and alligator cracks). Potholes are counted separately.",
        "total_waterlogging": None,
        "total_missing_zebra_crossings": None,
        "total_road_obstructions": None,
        "high_severity_issues": int(high_severity),
        "high_severity_definition": "Detections rated high or critical by the rule-based severity module.",
        "critical_issues": int(critical_issues),
        "total_issues": int(total_issues),
        "resolved_issues": int(resolved_issues),
        "open_issues": int(total_issues - resolved_issues),
        "located_detections": int(located),
        "unlocated_detections": int(total_detections - located),
        "total_gps_records": int(total_gps_records),
        "gps_coverage_percent": round((located / total_detections) * 100, 1) if total_detections else 0.0,
        "by_class": by_class,
        "by_severity": by_severity,
        "by_issue_status": by_issue_status,
        "supported_classes": [
            {
                "name": name,
                "display_name": spec.display_name,
                "category": spec.category,
                "color": spec.color,
            }
            for name, spec in config.classes.items()
        ],
        "unsupported_categories": [
            {
                "key": item.key,
                "label": item.label,
                "supported": False,
                "dashboard_field": UNSUPPORTED_CARD_KEYS.get(item.key),
            }
            for item in config.unsupported_categories
        ],
        "model_supported_categories": sorted(
            {spec.category for spec in config.classes.values()}
        ),
        "unavailable_dashboard_fields": sorted(
            UNSUPPORTED_CARD_KEYS[item.key]
            for item in config.unsupported_categories
            if item.key in UNSUPPORTED_CARD_KEYS
        ),
    }
    # Defensive: any configured unsupported card key stays null even if the
    # config gains new unsupported categories.
    for key in unsupported_set:
        field = UNSUPPORTED_CARD_KEYS.get(key)
        if field:
            stats[field] = None
    return stats
