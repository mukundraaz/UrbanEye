"""Shared JSON serializers. All timestamps are emitted as UTC ISO-8601 strings."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import lru_cache

from ai_module.config import ClassSpec, load_ai_config


def iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value.replace(microsecond=0).isoformat() + "Z"


def media_url(path: str | None) -> str | None:
    """Convert a stored uploads/... path into a URL served by StaticFiles."""

    if not path:
        return None
    normalized = path.replace("\\", "/").lstrip("/")
    if normalized.startswith("uploads/"):
        normalized = normalized[len("uploads/") :]
    return f"/uploads/{normalized}"


@lru_cache(maxsize=1)
def _class_specs() -> dict[str, ClassSpec]:
    return load_ai_config(apply_env=False).classes


def class_spec(class_name: str) -> ClassSpec | None:
    return _class_specs().get(class_name)


def serialize_user(user) -> dict:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "created_at": iso_utc(user.created_at),
    }


def serialize_department(department) -> dict:
    return {"id": department.id, "department_name": department.department_name}


def serialize_issue_brief(issue) -> dict | None:
    if issue is None:
        return None
    return {
        "id": issue.id,
        "issue_status": issue.issue_status,
        "department_id": issue.department_id,
        "department_name": issue.department.department_name if issue.department else None,
        "created_at": iso_utc(issue.created_at),
        "updated_at": iso_utc(issue.updated_at),
    }


def serialize_video(video, *, detection_count: int | None = None, gps_record_count: int | None = None) -> dict:
    if detection_count is None:
        detection_count = len(video.detections) if "detections" in video.__dict__ else None
    if gps_record_count is None:
        gps_record_count = len(video.gps_records) if "gps_records" in video.__dict__ else None
    return {
        "id": video.id,
        "filename": video.filename,
        "original_filename": video.original_filename,
        "file_path": video.file_path,
        "file_size_bytes": video.file_size_bytes,
        "duration": round(video.duration, 3) if video.duration is not None else None,
        "fps": round(video.fps, 3) if video.fps is not None else None,
        "width": video.width,
        "height": video.height,
        "upload_time": iso_utc(video.upload_time),
        "processing_status": video.processing_status,
        "processing_progress": video.processing_progress,
        "processed_frames": video.processed_frames,
        "total_frames": video.total_frames,
        "error_message": video.error_message,
        "owner_id": video.owner_id,
        "latitude": video.latitude,
        "longitude": video.longitude,
        "video_start_utc": iso_utc(video.video_start_utc),
        "gps_time_offset_seconds": video.gps_time_offset_seconds,
        "gps_alignment": video.gps_alignment,
        "gps_source_filename": video.gps_source_filename,
        "detection_count": detection_count if detection_count is not None else 0,
        "gps_record_count": gps_record_count if gps_record_count is not None else 0,
    }


def _detection_gps_timestamp(detection) -> str | None:
    """Target UTC time used to match this detection against the GPX track.

    video_start_utc + frame_timestamp + time_offset_seconds = GPS target time.
    Unlocated detections have no matched GPS timestamp.
    """

    video = detection.video
    if video is None or video.video_start_utc is None:
        return None
    if detection.location_status not in {"gps_exact", "gps_interpolated"}:
        return None
    offset = float(video.gps_time_offset_seconds or 0.0)
    target = video.video_start_utc + timedelta(
        seconds=float(detection.frame_timestamp) + offset
    )
    return iso_utc(target)


def serialize_detection(detection) -> dict:
    spec = class_spec(detection.class_name)
    issue = detection.issue
    video = detection.video
    latitude = detection.latitude
    longitude = detection.longitude
    location_status = detection.location_status
    if (
        (latitude is None or longitude is None or location_status == "unavailable")
        and video is not None
        and video.latitude is not None
        and video.longitude is not None
    ):
        latitude = float(video.latitude)
        longitude = float(video.longitude)
        location_status = "manual"
    return {
        "id": detection.id,
        "detection_code": f"DET-{detection.id:05d}",
        "video_id": detection.video_id,
        "detection_class": detection.class_name,
        "class_name": detection.class_name,
        "display_name": spec.display_name if spec else detection.class_name.replace("_", " ").title(),
        "category": spec.category if spec else "road_damage",
        "confidence": round(float(detection.confidence), 4),
        "bbox": {
            "x1": detection.bbox_x1,
            "y1": detection.bbox_y1,
            "x2": detection.bbox_x2,
            "y2": detection.bbox_y2,
        },
        "frame_number": detection.frame_index,
        "frame_index": detection.frame_index,
        "video_timestamp": detection.frame_timestamp,
        "frame_timestamp": detection.frame_timestamp,
        "gps_timestamp": _detection_gps_timestamp(detection),
        "latitude": latitude,
        "longitude": longitude,
        "location_status": location_status,
        "severity": detection.severity,
        "annotated_frame_path": detection.annotated_frame_path,
        "annotated_frame_url": media_url(detection.annotated_frame_path),
        "video_name": video.original_filename if video else None,
        "video_source": video.original_filename if video else None,
        "video": {
            "id": video.id,
            "original_filename": video.original_filename,
            "processing_status": video.processing_status,
            "latitude": video.latitude,
            "longitude": video.longitude,
            "video_start_utc": iso_utc(video.video_start_utc),
            "gps_time_offset_seconds": video.gps_time_offset_seconds,
            "gps_alignment": video.gps_alignment,
        }
        if video
        else None,
        "issue": serialize_issue_brief(issue),
        "created_at": iso_utc(detection.created_at),
    }


def serialize_issue(issue) -> dict:
    detection = issue.detection
    detail = serialize_detection(detection) if detection is not None else None
    return {
        "id": issue.id,
        "detection_id": issue.detection_id,
        "issue_status": issue.issue_status,
        "department_id": issue.department_id,
        "department_name": issue.department.department_name if issue.department else None,
        "created_at": iso_utc(issue.created_at),
        "updated_at": iso_utc(issue.updated_at),
        "detection": detail,
    }


def serialize_gps_record(record) -> dict:
    return {
        "id": record.id,
        "video_id": record.video_id,
        "timestamp": iso_utc(record.timestamp),
        "latitude": record.latitude,
        "longitude": record.longitude,
    }
