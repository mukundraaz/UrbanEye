from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, selectinload

from ai_module.gps_sync import format_utc
from backend.api.deps import get_current_user
from backend.database.connection import get_db
from backend.models.detection import Detection
from backend.models.issue import Issue
from backend.models.user import User
from backend.services.serializers import serialize_detection, serialize_issue

router = APIRouter()

CSV_COLUMNS = [
    "id",
    "detection_code",
    "video_id",
    "video_source",
    "class_name",
    "display_name",
    "category",
    "confidence",
    "bbox_x1",
    "bbox_y1",
    "bbox_x2",
    "bbox_y2",
    "frame_timestamp",
    "latitude",
    "longitude",
    "location_status",
    "severity",
    "annotated_frame_path",
    "issue_id",
    "issue_status",
    "department_name",
    "created_at",
]

VALID_SEVERITIES = {"low", "medium", "high", "critical"}


def _filtered_detections(
    db: Session,
    *,
    video_id: int | None,
    severity: str | None,
    class_name: str | None,
) -> list[Detection]:
    query = db.query(Detection).options(
        selectinload(Detection.video),
        selectinload(Detection.issue).selectinload(Issue.department),
    )
    if video_id is not None:
        query = query.filter(Detection.video_id == video_id)
    if severity and severity != "all":
        if severity not in VALID_SEVERITIES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid severity filter.",
            )
        query = query.filter(Detection.severity == severity)
    if class_name and class_name != "all":
        query = query.filter(Detection.class_name == class_name)
    return query.order_by(Detection.created_at.asc(), Detection.id.asc()).all()


def _csv_row(item: dict) -> dict:
    issue = item.get("issue") or {}
    return {
        "id": item["id"],
        "detection_code": item["detection_code"],
        "video_id": item["video_id"],
        "video_source": item.get("video_source"),
        "class_name": item["class_name"],
        "display_name": item["display_name"],
        "category": item["category"],
        "confidence": item["confidence"],
        "bbox_x1": item["bbox"]["x1"],
        "bbox_y1": item["bbox"]["y1"],
        "bbox_x2": item["bbox"]["x2"],
        "bbox_y2": item["bbox"]["y2"],
        "frame_timestamp": item["frame_timestamp"],
        "latitude": item["latitude"],
        "longitude": item["longitude"],
        "location_status": item["location_status"],
        "severity": item["severity"],
        "annotated_frame_path": item["annotated_frame_path"],
        "issue_id": issue.get("id"),
        "issue_status": issue.get("issue_status"),
        "department_name": issue.get("department_name"),
        "created_at": item["created_at"],
    }


@router.get("/detections.csv")
def export_detections_csv(
    video_id: int | None = Query(None, ge=1),
    severity: str | None = Query(None),
    class_name: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    detections = _filtered_detections(
        db, video_id=video_id, severity=severity, class_name=class_name
    )
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for detection in detections:
        writer.writerow(_csv_row(serialize_detection(detection)))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="urbaneye_detections_{stamp}.csv"'
        },
    )


@router.get("/detections.json")
def export_detections_json(
    video_id: int | None = Query(None, ge=1),
    severity: str | None = Query(None),
    class_name: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    detections = _filtered_detections(
        db, video_id=video_id, severity=severity, class_name=class_name
    )
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    payload = {
        "report": "Urban Eye Detection Report",
        "generated_at": stamp,
        "filters": {
            "video_id": video_id,
            "severity": severity if severity and severity != "all" else None,
            "class_name": class_name if class_name and class_name != "all" else None,
        },
        "count": len(detections),
        "detections": [serialize_detection(detection) for detection in detections],
    }
    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="urbaneye_detections_{stamp.replace(":", "")}.json"'
        },
    )


@router.get("/issues.csv")
def export_issues_csv(
    issue_status: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Issue).options(
        selectinload(Issue.department),
        selectinload(Issue.detection).selectinload(Detection.video),
        selectinload(Issue.detection).selectinload(Detection.issue).selectinload(Issue.department),
    )
    if issue_status and issue_status != "all":
        query = query.filter(Issue.issue_status == issue_status)
    issues = query.order_by(Issue.id.asc()).all()
    columns = [
        "issue_id",
        "detection_id",
        "detection_code",
        "class_name",
        "severity",
        "latitude",
        "longitude",
        "location_status",
        "issue_status",
        "department_id",
        "department_name",
        "video_id",
        "frame_timestamp",
        "created_at",
        "updated_at",
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for issue in issues:
        item = serialize_issue(issue)
        detection = item.get("detection") or {}
        writer.writerow(
            {
                "issue_id": item["id"],
                "detection_id": item["detection_id"],
                "detection_code": detection.get("detection_code"),
                "class_name": detection.get("class_name"),
                "severity": detection.get("severity"),
                "latitude": detection.get("latitude"),
                "longitude": detection.get("longitude"),
                "location_status": detection.get("location_status"),
                "issue_status": item["issue_status"],
                "department_id": item["department_id"],
                "department_name": item["department_name"],
                "video_id": detection.get("video_id"),
                "frame_timestamp": detection.get("frame_timestamp"),
                "created_at": item["created_at"],
                "updated_at": item["updated_at"],
            }
        )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="urbaneye_issues_{stamp}.csv"'},
    )


@router.get("/issues.json")
def export_issues_json(
    issue_status: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Issue).options(
        selectinload(Issue.department),
        selectinload(Issue.detection).selectinload(Detection.video),
        selectinload(Issue.detection).selectinload(Detection.issue).selectinload(Issue.department),
    )
    if issue_status and issue_status != "all":
        query = query.filter(Issue.issue_status == issue_status)
    issues = query.order_by(Issue.id.asc()).all()
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    payload = {
        "report": "Urban Eye Issue Report",
        "generated_at": stamp,
        "filters": {"issue_status": issue_status if issue_status and issue_status != "all" else None},
        "count": len(issues),
        "issues": [serialize_issue(issue) for issue in issues],
    }
    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="urbaneye_issues_{stamp.replace(":", "")}.json"'
        },
    )
